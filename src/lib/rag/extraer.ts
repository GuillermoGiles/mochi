// Saca el texto de un archivo para indexarlo, con la página o la sección de donde sale.
// Es parecido a readText (lib/ia.ts), que arma un solo texto recortado para el asistente; acá hace falta
// el archivo entero, separado, y que un error sea un error y no un mensaje que termine en el índice.

import { extOf, kindOf } from '../files';
import type { Parte } from './api';

const TEXTO = ['txt', 'md', 'json', 'csv'];

export function sePuedeLeer(f: { name: string; mimeType: string }) {
  const e = extOf(f.name);
  const k = kindOf(f);
  // PowerPoint no: para leerlo habría que crear una copia temporal en Drive, y el RAG solo lee.
  return k === 'pdf' || e === 'docx' || e === 'xlsx' || e === 'xls' || e === 'excalidraw' || TEXTO.includes(e);
}

export async function extraer(f: { name: string; mimeType: string }, blob: Blob): Promise<Parte[]> {
  const partes = await leer(f, blob);
  // Un emoji cortado al medio (pasa en algunos PDF) no es texto válido y el servidor lo rechazaría.
  const limpio = (s: string) => s.replace(/\p{Surrogate}/gu, '');
  return partes.map((p) => ({ ...p, texto: limpio(p.texto), ...(p.seccion && { seccion: limpio(p.seccion).slice(0, 300) }) }));
}

async function leer(f: { name: string; mimeType: string }, blob: Blob): Promise<Parte[]> {
  const e = extOf(f.name);
  if (kindOf(f) === 'pdf') return pdf(blob);
  if (e === 'docx') {
    const mammoth = (await import('mammoth/mammoth.browser.js')).default;
    return deWord((await mammoth.convertToHtml({ arrayBuffer: await blob.arrayBuffer() })).value);
  }
  if (e === 'xlsx' || e === 'xls') {
    const XLSX = await import('xlsx');
    const libro = XLSX.read(await blob.arrayBuffer(), { type: 'array' });
    return libro.SheetNames.map((n) => ({ seccion: `Hoja ${n}`, texto: XLSX.utils.sheet_to_csv(libro.Sheets[n], { blankrows: false }) }));
  }
  const texto = await blob.text();
  if (e === 'excalidraw') return deExcalidraw(texto);
  if (e === 'md') return deMarkdown(texto);
  return [{ texto }];
}

async function pdf(blob: Blob): Promise<Parte[]> {
  const pdfjs = await import('pdfjs-dist');
  pdfjs.GlobalWorkerOptions.workerSrc = (await import('pdfjs-dist/build/pdf.worker.min.mjs?url')).default;
  const carga = pdfjs.getDocument({ data: new Uint8Array(await blob.arrayBuffer()) });
  try {
    const doc = await carga.promise;
    const partes: Parte[] = [];
    for (let i = 1; i <= doc.numPages; i++) {
      const pagina = await doc.getPage(i);
      partes.push({ pagina: i, texto: deItems((await pagina.getTextContent()).items) });
      pagina.cleanup();
    }
    return partes;
  } finally {
    await carga.destroy();
  }
}

// PDF.js da pedacitos de texto, incluidos los espacios, y avisa dónde termina cada renglón.
export const deItems = (items: object[]) =>
  (items as { str?: string; hasEOL?: boolean }[]).map((x) => (x.str ?? '') + (x.hasEOL ? '\n' : '')).join('');

const ENTIDADES: Record<string, string> = { amp: '&', lt: '<', gt: '>', quot: '"', nbsp: ' ', '#39': "'" };
const sinEtiquetas = (html: string) =>
  html
    .replace(/<\/(p|li|tr|h\d)>|<br ?\/?>/g, '\n')
    .replace(/<\/t[dh]>/g, ' | ')
    .replace(/<[^>]*>/g, '')
    .replace(/&([a-z]+|#39);/g, (todo, n) => ENTIDADES[n] ?? todo);

// Mammoth convierte el Word en HTML simple. Un Word no sabe en qué página va cada cosa (depende de quién
// lo abra), así que se cita por título de sección.
export function deWord(html: string): Parte[] {
  const partes: Parte[] = [];
  // El separador captura el título: quedan alternados [texto, título, texto, título, texto...].
  const trozos = html.split(/<h[1-6][^>]*>([\s\S]*?)<\/h[1-6]>/);
  for (let i = 0; i < trozos.length; i += 2) {
    const seccion = i ? sinEtiquetas(trozos[i - 1]).trim() : undefined;
    agregar(partes, sinEtiquetas(trozos[i]), seccion);
  }
  return partes;
}

export function deMarkdown(texto: string): Parte[] {
  const partes: Parte[] = [];
  let seccion: string | undefined;
  let actual: string[] = [];
  let codigo = false;
  for (const renglon of texto.split(/\r?\n/)) {
    if (renglon.startsWith('```')) codigo = !codigo;
    // Adentro de un bloque de código, "# algo" es un comentario y no un título.
    const titulo = codigo ? null : /^#{1,6}\s+(.+?)\s*#*$/.exec(renglon);
    if (!titulo) {
      actual.push(renglon);
      continue;
    }
    agregar(partes, actual.join('\n'), seccion);
    seccion = titulo[1];
    actual = [];
  }
  agregar(partes, actual.join('\n'), seccion);
  return partes;
}

// El título va también en el texto, para poder encontrar la sección por su nombre.
function agregar(partes: Parte[], texto: string, seccion?: string) {
  if (seccion) partes.push({ seccion, texto: `${seccion}\n${texto.trim()}` });
  else if (texto.trim()) partes.push({ texto: texto.trim() });
}

export function deExcalidraw(json: string): Parte[] {
  const els: { type?: string; text?: string; isDeleted?: boolean }[] = JSON.parse(json).elements ?? [];
  const texto = els.filter((x) => x.type === 'text' && x.text && !x.isDeleted).map((x) => x.text!.trim());
  return texto.length ? [{ texto: texto.join('\n') }] : [];
}
