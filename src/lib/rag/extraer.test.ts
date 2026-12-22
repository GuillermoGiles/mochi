import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { deExcalidraw, deItems, deMarkdown, deWord, extraer, sePuedeLeer } from './extraer';

const f = (name: string, mimeType = 'application/octet-stream') => ({ name, mimeType });

describe('extraer', () => {
  it('sabe qué archivos puede leer sin crear nada en Drive', () => {
    for (const n of ['a.pdf', 'a.docx', 'a.xlsx', 'a.md', 'a.txt', 'a.excalidraw']) expect(sePuedeLeer(f(n)), n).toBe(true);
    for (const n of ['a.pptx', 'a.doc', 'a.jpg', 'a.zip', 'sin extension']) expect(sePuedeLeer(f(n)), n).toBe(false);
  });

  it('respeta los renglones y espacios del PDF', () => {
    expect(deItems([{ str: 'Clave' }, { str: ' ' }, { str: 'primaria', hasEOL: true }, { type: 'marca' }, { str: 'fin' }])).toBe('Clave primaria\nfin');
  });

  it('separa el Word por títulos y nunca inventa una página', () => {
    const html = '<p>Antes &amp; después</p><h1><a id="x"></a>Uno</h1><p>a&lt;b</p><ul><li>c</li></ul><h2>Dos</h2><table><tr><td><p>1</p></td><td>2</td></tr></table>';
    const p = deWord(html);
    expect(p.map((x) => x.seccion)).toEqual([undefined, 'Uno', 'Dos']);
    expect(p[0].texto).toBe('Antes & después');
    expect(p[1].texto).toBe('Uno\na<b\nc');
    expect(p[2].texto).toContain('1');
    expect(p.every((x) => !('pagina' in x))).toBe(true);
  });

  it('no vuelve a interpretar lo que ya estaba escapado', () => {
    expect(deWord('<p>&amp;lt;b&amp;gt;</p>')[0].texto).toBe('&lt;b&gt;');
  });

  it('lee un .docx de verdad', async () => {
    const p = await extraer(f('ejemplo.docx'), new Blob([readFileSync(new URL('./ejemplos/ejemplo.docx', import.meta.url))]));
    expect(p).toEqual([
      { texto: 'Resumen inventado para probar.' },
      { seccion: 'Pilas', texto: 'Pilas\nLo último que entra es lo primero que sale (LIFO).' },
      { seccion: 'Colas', texto: 'Colas\nLo primero que entra es lo primero que sale (FIFO).' },
    ]);
  });

  it('separa el Markdown por títulos, sin confundir comentarios de código', () => {
    expect(deMarkdown('intro\n# Uno\ntexto\n```\n# comentario\n```\n## Dos ##\nfin')).toEqual([
      { texto: 'intro' },
      { seccion: 'Uno', texto: 'Uno\ntexto\n```\n# comentario\n```' },
      { seccion: 'Dos', texto: 'Dos\nfin' },
    ]);
  });

  it('de Excalidraw saca solo lo escrito y no borrado', () => {
    const els = [{ type: 'text', text: ' hola ' }, { type: 'text', text: 'no', isDeleted: true }, { type: 'line' }];
    expect(deExcalidraw(JSON.stringify({ elements: els }))).toEqual([{ texto: 'hola' }]);
    expect(deExcalidraw('{}')).toEqual([]);
  });

  it('saca medios emojis, que el servidor rechazaría, y deja los enteros', async () => {
    const blob = { text: async () => 'a\ud83db 😀' } as Blob;
    expect(await extraer(f('a.txt'), blob)).toEqual([{ texto: 'ab 😀' }]);
  });
});
