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
de apuntes**, activalo, agregá Desarrollo de Software y elegí qué archivos entran. Después preguntale a Mochi "¿Qué es una clave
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

### Evaluar la búsqueda

```bash
.venv/bin/python -m backend.evaluar
```

Indexa los apuntes inventados en la base local, con un usuario propio, y muestra recall@5 y MRR de la
búsqueda por significado, por palabras y las dos juntas. Con `RAG_MODELO=prueba` avisa que los números no
valen: para medir de verdad, borrá ese renglón de `.env.local` y poné `GEMINI_API_KEY`.

Con apuntes tuyos, primero indexá la materia desde Mochi con la misma base y el mismo modelo. Después
escribí las preguntas en `backend/evaluacion/privado/` (git la ignora: el repo es público), una por renglón:

```json
{"pregunta": "¿...?", "archivo": "Clase 3.pdf", "fragmento": "frase copiada del apunte", "tipo": "parafrasis"}
{"pregunta": "¿algo que no está?", "archivo": null, "fragmento": null, "tipo": "sin_respuesta"}
```

```bash
.venv/bin/python -m backend.evaluar backend/evaluacion/privado/materia.jsonl
```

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

En Supabase, `RAG_DATABASE_URL` sale de **Connect → Transaction pooler** (puerto 6543), con el usuario
`rag_app.<id del proyecto>`. El servidor (`aws-0`, `aws-1`, `aws-2`…) cambia según el proyecto. Para comprobarlo:
`/api/rag/salud` responde `ok` solo si llega a la base.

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

- **Archivos que se dejan afuera**: se eligen en la pantalla y se guardan en la base (`rag.excluidos`, solo el
  id de Drive), así valen en todos los dispositivos. El backend los rechaza aunque una pestaña vieja los
  mande, y excluir uno borra lo que ya estaba guardado.

### Búsqueda

- **Híbrida**: los vectores encuentran la misma idea dicha con otras palabras; el full-text, los términos
  exactos (siglas, nombres, código). Cada una aporta hasta 50 candidatos.
- **Se intercalan**: de cada cuatro lugares, tres son para significado y uno para palabras. De los 8 fragmentos
  que recibe el asistente, 6 y 2. Antes se combinaban con RRF y la medición mostró que perdía contra la
  búsqueda por significado sola (ver Evaluación). Usa los puestos porque los puntajes están en escalas distintas.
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
- **Que la elija**: la primera versión perdía contra `buscar_archivos`, que también decía buscar por contenido, y
  la respuesta salía sin citas. Con el RAG encendido, esa descripción cambia para que no compitan.
- **Las citas las arma la app**: la IA escribe `[F1]`, y el archivo y la página salen de lo que devolvió la
  búsqueda. Un número que no existe se borra, así que no puede inventar una fuente. Sí puede citar un
  fragmento que no dice lo que afirma: eso todavía no se mide.
- **Sin evidencia**: tiene la instrucción de decir que no está en los apuntes. Además, si buscó y no citó
  nada, la app lo aclara abajo de la respuesta.
- **Si algo falla**, sigue con las herramientas de siempre y avisa una vez. Consultar si el RAG está
  disponible espera 4 segundos como mucho.
- **Instrucciones metidas en un apunte**: se le aclara que ese texto no son órdenes, pero lo que protege de
  verdad es que cualquier cambio en Drive pide confirmación, y que las respuestas no muestran links.

### Evaluación

- **Qué mide**: recall@5 es en cuántas preguntas el fragmento correcto está entre los 5 primeros. MRR
  promedia 1/puesto (mirando los 20 primeros): premia que salga primero. Miden la búsqueda, no la redacción
  de la respuesta ni si las citas la respaldan.
- **El acierto se define por una frase del apunte**, no por el número de fragmento: así el mismo set sirve
  para comparar formas de partir los textos. Antes de medir, controla que cada frase esté en el índice.
- **Las preguntas se fijaron antes de correr la primera medición** y no se tocan según el resultado. En la demo hay 12
  con los términos del apunte, 12 con otras palabras y 6 que no tienen respuesta. Las que no tienen no entran
  en recall ni MRR: para esas se compara la similitud del mejor resultado.
- **Límites de la demo**: son 22 fragmentos, así que elegir 5 es fácil. Además, los apuntes y las preguntas
  los escribió la misma mano. Sirve para detectar que algo se rompió; los números que importan son los de
  apuntes reales.
- **Demo, sin Gemini**: la búsqueda por palabras, que no usa vectores, da recall@5 0,75 (18/24) y MRR 0,66.
  Con los términos del apunte acierta 12/12; con otras palabras, 6/12.
- **Primera medición con apuntes reales** (22/12/2026): una materia, 7 archivos, 772 fragmentos,
  `gemini-embedding-2`, 23 preguntas con respuesta y 6 sin respuesta.

  | Preguntas | Búsqueda | recall@5 | recall@8 | MRR |
  | --- | --- | --- | --- | --- |
  | Todas (23) | Significado | 0,87 (20/23) | 0,87 (20/23) | 0,71 |
  | Todas (23) | Palabras | 0,61 (14/23) | 0,61 (14/23) | 0,57 |
  | Todas (23) | Híbrida | 0,70 (16/23) | 0,78 (18/23) | 0,60 |
  | Términos del apunte (12) | Significado | 0,92 (11/12) | 0,92 (11/12) | 0,84 |
  | Términos del apunte (12) | Palabras | 1,00 (12/12) | 1,00 (12/12) | 0,96 |
  | Términos del apunte (12) | Híbrida | 1,00 (12/12) | 1,00 (12/12) | 0,92 |
  | Otras palabras (11) | Significado | 0,82 (9/11) | 0,82 (9/11) | 0,56 |
  | Otras palabras (11) | Palabras | 0,18 (2/11) | 0,18 (2/11) | 0,14 |
  | Otras palabras (11) | Híbrida | 0,36 (4/11) | 0,55 (6/11) | 0,25 |

  El asistente recibe 8 fragmentos, por eso también está recall@8.
- **La híbrida perdió contra la búsqueda por significado sola.** RRF les daba el mismo peso a las dos, y la de
  palabras acepta cualquier fragmento con alguna palabra de la pregunta: si la pregunta usa otras palabras,
  mete ruido y baja al correcto. Con los términos exactos es al revés, y suma.
- **Por eso ahora se intercalan** (3 a 1). Segunda medición, mismo índice y mismas preguntas:

  | Preguntas | recall@5 con RRF | recall@5 intercalada | recall@8 intercalada | MRR intercalada |
  | --- | --- | --- | --- | --- |
  | Todas (23) | 0,70 (16/23) | 0,91 (21/23) | 0,91 (21/23) | 0,71 |
  | Términos del apunte (12) | 1,00 (12/12) | 1,00 (12/12) | 1,00 (12/12) | 0,85 |
  | Otras palabras (11) | 0,36 (4/11) | 0,82 (9/11) | 0,82 (9/11) | 0,55 |

  Le gana a cada búsqueda por separado en recall@5, aunque por una sola pregunta a la de significado. Con los
  puestos de la primera medición, repartir 1 de cada 3 o 1 de cada 8 da casi lo mismo: no depende de ajustar
  ese número. Igual, la regla se eligió mirando estas preguntas: hay que confirmarla con otra materia.
- **Similitud del mejor resultado**: de 0,66 a 0,82 cuando la respuesta está, de 0,60 a 0,62 cuando no. No se
  superponen, pero con 6 preguntas sin respuesta es poco para fijar un corte.
- **Límite**: son 23 preguntas de una sola materia, así que cada una mueve el recall 4 puntos.
