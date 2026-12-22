-- Base del RAG: qué se indexó de cada usuario y los fragmentos de texto con su vector.
-- Se aplica con backend/migrar.py (una sola vez, en una transacción).

create schema if not exists extensions;
create extension if not exists vector with schema extensions;
create extension if not exists unaccent with schema extensions;

-- Rol con el que se conecta el backend. No es dueño de las tablas ni puede saltear RLS:
-- aunque una consulta se olvide de filtrar por usuario, Postgres no le muestra lo de otro.
-- La contraseña la pone migrar.py.
do $$
begin
  if not exists (select from pg_roles where rolname = 'rag_app') then
    create role rag_app login nosuperuser nobypassrls nocreatedb nocreaterole noinherit;
  end if;
end $$;

-- El esquema "rag" no se publica en la API automática de Supabase (que solo muestra "public").
grant usage on schema rag, extensions to rag_app;

-- Español sin tildes: "analisis" encuentra "análisis".
create text search configuration rag.es (copy = pg_catalog.spanish);
alter text search configuration rag.es
  alter mapping for hword, hword_part, word with extensions.unaccent, pg_catalog.spanish_stem;

-- Usuario del pedido actual. El backend lo fija en cada transacción a partir de la sesión verificada.
create function rag.usuario_actual() returns text
language sql stable
as $$ select nullif(current_setting('app.usuario', true), '') $$;

-- Una fila por persona que aceptó guardar fragmentos. Todo lo demás cuelga de acá:
-- sin consentimiento no se puede guardar nada, y al borrar esta fila se borra todo el índice.
create table rag.consentimientos (
  usuario text primary key check (usuario <> ''),
  version int not null,
  aceptado_en timestamptz not null default now()
);

create table rag.documentos (
  id bigint generated always as identity primary key,
  usuario text not null references rag.consentimientos on delete cascade,
  drive_id text not null,
  materia_id text not null,
  materia text not null,
  nombre text not null,
  modificado_en timestamptz,
  estado text not null default 'pendiente' check (estado in ('pendiente', 'listo', 'sin_texto', 'error')),
  -- Huella del contenido que se puede buscar hoy, y de la versión nueva mientras se está indexando.
  -- Así la versión anterior sigue sirviendo hasta que la nueva está completa.
  hash text,
  hash_nuevo text,
  -- Con qué modelo se hicieron los vectores: los de modelos distintos no se pueden comparar.
  modelo text,
  actualizado_en timestamptz not null default now(),
  unique (usuario, drive_id),
  unique (id, usuario)
);

create table rag.fragmentos (
  id bigint generated always as identity primary key,
  usuario text not null,
  documento_id bigint not null,
  hash text not null,
  orden int not null check (orden >= 0),
  texto text not null check (texto <> ''),
  -- Página solo si el archivo la tiene de verdad (PDF). En Word va la sección, si hay.
  pagina_desde int check (pagina_desde >= 1),
  pagina_hasta int,
  seccion text,
  embedding extensions.vector(768) not null,
  -- Se guardan las dos formas de cada palabra. Sacar la tilde antes de buscar la raíz separa
  -- "normalización" (normalizacion) de "normalizaciones" (normaliz); juntas, se encuentran entre sí.
  busqueda tsvector not null generated always as (
    to_tsvector('pg_catalog.spanish'::regconfig, texto) || to_tsvector('rag.es'::regconfig, texto)
  ) stored,
  check ((pagina_desde is null) = (pagina_hasta is null)),
  check (pagina_hasta >= pagina_desde),
  -- Permite retomar un indexado cortado sin duplicar fragmentos.
  unique (documento_id, hash, orden),
  -- Con el usuario en la clave, un fragmento no se puede colgar del documento de otra persona.
  foreign key (documento_id, usuario) references rag.documentos (id, usuario) on delete cascade
);

create index on rag.documentos (usuario, materia_id);
create index on rag.fragmentos (usuario);
create index on rag.fragmentos using gin (busqueda);
-- Sin índice vectorial a propósito: con miles de fragmentos la búsqueda exacta alcanza, y uno
-- aproximado (HNSW) puede perder resultados al filtrar por usuario y materia.

alter table rag.consentimientos enable row level security;
alter table rag.documentos enable row level security;
alter table rag.fragmentos enable row level security;

create policy propio on rag.consentimientos to rag_app
  using (usuario = (select rag.usuario_actual())) with check (usuario = (select rag.usuario_actual()));
create policy propio on rag.documentos to rag_app
  using (usuario = (select rag.usuario_actual())) with check (usuario = (select rag.usuario_actual()));
create policy propio on rag.fragmentos to rag_app
  using (usuario = (select rag.usuario_actual())) with check (usuario = (select rag.usuario_actual()));

grant select, insert, update, delete on rag.consentimientos, rag.documentos, rag.fragmentos to rag_app;
