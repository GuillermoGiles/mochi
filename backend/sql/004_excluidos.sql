-- Archivos que la persona dejó afuera del buscador. Va aparte de "documentos" para que dure aunque se
-- quite y se vuelva a agregar la materia. Solo guarda el id de Drive: ni el nombre ni nada del contenido.
create table rag.excluidos (
  usuario text not null references rag.consentimientos on delete cascade,
  drive_id text not null,
  primary key (usuario, drive_id)
);

alter table rag.excluidos enable row level security;
create policy propio on rag.excluidos to rag_app
  using (usuario = (select rag.usuario_actual())) with check (usuario = (select rag.usuario_actual()));
grant select, insert, delete on rag.excluidos to rag_app;
