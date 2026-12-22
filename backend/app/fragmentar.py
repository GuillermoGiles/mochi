"""Parte el texto de un archivo en fragmentos para buscar.

Cada fragmento junta oraciones enteras hasta unos 1500 caracteres (alrededor de 400 tokens): alcanza para
tener una idea completa y es chico como para citarlo. Si el corte cae en medio de un texto, el siguiente
repite el final del anterior, así una idea partida al medio se encuentra igual.
"""

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass

# Si cambia algo que altera los fragmentos, subir el número: todo se vuelve a indexar.
VERSION = 1

MAXIMO = 1500
MINIMO_PAGINA = 400
SOLAPE = 200


@dataclass(frozen=True)
class Parte:
    """Un pedazo del archivo tal como viene: una página de PDF, una sección de Word, una hoja de Excel."""

    texto: str
    pagina: int | None = None
    seccion: str | None = None


@dataclass(frozen=True)
class Fragmento:
    texto: str
    pagina_desde: int | None
    pagina_hasta: int | None
    seccion: str | None


LIGADURAS = str.maketrans({"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl", "\u00ad": None, "\u00a0": " ", "\t": " ", "\r": "\n"})


def normalizar(texto: str) -> str:
    # NFC y no NFKC: NFKC convierte x² en x2, y en apuntes de matemática eso cambia el significado.
    texto = unicodedata.normalize("NFC", texto.replace("\r\n", "\n").translate(LIGADURAS))
    # Postgres no acepta el carácter nulo, que aparece en algunos PDF.
    texto = "".join(c for c in texto if c == "\n" or unicodedata.category(c) not in ("Cc", "Cs"))
    texto = re.sub(r"(?<=[^\W\d_])-\n(?=[a-záéíóúüñ])", "", texto)  # palabra cor-\ntada al final del renglón
    texto = re.sub(r" +", " ", texto)
    texto = re.sub(r" ?\n ?", "\n", texto)
    return re.sub(r"\n{3,}", "\n\n", texto).strip()


def letras(texto: str) -> int:
    return sum(c.isalnum() for c in texto)


def sin_texto(partes: list[Parte]) -> bool:
    """True si es un escaneo. No cuenta lo repetido: "Escaneado con CamScanner" en cada hoja no es texto."""
    return sum(letras(t) for t in {p.texto for p in partes}) < 15 * max(len(partes), 1)


def _oraciones(texto: str) -> list[str]:
    limite = MAXIMO - SOLAPE
    salida = []
    for o in re.split(r"(?<=[.!?])(?=\s)|(?<=\n)", texto):
        while len(o) > limite:  # sin puntos ni renglones: se corta en un espacio
            corte = o.rfind(" ", limite // 2, limite) + 1 or limite
            salida.append(o[:corte])
            o = o[corte:]
        if o:
            salida.append(o)
    return salida


def fragmentar(partes: list[Parte]) -> list[Fragmento]:
    """Espera las partes ya normalizadas."""
    salida: list[Fragmento] = []
    actual: list[tuple[str, Parte]] = []
    nuevas = 0  # oraciones que no son repetidas del fragmento anterior

    def largo() -> int:
        return sum(len(o) for o, _ in actual)

    def cerrar(solapar: bool) -> None:
        nonlocal actual, nuevas
        texto = "".join(o for o, _ in actual).strip()
        if nuevas and letras(texto):
            paginas = [p.pagina for _, p in actual if p.pagina]
            salida.append(Fragmento(texto, min(paginas, default=None), max(paginas, default=None), actual[-1][1].seccion))
        cola: list[tuple[str, Parte]] = []
        if solapar:
            for o in reversed(actual):
                if sum(len(x) for x, _ in cola) + len(o[0]) > SOLAPE:
                    break
                cola.insert(0, o)
        actual, nuevas = cola, 0

    for i, parte in enumerate(partes):
        if i and actual:
            anterior = actual[-1][1]
            if parte.seccion != anterior.seccion:
                cerrar(False)
            elif largo() >= MINIMO_PAGINA:
                # Una página por fragmento, para citar con precisión. Las muy cortas (diapositivas) se juntan.
                # Solo se repite el final si la oración sigue en la página siguiente.
                sigue = parte.texto[:1].islower() and actual[-1][0].rstrip()[-1:] not in ".!?:;"
                cerrar(sigue)
            if actual:  # que no se peguen la última palabra de una página y la primera de la otra
                actual[-1] = (actual[-1][0].rstrip() + "\n", anterior)
        for o in _oraciones(parte.texto):
            if actual and largo() + len(o) > MAXIMO:
                cerrar(True)
            actual.append((o, parte))
            nuevas += 1
    cerrar(False)
    return salida


def huella(partes: list[Parte], receta: str) -> str:
    """Cambia si cambia el texto, dónde está, o la forma de indexarlo. No depende del nombre del archivo."""
    datos = json.dumps([receta, [[p.texto, p.pagina, p.seccion] for p in partes]], ensure_ascii=False)
    return hashlib.sha256(datos.encode()).hexdigest()
