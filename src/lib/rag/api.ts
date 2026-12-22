// Pedidos al backend del RAG (backend/). La identidad va en la cookie de sesión.

export type Parte = { texto: string; pagina?: number; seccion?: string };

export type DocIndexado = {
  drive_id: string;
  nombre: string;
  modificado_en: string;
  estado: 'pendiente' | 'listo' | 'sin_texto' | 'error';
  paginas_sin_texto: number;
  // Tiene una versión nueva a medio hacer.
  indexando: boolean;
  // false si se indexó con otro modelo u otra forma de partir el texto: hay que rehacerlo.
  receta_actual: boolean;
  // Drive dijo una vez que no existe.
  dudoso: boolean;
};

export class RagError extends Error {
  constructor(
    public codigo: string,
    public status: number,
    public datos: { reintentar_en?: number; diaria?: boolean } = {},
  ) {
    super(`RAG: ${codigo}`);
  }
}

// Vercel no acepta pedidos de más de 4,5 MB.
export const MAX_BYTES = 4_000_000;

async function pedir<T>(ruta: string, method = 'GET', body?: unknown, signal?: AbortSignal): Promise<T> {
  let r: Response;
  try {
    r = await fetch(`/api/rag/${ruta}`, {
      method,
      signal,
      credentials: 'same-origin',
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (e) {
    if (signal?.aborted) throw e;
    throw new RagError('sin_conexion', 0);
  }
  const j = await r.json().catch(() => null);
  // Si el backend está caído puede contestar otra cosa que no es JSON.
  if (!r.ok || !j) throw new RagError(j?.error ?? (r.status === 413 ? 'muy_grande' : 'no_disponible'), r.status, j ?? {});
  return j;
}

export type DatosDoc = { materia_id: string; materia: string; nombre: string; modificado_en: string; partes: Parte[] };

export const aceptar = (version: number) => pedir('consentimiento', 'PUT', { version });
export type Estado = {
  consentimiento: boolean;
  consentimiento_version: number;
  materias: { materia_id: string; materia: string; archivos: number; listos: number; sin_texto: number; indexando: number }[];
};
export const estado = (signal?: AbortSignal) => pedir<Estado>('estado', 'GET', undefined, signal);
export const borrarIndice = () => pedir('indice', 'DELETE');
export const borrarMateria = (id: string) => pedir(`materias/${encodeURIComponent(id)}`, 'DELETE');

// excluidos: ids de los archivos que se dejaron afuera, de todas las materias.
export const documentos = (materiaId: string, signal?: AbortSignal) =>
  pedir<{ documentos: DocIndexado[]; excluidos: string[] }>(`documentos?materia_id=${encodeURIComponent(materiaId)}`, 'GET', undefined, signal);

export const excluir = (x: { excluir: string[]; incluir: string[] }) => pedir<{ borrados: number }>('excluidos', 'POST', x);

export const guardar = (id: string, d: DatosDoc, signal?: AbortSignal) =>
  pedir<{ estado: DocIndexado['estado']; fragmentos: number; pendientes: number }>(`documentos/${encodeURIComponent(id)}`, 'PUT', d, signal);

export const indexar = (materiaId: string, signal?: AbortSignal) =>
  pedir<{ hechos: number; pendientes: number }>('indexar', 'POST', { materia_id: materiaId }, signal);

export const faltantes = (f: { en_papelera: string[]; no_encontrados: string[]; encontrados: string[] }, signal?: AbortSignal) =>
  pedir<{ borrados: number; por_confirmar: number }>('faltantes', 'POST', f, signal);

export type Hallazgo = {
  drive_id: string;
  nombre: string;
  materia_id: string;
  materia: string;
  // Solo si el archivo tiene páginas (PDF).
  pagina_desde: number | null;
  pagina_hasta: number | null;
  seccion: string | null;
  texto: string;
  // En qué puesto salió en cada búsqueda; null si no salió.
  puesto_vectorial: number | null;
  puesto_texto: number | null;
  similitud: number | null;
  puntaje: number;
};

// solo_texto: Gemini no respondió y se buscó únicamente por palabras.
// indexado: false si todavía no hay nada para buscar (no es lo mismo que "no está en los apuntes").
export type Busqueda = { resultados: Hallazgo[]; solo_texto: boolean; indexado: boolean };

export const buscar = (pregunta: string, materiaId?: string, signal?: AbortSignal) =>
  pedir<Busqueda>('buscar', 'POST', { pregunta, materia_id: materiaId ?? null }, signal);
