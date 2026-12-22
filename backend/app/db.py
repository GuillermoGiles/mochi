"""Conexión a Postgres, siempre a nombre de un usuario."""

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg

from .config import env


@contextmanager
def como(usuario: str) -> Iterator[psycopg.Connection]:
    """Abre una transacción en la que RLS solo deja ver y tocar lo de ese usuario.

    Se confirma al salir, o se deshace si hubo un error. El usuario vale solo en esta transacción
    (tercer parámetro, true): el pooler de Supabase reparte la misma conexión entre varios pedidos
    y no puede quedar puesto el del anterior. Por el pooler tampoco se usan sentencias preparadas.
    """
    with psycopg.connect(env("RAG_DATABASE_URL"), prepare_threshold=None, connect_timeout=5) as conn:
        conn.execute("select set_config('app.usuario', %s, true), set_config('statement_timeout', '15s', true)", [usuario])
        yield conn
