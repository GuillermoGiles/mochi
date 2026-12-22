// Solo en desarrollo y con VITE_RAG=1: permite probar la ingesta desde la consola del navegador mientras
// no está la pantalla. Se escribe mochiRag.ayuda() y se listan los comandos.

import { loadTree } from '../facu';
import * as api from './api';
import { indexarMateria } from './ingesta';

const normal = (s: string) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();

async function materia(nombre: string) {
  const todas = [...(await loadTree()).materias.values()];
  const una = todas.filter((m) => normal(m.name).includes(normal(nombre)));
  if (una.length !== 1) throw new Error(`Elegí una materia: ${(una.length ? una : todas).map((m) => m.name).join(', ')}`);
  return una[0];
}

const mochiRag = {
  ayuda: () =>
    console.log(
      `await mochiRag.aceptar()            Acepta guardar fragmentos de tus apuntes en la base y mandarlos a Gemini\n` +
        `await mochiRag.indexar('redes')     Indexa una materia\n` +
        `await mochiRag.buscar('qué es una clave foránea', 'desarrollo')   La materia es opcional\n` +
        `await mochiRag.estado()             Qué hay indexado\n` +
        `await mochiRag.borrarMateria('redes')\n` +
        `await mochiRag.borrarTodo()         Borra el índice y el permiso. No toca Drive`,
    ),
  aceptar: async () => api.aceptar((await api.estado()).consentimiento_version),
  estado: () => api.estado(),
  indexar: async (nombre: string) => indexarMateria(await materia(nombre), { avisar: (p) => console.log(p) }),
  buscar: async (pregunta: string, nombre?: string) => {
    const r = await api.buscar(pregunta, nombre ? (await materia(nombre)).id : undefined);
    if (r.solo_texto) console.log('Gemini no respondió: se buscó solo por palabras.');
    console.table(
      r.resultados.map((x) => ({
        archivo: x.nombre,
        lugar: x.pagina_desde ? `pág. ${x.pagina_desde}${x.pagina_hasta !== x.pagina_desde ? `-${x.pagina_hasta}` : ''}` : x.seccion,
        significado: x.puesto_vectorial,
        palabras: x.puesto_texto,
        texto: x.texto.slice(0, 80),
      })),
    );
    return r;
  },
  borrarMateria: async (nombre: string) => api.borrarMateria((await materia(nombre)).id),
  borrarTodo: api.borrarIndice,
};

Object.assign(window, { mochiRag });
console.log('RAG de prueba listo. Escribí mochiRag.ayuda()');
