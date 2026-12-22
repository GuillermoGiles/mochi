import { useCallback, useEffect, useState } from 'react';
import { useFacu } from '../lib/context';
import type { DFile } from '../lib/drive';
import type { Materia } from '../lib/facu';
import * as api from '../lib/rag/api';
import { RagError, type Estado } from '../lib/rag/api';
import { olvidarEstado, recordar } from '../lib/rag/asistente';
import { listar } from '../lib/rag/drive';
import { sePuedeLeer } from '../lib/rag/extraer';
import { detener, indexar, mensaje, olvidar, useIndice } from '../lib/rag/indice';
import type { Progreso, Resultado } from '../lib/rag/ingesta';
import { Button, ConfirmModal, Menu, Modal, Spinner, useToast } from './ui';

// La versión del texto de Permiso(). Si cambia lo que se guarda o cómo se usa, se sube acá y en
// backend/app/config.py, y se vuelve a pedir.
const VERSION_TEXTO = 1;

// En Vos: activar la búsqueda en los apuntes, elegir materias, ver cómo va y borrar todo.
export default function RagAjustes() {
  const { tree } = useFacu();
  const toast = useToast();
  const marcha = useIndice();
  const [estado, setEstado] = useState<Estado | null>(null);
  const [falla, setFalla] = useState<'oculto' | 'caido' | null>(null);
  const [modal, setModal] = useState<'permiso' | 'borrar' | null>(null);
  const [elegir, setElegir] = useState<Materia | null>(null);
  const [todas, setTodas] = useState(false);

  const cargar = useCallback(async () => {
    olvidarEstado();
    try {
      setEstado(await api.estado());
      setFalla(null);
    } catch (e) {
      // Apagado en el servidor, o cuenta no habilitada: como si no existiera.
      setFalla(e instanceof RagError && [401, 403, 404].includes(e.status) ? 'oculto' : 'caido');
    }
  }, []);

  // Al terminar cada materia se vuelve a mirar qué quedó.
  const actual = marcha.actual?.id;
  useEffect(() => void cargar(), [cargar, actual]);

  if (falla === 'oculto' || (!estado && !falla)) return null;

  const enIndice = new Map(estado?.materias.map((m) => [m.materia_id, m]));
  const activa = (m: Materia) => enIndice.has(m.id) || actual === m.id || marcha.cola.some((x) => x.id === m.id) || !!marcha.errores[m.id];
  const materias = [...tree.materias.values()];
  const primero = materias.filter((m) => activa(m) || m.estado === 'cursando');
  const visibles = todas || !primero.length ? materias : primero;
  // Quedaron en el índice pero ya no están en Mochi (se borró la materia).
  const huerfanas = estado?.materias.filter((m) => !tree.materias.has(m.materia_id)) ?? [];

  async function quitar(id: string) {
    try {
      await api.borrarMateria(id);
      olvidar(id);
      toast('Listo, la sacamos del buscador. Tus archivos siguen en Drive.');
    } catch (e) {
      toast(mensaje(e));
    }
    await cargar();
  }

  return (
    <section className="mb-8">
      <h2 className="text-sm font-bold text-muted mb-2">Buscador de apuntes</h2>
      <div className="bg-surface border border-line rounded-3xl overflow-hidden">
        {falla ? (
          <div className="p-4 flex items-center gap-3">
            <p className="flex-1 text-[15px] text-muted">No está disponible en este momento. El resto de Mochi funciona igual.</p>
            <Button onClick={cargar}>Reintentar</Button>
          </div>
        ) : !estado!.consentimiento ? (
          <div className="p-4">
            <p className="text-[15px] text-muted">
              Mochi puede buscar adentro de tus apuntes por significado y responderte citando el archivo y la página. Vos elegís en qué materias.
            </p>
            <Button variant="primary" className="mt-3" onClick={() => setModal('permiso')}>
              Activar
            </Button>
          </div>
        ) : (
          <>
            <ul className="divide-y divide-line">
              {visibles.map((m) => {
                const cola = marcha.cola.some((x) => x.id === m.id);
                const ocupada = actual === m.id || cola;
                const info = enIndice.get(m.id);
                return (
                  <li key={m.id} className="flex items-center gap-2 pl-4 pr-2 py-2 min-h-14">
                    <div className="flex-1 min-w-0">
                      <p className="font-medium truncate">{m.name}</p>
                      <div className="text-sm text-muted" aria-live="polite">
                        {actual === m.id ? (
                          <Avance p={marcha.actual!.progreso} />
                        ) : cola ? (
                          'En espera'
                        ) : marcha.errores[m.id] ? (
                          <span className="text-danger">{marcha.errores[m.id]}</span>
                        ) : info ? (
                          <Detalle info={info} r={marcha.resultados[m.id]} />
                        ) : marcha.resultados[m.id] ? (
                          <Detalle r={marcha.resultados[m.id]} />
                        ) : null}
                      </div>
                    </div>
                    {ocupada ? (
                      actual === m.id && (
                        <Button variant="ghost" className="text-sm px-3" onClick={detener}>
                          Detener
                        </Button>
                      )
                    ) : (
                      <Button variant="ghost" className="text-sm px-3" onClick={() => (info ? indexar(m) : setElegir(m))}>
                        {info ? 'Actualizar' : 'Agregar'}
                      </Button>
                    )}
                    {info && !ocupada && (
                      <Menu
                        label={`Opciones de ${m.name}`}
                        items={[
                          { label: 'Elegir archivos', onClick: () => setElegir(m) },
                          { label: 'Quitar del buscador', onClick: () => quitar(m.id), danger: true },
                        ]}
                      />
                    )}
                  </li>
                );
              })}
              {huerfanas.map((m) => (
                <li key={m.materia_id} className="flex items-center gap-2 pl-4 pr-2 py-2 min-h-14">
                  <div className="flex-1 min-w-0">
                    <p className="font-medium truncate">{m.materia}</p>
                    <p className="text-sm text-muted">Ya no está en Mochi</p>
                  </div>
                  <Button variant="ghost" className="text-sm px-3" onClick={() => quitar(m.materia_id)}>
                    Quitar
                  </Button>
                </li>
              ))}
            </ul>
            <div className="flex flex-wrap gap-x-5 gap-y-2 px-4 py-3 border-t border-line text-sm font-semibold">
              {!!primero.length && primero.length < materias.length && (
                <button className="tap text-accent" onClick={() => setTodas(!todas)}>
                  {todas ? 'Ver menos' : 'Ver todas las materias'}
                </button>
              )}
              <button className="tap text-danger ml-auto disabled:opacity-50" disabled={!!actual} onClick={() => setModal('borrar')}>
                Borrar mi índice
              </button>
            </div>
          </>
        )}
      </div>

      {elegir && <Archivos m={elegir} onClose={() => setElegir(null)} />}
      {modal === 'permiso' && (
        <Permiso
          onClose={() => setModal(null)}
          onListo={async () => {
            setModal(null);
            await cargar();
          }}
        />
      )}
      {modal === 'borrar' && (
        <ConfirmModal
          title="Borrar mi índice"
          text="Se borra todo lo guardado para buscar en tus apuntes, y tu permiso. Tus archivos de Drive no se tocan. Podés volver a activarlo cuando quieras."
          action="Borrar"
          onConfirm={async () => {
            try {
              await api.borrarIndice();
            } catch (e) {
              throw new Error(mensaje(e));
            }
            Object.keys(marcha.resultados).concat(Object.keys(marcha.errores)).forEach(olvidar);
            recordar(false);
            await cargar();
            toast('Listo, borramos tu índice');
          }}
          onClose={() => setModal(null)}
        />
      )}
    </section>
  );
}

function Permiso({ onClose, onListo }: { onClose: () => void; onListo: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  return (
    <Modal title="Antes de activarlo" onClose={onClose}>
      <div className="space-y-3 text-[15px]">
        <p>Hasta ahora, el contenido de tus archivos no se guardaba fuera de tu Drive. Con esta función, eso cambia para las materias que elijas:</p>
        <ul className="list-disc pl-5 space-y-2 text-muted">
          <li>
            Se guarda <b className="text-ink">el texto de tus apuntes, en fragmentos</b>, en la base de datos de Mochi (Supabase). Los archivos no se copian, y
            tu cuenta se identifica con un código, no con tu mail.
          </li>
          <li>
            Ese texto y tus preguntas se mandan a <b className="text-ink">Gemini (Google)</b>. Mochi usa el plan gratuito: Google puede usar ese contenido para
            mejorar sus productos y puede haber personas que lo revisen.
          </li>
          <li>En tu Drive solo se lee: no se cambia ni se borra nada.</li>
          <li>Podés dejar archivos afuera, y borrar todo cuando quieras, desde acá.</li>
        </ul>
        <p>No agregues archivos con información personal, sensible o que no puedas compartir.</p>
        <a href="/privacidad.html" target="_blank" rel="noreferrer" className="tap inline-block text-accent font-semibold underline">
          Política de privacidad
        </a>
      </div>
      {error && <p className="text-danger mt-3 text-[15px]">{error}</p>}
      <div className="flex gap-3 mt-5">
        <Button className="flex-1" onClick={onClose}>
          Ahora no
        </Button>
        <Button
          variant="primary"
          className="flex-1"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            setError('');
            try {
              await api.aceptar(VERSION_TEXTO);
              await onListo();
            } catch (e) {
              setError(mensaje(e));
              setBusy(false);
            }
          }}
        >
          {busy ? '…' : 'Acepto'}
        </Button>
      </div>
    </Modal>
  );
}

// Qué archivos de la materia entran al buscador. Lo que se destilda se borra del índice y no se vuelve a leer.
function Archivos({ m, onClose }: { m: Materia; onClose: () => void }) {
  const { tree } = useFacu();
  const [archivos, setArchivos] = useState<DFile[] | null>(null);
  const [antes, setAntes] = useState<Set<string>>(new Set());
  const [afuera, setAfuera] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let vigente = true;
    Promise.all([listar(m), api.documentos(m.id)]).then(
      ([fs, { excluidos }]) => {
        if (!vigente) return;
        setArchivos(fs.filter(sePuedeLeer).sort((a, b) => a.name.localeCompare(b.name, 'es', { numeric: true })));
        setAntes(new Set(excluidos));
        setAfuera(new Set(excluidos));
      },
      (e) => vigente && setError(mensaje(e)),
    );
    return () => void (vigente = false);
  }, [m]);

  const elegidos = archivos?.filter((f) => !afuera.has(f.id)).length ?? 0;
  const alternar = (id: string) =>
    setAfuera((x) => {
      const y = new Set(x);
      if (!y.delete(id)) y.add(id);
      return y;
    });

  async function guardar() {
    setBusy(true);
    setError('');
    try {
      const ids = archivos!.map((f) => f.id);
      const excluir = ids.filter((id) => afuera.has(id) && !antes.has(id));
      const incluir = ids.filter((id) => !afuera.has(id) && antes.has(id));
      // Primero se guarda qué queda afuera: si esto falla, no se manda ningún archivo.
      if (excluir.length || incluir.length) await api.excluir({ excluir, incluir });
      indexar(m);
      onClose();
    } catch (e) {
      setError(mensaje(e));
      setBusy(false);
    }
  }

  return (
    <Modal title={m.name} onClose={onClose}>
      <p className="text-[15px] text-muted">
        Destildá lo que tenga datos de otras personas o no quieras guardar. Los archivos que subas más adelante entran al tocar Actualizar.
      </p>
      {!archivos && !error && <Spinner className="mx-auto my-8" />}
      {archivos && !archivos.length && <p className="my-6 text-[15px]">No hay archivos que se puedan leer.</p>}
      {!!archivos?.length && (
        <>
          <button
            className="tap mt-3 text-sm font-semibold text-accent"
            onClick={() => setAfuera(new Set([...afuera].filter((id) => !archivos.some((f) => f.id === id)).concat(elegidos ? archivos.map((f) => f.id) : [])))}
          >
            {elegidos ? 'Destildar todos' : 'Tildar todos'}
          </button>
          <ul className="mt-1 max-h-[42dvh] overflow-y-auto overscroll-contain divide-y divide-line">
            {archivos.map((f) => {
              // La carpeta distingue los que se llaman igual.
              const carpeta = f.parents?.map((p) => (p === m.id ? '' : tree.folders.get(p)?.name)).find(Boolean);
              return (
                <li key={f.id}>
                  <label className="flex items-center gap-3 py-2.5 cursor-pointer">
                    <input type="checkbox" className="size-5 shrink-0 accent-[var(--accent)]" checked={!afuera.has(f.id)} onChange={() => alternar(f.id)} />
                    <span className="min-w-0">
                      <span className="block text-[15px] break-words">{f.name}</span>
                      {carpeta && <span className="block text-sm text-muted truncate">{carpeta}</span>}
                    </span>
                  </label>
                </li>
              );
            })}
          </ul>
          <p className="mt-3 text-sm text-muted">Esto vale para el buscador. Si le pedís a Mochi que lea un archivo puntual, igual se manda a Gemini, como siempre.</p>
        </>
      )}
      {error && <p className="text-danger mt-3 text-[15px]">{error}</p>}
      <div className="flex gap-3 mt-5">
        <Button className="flex-1" onClick={onClose}>
          Cancelar
        </Button>
        <Button variant="primary" className="flex-1" disabled={busy || !archivos?.length} onClick={guardar}>
          {busy ? '…' : `Guardar (${elegidos})`}
        </Button>
      </div>
    </Modal>
  );
}

function Avance({ p }: { p: Progreso }) {
  const barra = 'total' in p ? p.hechos / Math.max(p.total, 1) : null;
  const texto =
    p.paso === 'revisando'
      ? 'Mirando qué cambió…'
      : p.paso === 'leyendo'
        ? `Leyendo ${p.hechos + 1} de ${p.total}: ${p.nombre}`
        : p.paso === 'indexando'
          ? `Preparando la búsqueda: ${Math.round(barra! * 100)}%`
          : `Gemini pidió esperar ${p.segundos} segundos. Sigue solo.`;
  return (
    <div>
      <div className="flex items-center gap-2 min-w-0">
        <Spinner className="size-4 border-2 shrink-0" />
        <span className="truncate">{texto}</span>
      </div>
      {barra !== null && (
        <div className="h-1 rounded-full bg-line mt-1.5 overflow-hidden">
          <div className="h-full bg-accent transition-all" style={{ width: `${barra * 100}%` }} />
        </div>
      )}
    </div>
  );
}

const cuantos = (n: number, uno: string, varios: string) => `${n} ${n === 1 ? uno : varios}`;

function Detalle({ info, r }: { info?: Estado['materias'][number]; r?: Resultado }) {
  const nombres = (t: string, xs: string[]) =>
    xs.length > 0 && (
      <p className="mt-1">
        <b className="text-ink">{t}:</b> {xs.join(', ')}
      </p>
    );
  const partes = [
    info ? cuantos(info.listos, 'archivo listo', 'archivos listos') : 'No hay archivos para buscar',
    info?.sin_texto && cuantos(info.sin_texto, 'escaneado', 'escaneados'),
    info?.indexando && `${info.indexando} sin terminar`,
  ].filter(Boolean);
  const omitidos = r ? r.escaneados.length + r.incompletos.length + r.noSoportados.length + r.excluidos.length + r.conError.length : 0;
  return (
    <>
      <p>{partes.join(' · ')}</p>
      {r?.estado === 'pausado' && <p>Se terminó el cupo de Gemini por hoy. Lo hecho quedó guardado: tocá Actualizar mañana para seguir.</p>}
      {r && omitidos > 0 && (
        <details>
          <summary className="cursor-pointer underline">Qué quedó afuera</summary>
          {nombres('Los dejaste afuera', r.excluidos)}
          {nombres('Escaneados, sin texto para buscar', r.escaneados)}
          {nombres('Con páginas escaneadas', r.incompletos.map((x) => `${x.nombre} (${x.paginas})`))}
          {nombres('Tipos de archivo que no se pueden leer', r.noSoportados)}
          {nombres('No se pudieron abrir', r.conError.map((x) => x.nombre))}
        </details>
      )}
    </>
  );
}
