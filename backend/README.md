# Backend del RAG

Guarda y busca fragmentos de los apuntes. FastAPI + Postgres con pgvector, sin frameworks de RAG.
Está apagado salvo que `RAG_ACTIVO=1`, y solo lo pueden usar los mails de `RAG_USUARIOS`.

Las respuestas del asistente las sigue armando `/api/ia`: si este backend se cae, el asistente anda igual.

## Correrlo en local

Hace falta Python 3.12 o más nuevo y Docker. Todo desde la raíz del repo.

```bash
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements-dev.txt
docker compose -f backend/docker-compose.yml up -d
```

Tests (crean una base aparte y la borran al terminar; también usan `node` 22.6 o más nuevo):

```bash
.venv/bin/python -m pytest backend
```

Para levantarlo junto con la app, sumá esto a `.env.local`, al lado de tus variables de siempre:

```
RAG_ACTIVO=1
RAG_USUARIOS=tu-mail@gmail.com
RAG_DATABASE_URL=postgresql://rag_app:local@localhost:5433/postgres
```

```bash
RAG_ADMIN_URL=postgresql://postgres:local@localhost:5433/postgres RAG_APP_PASSWORD=local .venv/bin/python -m backend.migrar
.venv/bin/python -m uvicorn api.rag:app --port 8000 --reload --env-file .env.local
```

Y en otra terminal, `npm run dev`. Con la sesión iniciada, http://localhost:5173/api/rag/estado muestra
qué hay indexado.

## Variables

| Variable | Dónde | Para qué |
| --- | --- | --- |
| `RAG_ACTIVO` | Servidor | `1` lo enciende. Cualquier otra cosa, o nada, lo deja apagado. |
| `RAG_USUARIOS` | Servidor | Mails habilitados, separados por coma. Vacía = nadie. |
| `RAG_DATABASE_URL` | Servidor | Conexión con el rol `rag_app`, nunca con `postgres`. |
| `SESSION_SECRET` | Servidor | La que ya usa Mochi, para leer la cookie de sesión. |
| `RAG_ADMIN_URL`, `RAG_APP_PASSWORD` | Solo al migrar | Crear las tablas. No se cargan en Vercel. |

Si cambia `SESSION_SECRET`, cambian también los códigos de usuario y lo indexado queda huérfano: conviene
borrar el índice antes.

## Decisiones

- **Quién sos** sale de la cookie cifrada de Mochi, no de un dato que mande el navegador. En la base no
  está el mail, sino un código (HMAC) que no se puede revertir sin `SESSION_SECRET`.
- **RLS**: el backend entra con un rol que no es dueño de las tablas. Aunque una consulta se olvide de
  filtrar, Postgres solo devuelve lo del usuario de esa transacción.
- **Consentimiento en la base**: documentos y fragmentos dependen de esa fila. Sin permiso no se puede
  guardar, y borrarla borra todo.
- **Vectores de 768 dimensiones**: ocupan la cuarta parte que los de 3072, y el plan gratis tiene 500 MB.
- **Búsqueda exacta, sin índice HNSW**: con miles de fragmentos alcanza, y no pierde resultados al filtrar.
- **Español con y sin tildes**: se indexan las dos formas. Sacar las tildes antes de buscar la raíz hacía
  que "normalización" no encontrara "normalizaciones".
