"""Guardar archivos en el índice, completar sus vectores y borrar los que ya no están."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException
from fastapi import Path as Ruta
from psycopg import Connection
from pydantic import BaseModel, Field

from . import embeddings
from .acceso import Usuario, exigir_consentimiento
from .db import como
from .fragmentar import VERSION, Parte, fragmentar, huella, letras, normalizar, sin_texto

rutas = APIRouter(prefix="/api/rag")

# La base gratis tiene 500 MB y cada fragmento ocupa unos 8 KB con sus índices.
MAX_FRAGMENTOS = 30_000

IdDrive = Annotated[str, Field(pattern=r"^[\w-]{1,200}$")]


def receta() -> str:
    return f"{embeddings.modelo()}/{VERSION}"


class ParteEntrada(BaseModel):
    texto: str
    pagina: int | None = Field(None, ge=1)
    seccion: str | None = Field(None, max_length=300)


class Documento(BaseModel):
    materia_id: IdDrive
    materia: str = Field(max_length=300)
    nombre: str = Field(max_length=500)
    modificado_en: datetime
    partes: list[ParteEntrada] = Field(max_length=5000)


@rutas.get("/documentos")
def documentos(u: Usuario, materia_id: str):
    """Qué hay guardado de una materia. Con esto la app decide qué archivos no hace falta volver a leer."""
    with como(u) as db:
        filas = db.execute(
            """
            select d.drive_id, d.nombre, d.modificado_en, d.estado, d.paginas_sin_texto,
                   d.hash_nuevo is not null, coalesce(d.receta_nueva, d.receta) is not distinct from %s,
                   d.no_encontrado_en is not null
            from rag.documentos d where d.materia_id = %s order by d.nombre
            """,
            [receta(), materia_id],
        ).fetchall()
        excluidos = [i for (i,) in db.execute("select drive_id from rag.excluidos order by 1")]
    campos = ("drive_id", "nombre", "modificado_en", "estado", "paginas_sin_texto", "indexando", "receta_actual", "dudoso")
    return {"documentos": [dict(zip(campos, f)) for f in filas], "excluidos": excluidos}


@rutas.put("/documentos/{drive_id}")
def guardar(drive_id: Annotated[str, Ruta(pattern=r"^[\w-]{1,200}$")], d: Documento, u: Usuario):
    """Recibe el texto de un archivo y deja sus fragmentos listos para vectorizar. Si no cambió, no hace nada."""
    partes = [Parte(normalizar(p.texto), p.pagina, normalizar(p.seccion or "") or None) for p in d.partes]
    escaneado = sin_texto(partes)
    h = huella(partes, receta())
    fragmentos = [] if escaneado else fragmentar(partes)
    vacias = sum(p.pagina is not None and letras(p.texto) == 0 for p in partes)
    paginas = max((p.pagina for p in partes if p.pagina), default=None)

    with como(u) as db:
        exigir_consentimiento(db)
        doc, hash_viejo, hash_nuevo, receta_vieja = db.execute(
            """
            insert into rag.documentos (usuario, drive_id, materia_id, materia, nombre, modificado_en, paginas, paginas_sin_texto)
            values (%s, %s, %s, %s, %s, %s, %s, %s)
            on conflict (usuario, drive_id) do update set
              materia_id = excluded.materia_id, materia = excluded.materia, nombre = excluded.nombre,
              modificado_en = excluded.modificado_en, paginas = excluded.paginas,
              paginas_sin_texto = excluded.paginas_sin_texto, no_encontrado_en = null, actualizado_en = now()
            returning id, hash, hash_nuevo, receta
            """,
            [u, drive_id, d.materia_id, d.materia, normalizar(d.nombre), d.modificado_en, paginas, vacias],
        ).fetchone()
        # Se mira después de insertar, que espera si justo se está excluyendo (ver excluir): así no se cuela.
        if db.execute("select 1 from rag.excluidos where drive_id = %s", [drive_id]).fetchone():
            raise HTTPException(409, "excluido")

        if h == hash_viejo:
            # Volvió a la versión que ya está publicada: se descarta la que se estaba armando.
            db.execute("update rag.documentos set hash_nuevo = null, receta_nueva = null where id = %s", [doc])
            db.execute("delete from rag.fragmentos where documento_id = %s and hash <> %s", [doc, h])
        elif escaneado:
            db.execute("delete from rag.fragmentos where documento_id = %s", [doc])
            db.execute(
                "update rag.documentos set estado = 'sin_texto', hash = %s, receta = %s, hash_nuevo = null, receta_nueva = null where id = %s",
                [h, receta(), doc],
            )
        elif h != hash_nuevo:
            _guardar_fragmentos(db, u, doc, h, fragmentos, hash_viejo if receta_vieja == receta() else None)
        _publicar(db, [doc])
        estado, pendientes = db.execute(
            """
            select d.estado, (select count(*) from rag.fragmentos f where f.documento_id = d.id and f.embedding is null)
            from rag.documentos d where d.id = %s
            """,
            [doc],
        ).fetchone()
    return {"estado": estado, "fragmentos": len(fragmentos), "pendientes": pendientes}


def _guardar_fragmentos(db: Connection, u: str, doc: int, h: str, fragmentos: list, hash_util: str | None) -> None:
    # Lo publicado no se toca: se sigue pudiendo buscar hasta que la versión nueva esté completa.
    db.execute(
        "delete from rag.fragmentos f using rag.documentos d where d.id = %s and f.documento_id = d.id and f.hash is distinct from d.hash",
        [doc],
    )
    total = db.execute("select count(*) from rag.fragmentos").fetchone()[0]
    if total + len(fragmentos) > MAX_FRAGMENTOS:
        raise HTTPException(413, "indice_lleno")
    db.execute(
        "update rag.documentos set hash_nuevo = %s, receta_nueva = %s, estado = case when hash is null or estado = 'sin_texto' then 'pendiente' else estado end where id = %s",
        [h, receta(), doc],
    )
    # Los fragmentos que no cambiaron reusan su vector: corregir una página no gasta cuota por todo el archivo.
    db.execute(
        """
        insert into rag.fragmentos (usuario, documento_id, hash, orden, texto, pagina_desde, pagina_hasta, seccion, embedding)
        select %(u)s, %(doc)s, %(h)s, t.n - 1, t.texto, t.desde, t.hasta, t.seccion, v.embedding
        from unnest(%(texto)s::text[], %(desde)s::int[], %(hasta)s::int[], %(seccion)s::text[])
          with ordinality as t (texto, desde, hasta, seccion, n)
        left join (
          select distinct on (texto) texto, embedding from rag.fragmentos where documento_id = %(doc)s and hash = %(util)s
        ) v on v.texto = t.texto
        """,
        {
            "u": u, "doc": doc, "h": h, "util": hash_util,
            "texto": [f.texto for f in fragmentos],
            "desde": [f.pagina_desde for f in fragmentos],
            "hasta": [f.pagina_hasta for f in fragmentos],
            "seccion": [f.seccion for f in fragmentos],
        },
    )


def _publicar(db: Connection, docs: list[int]) -> None:
    """Pone a la vista las versiones nuevas que ya tienen todos sus vectores, y borra las anteriores."""
    listos = db.execute(
        """
        update rag.documentos d set
          hash = hash_nuevo, receta = receta_nueva, hash_nuevo = null, receta_nueva = null, estado = 'listo', actualizado_en = now()
        where id = any(%s) and hash_nuevo is not null and not exists (
          select from rag.fragmentos f where f.documento_id = d.id and f.hash = d.hash_nuevo and f.embedding is null
        ) returning id
        """,
        [docs],
    ).fetchall()
    db.execute(
        "delete from rag.fragmentos f using rag.documentos d where d.id = any(%s) and f.documento_id = d.id and f.hash <> d.hash",
        [[i for (i,) in listos]],
    )


class Indexar(BaseModel):
    materia_id: IdDrive


PENDIENTES = """
  from rag.fragmentos f join rag.documentos d on d.id = f.documento_id and d.hash_nuevo = f.hash
  where f.embedding is null and d.materia_id = %s and d.receta_nueva = %s
"""


@rutas.post("/indexar")
def indexar(p: Indexar, u: Usuario):
    """Completa una tanda de vectores. La app lo llama hasta que no quedan pendientes."""
    with como(u) as db:
        exigir_consentimiento(db)
        filas = db.execute(
            f"select f.id, f.documento_id, d.nombre, f.seccion, f.texto {PENDIENTES} order by f.documento_id, f.orden limit %s",
            [p.materia_id, receta(), embeddings.POR_TANDA],
        ).fetchall()
    if not filas:
        return {"hechos": 0, "pendientes": 0}

    # Fuera de la transacción: no se deja la base ocupada mientras responde Gemini.
    vectores = embeddings.de_documentos([(" - ".join(filter(None, (n, s))), t) for _, _, n, s, t in filas])

    with como(u) as db:
        docs = sorted({doc for _, doc, *_ in filas})
        # Si justo llega otra versión del mismo archivo, espera; si se borró, no actualiza nada.
        db.execute("select from rag.documentos where id = any(%s) order by id for update", [docs])
        db.execute(
            """
            update rag.fragmentos f set embedding = t.v::extensions.vector
            from unnest(%s::bigint[], %s::text[]) as t (id, v) where f.id = t.id
            """,
            [[f[0] for f in filas], [str(v) for v in vectores]],
        )
        _publicar(db, docs)
        pendientes = db.execute(f"select count(*) {PENDIENTES}", [p.materia_id, receta()]).fetchone()[0]
    return {"hechos": len(filas), "pendientes": pendientes}


class Faltantes(BaseModel):
    # En la papelera de Drive: confirmado.
    en_papelera: list[IdDrive] = Field([], max_length=2000)
    # Drive respondió 404: puede ser un permiso que se perdió un rato, así que se confirma dos veces.
    no_encontrados: list[IdDrive] = Field([], max_length=2000)
    # Reaparecieron: se olvida el 404 anterior.
    encontrados: list[IdDrive] = Field([], max_length=2000)


@rutas.post("/faltantes")
def faltantes(f: Faltantes, u: Usuario):
    """Saca del índice archivos que ya no están en Drive. Solo toca los ids que recibe, nunca "todo lo demás"."""
    with como(u) as db:
        db.execute("update rag.documentos set no_encontrado_en = null where drive_id = any(%s)", [f.encontrados])
        borrados = db.execute(
            """
            delete from rag.documentos where drive_id = any(%s)
              or (drive_id = any(%s) and no_encontrado_en < now() - interval '1 hour')
            """,
            [f.en_papelera, f.no_encontrados],
        ).rowcount
        por_confirmar = db.execute(
            "update rag.documentos set no_encontrado_en = coalesce(no_encontrado_en, now()) where drive_id = any(%s)",
            [f.no_encontrados],
        ).rowcount
    return {"borrados": borrados, "por_confirmar": por_confirmar}


class Exclusiones(BaseModel):
    excluir: list[IdDrive] = Field([], max_length=5000)
    incluir: list[IdDrive] = Field([], max_length=5000)


@rutas.post("/excluidos")
def excluir(e: Exclusiones, u: Usuario):
    """Deja archivos afuera del buscador y borra lo que hubiera guardado de ellos. Lo que se vuelve a incluir se lee al actualizar."""
    with como(u) as db:
        exigir_consentimiento(db)
        # Frena los archivos que estén entrando en este momento hasta que termine.
        db.execute("select from rag.consentimientos for update")
        db.execute("delete from rag.excluidos where drive_id = any(%s)", [e.incluir])
        db.execute(
            "insert into rag.excluidos (usuario, drive_id) select %s, unnest(%s::text[]) on conflict do nothing", [u, e.excluir]
        )
        borrados = db.execute("delete from rag.documentos where drive_id = any(%s)", [e.excluir]).rowcount
    return {"borrados": borrados}


@rutas.delete("/materias/{materia_id}")
def borrar_materia(materia_id: str, u: Usuario):
    with como(u) as db:
        return {"borrados": db.execute("delete from rag.documentos where materia_id = %s", [materia_id]).rowcount}
