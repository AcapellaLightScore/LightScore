import { serverRestart } from './socket-restart';
import { isOffline, setOffline } from './offline-state';
import { storageUnavailable, ensembleEpoch, readPrepared, readOfflineCatalog, writeOfflineCatalog, writePrepared, removePrepared, purgeEnsemble, offlineAccountId } from './offline-store';
import { account, ensembleById } from './ensembles';
import { randomId } from './uuid';
import { unzipSync, strFromU8 } from "fflate";
import { api, ApiError } from "./domain-client";
import { localLibrary } from "./local-library";
import { activeEnsemble, canEditPieces, PUBLIC_ID } from "./ensembles";
import { io } from "socket.io-client";
import { offlineQuotaMessages, lang as offlineLanguage } from './i18n';
import type { PieceMetadata } from "./api/domain";
export type SongFormat = "musicxml" | "score";

export interface StoredSong {
  id: string;
  contentHash?: string;
  title: string;
  // MusicXML markup when format is 'musicxml'; a JSON-serialized Score (see score.ts) when
  // format is 'score' -- MIDI imports go this route since MIDI notes are already plain numeric
  // pitches with no notation-level spelling to encode, so round-tripping them through MusicXML
  // text would only add a lossy, unnecessary conversion step.
  xml: string;
  format: SongFormat;
  importedAt: number;
  // Where it stands in the repertoire, when someone moved it there by hand (else by importedAt).
  sortKey?: number;
  // User-renamed voice/part names, keyed by part id -- a side-channel field rather than rewriting
  // the xml/xmlGz blob itself (far less invasive: no need to re-parse/re-serialize MusicXML or
  // mutate a JSON Score just to change a label). Applied client-side after parsing, before the
  // part name is shown anywhere. Absent/undefined for a song with no renamed voices.
  partNameOverrides?: Record<string, string>;
  voiceNumbers?: Record<string, number>;
  // A deliberately-saved default for this song (the "Save" action in main.ts), applied when the
  // song is freshly selected -- not written automatically on every transpose/BPM/marker change,
  // only when the user explicitly asks to remember the current setup. sections is only ever
  // populated here for a song whose MusicXML has no <rehearsal> marks of its own (see
  // Score.rehearsalMarks) -- when it does, those are used directly and nothing needs saving.
  // played: the sections' beats count a piece's repeats as played (saved since repeats are played
  // out); older ones count each printed bar once (main.ts carries them over, score.ts playedBeat).
  savedConfig?: {
    transpose?: number;
    bpm?: number;
    sections?: { label: string; beat: number }[];
    played?: boolean;
  };
  // Per-voice clef chosen in the app (keyed by part id), overriding the file's own <clef>.
  clefOverrides?: Record<string, VoiceClef>;
  // Per voice (part id): played as percussion -- claps, stamps -- or not, chosen in the app; else
  // as percussion.ts recognises it.
  percussion?: Record<string, boolean>;
  // Voices removed in the app (part ids). The stored score itself is never rewritten, so a removed
  // voice can be restored at any time; it is filtered out when the song loads.
  removedParts?: string[];
  // Parts on several staves whose staves are voices of their own (part ids): a piano whose two
  // hands two people play. Otherwise such a part is one voice.
  splitParts?: string[];
  // Played with swing (swing.ts) instead of straight -- a choice for the song, for everyone.
  swing?: boolean;
  // A scanned song (scan.ts): the places the scan wasn't sure of, for the singers to check, until
  // someone says they're fine. img: a small JPEG of the bar on the scanned page.
  scanMarks?: ScanMark[];
  // The scan it was read from: the way back to the original.
  scanId?: string;
}

export interface ScanMark {
  m: number; // the bar's position in the file
  measure: string; // its printed number
  part: string; // the voice's name, "" for all
  note: string;
  img?: Uint8Array;
}

export type VoiceClef = "treble" | "treble8" | "bass";

const metadata = new Map<string, PieceMetadata>();
const bodies = new Map<string, Promise<string>>();
let notify: (() => void) | undefined;
let stopSubscription: (() => void) | undefined;
const base = () => `/ensembles/${activeEnsemble()}/pieces`;
function stored(m: PieceMetadata): StoredSong {
  const s = m.settings as any;
  return {
    contentHash: m.contentHash,
    id: m.id,
    title: m.title,
    xml: "",
    format: m.format,
    importedAt: Date.parse(m.updatedAt),
    sortKey: Number(m.sortKey),
    partNameOverrides: s.partNames,
    voiceNumbers: s.formatDefaults?.voiceNumbers,
    clefOverrides: s.clefOverrides,
    removedParts: Object.keys(s.removedParts ?? {}).filter(
      (k) => s.removedParts[k],
    ),
    splitParts: Object.keys(s.splitParts ?? {}).filter((k) => s.splitParts[k]),
    swing: s.swing,
    percussion: s.formatDefaults?.percussion,
    savedConfig: s.savedConfig,
    scanId: m.scanId ?? undefined,
  };
}
const prepared = new Map<string, {metadata: PieceMetadata; body: string}>();
let generation = 0;
const pieceEpochs=new Map<string,number>();
window.addEventListener('offline:ensemble-purged',event=>{const d=(event as CustomEvent).detail;if(d.user!==account?.id)return;for(const [id,row] of prepared)if(row.metadata.ensembleId===d.ensemble)prepared.delete(id);notify?.();});
export const offlineStorageStatus={persistent:false,usage:0,quota:0};
const PERSIST_RETRY_MS=7*86400000;
async function durability(){try{{offlineStorageStatus.persistent=await navigator.storage?.persisted?.()??false;const last=Number(localStorage.getItem('lightscore-persist-attempt'));if(!offlineStorageStatus.persistent && (!last || Date.now()-last>=PERSIST_RETRY_MS)){localStorage.setItem('lightscore-persist-attempt',String(Date.now()));offlineStorageStatus.persistent=await navigator.storage?.persist?.()??false;}}const estimate=await navigator.storage?.estimate?.();offlineStorageStatus.usage=estimate?.usage??0;offlineStorageStatus.quota=estimate?.quota??0;}catch { /* Persistence and estimates are optional browser hints. */ }}
export const isPrepared = (id: string) => prepared.has(id);
export const offlineUsage = () => ({count: prepared.size, persistent:offlineStorageStatus.persistent, quota:offlineStorageStatus.quota, bytes: offlineStorageStatus.usage || [...prepared.values()].reduce((n, r) => n + new Blob([JSON.stringify(r)]).size, 0)});
export async function unpreparePiece(id: string) {
  pieceEpochs.set(id,(pieceEpochs.get(id)??0)+1);
  const row = prepared.get(id); if (!row || !account) return;
  await removePrepared(account.id, row.metadata); prepared.delete(id); notify?.();
}
export async function removeOfflineEnsemble() {
  generation++;
  const user = account?.id, ensemble = activeEnsemble(); if (!user || !ensemble) return;
  await purgeEnsemble(user, ensemble, false); prepared.clear(); notify?.();
}
async function publicAssetsReady(signal?: AbortSignal) {
  if (!('serviceWorker' in navigator) || import.meta.env.MODE === 'development') return;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let abort: (() => void) | undefined;
  try {
    const registration=await Promise.race([navigator.serviceWorker.ready,new Promise<never>((_,reject)=>{
      timer=setTimeout(()=>reject(Error('Offline app assets are not ready')),30000);
      abort=()=>reject(new DOMException('Cancelled','AbortError'));
      signal?.addEventListener('abort',abort,{once:true});
      if(signal?.aborted)abort();
    })]);
    // Preparation must wait for the complete public asset cache.
    // Worker acknowledges full caching below through a message port.
    await new Promise<void>((resolve,reject)=>{const channel=new MessageChannel();const timeout=setTimeout(()=>reject(Error('Offline assets unavailable')),30000);channel.port1.onmessage=e=>{clearTimeout(timeout);channel.port1.close();e.data.ok?resolve():reject(Error('Offline assets unavailable'));};registration.active?.postMessage('PREPARE_ASSETS_ACK',[channel.port2]);});
  } finally {clearTimeout(timer);if(abort)signal?.removeEventListener('abort',abort);}
}
export async function preparePiece(id: string, signal?: AbortSignal) {
  if (isOffline()) throw Error('Please connect online');
  const user = account?.id, epoch = generation, pieceEpoch=pieceEpochs.get(id)??0, m = metadata.get(id);
  if (!user || !m) return;
  const scopeEpoch=ensembleEpoch(user,m.ensembleId);
  const valid=()=>epoch===generation && pieceEpoch===(pieceEpochs.get(id)??0) && scopeEpoch===ensembleEpoch(user,m.ensembleId) && !signal?.aborted && !!ensembleById(m.ensembleId);
  const response = await fetch(`/api/ensembles/${m.ensembleId}/pieces/${id}/versions/${m.contentHash}`, {signal, cache:'no-store'});
  if (!response.ok) throw new ApiError('unavailable', response.status);
  const body = await response.text();
  await publicAssetsReady(signal);
  if (signal?.aborted || epoch !== generation || offlineAccountId() !== user || !ensembleById(m.ensembleId)) return;
  const row = {metadata:m, body};
  try {await writePrepared(user,row,valid);} catch(error){if((error as DOMException)?.name==='QuotaExceededError')throw new DOMException(offlineQuotaMessages[offlineLanguage], 'QuotaExceededError');throw error;}
  if (!valid()) return;
  prepared.set(id,row); notify?.();
  void durability();
}
export async function preparePieces(ids: string[], signal?: AbortSignal, progress?: (index:number,total:number)=>void) {
  let failed=0, skipped=0;
  for(let index=0;index<ids.length;index++) {
    if(signal?.aborted){skipped+=ids.length-index;break;}
    progress?.(index+1,ids.length);
    try {await preparePiece(ids[index],signal);if(!isPrepared(ids[index]))skipped++;}
    catch(error) {if((error as DOMException)?.name==='QuotaExceededError')throw error;if(signal?.aborted)skipped++;else failed++;}
  }
  return {failed,skipped};
}
async function refreshPrepared(rows: PieceMetadata[]) {
  for (const id of [...prepared.keys()]) {
    const m = rows.find(r => r.id === id), old = prepared.get(id)!;
    try {
      if (!m) await unpreparePiece(id);
      else if (m.contentHash !== old.metadata.contentHash || m.revision !== old.metadata.revision) await preparePiece(id);
    } catch {window.dispatchEvent(new Event('offline:refresh-failed'));}
  }
}
export async function scoreBody(id: string): Promise<string> {
  if (isOffline()) {
    const row = prepared.get(id); if (!row) throw Error('Not available offline'); return row.body;
  }
  let m = metadata.get(id);
  if (!m) {
    m = await api<PieceMetadata>(`${base()}/${id}`);
    metadata.set(id, m);
    notify?.();
  }
  let body = bodies.get(m.contentHash);
  if (!body) {
    body = fetch(
      `/api/ensembles/${m.ensembleId}/pieces/${id}/versions/${m.contentHash}`, {cache: 'no-store'},
    ).then(async (r) => {
      if (!r.ok) throw new ApiError("not_found", r.status);
      const text = await r.text();
      return text;
    }).catch(error => {
      if (!(error instanceof ApiError) || error.status >= 500) { if(!navigator.onLine)setOffline(true); const row=prepared.get(id);if(row)return row.body; }
      throw error;
    });
    bodies.set(m.contentHash, body);
    body.catch(() => bodies.delete(m!.contentHash));
  }
  return body;
}
export function clearLibrary() {
  generation++;
  prepared.clear();
  const stop = stopSubscription;
  stopSubscription = undefined;
  stop?.();
  metadata.clear();
  bodies.clear();
  notify = undefined;
}
export function subscribeToSongs(
  callback: (songs: StoredSong[], fromCache: boolean) => void,
  onError: (e: unknown) => void,
  ensemble: string,
): () => void {
  clearLibrary();
  let closed = false;
  const user = account?.id;
  let fromCache = false;
  const deleted = new Map<string, number>();
  const currentEnough = (id: string, revision: number, versionNo: number) => {
    const previous = metadata.get(id);
    return revision > (deleted.get(id) ?? -1) && (!previous || (revision >= previous.revision && versionNo >= previous.versionNo));
  };
  const emit = () => {
    if (!closed)
      callback(
        [...metadata.values()]
          .sort((a, b) => a.sortKey.localeCompare(b.sortKey))
          .map(stored),
        fromCache,
      );
  };
  notify = emit;
  const refresh = async () => {
    const scopeEpoch=user?ensembleEpoch(user,ensemble):0;
    if(user && !prepared.size) {const saved=await readPrepared(user,ensemble).catch(error=>{storageUnavailable(error);return [];});if(closed || scopeEpoch!==ensembleEpoch(user,ensemble))return;saved.forEach(row=>prepared.set(row.metadata.id,row));}
    const rows = await api<PieceMetadata[]>(`/ensembles/${ensemble}/pieces`);
    if (closed) return;
    metadata.clear();
    rows.forEach((m) => metadata.set(m.id, m));
    if(user && offlineAccountId()===user) await writeOfflineCatalog(user,ensemble,rows,()=>!closed && scopeEpoch===ensembleEpoch(user,ensemble) && !!ensembleById(ensemble)).catch(storageUnavailable);
    if(closed)return;
    fromCache = false;
    emit();
    await refreshPrepared(rows);
  };
  const fallback = async (error?: unknown) => {
    if (closed) return;
    if (error instanceof ApiError && error.status < 500) { onError(error); return; }
    setOffline(true); fromCache = true;
    if (user) {
      const rows = await readPrepared(user, ensemble);
      const catalog = await readOfflineCatalog(user,ensemble);
      if (closed) return;
      catalog.forEach(m=>metadata.set(m.id,m));
      rows.forEach(row => {prepared.set(row.metadata.id,row); metadata.set(row.metadata.id,row.metadata);});
    }
    emit();
  };
  const socket = io({ autoConnect: !isOffline(), withCredentials: true, transports: ["websocket"] });
  const restart=serverRestart(socket);
  socket.on("membership:changed", () =>
    window.dispatchEvent(new Event("membership:refresh")),
  );
  socket.on("connect", () => {
    socket.emit("ensemble:join", ensemble);
    window.dispatchEvent(new Event("membership:refresh"));
    void refresh().catch(fallback);
  });
  socket.on("library:changed", async (event) => {
    if (event.ensembleId !== ensemble) return;
    try {
      await Promise.all(
        event.changes.map(async (c: any) => {
          if (closed || !currentEnough(c.pieceId ?? c.id, c.revision, c.versionNo)) return;
          if (c.deleted) { metadata.delete(c.pieceId); deleted.set(c.pieceId,c.revision); }
          else if (c.id && c.settings && c.sortKey !== undefined) metadata.set(c.id, c);
          else {
            const m = await api<PieceMetadata>(
              `/ensembles/${ensemble}/pieces/${c.pieceId}`,
            );
            if (!closed && currentEnough(m.id,m.revision,m.versionNo)) metadata.set(m.id, m);
          }
        }),
      );
      emit();
      if(user && offlineAccountId()===user)await writeOfflineCatalog(user,ensemble,[...metadata.values()],()=>!closed && !!ensembleById(ensemble)).catch(storageUnavailable);
      await refreshPrepared([...metadata.values()]);
    } catch (e) {
      onError(e);
    }
  });
  socket.on('disconnect', () => { if (!navigator.onLine) void fallback(); });
  socket.on('connect_error', () => { void fallback(); });
  const offline = () => { socket.disconnect(); void fallback(); };
  const online = () => { restart.connect(); void refresh().catch(fallback); };
  window.addEventListener('offline', offline);
  window.addEventListener('online', online);
  const rejoin = () => socket.emit("ensemble:join", ensemble);
  window.addEventListener("membership:changed", rejoin);
  if (isOffline()) void fallback(); else {
    void refresh().catch(fallback);
  }
  const stop = () => {
    closed = true;restart.dispose();
    window.removeEventListener('offline', offline);
    window.removeEventListener('online', online);
    socket.disconnect();
    window.removeEventListener("membership:changed", rejoin);
  };
  stopSubscription = stop;
  return () => {
    if (stopSubscription === stop) clearLibrary();
    else stop();
  };
}
export const songOrder = (s: { sortKey?: number; importedAt: number }) =>
  s.sortKey ?? s.importedAt;
export async function saveSongOrder(places: { id: string; sortKey: number }[]) {
  await api(`/ensembles/${activeEnsemble()}/reorder`, "POST", {
    expectedOrder: [...metadata.values()]
      .sort(
        (a, b) =>
          a.sortKey.localeCompare(b.sortKey) || a.id.localeCompare(b.id),
      )
      .map((p) => p.id),
    pieceIds: [...places]
      .sort((a, b) => a.sortKey - b.sortKey)
      .map((p) => p.id),
  });
}
export async function saveImportedSong(song: {
  title: string;
  xml: string;
  format: SongFormat;
  ensemble?: string;
  scanMarks?: ScanMark[];
}) {
  if (!canEditPieces(activeEnsemble() ?? PUBLIC_ID))
    return localLibrary.add(song);
  const m = await api<PieceMetadata>(base(), "POST", {
    title: song.title,
    content: {
      format: song.format,
      schemaVersion: 1,
      body: song.format === "score" ? JSON.parse(song.xml) : song.xml,
    },
    idempotencyKey: randomId(),
  });
  metadata.set(m.id, m);
  notify?.();
  return m.id;
}
async function update(id: string, op: string, value: unknown, key?: string) {
  if (!canEditPieces(activeEnsemble() ?? PUBLIC_ID))
    throw new ApiError("forbidden", 403);
  try {
    const m = await api<PieceMetadata>(`${base()}/${id}`, "PATCH", {
      op,
      value,
      ...(key ? { key } : {}),
      expectedRevision: metadata.get(id)?.revision,
    });
    metadata.set(id, m);
    notify?.();
  } catch (e) {
    if (e instanceof ApiError && e.status === 409) {
      const m = await api<PieceMetadata>(`${base()}/${id}`);
      metadata.set(id, m);
      notify?.();
      setTimeout(() => {
        notify?.();
        window.dispatchEvent(new Event("piece:conflict"));
      }, 0);
    }
    throw e;
  }
}
export async function saveVoiceNumbers(id: string, numbers: Record<string, number>) {
  if (isOffline() || activeEnsemble() === PUBLIC_ID || !account || !canEditPieces(activeEnsemble() ?? PUBLIC_ID)) return false;
  const epoch = generation;
  try {
    // Deterministic initialization is best-effort: concurrent editors may write the
    // same mapping. Do not use optimistic revision checks or interactive error events.
    const response = await fetch(`/api${base()}/${id}`, {
      method: "PATCH",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ op: "defaults", key: "voiceNumbers", value: numbers }),
    });
    if (response.status === 409) return true;
    if (!response.ok) return false;
    const m = await response.json() as PieceMetadata;
    if (epoch === generation && m.revision >= (metadata.get(id)?.revision ?? 0)) {
      metadata.set(id, m);
      notify?.();
    }
    return true;
  } catch {
    // Keep the local numbers; missing stored defaults retry on a later opening.
    return false;
  }
}
export async function updateSongMetadata(
  id: string,
  patch: {
    title?: string;
    ensemble?: string;
    swing?: boolean;
    partName?: { partId: string; name: string };
    clef?: { partId: string; clef: VoiceClef };
    percussion?: { partId: string; on: boolean };
    removedParts?: string[];
    splitParts?: string[];
  },
) {
  if (patch.title !== undefined) await update(id, "title", patch.title);
  if (patch.swing !== undefined) await update(id, "swing", patch.swing);
  if (patch.partName)
    await update(id, "partName", patch.partName.name, patch.partName.partId);
  if (patch.percussion) {
    const percussion = {
      ...((metadata.get(id)?.settings.formatDefaults as any)?.percussion ?? {}),
      [patch.percussion.partId]: patch.percussion.on,
    };
    await update(id, "defaults", percussion, "percussion");
  }
  if (patch.clef) await update(id, "clef", patch.clef.clef, patch.clef.partId);
  for (const [field, op] of [
    ["removedParts", "removed"],
    ["splitParts", "split"],
  ] as const)
    if (patch[field]) {
      const previous = (metadata.get(id)?.settings[field] ?? {}) as Record<
        string,
        unknown
      >;
      for (const key of new Set([...Object.keys(previous), ...patch[field]!]))
        if (!!previous[key] !== patch[field]!.includes(key))
          await update(id, op, patch[field]!.includes(key) ? true : null, key);
    }
}
export async function deleteImportedSong(id: string) {
  await api(`${base()}/${id}`, "DELETE");
  metadata.delete(id);
  notify?.();
}
export async function saveSongConfig(
  id: string,
  config: {
    transpose: number;
    bpm: number;
    sections: { label: string; beat: number }[];
  },
) {
  await update(id, "replace", { ...config, played: true });
}
export async function saveSongSections(
  id: string,
  sections: { label: string; beat: number }[],
) {
  await update(id, "saved", sections, "sections");
  await update(id, "saved", true, "played");
}
export async function saveScanMarks(_id: string, _marks: ScanMark[]) {
  /* Phase 4 owns scan annotations. */
}
/** Reads a .musicxml/.xml file as-is, or unzips a compressed .mxl (MuseScore's default export format). */
export async function readScoreFile(file: File): Promise<string> {
  const isCompressed = file.name.toLowerCase().endsWith(".mxl");
  if (!isCompressed) return file.text();

  const bytes = new Uint8Array(await file.arrayBuffer());
  const entries = unzipSync(bytes);

  const containerXml = entries["META-INF/container.xml"];
  if (containerXml) {
    const containerText = strFromU8(containerXml);
    const match = containerText.match(/full-path="([^"]+)"/);
    const targetPath = match?.[1];
    if (targetPath && entries[targetPath])
      return strFromU8(entries[targetPath]);
  }

  const xmlEntryName = Object.keys(entries).find(
    (name) => /\.(musicxml|xml)$/i.test(name) && !name.startsWith("META-INF/"),
  );
  if (xmlEntryName) return strFromU8(entries[xmlEntryName]);

  throw new Error("No MusicXML data found inside the .mxl file");
}
