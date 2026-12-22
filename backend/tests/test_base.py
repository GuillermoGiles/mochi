"""Lo que garantiza la base aunque el código de arriba se equivoque."""

import os

import psycopg
import pytest

from backend.app.db import como
from backend.app.sesion import id_usuario
from backend.migrar import migrar

VECTOR = "[" + ",".join(["0.1"] * 768) + "]"


def cargar(email: str, texto="La clave primaria identifica cada fila", drive_id="f1") -> tuple[str, int]:
    u = id_usuario(email)
    with como(u) as db:
        db.execute("insert into rag.consentimientos (usuario, version) values (%s, 1) on conflict do nothing", [u])
        doc = db.execute(
            "insert into rag.documentos (usuario, drive_id, materia_id, materia, nombre, estado, hash)"
            " values (%s, %s, 'm1', 'Bases', 'C1.pdf', 'listo', 'h') returning id",
            [u, drive_id],
        ).fetchone()[0]
        fragmento(db, u, doc, texto)
    return u, doc


def fragmento(db, u, doc, texto="x", orden=0, pagina=(1, 1)):
    db.execute(
        "insert into rag.fragmentos (usuario, documento_id, hash, orden, texto, pagina_desde, pagina_hasta, embedding)"
        " values (%s, %s, 'h', %s, %s, %s, %s, %s)",
        [u, doc, orden, texto, *pagina, VECTOR],
    )


def test_cada_uno_ve_solo_lo_suyo_aunque_la_consulta_no_filtre():
    ana, _ = cargar("ana@test.com", "texto de ana")
    beto, _ = cargar("beto@test.com", "texto de beto")
    with como(ana) as db:
        assert db.execute("select texto from rag.fragmentos").fetchall() == [("texto de ana",)]
        assert db.execute("update rag.documentos set nombre = 'x' where usuario = %s", [beto]).rowcount == 0
        assert db.execute("delete from rag.fragmentos where usuario = %s", [beto]).rowcount == 0


def test_sin_usuario_no_se_ve_nada():
    cargar("ana@test.com")
    with psycopg.connect(os.environ["RAG_DATABASE_URL"]) as db:
        assert db.execute("select count(*) from rag.fragmentos").fetchone() == (0,)
        assert db.execute("select count(*) from rag.documentos").fetchone() == (0,)


def test_el_usuario_no_queda_puesto_en_la_conexion():
    # Es lo que pasaría con el pooler: la misma conexión atiende después a otra persona.
    ana, _ = cargar("ana@test.com")
    with psycopg.connect(os.environ["RAG_DATABASE_URL"]) as db:
        with db.transaction():
            db.execute("select set_config('app.usuario', %s, true)", [ana])
            assert db.execute("select count(*) from rag.fragmentos").fetchone() == (1,)
        db.commit()
        assert db.execute("select count(*) from rag.fragmentos").fetchone() == (0,)


def test_no_se_puede_escribir_a_nombre_de_otro():
    ana, doc_ana = cargar("ana@test.com")
    beto, _ = cargar("beto@test.com")
    with pytest.raises(psycopg.errors.InsufficientPrivilege), como(beto) as db:
        fragmento(db, ana, doc_ana, orden=1)
    # Con su propio nombre pero en el documento de otra persona: lo frena la clave foránea.
    with pytest.raises(psycopg.errors.ForeignKeyViolation), como(beto) as db:
        fragmento(db, beto, doc_ana, orden=1)


def test_sin_consentimiento_no_se_guarda():
    u = id_usuario("ana@test.com")
    with pytest.raises(psycopg.errors.ForeignKeyViolation), como(u) as db:
        db.execute(
            "insert into rag.documentos (usuario, drive_id, materia_id, materia, nombre) values (%s, 'f', 'm', 'M', 'N')", [u]
        )


def test_el_rol_no_puede_saltear_los_permisos():
    with psycopg.connect(os.environ["RAG_DATABASE_URL"]) as db:
        assert db.execute("select rolsuper, rolbypassrls from pg_roles where rolname = current_user").fetchone() == (False, False)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("alter table rag.fragmentos disable row level security")


def test_borrar_mi_indice_borra_todo_lo_mio_y_nada_mas(cliente, admin_url):
    cargar("ana@test.com")
    cargar("beto@test.com")
    assert cliente("ana").delete("/api/rag/indice").status_code == 200
    with psycopg.connect(admin_url) as db:
        for tabla in ("consentimientos", "documentos", "fragmentos"):
            assert db.execute(f"select usuario from rag.{tabla}").fetchall() == [(id_usuario("beto@test.com"),)]


def test_estado_cuenta_por_materia(cliente):
    cargar("ana@test.com")
    cargar("beto@test.com")
    assert cliente("ana").get("/api/rag/estado").json()["materias"] == [
        {"materia_id": "m1", "materia": "Bases", "archivos": 1, "listos": 1, "sin_texto": 0, "con_error": 0}
    ]


def test_pagina_invalida_no_entra():
    u, doc = cargar("ana@test.com")
    for pagina in ((0, 1), (3, 2), (1, None)):
        with pytest.raises(psycopg.errors.CheckViolation), como(u) as db:
            fragmento(db, u, doc, orden=1, pagina=pagina)


@pytest.mark.parametrize(
    "texto, consulta",
    [
        ("La normalización evita redundancia", "normalizaciones"),
        ("Las normalizaciones evitan redundancia", "normalización"),
        ("La normalización evita redundancia", "normalizacion"),
        ("Análisis de árboles", "analisis"),
        ("Análisis de árboles", "arbol"),
    ],
)
def test_full_text_en_espanol(texto, consulta):
    u, _ = cargar("ana@test.com", texto)
    with como(u) as db:
        n = db.execute(
            "select count(*) from rag.fragmentos where busqueda @@"
            " (plainto_tsquery('pg_catalog.spanish', %(q)s) || plainto_tsquery('rag.es', %(q)s))",
            {"q": consulta},
        ).fetchone()
    assert n == (1,)


def test_migrar_dos_veces_no_hace_nada(admin_url):
    assert migrar(admin_url) == []
