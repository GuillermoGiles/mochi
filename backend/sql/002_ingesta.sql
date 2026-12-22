-- Ingesta: los fragmentos se guardan apenas llega el texto y el vector se completa después, de a tandas.
-- Así, si se corta o se acaba la cuota de Gemini, se retoma sin volver a bajar ni a leer el archivo.

alter table rag.fragmentos alter column embedding drop not null;
create index on rag.fragmentos (documento_id, orden) where embedding is null;

-- "modelo" pasa a guardar la receta: modelo de embeddings + versión del fragmentador. Si cambia, se rehace.
alter table rag.documentos rename column modelo to receta;
alter table rag.documentos add column receta_nueva text;

-- Para avisar que a un PDF le faltan páginas (escaneadas), sin fallar.
alter table rag.documentos add column paginas int;
alter table rag.documentos add column paginas_sin_texto int not null default 0;

-- Primera vez que Drive dijo que el archivo no existe. Se borra recién si lo repite más tarde.
alter table rag.documentos add column no_encontrado_en timestamptz;
