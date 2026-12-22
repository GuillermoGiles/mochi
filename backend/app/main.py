"""Backend del RAG de Mochi: guarda y busca fragmentos de los apuntes. En Vercel lo carga api/rag.py.

Las respuestas del asistente las sigue armando /api/ia: si esto se cae, el asistente anda igual.
"""

import logging

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import buscar, ingesta
from .acceso import Usuario
from .config import CONSENTIMIENTO_VERSION, FaltaConfigurar, activo
from .db import como
from .embeddings import Cuota, GeminiError

log = logging.getLogger("rag")
MOTIVOS = ("not found", "password", "resolve", "refused", "timeout", "ssl", "too many", "unreachable")
app = FastAPI(title="Mochi RAG", docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(ingesta.rutas)
app.include_router(buscar.rutas)


@app.exception_handler(HTTPException)
def error_http(_: Request, e: HTTPException):
    # Mismo formato que el resto de la API de Mochi: {"error": "codigo"}.
    return JSONResponse({"error": e.detail}, e.status_code, headers={"Cache-Control": "no-store"})


@app.exception_handler(psycopg.Error)
@app.exception_handler(FaltaConfigurar)
def error_base(_: Request, e: Exception):
    # Solo el tipo de error: el mensaje puede traer datos de la conexión o texto de los apuntes.
    # Los de conexión no traen código, así que se anota qué palabra conocida aparece.
    motivo = getattr(e, "sqlstate", None) or next((m for m in MOTIVOS if m in str(e).lower()), "")
    log.error("RAG no disponible: %s %s", type(e).__name__, motivo)
    return JSONResponse({"error": "no_disponible"}, 503, headers={"Cache-Control": "no-store"})


@app.exception_handler(Cuota)
def error_cuota(_: Request, e: Cuota):
    return JSONResponse({"error": "cuota", "reintentar_en": e.segundos, "diaria": e.diaria}, 429)


@app.exception_handler(GeminiError)
def error_gemini(_: Request, e: GeminiError):
    log.error("Gemini: %s", e)
    return JSONResponse({"error": e.codigo}, 503)


@app.exception_handler(RequestValidationError)
def error_datos(_: Request, e: RequestValidationError):
    # La respuesta por defecto devuelve lo que se mandó, que puede ser un apunte entero.
    return JSONResponse({"error": "datos_invalidos"}, 422)


@app.middleware("http")
async def sin_cache(request: Request, call_next):
    r = await call_next(request)
    r.headers["Cache-Control"] = "no-store"
    return r


@app.get("/api/rag/salud")
def salud():
    """Para comprobar que el backend está publicado y llega a la base. No mira la sesión ni muestra datos."""
    if activo():
        with como("salud") as db:
            db.execute("select from rag.consentimientos limit 1")
    return {"ok": True, "activo": activo()}


@app.get("/api/rag/estado")
def estado(u: Usuario):
    """Si aceptó guardar fragmentos y qué hay indexado, por materia."""
    with como(u) as db:
        fila = db.execute("select version from rag.consentimientos").fetchone()
        materias = db.execute(
            """
            select d.materia_id, max(d.materia), count(*),
                   count(*) filter (where d.estado = 'listo'),
                   count(*) filter (where d.estado = 'sin_texto'),
                   count(*) filter (where d.hash_nuevo is not null)
            from rag.documentos d group by d.materia_id order by 2
            """
        ).fetchall()
    return {
        "consentimiento": bool(fila) and fila[0] == CONSENTIMIENTO_VERSION,
        "consentimiento_version": CONSENTIMIENTO_VERSION,
        "materias": [
            {"materia_id": m, "materia": n, "archivos": t, "listos": l, "sin_texto": s, "indexando": i}
            for m, n, t, l, s, i in materias
        ],
    }


class Consentimiento(BaseModel):
    version: int


@app.put("/api/rag/consentimiento")
def aceptar(c: Consentimiento, u: Usuario):
    # La versión que manda la app es la del texto que se mostró: si es vieja, hay que mostrar el nuevo.
    if c.version != CONSENTIMIENTO_VERSION:
        raise HTTPException(409, "consentimiento_viejo")
    with como(u) as db:
        db.execute(
            """
            insert into rag.consentimientos (usuario, version) values (%s, %s)
            on conflict (usuario) do update set version = excluded.version, aceptado_en = now()
            """,
            [u, c.version],
        )
    return {"ok": True}


@app.delete("/api/rag/indice")
def borrar_indice(u: Usuario):
    """Borra todo lo guardado de la persona, y también su permiso."""
    with como(u) as db:
        db.execute("delete from rag.consentimientos where usuario = %s", [u])
    return {"ok": True}
