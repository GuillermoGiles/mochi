import psycopg
import pytest

from backend.app import embeddings, ingesta
from backend.app.db import como
from backend.app.sesion import id_usuario

FECHA = "2026-12-01T10:00:00.123Z"


def texto(tema: str, n=12) -> str:
    return "".join(f"{tema}: explicación número {i} con bastante detalle para el apunte. " for i in range(n))


def doc(*paginas: str, materia="m1", nombre="C1.pdf", fecha=FECHA) -> dict:
    partes = [{"texto": t, "pagina": i} for i, t in enumerate(paginas, 1)]
    return {"materia_id": materia, "materia": "Bases", "nombre": nombre, "modificado_en": fecha, "partes": partes}


@pytest.fixture
def ana(cliente):
    c = cliente("ana")
    assert c.put("/api/rag/consentimiento", json={"version": 1}).status_code == 200
    return c


def subir(c, id="f1", *paginas, **kw):
    r = c.put(f"/api/rag/documentos/{id}", json=doc(*paginas, **kw))
    assert r.status_code == 200, r.text
    return r.json()


def indexar(c, materia="m1"):
    r = c.post("/api/rag/indexar", json={"materia_id": materia})
    assert r.status_code == 200, r.text
    return r.json()


def lista(c, materia="m1"):
    return {d["drive_id"]: d for d in c.get("/api/rag/documentos", params={"materia_id": materia}).json()["documentos"]}


def fragmentos(email="ana@test.com"):
    with como(id_usuario(email)) as db:
        return db.execute(
            "select f.texto, f.pagina_desde, f.embedding is not null, f.hash = d.hash from rag.fragmentos f"
            " join rag.documentos d on d.id = f.documento_id order by d.drive_id, f.hash = d.hash desc, f.orden"
        ).fetchall()


def test_recorrido_completo(ana):
    assert subir(ana, "f1", texto("Uno"), texto("Dos")) == {"estado": "pendiente", "fragmentos": 2, "pendientes": 2}
    assert lista(ana)["f1"]["indexando"] is True
    assert indexar(ana) == {"hechos": 2, "pendientes": 0}
    d = lista(ana)["f1"]
    assert (d["estado"], d["indexando"], d["receta_actual"], d["dudoso"]) == ("listo", False, True, False)
    assert d["modificado_en"].startswith("2026-12-01T10:00:00.123")
    assert [(p, v, pub) for _, p, v, pub in fragmentos()] == [(1, True, True), (2, True, True)]
    assert indexar(ana) == {"hechos": 0, "pendientes": 0}


def test_sin_consentimiento(cliente):
    r = cliente("beto").put("/api/rag/documentos/f1", json=doc(texto("x")))
    assert (r.status_code, r.json()) == (403, {"error": "sin_consentimiento"})
    assert cliente("beto").post("/api/rag/indexar", json={"materia_id": "m1"}).status_code == 403


def test_sin_cambios_no_gasta_cuota_aunque_cambie_de_nombre(ana):
    subir(ana, "f1", texto("Uno"))
    indexar(ana)
    r = subir(ana, "f1", texto("Uno"), nombre="Otro.pdf", materia="m2")
    assert (r["estado"], r["pendientes"]) == ("listo", 0)
    assert lista(ana) == {} and lista(ana, "m2")["f1"]["nombre"] == "Otro.pdf"


def test_un_cambio_solo_rehace_lo_que_cambio_y_lo_viejo_sigue_visible(ana):
    subir(ana, "f1", texto("Uno"), texto("Dos"), texto("Tres"))
    indexar(ana)
    r = subir(ana, "f1", texto("Uno"), texto("Dos corregido"), texto("Tres"))
    assert r == {"estado": "listo", "fragmentos": 3, "pendientes": 1}
    publicados = [t for t, _, _, pub in fragmentos() if pub]
    assert len(publicados) == 3 and not any("corregido" in t for t in publicados)
    assert indexar(ana) == {"hechos": 1, "pendientes": 0}
    assert ["corregido" in t for t, *_ in fragmentos()] == [False, True, False]


def test_volver_a_la_version_anterior_descarta_la_nueva(ana):
    subir(ana, "f1", texto("Uno"))
    indexar(ana)
    subir(ana, "f1", texto("Otro"))
    assert subir(ana, "f1", texto("Uno"))["pendientes"] == 0
    assert len(fragmentos()) == 1 and indexar(ana)["hechos"] == 0


def test_retoma_despues_de_un_corte_por_cuota(ana, monkeypatch):
    monkeypatch.setattr(embeddings, "POR_TANDA", 2)
    subir(ana, "f1", *[texto(f"Tema {i}") for i in range(5)])
    assert indexar(ana) == {"hechos": 2, "pendientes": 3}

    def sin_cuota(_):
        raise embeddings.Cuota(35, False)

    with monkeypatch.context() as m:
        m.setattr(embeddings, "de_documentos", sin_cuota)
        r = ana.post("/api/rag/indexar", json={"materia_id": "m1"})
        assert (r.status_code, r.json()) == (429, {"error": "cuota", "reintentar_en": 35, "diaria": False})
    # Volver a mandar el mismo archivo no pierde lo hecho.
    assert subir(ana, "f1", *[texto(f"Tema {i}") for i in range(5)])["pendientes"] == 3
    assert indexar(ana)["pendientes"] == 1 and indexar(ana)["pendientes"] == 0
    assert lista(ana)["f1"]["estado"] == "listo"


def test_gemini_caido(ana, monkeypatch):
    subir(ana, "f1", texto("Uno"))

    def caido(_):
        raise embeddings.GeminiError("gemini_caido", 500)

    monkeypatch.setattr(embeddings, "de_documentos", caido)
    r = ana.post("/api/rag/indexar", json={"materia_id": "m1"})
    assert (r.status_code, r.json()) == (503, {"error": "gemini_caido"})


def test_escaneado_se_informa_y_no_falla(ana):
    assert subir(ana, "f1", "", "", "") == {"estado": "sin_texto", "fragmentos": 0, "pendientes": 0}
    subir(ana, "f2", texto("Uno"), "", texto("Tres"))
    assert lista(ana)["f2"]["paginas_sin_texto"] == 1
    # Si después se reemplaza por uno con texto, se indexa.
    assert subir(ana, "f1", texto("Ahora sí"))["estado"] == "pendiente"
    indexar(ana)
    assert lista(ana)["f1"]["estado"] == "listo"


def test_cambiar_de_modelo_rehace_todo(ana, monkeypatch):
    subir(ana, "f1", texto("Uno"))
    indexar(ana)
    monkeypatch.setattr(ingesta, "VERSION", 99)
    assert lista(ana)["f1"]["receta_actual"] is False
    assert subir(ana, "f1", texto("Uno"))["pendientes"] == 1


def test_borrar_solo_lo_confirmado(ana, admin_url):
    for i in ("papelera", "perdido", "sano"):
        subir(ana, i, texto(i))
    pedir = lambda **k: ana.post("/api/rag/faltantes", json=k).json()
    assert pedir(en_papelera=["papelera"], no_encontrados=["perdido"]) == {"borrados": 1, "por_confirmar": 1}
    assert set(lista(ana)) == {"perdido", "sano"}
    # Repetirlo enseguida no alcanza.
    assert pedir(no_encontrados=["perdido"]) == {"borrados": 0, "por_confirmar": 1}
    # Si reaparece, el 404 anterior se olvida.
    pedir(encontrados=["perdido"])
    assert lista(ana)["perdido"]["dudoso"] is False
    pedir(no_encontrados=["perdido"])
    with psycopg.connect(admin_url) as c:
        c.execute("update rag.documentos set no_encontrado_en = now() - interval '2 hours' where drive_id = 'perdido'")
    assert pedir(no_encontrados=["perdido"]) == {"borrados": 1, "por_confirmar": 0}
    assert set(lista(ana)) == {"sano"}


def test_otro_usuario_no_toca_lo_mio(ana, cliente):
    subir(ana, "f1", texto("Uno"))
    beto = cliente("beto")
    beto.put("/api/rag/consentimiento", json={"version": 1})
    assert indexar(beto) == {"hechos": 0, "pendientes": 0}
    assert beto.post("/api/rag/faltantes", json={"en_papelera": ["f1"]}).json()["borrados"] == 0
    assert beto.delete("/api/rag/materias/m1").json() == {"borrados": 0}
    # El mismo archivo de Drive (compartido) puede estar en los dos índices sin mezclarse.
    subir(beto, "f1", texto("De Beto"))
    assert "Uno" in fragmentos()[0][0] and "Beto" in fragmentos("beto@test.com")[0][0]
    assert ana.delete("/api/rag/materias/m1").json() == {"borrados": 1}
    assert len(fragmentos("beto@test.com")) == 1


def test_limites_y_datos_invalidos(ana, monkeypatch):
    malo = doc("secreto") | {"modificado_en": "no es fecha"}
    r = ana.put("/api/rag/documentos/f1", json=malo)
    assert (r.status_code, r.json()) == (422, {"error": "datos_invalidos"})
    monkeypatch.setattr(ingesta, "MAX_FRAGMENTOS", 1)
    r = ana.put("/api/rag/documentos/f1", json=doc(texto("Uno"), texto("Dos")))
    assert (r.status_code, r.json()) == (413, {"error": "indice_lleno"})
    assert lista(ana) == {}


def test_archivo_enorme_entra_en_tiempo(ana):
    r = subir(ana, "f1", *[texto(f"Página {i}", 40) for i in range(1000)])
    assert r["fragmentos"] > 1500 and r["pendientes"] == r["fragmentos"]
