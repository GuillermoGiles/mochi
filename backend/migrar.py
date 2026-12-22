"""Aplica los .sql de backend/sql que falten, en orden, y le pone la contraseña al rol del backend.

    RAG_ADMIN_URL=postgresql://postgres:...@host:5432/postgres RAG_APP_PASSWORD=... python -m backend.migrar

RAG_ADMIN_URL es solo para esto: no se carga en Vercel.
"""

import os
from pathlib import Path

import psycopg
from psycopg import sql

SQL = Path(__file__).parent / "sql"


def migrar(url: str, password: str | None = None) -> list[str]:
    nuevas = []
    with psycopg.connect(url) as conn:
        conn.execute("create schema if not exists rag")
        conn.execute("create table if not exists rag.migraciones (nombre text primary key, aplicada_en timestamptz not null default now())")
        conn.execute("alter table rag.migraciones enable row level security")
        hechas = {n for (n,) in conn.execute("select nombre from rag.migraciones")}
        for archivo in sorted(SQL.glob("*.sql")):
            if archivo.name in hechas:
                continue
            conn.execute(archivo.read_text(encoding="utf-8"))
            conn.execute("insert into rag.migraciones (nombre) values (%s)", [archivo.name])
            nuevas.append(archivo.name)
        if password:
            # Se manda ya cifrada (SCRAM): la contraseña no queda en los registros de la base.
            cifrada = conn.pgconn.encrypt_password(password.encode(), b"rag_app", b"scram-sha-256").decode()
            conn.execute(sql.SQL("alter role rag_app password {}").format(sql.Literal(cifrada)))
    return nuevas


if __name__ == "__main__":
    hechas = migrar(os.environ["RAG_ADMIN_URL"], os.environ.get("RAG_APP_PASSWORD"))
    print("Aplicadas:", ", ".join(hechas) if hechas else "ninguna, ya estaba al día")
