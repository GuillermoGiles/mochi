import { describe, expect, it } from 'vitest';
import { citadas, lugar, numerar, partir, sinExtension, type Fuente } from './citas';

const fuente = (texto: string, extra: Partial<Fuente> = {}): Fuente => ({
  drive_id: 'a', nombre: 'a.pdf', materia: 'M', pagina_desde: 1, pagina_hasta: 1, seccion: null, texto, ...extra,
});

describe('citas', () => {
  it('numera a lo largo de la charla y no repite', () => {
    const fuentes: Fuente[] = [];
    expect(numerar(fuentes, [fuente('uno'), fuente('dos')])).toEqual([1, 2]);
    expect(numerar(fuentes, [fuente('dos'), fuente('tres'), fuente('uno', { drive_id: 'b' })])).toEqual([2, 3, 4]);
    expect(fuentes).toHaveLength(4);
  });

  it('convierte las citas y saca las inventadas', () => {
    expect(partir('Es única [F1]. No es nula [F2, F9] (F3; 1).', 3)).toEqual([
      { texto: 'Es única' }, { citas: [1] }, { texto: '. No es nula' }, { citas: [2] }, { citas: [3, 1] }, { texto: '.' },
    ]);
    expect(partir('Nada [F7].', 3)).toEqual([{ texto: 'Nada' }, { texto: '.' }]);
    expect(citadas('a [F3] b [F1] c [F3] [F0]', 3)).toEqual([3, 1]);
  });

  it('no toca vectores, funciones ni otros corchetes', () => {
    for (const t of ['v[3] = f(1)', '[1] y (2)', 'tecla F5', '[ver F1 del plan]']) expect(partir(t, 9)).toEqual([{ texto: t }]);
  });

  it('dice la página solo si existe', () => {
    expect(lugar(fuente(''))).toBe('pág. 1');
    expect(lugar(fuente('', { pagina_hasta: 3 }))).toBe('págs. 1 a 3');
    expect(lugar(fuente('', { pagina_desde: null, pagina_hasta: null, seccion: 'Pilas' }))).toBe('Pilas');
    expect(lugar(fuente('', { pagina_desde: null, pagina_hasta: null }))).toBe('');
  });

  it('saca la extensión, pero no el número de un título', () => {
    expect(['Clase 1.pdf', 'Marketing 5.0_', 'Clase 2.1', 'notas'].map(sinExtension)).toEqual(['Clase 1', 'Marketing 5.0_', 'Clase 2.1', 'notas']);
  });
});
