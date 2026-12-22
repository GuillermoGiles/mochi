"""Quién puede entrar, y qué pasa cuando algo falla."""

from backend.app.sesion import id_usuario


def test_acepta_la_cookie_real_de_mochi(cliente):
    r = cliente("ana").get("/api/rag/estado")
    assert r.status_code == 200
    assert r.json() == {"consentimiento": False, "consentimiento_version": 1, "materias": []}
    assert r.headers["cache-control"] == "no-store"


def test_apagado_por_defecto(cliente, monkeypatch):
    monkeypatch.delenv("RAG_ACTIVO")
    assert cliente("ana").get("/api/rag/estado").status_code == 404
    assert cliente("ana").delete("/api/rag/indice").status_code == 404
    assert cliente().get("/api/rag/salud").json() == {"ok": True, "activo": False}


def test_sin_sesion_o_cookie_invalida(cliente, cookies, sellar):
    buena = cookies["ana"]
    cambiada = buena[:30] + ("A" if buena[30] != "A" else "B") + buena[31:]
    otra_clave = sellar({"rt": "x", "user": {"email": "ana@test.com"}}, "otro-secreto")
    for mala in (None, "x", "hola que tal", "ñandú".encode().hex(), cambiada, otra_clave):
        assert cliente(cookie=mala).get("/api/rag/estado").status_code == 401, mala


def test_un_permiso_del_conector_no_sirve_como_sesion(cliente, sellar):
    c = sellar({"k": "at", "rt": "x", "user": {"email": "ana@test.com"}, "exp": 9999999999})
    assert cliente(cookie=c).get("/api/rag/estado").status_code == 401


def test_solo_cuentas_habilitadas(cliente, monkeypatch):
    assert cliente("caro").get("/api/rag/estado").status_code == 403
    monkeypatch.setenv("RAG_USUARIOS", "")
    assert cliente("ana").get("/api/rag/estado").status_code == 403


def test_el_id_no_depende_de_mayusculas_ni_muestra_el_mail():
    assert id_usuario("Ana@Test.com") == id_usuario("ana@test.com") != id_usuario("beto@test.com")
    assert "ana" not in id_usuario("ana@test.com")


def test_base_caida_no_filtra_datos(cliente, monkeypatch, caplog):
    monkeypatch.setenv("RAG_DATABASE_URL", "postgresql://rag_app:supersecreta@localhost:1/x")
    r = cliente("ana").get("/api/rag/estado")
    assert (r.status_code, r.json()) == (503, {"error": "no_disponible"})
    assert caplog.messages == ["RAG no disponible: OperationalError refused"]
    monkeypatch.delenv("RAG_DATABASE_URL")
    assert cliente("ana").get("/api/rag/estado").status_code == 503
    assert "supersecreta" not in caplog.text


def test_consentimiento(cliente):
    ana = cliente("ana")
    assert ana.put("/api/rag/consentimiento", json={"version": 0}).status_code == 409
    assert ana.put("/api/rag/consentimiento", json={"version": 1}).status_code == 200
    assert ana.get("/api/rag/estado").json()["consentimiento"] is True
    assert cliente("beto").get("/api/rag/estado").json()["consentimiento"] is False


def test_salud_avisa_si_no_llega_a_la_base(cliente, monkeypatch, caplog):
    assert cliente().get("/api/rag/salud").json() == {"ok": True, "activo": True}
    monkeypatch.setenv("RAG_DATABASE_URL", "postgresql://rag_app:mala@localhost:1/x")
    r = cliente().get("/api/rag/salud")
    assert (r.status_code, r.json()) == (503, {"error": "no_disponible"})
    assert caplog.messages == ["RAG no disponible: OperationalError refused"]
    monkeypatch.delenv("RAG_ACTIVO")
    assert cliente().get("/api/rag/salud").json() == {"ok": True, "activo": False}
