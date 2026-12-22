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
RAG_MODELO=prueba
VITE_RAG=1
```

`RAG_MODELO=prueba` usa vectores de mentira: sirve para ver el recorrido sin clave de Gemini y sin que
salga nada de tu compu. Para usar los de verdad, borrá ese renglón y agregá `GEMINI_API_KEY=...` (la
clave gratis de [AI Studio](https://aistudio.google.com/apikey)).

```bash
RAG_ADMIN_URL=postgresql://postgres:local@localhost:5433/postgres RAG_APP_PASSWORD=local .venv/bin/python -m backend.migrar
.venv/bin/python -m uvicorn api.rag:app --port 8000 --reload --env-file .env.local
```

Y en otra terminal, `npm run dev`. Con la sesión iniciada, http://localhost:5173/api/rag/estado muestra
qué hay indexado.

### Probar la app

Con la sesión iniciada, abrí http://localhost:5173/?demo, que trae apuntes inventados. En **Vos → Buscador
de apuntes**, activalo y agregá Desarrollo de Software. Después preguntale a Mochi "¿Qué es una clave
foránea?": tiene que responder con una cita que abre el PDF en la página. El chat necesita
`GEMINI_API_KEY`; con `RAG_MODELO=prueba`, los vectores no.

### Probar la ingesta desde la consola

Muestra más detalle que la pantalla. En la consola del navegador (F12):

```js
await mochiRag.aceptar()
await mochiRag.indexar('desarrollo')
await mochiRag.estado()
```

Tienen que quedar 17 archivos leídos, un PDF escaneado detectado, 2 no soportados y 2 con error (son
archivos falsos de la demo). La segunda vez que se indexa, ninguno se vuelve a leer. Sin `?demo` se usan
tus materias reales. `mochiRag.ayuda()` lista el resto de los comandos.

### Probar la búsqueda

Con la materia ya indexada:

```js
await mochiRag.buscar('¿Qué es una clave foránea?', 'desarrollo')
```

Muestra una tabla con el archivo, la página y en qué puesto salió por significado y por palabras. Con
`RAG_MODELO=prueba` la parte de significado solo cuenta palabras: para juzgar la calidad hace falta Gemini.

Los tests del navegador se corren con `npm test`.

## Variables

| Variable | Dónde | Para qué |
| --- | --- | --- |
| `RAG_ACTIVO` | Servidor | `1` lo enciende. Cualquier otra cosa, o nada, lo deja apagado. |
| `RAG_USUARIOS` | Servidor | Mails habilitados, separados por coma. Vacía = nadie. |
| `RAG_DATABASE_URL` | Servidor | Conexión con el rol `rag_app`, nunca con `postgres`. |
| `GEMINI_API_KEY` | Servidor | La que ya usa el asistente. Los vectores tienen su propia cuota, aparte de la del chat. |
| `RAG_MODELO` | Servidor | Modelo de vectores. Por defecto, `gemini-embedding-2`. Si cambia, se vuelve a indexar todo. |
| `VITE_RAG` | Al compilar | `1` suma el RAG a la app. Sin eso, su código ni se publica. En desarrollo, también habilita la consola de prueba. |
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

### Ingesta

- **El navegador lee, el backend indexa.** El token de Drive no pasa por el backend, y se aprovechan los
  lectores de PDF, Word y Excel que Mochi ya tiene. El RAG solo hace pedidos GET a Drive.
- **Fragmentos de hasta 1500 caracteres** (unos 400 tokens), cortados al final de una oración y con 200 de
  solapamiento. Se corta en cada página, salvo las muy cortas (diapositivas), que se juntan: así la cita
  apunta a la página justa.
- **Word sin página**: el archivo no la tiene guardada, depende de quién lo abra. Se cita la sección.
- **Incremental**: si la fecha y el nombre no cambiaron, ni se baja. Si cambió, se compara la huella del
  texto, y los fragmentos iguales reusan su vector.
- **Se puede cortar**: los fragmentos se guardan primero y los vectores se completan de a 50. La versión
  anterior se sigue pudiendo buscar hasta que la nueva está completa.
- **Borrados**: que un archivo falte en la lista no alcanza. Se pregunta por él: si está en la papelera se
  borra del índice; si Drive responde 404, se borra recién cuando lo repite más de una hora después.
- **PowerPoint no se indexa**: Mochi lo lee creando una copia temporal en Drive, y el RAG no escribe ahí.

### Búsqueda

- **Híbrida**: los vectores encuentran la misma idea dicha con otras palabras; el full-text, los términos
  exactos (siglas, nombres, código). Cada una aporta hasta 50 candidatos.
- **RRF para combinarlas**: suma `1 / (60 + puesto)` de cada lista. Usa los puestos porque los puntajes de
  una y otra están en escalas distintas. Lo que sale en las dos queda arriba.
- **Alcanza con alguna palabra**: Postgres por defecto las exige todas, y en una pregunta entera eso casi
  nunca se cumple. Se descartan las vacías, incluidas "qué", "cómo" y "cuál" con tilde.
- **Sin Gemini se busca igual**, solo por palabras, y la respuesta lo avisa (`solo_texto`).
- **Solo versiones completas** de cada archivo, y solo vectores del modelo actual.
- **Siempre hay algún resultado por significado**, aunque el tema no esté en los apuntes: es lo más
  parecido, no necesariamente algo que responda. Por eso se devuelve la similitud, y decidir si alcanza
  le toca al asistente. Un corte fijo se elige con la evaluación, no a ojo.
- **Velocidad**: unos 0,2 s con 30.000 fragmentos (el máximo por persona) en una base local, sin contar lo
  que tarda Gemini en convertir la pregunta.

### Asistente

- **Una herramienta más**: `buscar_en_apuntes` se suma a las de siempre, solo si el RAG está encendido y la
  persona tiene algo indexado. Con el RAG apagado, Gemini recibe exactamente lo mismo que antes (hay un test).
- **Las citas las arma la app**: la IA escribe `[F1]`, y el archivo y la página salen de lo que devolvió la
  búsqueda. Un número que no existe se borra, así que no puede inventar una fuente. Sí puede citar un
  fragmento que no dice lo que afirma: eso se mide en la evaluación.
- **Sin evidencia**: tiene la instrucción de decir que no está en los apuntes. Además, si buscó y no citó
  nada, la app lo aclara abajo de la respuesta.
- **Si algo falla**, sigue con las herramientas de siempre y avisa una vez. Consultar si el RAG está
  disponible espera 4 segundos como mucho.
- **Instrucciones metidas en un apunte**: se le aclara que ese texto no son órdenes, pero lo que protege de
  verdad es que cualquier cambio en Drive pide confirmación, y que las respuestas no muestran links.
