"""Mide qué tan bien encuentra la búsqueda, comparando significado, palabras y las dos juntas.

    python -m backend.evaluar                                    # apuntes inventados, no hace falta nada más
    python -m backend.evaluar backend/evaluacion/privado/x.jsonl  # tus materias ya indexadas en Mochi

Lee .env.local. Cada renglón del archivo es una pregunta: {"pregunta", "archivo", "fragmento", "tipo"}.
"fragmento" es una frase copiada del apunte, que tiene que estar en el resultado para contarlo como acierto.
Se usa el texto y no el número de fragmento para que el mismo set sirva si cambia la forma de partir los
apuntes. Si la respuesta también está en otro lado: "tambien": [{"archivo", "fragmento"}]. Si no está en
los apuntes, "archivo" y "fragmento" van en null.
"""

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

from .app import buscar, embeddings, ingesta
from .app.config import CONSENTIMIENTO_VERSION, FaltaConfigurar, habilitado
from .app.db import como
from .app.sesion import id_usuario

RAIZ = Path(__file__).parent
DEMO = RAIZ / "evaluacion" / "demo.jsonl"
APUNTES_DEMO = RAIZ.parent / "src" / "lib" / "rag" / "ejemplos" / "apuntes.json"
# No es el código de ninguna persona: los de verdad son un HMAC.
USUARIO_DEMO = "evaluacion-demo"

MODOS = {"Significado": (True, False), "Palabras": (False, True), "Híbrida": (True, True)}
CORTE = 5
# Hasta dónde se mira para el MRR. Si aparece más abajo, cuenta 0.
HASTA = 20


def con_espera(f):
    """Espera si Gemini lo pide. Con la cuota del día agotada no tiene sentido."""
    for _ in range(10):
        try:
            return f()
        except embeddings.Cuota as c:
            if c.diaria:
                break
            print(f"Gemini pidió esperar {c.segundos} segundos...", file=sys.stderr)
            time.sleep(c.segundos)
        except embeddings.GeminiError as g:
            sys.exit("Gemini rechazó la clave: revisá GEMINI_API_KEY." if g.codigo == "gemini_clave" else "Gemini no responde. Probá de nuevo en un rato.")
        except FaltaConfigurar as x:
            sys.exit(f"Falta en .env.local: {x}")
    sys.exit("Se terminó la cuota de Gemini. Probá más tarde: lo indexado queda guardado.")


def leer(ruta: Path) -> list[dict]:
    casos = []
    for n, renglon in enumerate(ruta.read_text(encoding="utf-8").splitlines(), 1):
        if not renglon.strip():
            continue
        c = json.loads(renglon)
        if not c.get("pregunta") or bool(c.get("archivo")) != bool(c.get("fragmento")):
            sys.exit(f"Renglón {n}: falta la pregunta, el archivo o el fragmento.")
        c["esperados"] = ([c] if c["archivo"] else []) + c.get("tambien", [])
        casos.append(c)
    return casos


def plano(texto: str) -> str:
    return " ".join(ingesta.normalizar(texto).lower().split())


def acierta(resultado: dict, esperados: list[dict]) -> bool:
    return any(resultado["nombre"] == e["archivo"] and plano(e["fragmento"]) in plano(resultado["texto"]) for e in esperados)


def puesto(resultados: list[dict], esperados: list[dict]) -> int | None:
    return next((i for i, r in enumerate(resultados, 1) if acierta(r, esperados)), None)


def indexar_demo() -> None:
    u = USUARIO_DEMO
    with como(u) as db:
        db.execute(
            "insert into rag.consentimientos (usuario, version) values (%s, %s) on conflict (usuario) do update set version = excluded.version",
            [u, CONSENTIMIENTO_VERSION],
        )
    for id, a in json.loads(APUNTES_DEMO.read_text(encoding="utf-8")).items():
        partes = [{"texto": t, "pagina": i} for i, t in enumerate(a["paginas"], 1)]
        d = {"materia_id": "demo", "materia": "Demo", "nombre": a["nombre"], "modificado_en": "2026-01-01T00:00:00Z", "partes": partes}
        ingesta.guardar(id, ingesta.Documento(**d), u)
    while con_espera(lambda: ingesta.indexar(ingesta.Indexar(materia_id="demo"), u))["pendientes"]:
        pass


def comprobar(u: str, casos: list[dict]) -> int:
    """Que lo esperado esté en el índice. Si no, sería un error del set y no de la búsqueda."""
    with como(u) as db:
        filas = db.execute(
            "select d.nombre, f.texto, d.receta from rag.fragmentos f join rag.documentos d on d.id = f.documento_id and d.hash = f.hash"
        ).fetchall()
    if not filas:
        sys.exit("No hay nada indexado para esta cuenta en esta base.")
    if viejos := {n for n, _, r in filas if r != ingesta.receta()}:
        sys.exit(f"Hay archivos indexados con otro modelo. Actualizá la materia en Mochi: {', '.join(sorted(viejos))}")
    indice = [{"nombre": n, "texto": t} for n, t, _ in filas]
    faltan = [(c, e) for c in casos for e in c["esperados"] if not any(acierta(r, [e]) for r in indice)]
    for c, e in faltan:
        print(f"- {c['pregunta']}\n  no está en el índice: «{e['fragmento']}» ({e['archivo']})", file=sys.stderr)
    # Las de "tambien" pueden faltar, por ejemplo si ese archivo se dejó afuera: queda la principal.
    if any(e is c for c, e in faltan):
        sys.exit("Corregí esos renglones, o indexá esos archivos.")
    return len(filas)


def evaluar(u: str, casos: list[dict]) -> list[dict]:
    """A cada caso le agrega en qué puesto salió con cada modo, y la similitud del primero por significado."""
    vectores = []
    for i in range(0, len(casos), embeddings.POR_TANDA):
        tanda = [c["pregunta"] for c in casos[i : i + embeddings.POR_TANDA]]
        vectores += con_espera(lambda: embeddings.de_preguntas(tanda))
    for c, v in zip(casos, vectores):
        c["puestos"] = {}
        for modo, (con_vector, con_palabras) in MODOS.items():
            r = buscar.consultar(u, str(v) if con_vector else None, c["pregunta"] if con_palabras else "", c.get("materia_id"), HASTA)
            c["puestos"][modo] = puesto(r, c["esperados"])
            if modo == "Significado":
                c["similitud"] = r[0]["similitud"] if r else None
            if modo == "Palabras":
                c["por_palabras"] = len(r)
    return casos


def metricas(casos: list[dict], modo: str) -> tuple[int, float]:
    """(aciertos entre los primeros CORTE, MRR). Con un solo fragmento esperado, aciertos / total es el recall."""
    puestos = [c["puestos"][modo] for c in casos]
    return sum(p is not None and p <= CORTE for p in puestos), sum(1 / p for p in puestos if p) / len(puestos)


def informe(casos: list[dict], fragmentos: int) -> str:
    con = [c for c in casos if c["esperados"]]
    sin = [c for c in casos if not c["esperados"]]
    out = [f"Modelo: {embeddings.modelo()} · {fragmentos} fragmentos · {len(con)} preguntas con respuesta y {len(sin)} sin respuesta", ""]
    if embeddings.modelo() == embeddings.PRUEBA:
        out += ["OJO: son vectores de mentira. Sirve para probar el script, no dice nada de la calidad.", ""]
    if con:
        tipos = sorted({c.get("tipo") for c in con if c.get("tipo")})
        grupos = [("Todas", con)] + [(t, [c for c in con if c.get("tipo") == t]) for t in tipos if len(tipos) > 1]
        out += [f"| Preguntas | Búsqueda | recall@{CORTE} | MRR |", "| --- | --- | --- | --- |"]
        for nombre, g in grupos:
            for modo in MODOS:
                n, mrr = metricas(g, modo)
                out.append(f"| {nombre} ({len(g)}) | {modo} | {n / len(g):.2f} ({n}/{len(g)}) | {mrr:.2f} |")
        peores = [c for c in con if any(p is None or p > 1 for p in c["puestos"].values())]
        if peores:
            out += ["", "Puesto del fragmento correcto, donde alguna no lo puso primero:", ""]
            out += [f"| Pregunta | {' | '.join(MODOS)} |", "| --- |" + " --- |" * len(MODOS)]
            out += [f"| {c['pregunta']} | {' | '.join(str(c['puestos'][m] or f'+{HASTA}') for m in MODOS)} |" for c in peores]
    out += ["", "Similitud del fragmento más parecido (para ver si alcanza para darse cuenta de que algo no está):", ""]
    for nombre, g in (("Con respuesta", con), ("Sin respuesta", sin)):
        s = [c["similitud"] for c in g if c["similitud"] is not None]
        if s:
            out.append(f"- {nombre}: mínimo {min(s):.2f}, mediana {statistics.median(s):.2f}, máximo {max(s):.2f}")
    if sin:
        out.append(f"- Sin respuesta, pero con algún resultado por palabras: {sum(c['por_palabras'] > 0 for c in sin)} de {len(sin)}")
    return "\n".join(out)


def main() -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv(RAIZ.parent / ".env.local")
    except ImportError:
        pass
    a = argparse.ArgumentParser(description="Evalúa la búsqueda del RAG.")
    a.add_argument("preguntas", nargs="?", type=Path, default=DEMO)
    a.add_argument("--usuario", help="mail de la cuenta que indexó los apuntes (por defecto, el de RAG_USUARIOS)")
    p = a.parse_args()
    casos = leer(p.preguntas)
    if p.preguntas.resolve() == DEMO:
        u = USUARIO_DEMO
        indexar_demo()
    else:
        email = p.usuario or os.environ.get("RAG_USUARIOS", "")
        if not habilitado(email):
            sys.exit("Indicá la cuenta con --usuario (tiene que estar en RAG_USUARIOS).")
        u = id_usuario(email.strip())
    fragmentos = comprobar(u, casos)
    print(informe(evaluar(u, casos), fragmentos))


if __name__ == "__main__":
    main()
