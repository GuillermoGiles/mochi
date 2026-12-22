"""Backend del RAG de Mochi: guarda y busca fragmentos de los apuntes. En Vercel lo carga api/rag.py.

Las respuestas del asistente las sigue armando /api/ia: si esto se cae, el asistente anda igual.
"""

import logging
from typing import Annotated

import psycopg
from fastapi import Cookie, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .config import CONSENTIMIENTO_VERSION, FaltaConfigurar, activo, habilitado
from .db import como
from .sesion import COOKIE, email_de_sesion, id_usuario

log = logging.getLogger("rag")
app = FastAPI(title="Mochi RAG", docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(HTTPException)
def error_http(_: Request, e: HTTPException):
    # Mismo formato que el resto de la API de Mochi: {"error": "codigo"}.
    return JSONResponse({"error": e.detail}, e.status_code, headers={"Cache-Control": "no-store"})


@app.exception_handler(psycopg.Error)
@app.exception_handler(FaltaConfigurar)
def error_base(_: Request, e: Exception):
    # Solo el tipo de error: el mensaje puede traer datos de la conexión o texto de los apuntes.
    log.error("RAG no disponible: %s %s", type(e).__name__, getattr(e, "sqlstate", None) or "")
    return JSONResponse({"error": "no_disponible"}, 503, headers={"Cache-Control": "no-store"})


@app.middleware("http")
async def sin_cache(request: Request, call_next):
    r = await call_next(request)
    r.headers["Cache-Control"] = "no-store"
    return r


def usuario(facu_session: Annotated[str | None, Cookie(alias=COOKIE)] = None) -> str:
    if not activo():
        raise HTTPException(404, "apagado")
    email = email_de_sesion(facu_session)
    if not email:
        raise HTTPException(401, "sin_sesion")
    if not habilitado(email):
        raise HTTPException(403, "no_habilitado")
    return id_usuario(email)


Usuario = Annotated[str, Depends(usuario)]


@app.get("/api/rag/salud")
def salud():
    """Para comprobar que el backend está publicado. No mira la base ni la sesión."""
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
                   count(*) filter (where d.estado = 'error')
            from rag.documentos d group by d.materia_id order by 2
            """
        ).fetchall()
    return {
        "consentimiento": bool(fila) and fila[0] == CONSENTIMIENTO_VERSION,
        "consentimiento_version": CONSENTIMIENTO_VERSION,
        "materias": [
            {"materia_id": m, "materia": n, "archivos": t, "listos": l, "sin_texto": s, "con_error": e}
            for m, n, t, l, s, e in materias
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
