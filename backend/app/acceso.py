"""Quién puede usar el RAG, y si aceptó guardar fragmentos."""

from typing import Annotated

from fastapi import Cookie, Depends, HTTPException
from psycopg import Connection

from .config import CONSENTIMIENTO_VERSION, activo, habilitado
from .sesion import COOKIE, email_de_sesion, id_usuario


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


def exigir_consentimiento(db: Connection) -> None:
    fila = db.execute("select version from rag.consentimientos").fetchone()
    if not fila or fila[0] != CONSENTIMIENTO_VERSION:
        raise HTTPException(403, "sin_consentimiento")
