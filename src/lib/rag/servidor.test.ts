import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { POST } from '../../../api/[action]';
import { seal } from '../../../api/_shared';

// Lo que /api/ia le manda a Gemini, según si el RAG está encendido.
let mandado: { systemInstruction: { parts: { text: string }[] }; tools: { functionDeclarations: { name: string; description: string }[] }[] };
beforeEach(() => {
  vi.stubEnv('SESSION_SECRET', 'test');
  vi.stubEnv('GEMINI_API_KEY', 'x');
  vi.stubGlobal('fetch', vi.fn(async (_: string, i: RequestInit) => {
    mandado = JSON.parse(i.body as string);
    return new Response(JSON.stringify({ candidates: [{ content: { role: 'model', parts: [{ text: 'ok' }] } }] }));
  }));
});
afterEach(() => (vi.unstubAllEnvs(), vi.unstubAllGlobals()));

async function pedir(activo: string, rag?: unknown) {
  vi.stubEnv('RAG_ACTIVO', activo);
  const cookie = await seal({ rt: 'x', user: { email: 'a@b.c', name: 'A' } });
  const body = JSON.stringify({ contents: [{ role: 'user', parts: [{ text: 'hola' }] }], contexto: 'ctx', rag });
  const r = await POST(new Request('http://localhost/api/ia', { method: 'POST', headers: { cookie: `facu_session=${cookie}` }, body }));
  expect(r.status).toBe(200);
  return { tools: mandado.tools[0].functionDeclarations.map((t) => t.name), system: mandado.systemInstruction.parts[0].text, detalle: mandado.tools[0].functionDeclarations };
}

it('sin el flag, en el servidor o en la app, Gemini recibe lo mismo de siempre', async () => {
  const base = await pedir('', undefined);
  expect(base.tools).toHaveLength(14);
  expect(base.system).not.toContain('buscar_en_apuntes');
  expect(await pedir('', true)).toEqual(base);
  expect(await pedir('1', undefined)).toEqual(base);
  expect(await pedir('1', 'true')).toEqual(base);
});

it('con el flag suma una herramienta sin sacar ninguna', async () => {
  const base = await pedir('1');
  const rag = await pedir('1', true);
  expect(rag.tools).toEqual([...base.tools, 'buscar_en_apuntes']);
  expect(rag.system).toContain('[F1]');
  expect(rag.system.endsWith('Contexto:\nctx')).toBe(true);
});

it('con el flag, buscar_archivos no compite con el buscador; las demás quedan igual', async () => {
  const base = await pedir('1');
  const rag = await pedir('1', true);
  const de = (x: typeof base, n: string) => x.detalle.find((t) => t.name === n)!.description;
  expect(de(base, 'buscar_archivos')).toContain('por contenido');
  expect(de(rag, 'buscar_archivos')).toContain('buscar_en_apuntes');
  for (const n of base.tools) if (n !== 'buscar_archivos') expect(de(rag, n)).toBe(de(base, n));
});
