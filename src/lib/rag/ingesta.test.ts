import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Materia } from '../facu';

// Un Drive y un backend de mentira, los dos detrás de fetch: así se ve qué se pide de verdad.
type Archivo = { id: string; name: string; modifiedTime: string; texto: string; trashed?: boolean };
type Doc = { nombre: string; modificado_en: string; estado: string; indexando: boolean; dudoso: boolean };

let archivos: Archivo[];
let docs: Map<string, Doc>;
let pedidos: string[];
let borrado: { en_papelera: string[]; no_encontrados: string[]; encontrados: string[] } | null;
let falla: (metodo: string, url: URL) => Response | undefined;
let pendientes: number;
let excluidos: string[];

const json = (x: unknown, status = 200) => new Response(JSON.stringify(x), { status });
const materia = { id: 'm1', name: 'Bases', folders: [] } as unknown as Materia;
const archivo = (id: string, extra: Partial<Archivo> = {}): Archivo => ({ id, name: `${id}.txt`, modifiedTime: '2026-12-01T00:00:00.000Z', texto: 'algo', ...extra });

async function servidor(entrada: string, init: RequestInit = {}) {
  const metodo = init.method ?? 'GET';
  const url = new URL(entrada, 'http://mochi');
  pedidos.push(`${metodo} ${url.host === 'mochi' ? '' : 'drive '}${url.pathname.split('/').slice(-2).join('/')}`);
  const mal = falla(metodo, url);
  if (mal) return mal;
  if (url.pathname === '/api/token') return json({ access_token: 't', expires_in: 3600, user: { email: 'a@b.c' } });
  if (url.host === 'www.googleapis.com') {
    if (metodo !== 'GET') throw new Error('El RAG intentó escribir en Drive');
    const id = url.pathname.split('/')[4];
    if (!id) return json({ files: archivos.filter((a) => !a.trashed).map(({ texto: _, ...a }) => ({ ...a, mimeType: 'text/plain', parents: ['m1'] })) });
    const a = archivos.find((x) => x.id === id);
    if (!a) return json({}, 404);
    return url.searchParams.has('alt') ? new Response(a.texto) : json({ trashed: !!a.trashed });
  }
  const [, , , recurso, id] = url.pathname.split('/');
  const body = init.body ? JSON.parse(init.body as string) : null;
  if (recurso === 'documentos' && metodo === 'GET')
    return json({ documentos: [...docs].map(([drive_id, d]) => ({ drive_id, ...d, paginas_sin_texto: 0, receta_actual: true })), excluidos });
  if (recurso === 'documentos') {
    docs.set(id, { nombre: body.nombre, modificado_en: body.modificado_en, estado: 'pendiente', indexando: true, dudoso: false });
    pendientes++;
    return json({ estado: 'pendiente', fragmentos: 1, pendientes: 1 });
  }
  if (recurso === 'faltantes') {
    borrado = body;
    return json({ borrados: body.en_papelera.length, por_confirmar: body.no_encontrados.length });
  }
  if (recurso === 'indexar') {
    const hechos = Math.min(pendientes, 1);
    pendientes -= hechos;
    if (!pendientes) docs.forEach((d) => Object.assign(d, { estado: 'listo', indexando: false }));
    return json({ hechos, pendientes });
  }
  return json({ error: 'no_existe' }, 404);
}

let indexarMateria: typeof import('./ingesta').indexarMateria;
beforeEach(async () => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  vi.resetModules();
  vi.stubGlobal('fetch', vi.fn(servidor));
  vi.stubGlobal('localStorage', { getItem: () => null, setItem: () => {} });
  vi.stubGlobal('location', { search: '' });
  vi.stubGlobal('dispatchEvent', () => true);
  archivos = [];
  docs = new Map();
  pedidos = [];
  borrado = null;
  pendientes = 0;
  excluidos = [];
  falla = () => undefined;
  ({ indexarMateria } = await import('./ingesta'));
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

async function correr(op?: Parameters<typeof indexarMateria>[1]) {
  const p = indexarMateria(materia, op);
  p.catch(() => {});
  await vi.runAllTimersAsync();
  return p;
}

describe('indexarMateria', () => {
  it('indexa todo la primera vez y nada la segunda', async () => {
    archivos = [archivo('a'), archivo('b'), archivo('c', { name: 'c.pptx' })];
    expect(await correr()).toMatchObject({ estado: 'listo', leidos: 2, sinCambios: 0, noSoportados: ['c.pptx'], conError: [] });
    pedidos = [];
    expect(await correr()).toMatchObject({ leidos: 0, sinCambios: 2 });
    expect(pedidos.filter((p) => p.startsWith('PUT') || p.startsWith('GET drive files/'))).toEqual([]);
  });

  it('vuelve a leer solo lo que cambió de fecha o de nombre', async () => {
    archivos = [archivo('a'), archivo('b'), archivo('c')];
    await correr();
    archivos[0].modifiedTime = '2026-12-02T00:00:00.000Z';
    archivos[1].name = 'otro.txt';
    expect(await correr()).toMatchObject({ leidos: 2, sinCambios: 1 });
  });

  it('si falla el listado de Drive no borra nada', async () => {
    archivos = [archivo('a')];
    await correr();
    for (const mal of [() => json({}, 500), () => { throw new TypeError('sin internet'); }]) {
      falla = (_, u) => (u.host === 'www.googleapis.com' ? mal() : undefined);
      await expect(correr()).rejects.toThrow();
    }
    expect(borrado).toBeNull();
  });

  it('pregunta por cada archivo que falta antes de borrar', async () => {
    archivos = ['papelera', 'perdido', 'duda', 'movido'].map((id) => archivo(id));
    await correr();
    archivos[0].trashed = true;
    // "movido" existe pero ya no está en la materia; de "duda" Drive no contesta; "perdido" no existe más.
    const originales = archivos;
    archivos = [originales[0], originales[2], originales[3]];
    falla = (_, u) => {
      if (u.host !== 'www.googleapis.com') return;
      if (u.pathname.endsWith('/files')) return json({ files: [] });
      if (u.pathname.endsWith('/duda')) return json({}, 500);
    };
    expect(await correr()).toMatchObject({ borrados: 1, porConfirmar: 1 });
    expect(borrado).toEqual({ en_papelera: ['papelera'], no_encontrados: ['perdido'], encontrados: [] });
  });

  it('un archivo que no se puede leer no frena al resto', async () => {
    archivos = [archivo('a', { name: 'roto.excalidraw', texto: '{no es json' }), archivo('b')];
    const r = await correr();
    expect(r.leidos).toBe(1);
    expect(r.conError.map((e) => e.nombre)).toEqual(['roto.excalidraw']);
  });

  it('espera lo que pide Gemini y sigue', async () => {
    archivos = [archivo('a')];
    let veces = 0;
    falla = (_, u) => (u.pathname.endsWith('/indexar') && veces++ < 2 ? json({ error: 'cuota', reintentar_en: 35, diaria: false }, 429) : undefined);
    const avisos: object[] = [];
    expect((await correr({ avisar: (p) => avisos.push(p) })).estado).toBe('listo');
    expect(avisos.filter((a) => 'segundos' in a)).toEqual([{ paso: 'esperando', segundos: 35 }, { paso: 'esperando', segundos: 35 }]);
  });

  it('con la cuota del día agotada queda en pausa, y después retoma sin volver a leer', async () => {
    archivos = [archivo('a')];
    falla = (_, u) => (u.pathname.endsWith('/indexar') ? json({ error: 'cuota', reintentar_en: 60, diaria: true }, 429) : undefined);
    expect((await correr()).estado).toBe('pausado');
    falla = () => undefined;
    pedidos = [];
    expect(await correr()).toMatchObject({ estado: 'listo', leidos: 0 });
    expect(pedidos).not.toContain('PUT documentos/a');
    expect(docs.get('a')!.estado).toBe('listo');
  });

  it('reintenta un corte breve, y si sigue caído avisa', async () => {
    archivos = [archivo('a')];
    let veces = 0;
    falla = (m, u) => (m === 'PUT' && u.host === 'mochi' && veces++ < 2 ? new Response('<html>502', { status: 502 }) : undefined);
    expect((await correr()).leidos).toBe(1);
    falla = (_, u) => (u.pathname.endsWith('/indexar') ? json({ error: 'gemini_caido' }, 503) : undefined);
    await expect(correr()).rejects.toMatchObject({ codigo: 'gemini_caido' });
  });

  it('se puede cancelar mientras espera', async () => {
    archivos = [archivo('a')];
    falla = (_, u) => (u.pathname.endsWith('/indexar') ? json({ error: 'cuota', reintentar_en: 60 }, 429) : undefined);
    const c = new AbortController();
    await expect(correr({ signal: c.signal, avisar: (p) => p.paso === 'esperando' && queueMicrotask(() => c.abort()) })).rejects.toThrow(/abort/i);
  });

  it('lo que se dejó afuera no se baja ni se manda', async () => {
    archivos = [archivo('a'), archivo('b'), archivo('c')];
    excluidos = ['b'];
    // "c" se excluye desde otro dispositivo mientras se está indexando.
    falla = (m, u) => (m === 'PUT' && u.pathname.endsWith('/c') ? json({ error: 'excluido' }, 409) : undefined);
    expect(await correr()).toMatchObject({ leidos: 1, excluidos: ['b.txt', 'c.txt'], conError: [], noSoportados: [] });
    expect(pedidos.filter((p) => p.endsWith('/b'))).toEqual([]);
    expect([...docs.keys()]).toEqual(['a']);
  });

  it('nunca escribe en Drive', async () => {
    archivos = [archivo('a'), archivo('b', { name: 'b.pptx' })];
    await correr();
    expect(pedidos.filter((p) => p.includes('drive') && !p.startsWith('GET'))).toEqual([]);
  });
});
