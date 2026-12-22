// El interruptor de la app. Sin VITE_RAG=1 al compilar, todo lo del RAG queda afuera de lo que se publica.
export const RAG = import.meta.env.VITE_RAG === '1';
