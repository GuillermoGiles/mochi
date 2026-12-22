// El indexado que está en marcha. Vive afuera de la pantalla, así sigue aunque cambies a otra.
// Las materias se hacen de a una.

import { useSyncExternalStore } from 'react';
import { AuthError } from '../drive';
import type { Materia } from '../facu';
import { RagError } from './api';
import { olvidarEstado } from './asistente';
import { indexarMateria, type Progreso, type Resultado } from './ingesta';

export type EnMarcha = {
  cola: Materia[];
  actual: { id: string; progreso: Progreso } | null;
  resultados: Record<string, Resultado>;
  errores: Record<string, string>;
};

let estado: EnMarcha = { cola: [], actual: null, resultados: {}, errores: {} };
let corte: AbortController | null = null;
const oyentes = new Set<() => void>();
const cambiar = (x: Partial<EnMarcha>) => {
  estado = { ...estado, ...x };
  oyentes.forEach((f) => f());
};

export const useIndice = () =>
  useSyncExternalStore(
    (f) => (oyentes.add(f), () => void oyentes.delete(f)),
    () => estado,
  );

const sin = <T,>(x: Record<string, T>, id: string) => Object.fromEntries(Object.entries(x).filter(([k]) => k !== id));

export function indexar(m: Materia) {
  if (estado.actual?.id === m.id || estado.cola.some((x) => x.id === m.id)) return;
  cambiar({ cola: [...estado.cola, m], errores: sin(estado.errores, m.id), resultados: sin(estado.resultados, m.id) });
  if (!estado.actual) seguir();
}

export function detener() {
  cambiar({ cola: [] });
  corte?.abort();
}

export function olvidar(id: string) {
  cambiar({ errores: sin(estado.errores, id), resultados: sin(estado.resultados, id) });
}

async function seguir() {
  for (let m = estado.cola[0]; m; m = estado.cola[0]) {
    const id = m.id;
    corte = new AbortController();
    cambiar({ cola: estado.cola.slice(1), actual: { id, progreso: { paso: 'revisando' } } });
    try {
      const r = await indexarMateria(m, { signal: corte.signal, avisar: (progreso) => cambiar({ actual: { id, progreso } }) });
      cambiar({ resultados: { ...estado.resultados, [id]: r } });
      // Sin cuota por hoy: las que siguen tampoco van a poder.
      if (r.estado === 'pausado') cambiar({ cola: [] });
    } catch (e) {
      if (!corte.signal.aborted) {
        cambiar({ errores: { ...estado.errores, [id]: mensaje(e) } });
        if (e instanceof RagError || e instanceof AuthError) cambiar({ cola: [] });
      }
    }
    olvidarEstado();
    cambiar({ actual: null });
  }
}

export function mensaje(e: unknown): string {
  if (e instanceof RagError)
    switch (e.codigo) {
      case 'sin_conexion':
        return 'No hay conexión. Lo que ya se hizo quedó guardado.';
      case 'indice_lleno':
        return 'Llegaste al máximo de apuntes que se pueden indexar. Quitá alguna materia.';
      case 'consentimiento_viejo':
        return 'Hay una versión nueva de Mochi. Recargá la página.';
      case 'sin_consentimiento':
        return 'Falta tu permiso. Recargá la página y volvé a activarlo.';
      case 'sin_sesion':
        return 'Se cerró tu sesión. Volvé a entrar.';
      case 'gemini_caido':
        return 'Gemini no responde. Probá en un rato: sigue desde donde quedó.';
      default:
        return 'El buscador de apuntes no está disponible. Probá en un rato.';
    }
  if (e instanceof AuthError) return 'Se cerró tu sesión. Volvé a entrar.';
  return 'No se pudieron leer tus apuntes de Drive. Probá de nuevo.';
}
