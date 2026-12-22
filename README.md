<p align="center">
  <img src="public/pwa-192x192.png" width="88" alt="Mochi" />
</p>

<h1 align="center">Mochi</h1>

<p align="center">
  Los apuntes de la facultad ordenados, en la compu y en el celu.<br />
  Todo se guarda en tu propio Google Drive.
</p>

<p align="center">
  <a href="https://mochi-facu.vercel.app"><b>mochi-facu.vercel.app</b></a>
</p>

<p align="center">
  <img src="docs/capturas/compu-inicio.png" alt="Inicio: repaso del día, próximas fechas y entregas" />
</p>

## Por qué

Los apuntes terminan repartidos entre el Drive, WhatsApp, la compu y el celu, y Notion se vuelve un desorden.
Mochi los junta en un solo lugar con una estructura simple: **año → materia → carpetas**.

Los archivos son tuyos: quedan en una carpeta **Facultad** de tu Google Drive, en carpetas normales.
Si algún día la app deja de andar, todo sigue ahí.

## Qué tiene

**Apuntes**

| | |
|---|---|
| **Materias** | Carpetas y subcarpetas libres. Se suben archivos o carpetas enteras arrastrándolas, y las clases quedan en orden (C2 antes que C10). |
| **Vista previa** | PDF, Word, Excel, presentaciones y fotos se abren sin salir de la app. |
| **Buscador** | Busca por nombre y también **adentro** de los PDF y Word. |
| **Compartir** | Le pasás una carpeta a un compañero con un link y se la copia a su Mochi. |
| **Sin conexión** | Los archivos que guardes se abren sin internet. Se instala como app en el celu. |

**Organización**

| | |
|---|---|
| **Fechas** | Parciales y finales con cuenta regresiva, en lista o calendario, y link para sumarlos a Google Calendar. |
| **Entregas** | TPs y actividades con fecha. Se tildan al entregarlas y se marca lo atrasado. |
| **Avisos** | Notificaciones de parciales y entregas, aunque la app esté cerrada. |
| **Carrera** | Qué aprobaste, qué podés cursar según las correlativas, qué porcentaje llevás y **cuándo terminarías**. Tiene los planes 2023 de Sistemas e Industrial de la UTN FRLP. |
| **Notas** | Notas de parciales y finales, y promedio con dos decimales. |

**Estudio con IA**

| | |
|---|---|
| **Asistente** | Lee tus apuntes con Gemini: resume, toma preguntas, busca y ordena. Los cambios en tus archivos piden confirmación. |
| **Buscador de apuntes** | Responde citando el archivo y la página. [Cómo funciona](#buscador-de-apuntes-rag). |
| **Repaso del día** | Cinco preguntas sobre tus apuntes. Las que errás vuelven antes. Suma días a tu racha. |
| **Liga y duelos** | Puntos por repasar, tabla mensual con tus compañeros y duelos con las mismas preguntas. |

**Desde otras apps**

| | |
|---|---|
| **Conector MCP** | Claude y otros asistentes compatibles pueden consultar tus apuntes y tu agenda, y guardar archivos de texto nuevos. |
| **Extensión de Chrome** | Guarda pizarras de Excalidraw y otros archivos directo en una materia. Está en [`extension/`](extension). |

## Cómo se ve

<table>
  <tr>
    <td width="50%"><img src="docs/capturas/compu-materia.png" alt="Una materia, con sus carpetas y las clases en orden" /></td>
    <td width="50%"><img src="docs/capturas/compu-asistente.png" alt="El asistente responde con citas numeradas" /></td>
  </tr>
  <tr>
    <td align="center">Una materia</td>
    <td align="center">El asistente, con citas</td>
  </tr>
  <tr>
    <td><img src="docs/capturas/compu-carrera.png" alt="Carrera: porcentaje, año estimado y materias que se pueden cursar" /></td>
    <td><img src="docs/capturas/compu-entregas.png" alt="Entregas atrasadas y pendientes" /></td>
  </tr>
  <tr>
    <td align="center">La carrera</td>
    <td align="center">Las entregas</td>
  </tr>
</table>

<table>
  <tr>
    <td width="33%"><img src="docs/capturas/celu-inicio.png" alt="Inicio en el celu" /></td>
    <td width="33%"><img src="docs/capturas/celu-asistente.png" alt="El asistente en el celu" /></td>
    <td width="33%"><img src="docs/capturas/celu-liga.png" alt="La liga mensual en el celu" /></td>
  </tr>
  <tr>
    <td align="center">Inicio</td>
    <td align="center">Asistente</td>
    <td align="center">Liga</td>
  </tr>
</table>

<sub>Las capturas usan datos y apuntes inventados. La respuesta del asistente es un ejemplo escrito a mano; las citas salen del buscador.</sub>

## Cómo está hecha

- **Frontend:** React 18, TypeScript, Vite y Tailwind CSS. Es una PWA: se instala y funciona sin conexión.
- **Archivos:** Google Drive API desde el navegador, con el permiso `drive.file` (la app solo ve lo que se subió desde la app).
- **Sesión:** inicio con Google en una función de Vercel; la sesión queda cifrada en una cookie.
- **IA:** Gemini, con herramientas que se ejecutan en el navegador sobre tu Drive.
- **Buscador de apuntes:** FastAPI (Python) en Vercel y Postgres con pgvector en Supabase.
- **Avisos, liga y duelos:** Redis (Upstash) y notificaciones web push.
- **Datos chicos** (fechas, notas, entregas, avance de la carrera): un archivo JSON dentro de la carpeta Facultad.
- **Lectores:** PDF.js, Mammoth (Word) y SheetJS (Excel).

## Buscador de apuntes (RAG)

El asistente puede responder con lo que dicen tus apuntes y citar el archivo y la página: tocás la cita y se
abre el PDF ahí. Si algo no está, tiene la instrucción de decirlo en vez de completar con lo que sabe.
Por ahora está habilitado solo para cuentas invitadas.

<p align="center">
  <img src="docs/capturas/compu-cita.png" width="720" alt="Al tocar una cita se abre el PDF en esa página" />
</p>

```mermaid
flowchart TB
  subgraph I["Indexar una materia"]
    direction LR
    D[(Google Drive)] -->|solo lectura| N["Navegador<br/>saca el texto por página"]
    N --> B["Backend FastAPI<br/>lo parte en fragmentos"]
    B --> E["Gemini<br/>un vector por fragmento"]
    E --> P[("Postgres + pgvector<br/>RLS por usuario")]
  end
  subgraph R["Preguntar"]
    direction LR
    Q[Pregunta] --> A["Asistente<br/>Gemini"]
    A -->|buscar_en_apuntes| H["Backend FastAPI"]
    H --> V["Por significado<br/>vectores"]
    H --> T["Por palabras<br/>full-text en español"]
    V -->|3 de cada 4| M["8 fragmentos"]
    T -->|1 de cada 4| M
    M --> C["Respuesta con citas<br/>archivo y página"]
  end
  I ~~~ R
```

Está hecho sin LangChain ni LlamaIndex: FastAPI, SQL y la API de Gemini.

### Qué tan bien encuentra

Medido con una materia real (7 archivos, 772 fragmentos) y 23 preguntas escritas antes de la primera medición.
**recall@5** es en cuántas el fragmento correcto aparece entre los 5 primeros.

| Búsqueda | Todas (23) | Con los términos del apunte (12) | Con otras palabras (11) |
| --- | --- | --- | --- |
| Por palabras | 0,61 | 1,00 | 0,18 |
| Por significado | 0,87 | 0,92 | 0,82 |
| Híbrida, primera versión (RRF) | 0,70 | 1,00 | 0,36 |
| **Híbrida, la actual (intercalada)** | **0,91** | **1,00** | **0,82** |

La primera versión combinaba las dos búsquedas con el mismo peso y perdía contra la de significado sola: las
coincidencias de palabras sueltas metían ruido. Ahora se intercalan, tres resultados por significado y uno por
palabras.

### Decisiones

- **Los apuntes siguen en Drive.** El navegador lee los archivos y el backend recibe solo el texto; el
  permiso de Drive no pasa por el buscador, que tampoco escribe ahí.
- **Cada persona ve solo lo suyo.** La identidad sale de la cookie cifrada, no de un dato que mande el
  navegador, y además la base filtra con RLS.
- **Las citas las arma la app.** La IA solo elige un número; el archivo y la página salen de la búsqueda, así
  que no puede inventar una fuente.
- **Un apunte no puede dar órdenes.** Su texto se trata como contenido, y cualquier cambio en Drive pide confirmación.
- **Si falla, el asistente sigue** con las herramientas de siempre. Sin Gemini para los vectores, busca por palabras.

### Limitaciones

- Son pocas preguntas y de una sola materia, y la forma de combinar se eligió mirando esos resultados: falta
  confirmarla con otra.
- Se mide si encuentra el fragmento, no si la respuesta está bien redactada ni si cada cita respalda lo que dice.
- No lee páginas escaneadas, fotos ni PowerPoint.
- Hay que tocar **Actualizar** cuando cambian los apuntes: no se entera solo.
- Usa planes gratuitos. Indexar unos 800 fragmentos tardó 8 minutos por el límite por minuto de Gemini, y
  Supabase pausa la base si pasa un tiempo sin uso.
- Con el plan gratuito de Gemini, Google puede usar el texto que recibe para mejorar sus productos. La app lo
  avisa antes de pedir permiso.

Cómo correrlo, los tests, la evaluación completa y el porqué de cada decisión: [backend/README.md](backend/README.md).

## Probarla en la compu

```bash
npm install
npm run dev
```

Abrí <http://localhost:5173/?demo> para verla con datos de prueba, sin cuenta.

Para usarla con tu cuenta de Google hay que crear las credenciales una sola vez: los pasos están en
[docs/CONFIGURACION.md](docs/CONFIGURACION.md).

Todo lo que se sube a `main` se publica solo en Vercel.

## Privacidad

Los archivos van directo de tu navegador a tu Google Drive: Mochi no guarda copias en un servidor. Lo que sí
se guarda, solo si usás cada función:

- **Buscador de apuntes:** fragmentos de texto de las materias que elijas. Pide permiso antes y se puede borrar
  en cualquier momento.
- **Avisos:** el título, la materia y el día de tus próximas fechas y entregas, tu racha y la
  dirección de tu dispositivo para mandarte la notificación.
- **Liga y duelos:** tu nombre de pila con la inicial del apellido, tu foto de Google, puntos, racha y medallas.
  De cada duelo, las preguntas y los aciertos; se borra a los 14 días.

Cuando usás el asistente, el repaso o el buscador, el texto necesario se manda a Gemini (Google).
Más detalle en la [política de privacidad](https://mochi-facu.vercel.app/privacidad).
