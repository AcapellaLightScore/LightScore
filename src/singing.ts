import type { Score } from './score';

/**
 * Singing ("Gesang"): every voice of a piece sung with its lyrics by a trained voice, rendered by a
 * render service -- for now the one on this computer (voice-training/render_service.py on the
 * `stimme-training` branch, started with ./serve.sh), later the cloud's, with the same API
 * (docs/PLAN.md, "Singing voice in the app").
 *
 * The app sends its own timeline -- the notes exactly as it plays them (repeats played out, swing
 * applied), at the tempo chosen -- so the singing lines up with the cursor and the voice light.
 * Each finished voice comes back as one recording (a stem), played through that voice's channel of
 * the mixer (audioEngine.ts), so solo, mute and the printed dynamics work as for the other sounds.
 */

const URL_KEY = 'ai-capella-singing-url';
const DEFAULT_URL = 'http://127.0.0.1:8765';
const POLL_MS = 1500;

/** Where the render service answers (a different one can be set per device in localStorage). */
export function singingServiceUrl(): string {
  try {
    return localStorage.getItem(URL_KEY) || DEFAULT_URL;
  } catch {
    return DEFAULT_URL;
  }
}

export interface TimelineNote { start: number; dur: number; midi: number; lyric?: string; join?: boolean }
export interface Timeline { bpm: number; language?: 'de' | 'en'; parts: { id: string; name: string; notes: TimelineNote[] }[] }

const round = (x: number) => Math.round(x * 1e6) / 1e6;

/** The played score's sung notes, per voice, in quarter-note beats, at `bpm`. */
export function timelineOf(score: Score, bpm: number, language?: 'de' | 'en'): Timeline {
  const parts = score.parts.map((p) => ({
    id: p.id,
    name: p.name,
    notes: score.notes
      .filter((n) => n.partId === p.id && !n.unpitched && Number.isFinite(n.startBeat) && Number.isFinite(n.durationBeats) && n.durationBeats > 0)
      .map((n): TimelineNote => ({
        start: round(n.startBeat),
        dur: round(n.durationBeats),
        midi: n.midi,
        ...(n.lyric ? { lyric: n.lyric, join: !!n.lyricJoin } : {}),
      })),
  }));
  return { bpm, ...(language ? { language } : {}), parts: parts.filter((p) => p.notes.length) };
}

/** When a sung voice is heard, in seconds from beat 0 (secPerBeat a beat): `open` the stretches
 *  around its notes (a little before a syllable starting with a consonant, a little after), and
 *  `dips` the onsets of new syllables inside them, where the renderer slurs ("oh oh oh" sung as
 *  one) -- a short break is put there, before syllables starting with a vowel only. Rests stay silent. */
export function stemGatePlan(score: Score, partId: string, secPerBeat: number) {
  const PRE_CONSONANT = 0.15, PRE_VOWEL = 0.04, POST = 0.07, JOIN = 0.12;
  const notes = score.notes
    .filter((n) => n.partId === partId && !n.unpitched && Number.isFinite(n.startBeat) && n.durationBeats > 0)
    .sort((a, b) => a.startBeat - b.startBeat);
  const vowel = (text?: string) => !!text && /^[aeiouyäöüàáâèéêìíîòóôùúû]/i.test(text.trim());
  const open: [number, number][] = [];
  const dips: { at: number; vowel: boolean }[] = [];
  let joined = false;
  for (const n of notes) {
    const start = n.startBeat * secPerBeat, end = (n.startBeat + n.durationBeats) * secPerBeat;
    const newSyllable = !!n.lyric && !joined;
    if (n.lyric) joined = !!n.lyricJoin;
    const on = start - (n.lyric && !vowel(n.lyric) ? PRE_CONSONANT : PRE_VOWEL);
    const last = open[open.length - 1];
    if (last && on - last[1] < JOIN) {
      // Only before vowels: before a consonant the break made fast "dm dm" sound like "deh ehm".
      if (newSyllable && vowel(n.lyric) && start >= last[1] - POST - 1e-6) dips.push({ at: start, vowel: true });
      last[1] = Math.max(last[1], end + POST);
    } else open.push([on, end + POST]);
  }
  return { open, dips };
}

/** A short, stable key for a timeline sung in a key (FNV-1a over its JSON). */
export function singingKey(timeline: Timeline, transpose: number): string {
  const text = JSON.stringify([timeline, transpose]);
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return `${h.toString(16)}-${text.length}`;
}

/** The finished voices of one rendering: what audioEngine.ts plays. */
export interface Stems {
  /** Seconds of silence in every recording before beat 0. */
  offsetSec: number;
  /** The tempo and key it was sung at: played only at exactly these. */
  bpm: number;
  transpose: number;
  buffers: ReadonlyMap<string, AudioBuffer>;
}

export type SingingStatus = 'rendering' | 'ready' | 'failed';

export interface SingingEntry {
  status: SingingStatus;
  progress: number;
  /** Replaced (never changed in place) as voices arrive, so a new object means news. */
  stems: Stems | null;
  error?: string;
  /** Loaded from the service's store without asking (after a reload): no toasts. */
  quiet?: boolean;
}

interface JobStatus {
  state: 'queued' | 'running' | 'done' | 'failed' | 'cancelled';
  progress: number;
  offsetSec: number;
  parts: Record<string, { name: string; state: string; url?: string }>;
  error?: string;
}

async function call<T>(path: string, init?: RequestInit & { timeoutMs?: number }): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), init?.timeoutMs ?? 10_000);
  try {
    const res = await fetch(singingServiceUrl() + path, { ...init, signal: controller.signal });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error((body as { error?: string }).error || `HTTP ${res.status}`);
    return body as T;
  } finally {
    clearTimeout(timer);
  }
}

/** The renderings of this page's life, by singingKey(); listeners hear of every change. */
class SingingStore {
  private entries = new Map<string, SingingEntry>();
  private listeners = new Set<(key: string, entry: SingingEntry) => void>();
  private quiet = new Set<string>();
  private looked = new Set<string>();

  onChange(listener: (key: string, entry: SingingEntry) => void) {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  entry(key: string): SingingEntry | undefined {
    return this.entries.get(key);
  }

  /** Whether a render service answers (quickly: it runs on this computer or not at all). */
  async available(): Promise<boolean> {
    try {
      return (await call<{ ok: boolean }>('/v1/health', { timeoutMs: 1500 })).ok === true;
    } catch {
      return false;
    }
  }

  /** How long rendering would take, and whether the service has it already. */
  estimate(timeline: Timeline, transpose: number) {
    return call<{ estimateSec: number; cached: boolean }>('/v1/jobs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ timeline, transpose, language: timeline.language, dryRun: true }),
    });
  }

  /** Starts rendering (unless it runs or is done); the voices are fetched as they finish. */
  start(timeline: Timeline, transpose: number, ctx: BaseAudioContext): string {
    const key = singingKey(timeline, transpose);
    const known = this.entries.get(key);
    if (known && known.status !== 'failed') return key;
    if (known) this.quiet.delete(key);
    this.set(key, { status: 'rendering', progress: 0, stems: null });
    void this.follow(key, timeline, transpose, ctx);
    return key;
  }

  /** Loads, without asking, a singing the service has already made (it keeps them on disk). */
  async restore(timeline: Timeline, transpose: number, ctx: BaseAudioContext) {
    const key = singingKey(timeline, transpose);
    if (this.entries.has(key) || this.looked.has(key)) return;
    this.looked.add(key);
    try {
      if (!(await this.available())) return;
      if (!(await this.estimate(timeline, transpose)).cached || this.entries.has(key)) return;
      this.quiet.add(key);
      this.start(timeline, transpose, ctx);
    } catch {
      // Nothing there: "Gesang" offers to generate it as before.
    }
  }

  private set(key: string, entry: SingingEntry) {
    if (this.quiet.has(key)) entry = { ...entry, quiet: true };
    this.entries.set(key, entry);
    for (const l of this.listeners) l(key, entry);
  }

  private async follow(key: string, timeline: Timeline, transpose: number, ctx: BaseAudioContext) {
    const buffers = new Map<string, AudioBuffer>();
    try {
      const { id } = await call<{ id: string }>('/v1/jobs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ timeline, transpose, language: timeline.language }),
      });
      for (;;) {
        const job = await call<JobStatus>(`/v1/jobs/${id}`);
        let arrived = false;
        for (const [partId, part] of Object.entries(job.parts)) {
          if (part.state !== 'done' || !part.url || buffers.has(partId)) continue;
          const res = await fetch(singingServiceUrl() + part.url);
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          buffers.set(partId, await ctx.decodeAudioData(await res.arrayBuffer()));
          arrived = true;
        }
        const stems = buffers.size ? { offsetSec: job.offsetSec, bpm: timeline.bpm, transpose, buffers: new Map(buffers) } : null;
        if (job.state === 'failed' || job.state === 'cancelled') throw new Error(job.error || job.state);
        if (job.state === 'done') {
          this.set(key, { status: 'ready', progress: 1, stems });
          return;
        }
        const previous = this.entries.get(key);
        if (arrived || !previous || Math.abs(previous.progress - job.progress) >= 0.01)
          this.set(key, { status: 'rendering', progress: job.progress, stems: arrived ? stems : previous?.stems ?? stems });
        await new Promise((r) => setTimeout(r, POLL_MS));
      }
    } catch (err) {
      this.set(key, { status: 'failed', progress: 0, stems: null, error: err instanceof Error ? err.message : String(err) });
    }
  }
}

export const singing = new SingingStore();
