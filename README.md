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
  <img src="docs/capturas/materia.png" alt="Una materia en Mochi, con sus carpetas y archivos" />
</p>

## Por qué

Los apuntes terminan repartidos entre el Drive, WhatsApp, la compu y el celu, y Notion se vuelve un desorden.
Mochi los junta en un solo lugar con una estructura simple: **año → materia → carpetas**.

Los archivos son tuyos: quedan en una carpeta **Facultad** de tu Google Drive, en carpetas normales.
Si algún día la app deja de andar, todo sigue ahí.

## Qué tiene

| | |
|---|---|
| **Materias** | Carpetas y subcarpetas libres, vista previa de PDF, Word, Excel y fotos, nombres de clase ordenados (C2 antes que C10). Subir archivos o carpetas enteras arrastrándolas. |
| **Buscador** | Busca por nombre y también **adentro** de los PDF y Word. |
| **Entregas** | TPs y actividades con fecha. Se tildan al entregarlas y avisa lo atrasado. |
| **Fechas** | Parciales y finales con cuenta regresiva y link para agregarlos a Google Calendar. |
| **Carrera** | Plan de estudios con correlativas: qué aprobaste, qué podés cursar y **qué porcentaje de la carrera llevás**. |
| **Notas** | Notas de parciales y finales, y promedio con dos decimales. |
| **Mochi (IA)** | Un asistente con Gemini que lee tus apuntes: resume, toma preguntas, busca y ordena (siempre pidiendo confirmación). |
| **Buscador de apuntes** | El asistente responde con citas al archivo y la página de tus apuntes. [Cómo funciona](#buscador-de-apuntes-rag). |
| **Compartir** | Pasale una carpeta a un compañero con un link y se la copia a su Mochi. |
| **Sin conexión** | Los archivos que guardes se abren sin internet. Se instala como app en el celu. |

<table>
  <tr>
    <td><img src="docs/capturas/inicio.png" alt="Inicio: próximas fechas y entregas" /></td>
    <td><img src="docs/capturas/carrera.png" alt="Carrera: porcentaje y correlativas" /></td>
  </tr>
  <tr>
    <td align="center">Inicio</td>
    <td align="center">Carrera</td>
  </tr>
</table>

## Cómo está hecha

- **Frontend:** React 18, TypeScript, Vite y Tailwind CSS. Es una PWA: se instala y funciona sin conexión.
- **Archivos:** Google Drive API desde el navegador, con el permiso `drive.file` (la app solo ve lo que se subió desde la app).
- **Sesión:** inicio con Google en una función de Vercel; la sesión queda cifrada en una cookie.
- **IA:** Gemini, con herramientas que se ejecutan en el navegador sobre tu Drive.
- **Buscador de apuntes:** FastAPI (Python) en Vercel y Postgres con pgvector en Supabase.
- **Datos chicos** (fechas, notas, entregas, avance de la carrera): un archivo JSON dentro de la carpeta Facultad.
- **Lectores:** PDF.js, Mammoth (Word) y SheetJS (Excel).

## Buscador de apuntes (RAG)

El asistente puede responder con lo que dicen tus apuntes y citar el archivo y la página: tocás la cita y se
abre el PDF ahí. Si algo no está, tiene la instrucción de decirlo en vez de completar con lo que sabe.
Por ahora está habilitado solo para cuentas invitadas.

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

Mochi no guarda tus archivos en ningún servidor: van directo de tu navegador a tu Google Drive.
La única función que guarda su contenido es el buscador de apuntes: es opcional, pide permiso antes, guarda
fragmentos de texto de las materias que elijas y se puede borrar en cualquier momento.
Más detalle en la [política de privacidad](https://mochi-facu.vercel.app/privacidad).
