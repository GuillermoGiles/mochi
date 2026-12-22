import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Fuente } from './citas';

let responder: (ruta: string, body: unknown) => Response | Promise<Response>;
let guardado: Record<string, string>;
let m: typeof import('./asistente');
const json = (x: unknown, status = 200) => new Response(JSON.stringify(x), { status });
const materia = { materia_id: 'm1', materia: 'Bases', archivos: 1, listos: 1, sin_texto: 0, indexando: 0 };
const estado = (materias = [materia], consentimiento = true) => json({ consentimiento, consentimiento_version: 1, materias });
const hallazgo = { drive_id: 'f1', nombre: 'C1.pdf', materia_id: 'm1', materia: 'Bases', pagina_desde: 2, pagina_hasta: 2, seccion: null, texto: 'hola' };
const llamada = { name: 'buscar_en_apuntes', args: { pregunta: '¿qué?' } };

beforeEach(async () => {
  vi.resetModules();
  guardado = {};
  vi.stubGlobal('localStorage', { getItem: (k: string) => guardado[k] ?? null, setItem: (k: string, v: string) => void (guardado[k] = v), removeItem: (k: string) => void delete guardado[k] });
  vi.stubGlobal('location', { search: '' });
  vi.stubGlobal('fetch', vi.fn(async (u: string, i?: RequestInit) => responder(u.replace('/api/rag/', ''), i?.body && JSON.parse(i.body as string))));
  m = await import('./asistente');
});
afterEach(() => vi.unstubAllGlobals());

describe('asistente con RAG', () => {
  it('suma la herramienta solo si hay algo indexado', async () => {
    responder = () => estado();
    expect(await m.preparar()).toEqual({ usar: true, contexto: expect.stringContaining('Bases [id m1]') });
    for (const r of [() => estado([]), () => estado([materia], false), () => estado([{ ...materia, listos: 0 }])]) {
      m.olvidarEstado();
      responder = r;
      expect(await m.preparar()).toEqual({ usar: false, contexto: '' });
    }
  });

  it('si está apagado o la cuenta no está habilitada, no avisa nada', async () => {
    guardado['mochi:rag'] = '1';
    for (const s of [401, 403, 404]) {
      responder = () => json({ error: 'x' }, s);
      expect(await m.preparar()).toEqual({ usar: false, contexto: '', aviso: undefined });
    }
  });

  it('si está caído avisa solo a quien lo usaba', async () => {
    for (const caido of [() => json({ error: 'no_disponible' }, 503), () => new Response('<html>', { status: 200 }), () => Promise.reject(new TypeError('red'))]) {
      responder = caido;
      guardado = {};
      expect(await m.preparar()).toEqual({ usar: false, contexto: '', aviso: undefined });
      guardado['mochi:rag'] = '1';
      expect((await m.preparar()).aviso).toBe(m.AVISO_CAIDO);
    }
  });

  it('devuelve los fragmentos numerados y guarda de dónde salen', async () => {
    const fuentes: Fuente[] = [];
    responder = () => json({ resultados: [hallazgo], solo_texto: true, indexado: true });
    const r = await m.buscarEnApuntes(llamada, fuentes);
    expect(r.respuesta).toMatchObject({ fragmentos: [{ cita: 'F1', archivo: 'C1.pdf', lugar: 'pág. 2', texto: 'hola' }] });
    expect(r.aviso).toMatch(/solo por palabras/);
    expect(fuentes).toHaveLength(1);
  });

  it('si la búsqueda falla, le dice a la IA que use las otras herramientas', async () => {
    responder = () => json({ error: 'no_disponible' }, 503);
    const r = await m.buscarEnApuntes(llamada, []);
    expect(JSON.stringify(r.respuesta)).toContain('leer_archivo');
    expect(r.aviso).toBe(m.AVISO_CAIDO);
  });

  it('si la IA arranca buscando archivos, le recuerda el buscador sin tocar el resultado', () => {
    expect(m.recordarBuscador('buscar_archivos', { archivos: [1] })).toEqual({ archivos: [1], nota: expect.stringContaining('buscar_en_apuntes') });
    const leido = { texto: 'x' };
    expect(m.recordarBuscador('leer_archivo', leido)).toBe(leido);
  });
});
