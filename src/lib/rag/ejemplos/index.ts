// Apuntes inventados para probar el RAG con http://localhost:5173/?demo, sin usar los de nadie.
// Reemplazan a los archivos de clase de lib/demo.ts, que casi no tienen texto. No se publican.
// Son un JSON porque también los usa la evaluación (backend/evaluar.py). Solo caracteres de Latin-1 (sin
// comillas tipográficas ni flechas), por cómo se arma el PDF.

import APUNTES from './apuntes.json';

export async function ejemplo(id: string): Promise<Blob | null> {
  // Un PDF "escaneado": tiene páginas pero ningún texto.
  if (id === 'p1') return armarPdf(['', '']);
  const paginas = (APUNTES as Record<string, { paginas: string[] }>)[id]?.paginas;
  return paginas ? armarPdf(paginas) : null;
}

// Un PDF mínimo, con un renglón cada 85 caracteres.
export function armarPdf(paginas: string[]): Blob {
  const objs = ['<< /Type /Catalog /Pages 2 0 R >>', '', '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>'];
  const hijos: string[] = [];
  for (const p of paginas) {
    const renglones = p.trim().split('\n').flatMap((l) => l.match(/.{1,85}(\s|$)/g) ?? ['']);
    const dibujo = `BT /F1 11 Tf 16 TL 50 790 Td ${renglones.map((l) => `(${l.trim().replace(/[()\\]/g, '\\$&')}) Tj T*`).join('\n')} ET`;
    hijos.push(`${objs.length + 1} 0 R`);
    objs.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents ${objs.length + 2} 0 R /Resources << /Font << /F1 3 0 R >> >> >>`);
    objs.push(`<< /Length ${dibujo.length} >>\nstream\n${dibujo}\nendstream`);
  }
  objs[1] = `<< /Type /Pages /Kids [${hijos.join(' ')}] /Count ${hijos.length} >>`;
  let out = '%PDF-1.4\n';
  const inicios = objs.map((o, i) => {
    const inicio = out.length;
    out += `${i + 1} 0 obj\n${o}\nendobj\n`;
    return inicio;
  });
  const xref = out.length;
  out += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n${inicios.map((n) => `${String(n).padStart(10, '0')} 00000 n \n`).join('')}`;
  out += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF`;
  // Un byte por letra (Latin-1), que es como lo lee la fuente: alcanza para las tildes y la ñ.
  return new Blob([Uint8Array.from(out, (c) => c.charCodeAt(0))], { type: 'application/pdf' });
}
