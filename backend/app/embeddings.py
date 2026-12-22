"""Convierte texto en vectores con Gemini.

Se llama a la API REST directamente: es un solo pedido y evita sumar una librería.
"""

import hashlib
import json
import math
import os
import re
import urllib.error
import urllib.request

from .config import env

DIMENSIONES = 768
POR_TANDA = 50
URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:batchEmbedContents"
# Modelo de mentira para desarrollar y testear sin clave ni internet (ver _de_prueba).
PRUEBA = "prueba"


def modelo() -> str:
    return os.environ.get("RAG_MODELO") or "gemini-embedding-2"


class Cuota(Exception):
    def __init__(self, segundos: int, diaria: bool):
        self.segundos, self.diaria = segundos, diaria


class GeminiError(Exception):
    """codigo: 'gemini_clave' (hay que arreglar la configuración) o 'gemini_caido' (se puede reintentar)."""

    def __init__(self, codigo: str, status: int | None = None):
        super().__init__(f"{codigo} {status or ''}".strip())
        self.codigo = codigo


def de_documentos(fragmentos: list[tuple[str, str]]) -> list[list[float]]:
    """Vectores de (título, texto). gemini-embedding-2 distingue documentos de preguntas por este formato."""
    return _pedir([f"title: {titulo or 'none'} | text: {texto}" for titulo, texto in fragmentos])


def de_pregunta(pregunta: str) -> list[float]:
    # Alguien está esperando la respuesta: si Gemini tarda, conviene seguir sin vectores.
    return de_preguntas([pregunta], espera=8)[0]


def de_preguntas(preguntas: list[str], espera: int = 45) -> list[list[float]]:
    return _pedir([f"task: search result | query: {p}" for p in preguntas], espera)


def _pedir(textos: list[str], espera: int = 45) -> list[list[float]]:
    nombre = modelo()
    if nombre == PRUEBA:
        return [_de_prueba(t) for t in textos]
    # Un pedido por texto: varios textos en un mismo "content" darían un solo vector mezclado.
    cuerpo = {
        "requests": [
            {
                "model": f"models/{nombre}",
                "content": {"parts": [{"text": t}]},
                "embedContentConfig": {"outputDimensionality": DIMENSIONES},
            }
            for t in textos
        ]
    }
    pedido = urllib.request.Request(
        URL.format(nombre),
        json.dumps(cuerpo).encode(),
        {"Content-Type": "application/json", "x-goog-api-key": env("GEMINI_API_KEY")},
    )
    try:
        with urllib.request.urlopen(pedido, timeout=espera) as r:
            vectores = [e["values"] for e in json.load(r)["embeddings"]]
    except urllib.error.HTTPError as e:
        raise _error(e.code, e.read()) from None
    except (OSError, ValueError, KeyError):
        raise GeminiError("gemini_caido") from None
    if len(vectores) != len(textos) or any(len(v) != DIMENSIONES for v in vectores):
        raise GeminiError("gemini_caido")
    return vectores


def _error(status: int, cuerpo: bytes) -> Exception:
    texto = cuerpo.decode(errors="replace")
    if status == 429:
        espera = re.search(r'"retryDelay":\s*"(\d+)', texto)
        return Cuota(min(int(espera[1]) + 1 if espera else 30, 3600), "PerDay" in texto)
    if status in (401, 403) or "API_KEY_INVALID" in texto:
        return GeminiError("gemini_clave", status)
    return GeminiError("gemini_caido", status)


def _de_prueba(texto: str) -> list[float]:
    """Cuenta palabras en 768 casilleros. No entiende significados: sirve para probar el recorrido, no la calidad."""
    v = [0.0] * DIMENSIONES
    for palabra in re.findall(r"\w+", texto.lower()):
        v[int.from_bytes(hashlib.md5(palabra.encode()).digest()[:4]) % DIMENSIONES] += 1
    norma = math.sqrt(sum(x * x for x in v)) or 1
    return [x / norma for x in v]
