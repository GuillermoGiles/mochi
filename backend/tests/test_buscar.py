import pytest

from backend.app import embeddings, ingesta
from backend.app.db import como
from backend.app.sesion import id_usuario
from backend.tests.test_ingesta import ana, doc, indexar, subir  # noqa: F401

CLAVES = "La clave foránea apunta a la clave primaria de otra tabla y mantiene la integridad referencial."
INDICES = "Un índice B-tree acelera las búsquedas por igualdad y por rango. Ocupa espacio en disco."
XSS = "En un ataque XSS el navegador ejecuta el script del atacante. Se evita escapando lo que se muestra."


def buscar(c, pregunta, **kw):
    r = c.post("/api/rag/buscar", json={"pregunta": pregunta, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def ids(r):
    return [x["drive_id"] for x in r["resultados"]]


@pytest.fixture
def apuntes(ana):  # noqa: F811
    subir(ana, "claves", "Portada de la clase, con bastante texto como para no juntarse. " * 8, CLAVES * 5)
    subir(ana, "indices", INDICES)
    subir(ana, "xss", XSS, materia="m2")
    indexar(ana)
    indexar(ana, "m2")
    return ana


@pytest.fixture
def sin_gemini(monkeypatch):
    def f(error):
        def falla(_):
            raise error

        monkeypatch.setattr(embeddings, "de_pregunta", falla)

    return f


@pytest.mark.parametrize("modo", ["hibrida", "vectorial", "texto"])
def test_encuentra_y_dice_de_donde_sale(apuntes, modo):
    r = buscar(apuntes, "¿Qué es una clave foránea?", modo=modo)
    p = r["resultados"][0]
    assert (p["drive_id"], p["pagina_desde"], p["pagina_hasta"], p["materia"]) == ("claves", 2, 2, "Bases")
    assert "integridad referencial" in p["texto"] and r["indexado"] and not r["solo_texto"]
    assert (p["puesto_vectorial"], p["puesto_texto"]) == (None if modo == "texto" else 1, None if modo == "vectorial" else 1)


def test_por_significado_va_primero_y_por_palabras_conserva_su_lugar(ana, monkeypatch):  # noqa: F811
    # Diez apuntes, del más al menos parecido por significado. Solo el último tiene la palabra buscada.
    for i in range(10):
        subir(ana, f"d{i}", f"Apunte de relleno para comparar. {'esternocleidomastoideo' if i == 9 else 'nada'}")
    indexar(ana)
    with como(id_usuario("ana@test.com")) as db:
        for i in range(10):
            v = [1.0, i / 10] + [0.0] * (embeddings.DIMENSIONES - 2)
            db.execute(
                "update rag.fragmentos f set embedding = %s::extensions.vector from rag.documentos d where d.id = f.documento_id and d.drive_id = %s",
                [str(v), f"d{i}"],
            )
    monkeypatch.setattr(embeddings, "de_pregunta", lambda _: [1.0] + [0.0] * (embeddings.DIMENSIONES - 1))
    r = buscar(ana, "esternocleidomastoideo", limite=5)
    assert ids(r) == ["d0", "d1", "d2", "d9", "d3"]
    # Si sale en las dos, aparece una sola vez.
    assert sorted(ids(buscar(ana, "apunte", limite=20))) == [f"d{i}" for i in range(10)]


def test_filtro_por_materia(apuntes):
    assert ids(buscar(apuntes, "ataque xss clave foránea", materia_id="m2")) == ["xss"]
    assert "xss" not in ids(buscar(apuntes, "ataque xss", materia_id="m1"))
    assert buscar(apuntes, "ataque", materia_id="otra") == {"resultados": [], "solo_texto": False, "indexado": False}


@pytest.mark.parametrize("pregunta", ["indice", "ÍNDICES", "¿Cómo funcionan los índices?", "índice inexistente palabrarara", "b-tree"])
def test_palabras_con_y_sin_tilde_plural_y_sobrantes(apuntes, pregunta):
    assert ids(buscar(apuntes, pregunta, modo="texto")) == ["indices"]


@pytest.mark.parametrize("pregunta", ["¿qué es?", "???", "¿Cómo y cuándo?", "'; select 1; --", "a & | ! ( <-> :*", "\\ ' \" %s %(k)s", "fotosíntesis"])
def test_preguntas_raras_no_fallan_ni_encuentran(apuntes, pregunta):
    assert ids(buscar(apuntes, pregunta, modo="texto")) == []


def test_preguntas_invalidas(apuntes):
    for malo in ({"pregunta": "  "}, {"pregunta": "\x00"}, {"pregunta": "x" * 1001}, {"pregunta": "x", "limite": 100}, {}):
        r = apuntes.post("/api/rag/buscar", json=malo)
        assert (r.status_code, r.json()) == (422, {"error": "datos_invalidos"})


@pytest.mark.parametrize("error", [embeddings.Cuota(30, True), embeddings.GeminiError("gemini_caido"), embeddings.GeminiError("gemini_clave")])
def test_sin_gemini_busca_por_palabras_y_avisa(apuntes, sin_gemini, error):
    sin_gemini(error)
    r = buscar(apuntes, "clave foránea")
    assert r["solo_texto"] is True and ids(r)[0] == "claves"
    # En la evaluación no se puede hacer pasar una búsqueda por otra.
    assert apuntes.post("/api/rag/buscar", json={"pregunta": "clave", "modo": "vectorial"}).status_code in (429, 503)


def test_sin_la_clave_configurada_tambien_busca(apuntes, monkeypatch):
    monkeypatch.setenv("RAG_MODELO", "gemini-embedding-2")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    r = buscar(apuntes, "clave foránea")
    assert r["solo_texto"] is True and ids(r)[0] == "claves"


def test_no_compara_vectores_de_otro_modelo(apuntes, monkeypatch):
    monkeypatch.setattr(ingesta, "VERSION", 99)
    assert ids(buscar(apuntes, "clave foránea", modo="vectorial")) == []
    assert ids(buscar(apuntes, "clave foránea"))[0] == "claves"


def test_solo_ve_versiones_completas(apuntes):
    subir(apuntes, "indices", "Ahora habla de semáforos y de exclusión mutua entre procesos.")
    assert ids(buscar(apuntes, "semáforos", modo="texto")) == []
    assert ids(buscar(apuntes, "igualdad", modo="texto")) == ["indices"]
    indexar(apuntes)
    assert ids(buscar(apuntes, "semáforos", modo="texto")) == ["indices"]
    assert ids(buscar(apuntes, "igualdad", modo="texto")) == []


def test_no_aparece_lo_de_otra_persona(apuntes, cliente):
    beto = cliente("beto")
    assert beto.post("/api/rag/buscar", json={"pregunta": "clave"}).json() == {"error": "sin_consentimiento"}
    beto.put("/api/rag/consentimiento", json={"version": 1})
    assert buscar(beto, "clave foránea") == {"resultados": [], "solo_texto": False, "indexado": False}
    subir(beto, "suyo", "Apunte de Beto sobre la clave foránea y las tablas relacionadas.")
    indexar(beto)
    assert ids(buscar(beto, "clave foránea")) == ["suyo"]
    assert "suyo" not in ids(buscar(apuntes, "clave foránea", limite=20))


def test_sin_consentimiento_la_pregunta_no_sale_a_gemini(cliente, sin_gemini):
    sin_gemini(AssertionError("se llamó a Gemini"))
    assert cliente("beto").post("/api/rag/buscar", json={"pregunta": "clave"}).status_code == 403


def test_rapida_con_el_indice_lleno(ana):  # noqa: F811
    import time

    subir(ana, "f1", INDICES)
    u = id_usuario("ana@test.com")
    with como(u) as db:
        d, h = db.execute("select id, hash_nuevo from rag.documentos").fetchone()
        db.execute(
            """
            insert into rag.fragmentos (usuario, documento_id, hash, orden, texto, embedding)
            select %s, %s, %s, n, 'Fragmento ' || n || ' sobre igualdad y rango. ' || repeat('relleno del apunte ', 60),
                   (select array_agg(random()) from generate_series(1, 768) where n > 0)::extensions.vector
            from generate_series(1, %s) n
            """,
            [u, d, h, ingesta.MAX_FRAGMENTOS - 1],
        )
    indexar(ana)
    t = time.perf_counter()
    assert len(buscar(ana, "igualdad y rango", limite=20)["resultados"]) == 20
    assert time.perf_counter() - t < 5
