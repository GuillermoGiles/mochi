"""Búsqueda híbrida: por significado (vectores) y por palabras (full-text), intercaladas."""

import logging
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, field_validator

from . import embeddings
from .acceso import Usuario, exigir_consentimiento
from .config import FaltaConfigurar
from .db import como
from .ingesta import IdDrive, receta

log = logging.getLogger("rag")
rutas = APIRouter(prefix="/api/rag")

# Cuántos aporta cada búsqueda antes de combinarlas.
CANDIDATOS = 50
# De cada tantos lugares del resultado, uno es para la búsqueda por palabras y el resto para la de significado.
CADA = 4


class Pregunta(BaseModel):
    pregunta: str = Field(max_length=1000)
    materia_id: IdDrive | None = None
    # Los modos sueltos son para comparar en la evaluación.
    modo: Literal["hibrida", "vectorial", "texto"] = "hibrida"
    limite: int = Field(8, ge=1, le=20)

    @field_validator("pregunta")
    @classmethod
    def con_contenido(cls, v: str) -> str:
        v = v.replace("\x00", "").strip()
        if not v:
            raise ValueError("vacía")
        return v


# Cada búsqueda ordena por su cuenta y después se intercalan: tres por significado, uno por palabras, y así.
# Si un fragmento sale en las dos, queda en el mejor de sus lugares. Se usan los puestos y no los puntajes
# porque la distancia entre vectores y el puntaje de texto están en escalas que no se pueden comparar.
# Los vectores se comparan solo si son del mismo modelo; las palabras sirven siempre.
CONSULTA = """
with visibles as materialized (
  select f.id, f.documento_id, f.embedding, f.busqueda, d.receta
  from rag.fragmentos f join rag.documentos d on d.id = f.documento_id and d.hash = f.hash
  where %(materia)s::text is null or d.materia_id = %(materia)s
), por_vector as (
  select id, row_number() over (order by distancia, id) as puesto, 1 - distancia as similitud
  from (
    select id, embedding operator(extensions.<=>) %(vector)s::extensions.vector as distancia
    from visibles where %(vector)s::text is not null and receta = %(receta)s
    order by distancia, id limit %(candidatos)s
  ) v
), por_texto as (
  select id, row_number() over (order by puntaje desc, id) as puesto
  from (
    select id, ts_rank(busqueda, q) as puntaje
    from visibles, rag.consulta(%(palabras)s) q where busqueda @@ q
    order by puntaje desc, id limit %(candidatos)s
  ) t
), mejores as (
  select id, v.puesto as puesto_v, v.similitud, t.puesto as puesto_t,
         -- Por significado, los lugares 1, 2, 3, 5, 6, 7, 9... y por palabras el 4, el 8, el 12...
         least(v.puesto + (v.puesto - 1) / (%(cada)s - 1), t.puesto * %(cada)s) as lugar
  from por_vector v full join por_texto t using (id)
  order by lugar, id limit %(limite)s
)
-- El "lateral ... limit 1" obliga a ir a buscar cada fragmento por su id. Con un join común, Postgres
-- recorría todos los fragmentos de la persona por cada resultado.
select f.drive_id, f.nombre, f.materia_id, f.materia, f.pagina_desde, f.pagina_hasta, f.seccion, f.texto,
       m.puesto_v, m.similitud, m.puesto_t
from mejores m cross join lateral (
  select d.drive_id, d.nombre, d.materia_id, d.materia, f.pagina_desde, f.pagina_hasta, f.seccion, f.texto
  from rag.fragmentos f join rag.documentos d on d.id = f.documento_id where f.id = m.id limit 1
) f
order by m.lugar, m.id
"""

CAMPOS = (
    "drive_id", "nombre", "materia_id", "materia", "pagina_desde", "pagina_hasta", "seccion", "texto",
    "puesto_vectorial", "similitud", "puesto_texto",
)


def consultar(u: str, vector: str | None, palabras: str, materia_id: str | None, limite: int) -> list[dict]:
    """Sin vector busca solo por palabras, y sin palabras solo por vector. También la usa la evaluación."""
    with como(u) as db:
        filas = db.execute(
            CONSULTA,
            {
                "materia": materia_id, "vector": vector, "receta": receta(), "cada": CADA, "palabras": palabras,
                "candidatos": CANDIDATOS, "limite": limite,
            },
        ).fetchall()
    return [dict(zip(CAMPOS, f)) for f in filas]


@rutas.post("/buscar")
def buscar(p: Pregunta, u: Usuario):
    """Los fragmentos más parecidos a la pregunta. Es POST para que la pregunta no quede en los logs de URLs."""
    with como(u) as db:
        exigir_consentimiento(db)
        hay = db.execute(
            "select exists (select from rag.documentos where hash is not null and (%(m)s::text is null or materia_id = %(m)s))",
            {"m": p.materia_id},
        ).fetchone()[0]
    if not hay:
        return {"resultados": [], "solo_texto": False, "indexado": False}

    vector = None
    if p.modo != "texto":
        try:
            vector = str(embeddings.de_pregunta(p.pregunta))
        except (embeddings.Cuota, embeddings.GeminiError, FaltaConfigurar) as e:
            if p.modo == "vectorial":
                raise
            # Sin Gemini se busca igual, solo por palabras.
            log.warning("Búsqueda solo por texto: %s", type(e).__name__)

    resultados = consultar(u, vector, "" if p.modo == "vectorial" else p.pregunta, p.materia_id, p.limite)
    return {"resultados": resultados, "solo_texto": p.modo == "hibrida" and vector is None, "indexado": True}
