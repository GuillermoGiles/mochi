-- Convierte una pregunta en una búsqueda de texto donde alcanza con que aparezca alguna palabra.
-- Con las funciones de Postgres tendrían que estar todas, y en una pregunta entera eso casi nunca pasa;
-- los fragmentos que tienen más palabras quedan primero por el puntaje.
-- Usa las mismas dos formas (con y sin tilde) que la columna "busqueda".
create function rag.consulta(pregunta text) returns tsquery
language sql stable
as $$
  with t as (
    -- "qué", "cómo" o "cuál" con tilde no son palabras vacías para el diccionario, pero sin tilde sí.
    select coalesce(string_agg(p.palabra, ' '), '') as util
    from unnest(regexp_split_to_array(pregunta, '\s+')) as p (palabra)
    where to_tsvector('rag.es', p.palabra) <> ''::tsvector
  )
  select string_agg(quote_literal(l.lexema), ' | ')::tsquery
  from t, unnest(tsvector_to_array(to_tsvector('pg_catalog.spanish', t.util) || to_tsvector('rag.es', t.util))) as l (lexema)
$$;
