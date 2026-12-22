"""El pedido a Gemini, contra un servidor de mentira: ni clave ni cuota."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from backend.app import embeddings


@pytest.fixture
def gemini(monkeypatch):
    estado = {"status": 200, "cuerpo": None, "pedidos": []}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            p = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            estado["pedidos"].append((self.path, self.headers["x-goog-api-key"], p))
            r = estado["cuerpo"] or {"embeddings": [{"values": [0.1] * 768} for _ in p["requests"]]}
            self.send_response(estado["status"])
            self.end_headers()
            self.wfile.write(json.dumps(r).encode())

        def log_message(self, *_):
            pass

    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setenv("RAG_MODELO", "gemini-embedding-2")
    monkeypatch.setenv("GEMINI_API_KEY", "clave-secreta")
    monkeypatch.setattr(embeddings, "URL", f"http://127.0.0.1:{s.server_port}/{{}}:batchEmbedContents")
    yield estado
    s.shutdown()


def test_formato_del_pedido(gemini):
    assert len(embeddings.de_documentos([("Clase 1", "hola"), ("", "chau")])) == 2
    ruta, clave, cuerpo = gemini["pedidos"][0]
    assert ruta == "/gemini-embedding-2:batchEmbedContents" and clave == "clave-secreta"
    assert [r["content"]["parts"] for r in cuerpo["requests"]] == [
        [{"text": "title: Clase 1 | text: hola"}],
        [{"text": "title: none | text: chau"}],
    ]
    assert all(r["embedContentConfig"] == {"outputDimensionality": 768} for r in cuerpo["requests"])


def test_cuota_por_minuto_y_por_dia(gemini):
    gemini["status"] = 429
    for quota, diaria in (("EmbedContentRequestsPerMinutePerProject", False), ("EmbedContentRequestsPerDayPerProject", True)):
        gemini["cuerpo"] = {"error": {"details": [{"violations": [{"quotaId": quota}]}, {"retryDelay": "34s"}]}}
        with pytest.raises(embeddings.Cuota) as e:
            embeddings.de_documentos([("", "x")])
        assert (e.value.segundos, e.value.diaria) == (35, diaria)


@pytest.mark.parametrize(
    "status, cuerpo, codigo",
    [
        (400, {"error": {"details": [{"reason": "API_KEY_INVALID"}]}}, "gemini_clave"),
        (500, {"error": {}}, "gemini_caido"),
        (200, {"embeddings": []}, "gemini_caido"),
        (200, {"embeddings": [{"values": [1.0]}]}, "gemini_caido"),
    ],
)
def test_errores(gemini, status, cuerpo, codigo):
    gemini.update(status=status, cuerpo=cuerpo)
    with pytest.raises(embeddings.GeminiError) as e:
        embeddings.de_documentos([("", "x")])
    assert e.value.codigo == codigo and "clave-secreta" not in str(e.value)


def test_formato_de_la_pregunta(gemini):
    assert len(embeddings.de_pregunta("¿qué es?")) == 768
    assert gemini["pedidos"][0][2]["requests"][0]["content"]["parts"] == [{"text": "task: search result | query: ¿qué es?"}]
