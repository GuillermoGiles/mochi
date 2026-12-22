// Las citas: la IA escribe [F1] y la app lo convierte en un botón que abre el archivo en esa página.
// La IA solo elige el número. El archivo y la página salen de lo que devolvió la búsqueda, así que no
// puede inventar una fuente: si el número no existe, la cita se saca.

import type { Hallazgo } from './api';

export type Fuente = Pick<Hallazgo, 'drive_id' | 'nombre' | 'materia' | 'pagina_desde' | 'pagina_hasta' | 'seccion' | 'texto'>;

const misma = (a: Fuente, b: Fuente) =>
  a.drive_id === b.drive_id && a.pagina_desde === b.pagina_desde && a.seccion === b.seccion && a.texto === b.texto;

// Numera los fragmentos a lo largo de toda la charla. Si uno vuelve a aparecer, conserva su número.
export function numerar(fuentes: Fuente[], nuevas: Fuente[]): number[] {
  return nuevas.map((n) => {
    const i = fuentes.findIndex((f) => misma(f, n));
    return i >= 0 ? i + 1 : fuentes.push(n);
  });
}

export function lugar(f: Fuente) {
  if (f.pagina_desde) return f.pagina_hasta && f.pagina_hasta !== f.pagina_desde ? `págs. ${f.pagina_desde} a ${f.pagina_hasta}` : `pág. ${f.pagina_desde}`;
  return f.seccion ?? '';
}

// "Marketing 5.0_" no tiene extensión: lo que sigue al punto tiene que empezar con una letra.
export const sinExtension = (nombre: string) => nombre.replace(/^(.+)\.[a-z][a-z0-9]{1,9}$/i, '$1');

// [F1], [F1, F2], (F3)... con el espacio de adelante, para que al sacarla no quede "texto ."
const CITA = /\s*[[(]\s*(F\d+(?:\s*[,;y]\s*F?\d+)*)\s*[\])]/g;

export type Trozo = { texto: string } | { citas: number[] };

export function partir(texto: string, total: number): Trozo[] {
  const out: Trozo[] = [];
  let desde = 0;
  for (const m of texto.matchAll(CITA)) {
    if (m.index > desde) out.push({ texto: texto.slice(desde, m.index) });
    const citas = [...new Set(m[1].match(/\d+/g)!.map(Number))].filter((n) => n >= 1 && n <= total);
    if (citas.length) out.push({ citas });
    desde = m.index + m[0].length;
  }
  if (desde < texto.length) out.push({ texto: texto.slice(desde) });
  return out;
}

// Las que se usaron en una respuesta, en orden de aparición y sin repetir.
export function citadas(texto: string, total: number): number[] {
  return [...new Set(partir(texto, total).flatMap((t) => ('citas' in t ? t.citas : [])))];
}
