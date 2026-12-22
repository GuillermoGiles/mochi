// Pone al día el índice de una materia: lee lo que cambió en Drive, lo manda al backend y espera a que
// queden listos los vectores. Se puede cortar en cualquier momento y volver a empezar: sigue desde ahí.

import { AuthError, type DFile } from '../drive';
import type { Materia } from '../facu';
import * as api from './api';
import { RagError, type DocIndexado } from './api';
import * as drive from './drive';
import { extraer, sePuedeLeer } from './extraer';

export type Progreso =
  | { paso: 'revisando' }
  | { paso: 'leyendo'; hechos: number; total: number; nombre: string }
  | { paso: 'indexando'; hechos: number; total: number }
  // Gemini pidió esperar: sigue solo.
  | { paso: 'esperando'; segundos: number };

export type Resultado = {
  // 'pausado': se acabó la cuota del día. Lo hecho queda guardado y se sigue otro día.
  estado: 'listo' | 'pausado';
  leidos: number;
  sinCambios: number;
  borrados: number;
  // Quedaron en el índice porque Drive todavía no confirmó que se borraron.
  porConfirmar: number;
  escaneados: string[];
  // PDF con texto pero con algunas páginas escaneadas.
  incompletos: { nombre: string; paginas: number }[];
  noSoportados: string[];
  excluidos: string[];
  conError: { nombre: string; motivo: string }[];
};

const MAX_ARCHIVO = 100_000_000;
const MAX_ESPERAS = 10;

export function alDia(f: DFile, d: DocIndexado | undefined) {
  return (
    !!d && d.receta_actual && (d.indexando || d.estado !== 'pendiente') && d.nombre === f.name &&
    Date.parse(d.modificado_en) === Date.parse(f.modifiedTime)
  );
}

const esperar = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((ok, mal) => {
    signal?.throwIfAborted();
    const t = setTimeout(() => (signal?.removeEventListener('abort', cortar), ok()), ms);
    const cortar = () => (clearTimeout(t), mal(signal!.reason));
    signal?.addEventListener('abort', cortar, { once: true });
  });

type Opciones = { avisar?: (p: Progreso) => void; signal?: AbortSignal };

export async function indexarMateria(m: Materia, { avisar = () => {}, signal }: Opciones = {}): Promise<Resultado> {
  const r: Resultado = {
    estado: 'listo', leidos: 0, sinCambios: 0, borrados: 0, porConfirmar: 0,
    escaneados: [], incompletos: [], noSoportados: [], excluidos: [], conError: [],
  };
  avisar({ paso: 'revisando' });
  // Si cualquiera de las dos falla se corta acá, sin haber tocado nada.
  const [archivos, { documentos: docs, excluidos }] = await Promise.all([drive.listar(m), api.documentos(m.id, signal)]);
  const indexados = new Map(docs.map((d) => [d.drive_id, d]));

  const afuera = new Set(excluidos);
  const legibles = archivos.filter((f) => sePuedeLeer(f) && !afuera.has(f.id));
  r.excluidos = archivos.filter((f) => afuera.has(f.id)).map((f) => f.name);
  r.noSoportados = archivos.filter((f) => !sePuedeLeer(f) && !afuera.has(f.id)).map((f) => f.name);
  await sacarBorrados(archivos, docs, r, signal);

  const cambiados = legibles.filter((f) => !alDia(f, indexados.get(f.id)));
  r.sinCambios = legibles.length - cambiados.length;
  for (const [i, f] of cambiados.entries()) {
    signal?.throwIfAborted();
    avisar({ paso: 'leyendo', hechos: i, total: cambiados.length, nombre: f.name });
    try {
      if (Number(f.size) > MAX_ARCHIVO) throw new Error('Es demasiado grande.');
      const partes = await extraer(f, await drive.bajar(f));
      const datos = { materia_id: m.id, materia: m.name, nombre: f.name, modificado_en: f.modifiedTime, partes };
      if (new Blob([JSON.stringify(datos)]).size > api.MAX_BYTES) throw new Error('Tiene demasiado texto.');
      await conReintentos(() => api.guardar(f.id, datos, signal), signal);
      r.leidos++;
    } catch (e) {
      // Se dejó afuera desde otro lado mientras tanto.
      if (e instanceof RagError && e.codigo === 'excluido') {
        r.excluidos.push(f.name);
        continue;
      }
      // Un archivo roto o con contraseña no frena al resto. Sin sesión o sin backend, no tiene sentido seguir.
      if (signal?.aborted || e instanceof AuthError || (e instanceof RagError && !['datos_invalidos', 'muy_grande'].includes(e.codigo))) throw e;
      r.conError.push({ nombre: f.name, motivo: e instanceof Error ? e.message : String(e) });
    }
  }

  await completarVectores(m, r, avisar, signal);
  for (const d of (await api.documentos(m.id, signal)).documentos) {
    if (d.estado === 'sin_texto') r.escaneados.push(d.nombre);
    else if (d.paginas_sin_texto) r.incompletos.push({ nombre: d.nombre, paginas: d.paginas_sin_texto });
  }
  return r;
}

// Que un archivo no aparezca en la lista no prueba que se haya borrado: se pregunta por cada uno.
async function sacarBorrados(archivos: DFile[], docs: DocIndexado[], r: Resultado, signal?: AbortSignal) {
  const vistos = new Set(archivos.map((f) => f.id));
  const f = {
    en_papelera: [] as string[],
    no_encontrados: [] as string[],
    encontrados: docs.filter((d) => d.dudoso && vistos.has(d.drive_id)).map((d) => d.drive_id),
  };
  for (const d of docs) {
    if (vistos.has(d.drive_id)) continue;
    signal?.throwIfAborted();
    try {
      const donde = await drive.buscar(d.drive_id);
      if (donde === 'papelera') f.en_papelera.push(d.drive_id);
      else if (donde === 'no_encontrado') f.no_encontrados.push(d.drive_id);
      else if (d.dudoso) f.encontrados.push(d.drive_id);
    } catch (e) {
      if (e instanceof AuthError) throw e;
      // Drive falló: no se sabe, así que no se toca.
    }
  }
  if (!f.en_papelera.length && !f.no_encontrados.length && !f.encontrados.length) return;
  const x = await api.faltantes(f, signal);
  r.borrados = x.borrados;
  r.porConfirmar = x.por_confirmar;
}

async function completarVectores(m: Materia, r: Resultado, avisar: (p: Progreso) => void, signal?: AbortSignal) {
  let hechos = 0;
  let esperas = 0;
  for (;;) {
    try {
      const x = await conReintentos(() => api.indexar(m.id, signal), signal);
      hechos += x.hechos;
      esperas = 0;
      if (hechos) avisar({ paso: 'indexando', hechos, total: hechos + x.pendientes });
      if (!x.pendientes) return;
    } catch (e) {
      if (!(e instanceof RagError) || e.codigo !== 'cuota') throw e;
      // Si después de esperar varias veces sigue sin avanzar, es lo mismo que la cuota del día.
      if (e.datos.diaria || ++esperas > MAX_ESPERAS) {
        r.estado = 'pausado';
        return;
      }
      const segundos = e.datos.reintentar_en ?? 30;
      avisar({ paso: 'esperando', segundos });
      await esperar(segundos * 1000, signal);
    }
  }
}

// Cortes cortos (internet, el backend o Gemini): 3 intentos, esperando cada vez más.
async function conReintentos<T>(f: () => Promise<T>, signal?: AbortSignal): Promise<T> {
  for (let i = 0; ; i++) {
    try {
      return await f();
    } catch (e) {
      const pasajero = e instanceof RagError && ['sin_conexion', 'no_disponible', 'gemini_caido'].includes(e.codigo);
      if (!pasajero || i >= 2) throw e;
      await esperar(1000 * 3 ** i, signal);
    }
  }
}
