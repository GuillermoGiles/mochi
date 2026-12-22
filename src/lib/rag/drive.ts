// Lo que el RAG lee de Drive. Todos son pedidos GET: acá no se importa nada que cree, mueva o borre.

import { API, DEMO, download, FOLDER, req, type DFile } from '../drive';
import { materiaFolders, type Materia } from '../facu';
import { getOffline } from '../offline';

// Los archivos de la materia, recién traídos. No usa list() porque sin internet devuelve lo último que se
// vio sin avisar, y con una lista vieja parecería que faltan archivos. Acá, si falla, falla.
export async function listar(m: Materia): Promise<DFile[]> {
  const ids = [m.id, ...materiaFolders(m).map((f) => f.id)];
  const out = new Map<string, DFile>();
  for (let i = 0; i < ids.length; i += 40) {
    const q = `(${ids.slice(i, i + 40).map((id) => `'${id}' in parents`).join(' or ')}) and mimeType!='${FOLDER}' and trashed=false`;
    if (DEMO) {
      for (const f of (await import('../demo')).demoList(q)) out.set(f.id, f);
      continue;
    }
    let pageToken: string | undefined;
    do {
      const p = new URLSearchParams({ q, fields: 'nextPageToken,files(id,name,mimeType,modifiedTime,size,parents)', pageSize: '1000', spaces: 'drive' });
      if (pageToken) p.set('pageToken', pageToken);
      const r: { files: DFile[]; nextPageToken?: string } = await (await req(`${API}/files?${p}`)).json();
      for (const f of r.files) out.set(f.id, f);
      pageToken = r.nextPageToken;
    } while (pageToken);
  }
  return [...out.values()];
}

// Qué pasó con un archivo que ya no aparece en la materia. Si Drive falla por otra cosa, tira el error.
export async function buscar(id: string): Promise<'esta' | 'papelera' | 'no_encontrado'> {
  if (DEMO) {
    const { demoFiles, demoTrashed } = await import('../demo');
    const f = demoFiles.find((x) => x.id === id);
    return !f ? 'no_encontrado' : demoTrashed(f) ? 'papelera' : 'esta';
  }
  try {
    const f: { trashed?: boolean } = await (await req(`${API}/files/${encodeURIComponent(id)}?fields=trashed`)).json();
    return f.trashed ? 'papelera' : 'esta';
  } catch (e) {
    if (e instanceof Error && e.message.startsWith('Error de Drive (404)')) return 'no_encontrado';
    throw e;
  }
}

// La copia guardada sirve solo si está al día. A diferencia de fileBlob(), nunca devuelve una vieja:
// quedaría indexada como si fuera la última versión.
export async function bajar(f: DFile): Promise<Blob> {
  if (import.meta.env.DEV && DEMO) {
    const ejemplo = await (await import('./ejemplos')).ejemplo(f.id);
    if (ejemplo) return ejemplo;
  }
  const guardado = await getOffline(f.id);
  return guardado?.modifiedTime === f.modifiedTime ? guardado.blob : download(f.id);
}
