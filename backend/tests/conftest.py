"""Los tests corren contra un Postgres de verdad (RLS no se puede simular), en una base descartable."""

import os
import subprocess
import uuid
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from backend.app.main import app
from backend.migrar import migrar

RAIZ = Path(__file__).resolve().parents[2]
ADMIN = os.environ.get("RAG_TEST_URL", "postgresql://postgres:local@localhost:5433/postgres")
# Los roles son de todo el servidor, no de una base: los tests le ponen esta contraseña a rag_app.
# Es la misma de la guía (backend/README.md), así correrlos no rompe el entorno local.
CLAVE = "local"
if conninfo_to_dict(ADMIN).get("host") not in ("localhost", "127.0.0.1"):
    pytest.exit("Los tests cambian la contraseña de rag_app: solo se corren contra un Postgres local.", 2)


@pytest.fixture(scope="session")
def admin_url():
    nombre = f"rag_test_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(ADMIN, autocommit=True, connect_timeout=3) as c:
        c.execute(sql.SQL("create database {}").format(sql.Identifier(nombre)))
    url = make_conninfo(ADMIN, dbname=nombre)
    try:
        migrar(url, CLAVE)
        yield url
    finally:
        with psycopg.connect(ADMIN, autocommit=True) as c:
            c.execute(sql.SQL("drop database {} with (force)").format(sql.Identifier(nombre)))


@pytest.fixture(autouse=True)
def entorno(monkeypatch, admin_url):
    monkeypatch.setenv("SESSION_SECRET", "secreto-de-test")
    monkeypatch.setenv("RAG_ACTIVO", "1")
    monkeypatch.setenv("RAG_USUARIOS", "ana@test.com, beto@test.com")
    monkeypatch.setenv("RAG_MODELO", "prueba")
    monkeypatch.setenv("RAG_DATABASE_URL", make_conninfo(admin_url, user="rag_app", password=CLAVE))
    yield
    with psycopg.connect(admin_url) as c:
        c.execute("truncate rag.consentimientos cascade")


@pytest.fixture(scope="session")
def sellar():
    """Crea cookies con el código real de Mochi (api/_shared.ts), no con una copia en Python."""
    import json

    def f(datos: dict, secreto="secreto-de-test") -> str:
        js = "import {seal} from './api/_shared.ts'; process.stdout.write(await seal(JSON.parse(process.argv[1])))"
        return subprocess.run(
            ["node", "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", js, json.dumps(datos)],
            cwd=RAIZ, env={**os.environ, "SESSION_SECRET": secreto}, check=True, capture_output=True, text=True,
        ).stdout

    return f


@pytest.fixture(scope="session")
def cookies(sellar):
    return {n: sellar({"rt": "x", "user": {"email": f"{n}@test.com", "name": n}}) for n in ("ana", "beto", "caro")}


@pytest.fixture
def cliente(cookies):
    def f(nombre: str | None = None, cookie: str | None = None) -> TestClient:
        valor = cookie or (cookies[nombre] if nombre else None)
        return TestClient(app, cookies={"facu_session": valor} if valor else None)

    return f
