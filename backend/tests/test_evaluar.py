import json

import pytest

from backend import evaluar as e
from backend.app import embeddings

CASO = {"pregunta": "p", "archivo": "a.pdf", "fragmento": "Clave  Foránea", "tipo": "x"}


def casos(tmp_path, *cs):
    f = tmp_path / "x.jsonl"
    f.write_text("\n".join(json.dumps(c) for c in cs) + "\n\n", encoding="utf-8")
    return e.leer(f)


def test_puesto_exige_archivo_y_texto():
    r = [{"nombre": "b.pdf", "texto": "la clave foránea"}, {"nombre": "a.pdf", "texto": "otra cosa"}, {"nombre": "a.pdf", "texto": "la clave\nforánea"}]
    assert e.puesto(r, [CASO]) == 3
    assert e.puesto(r, [CASO, {"archivo": "b.pdf", "fragmento": "clave foránea"}]) == 1
    assert e.puesto(r[:2], [CASO]) is None and e.puesto([], [CASO]) is None


def test_metricas():
    cs = [{"puestos": {"M": p}} for p in (1, 2, 5, 6, None)]
    n, mrr = e.metricas(cs, "M")
    assert n == 3 and mrr == pytest.approx((1 + 1 / 2 + 1 / 5 + 1 / 6) / 5)


def test_set_mal_armado(tmp_path):
    with pytest.raises(SystemExit, match="Renglón 2"):
        casos(tmp_path, CASO, CASO | {"fragmento": None})


def test_demo_completa():
    e.indexar_demo()
    e.indexar_demo()  # repetirlo no duplica
    cs = e.leer(e.DEMO)
    assert e.comprobar(e.USUARIO_DEMO, cs) == 22
    texto = e.informe(e.evaluar(e.USUARIO_DEMO, cs), 22)
    assert "vectores de mentira" in texto and "24 preguntas con respuesta y 6 sin respuesta" in texto
    assert all(c["puestos"] == dict.fromkeys(e.MODOS) for c in cs if not c["esperados"])


def test_al_cambiar_de_modelo_reindexa(monkeypatch):
    e.indexar_demo()
    cs = e.leer(e.DEMO)
    pedidos = []
    monkeypatch.setenv("RAG_MODELO", "otro")
    monkeypatch.setattr(embeddings, "_pedir", lambda ts, espera=45: pedidos.extend(ts) or [embeddings._de_prueba(t) for t in ts])
    with pytest.raises(SystemExit, match="otro modelo"):
        e.comprobar(e.USUARIO_DEMO, cs)
    e.indexar_demo()
    assert len(pedidos) == 22 and e.comprobar(e.USUARIO_DEMO, cs) == 22


def test_clave_rechazada():
    def f():
        raise embeddings.GeminiError("gemini_clave", 403)

    with pytest.raises(SystemExit, match="GEMINI_API_KEY"):
        e.con_espera(f)


def test_avisa_si_lo_esperado_no_esta_en_el_indice(tmp_path, capsys):
    e.indexar_demo()
    with pytest.raises(SystemExit):
        e.comprobar(e.USUARIO_DEMO, casos(tmp_path, CASO))
    assert "Clave  Foránea" in capsys.readouterr().err


def test_una_respuesta_alternativa_puede_faltar(capsys):
    e.indexar_demo()
    cs = [c | {"esperados": [c, CASO]} for c in e.leer(e.DEMO)[:1]]
    cs[0]["esperados"][0] = cs[0]
    assert e.comprobar(e.USUARIO_DEMO, cs) == 22
    assert "a.pdf" in capsys.readouterr().err


def test_espera_la_cuota_por_minuto_y_corta_con_la_diaria(monkeypatch):
    esperas = []
    monkeypatch.setattr(e.time, "sleep", esperas.append)
    respuestas = [embeddings.Cuota(35, False), None]

    def f():
        if r := respuestas.pop(0):
            raise r
        return "ok"

    assert e.con_espera(f) == "ok" and esperas == [35]
    respuestas[:] = [embeddings.Cuota(60, True)]
    with pytest.raises(SystemExit, match="cuota"):
        e.con_espera(f)
