import { balanceOf, type Singing } from './balance';
import type { Score } from './score';
import { singersOf } from './singers';
import { tempoMapOf } from './tempoMap';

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
const POLL_MS = 1000;

/** Where the render service answers (a different one can be set per device in localStorage). */
export function singingServiceUrl(): string {
  try {
    return localStorage.getItem(URL_KEY) || DEFAULT_URL;
  } catch {
    return DEFAULT_URL;
  }
}

export interface TimelineNote { start: number; dur: number; midi: number; lyric?: string; join?: boolean; sing?: Singing }
export interface Timeline { bpm: number; language?: 'de' | 'en'; parts: TimelinePart[] }
/** What one singer sings. `of`: a further singer of that part, where it divides (singers.ts). */
export interface TimelinePart { id: string; name: string; notes: TimelineNote[]; of?: string }

const round = (x: number) => Math.round(x * 1e6) / 1e6;

/**
 * The played score's sung notes, per voice, in quarter-note beats, at `bpm`. The service knows one tempo
 * per piece: where the score changes it, the notes are written as long as they sound (steadyBeat).
 * A part that divides comes as several, one per singer.
 * `balanced`: with how each note is to be sung (balance.ts).
 */
export function timelineOf(score: Score, bpm: number, language?: 'de' | 'en', balanced = false): Timeline {
  const how = balanced ? balanceOf(score) : null;
  const map = tempoMapOf(score);
  const parts = score.parts.flatMap((p) => singersOf(score.notes
    .filter((n) => n.partId === p.id && !n.unpitched && Number.isFinite(n.startBeat) && Number.isFinite(n.durationBeats) && n.durationBeats > 0),
  ).map((line, i): TimelinePart => ({
    id: i ? `${p.id}~${i + 1}` : p.id,
    name: p.name,
    ...(i ? { of: p.id } : {}),
    notes: line.map(({ note: n, lyric, join }): TimelineNote => ({
      start: round(map.steadyBeat(n.startBeat)),
      dur: round(map.steady ? n.durationBeats : map.steadyBeat(n.startBeat + n.durationBeats) - map.steadyBeat(n.startBeat)),
      midi: n.midi,
      ...(lyric ? { lyric, join } : {}),
      ...(how ? { sing: how.get(n) ?? {} } : {}),
    })),
  })));
  return { bpm, ...(language ? { language } : {}), parts: parts.filter((p) => p.notes.length) };
}

/** All singers' phrases by the part they sing in. */
function byPart(segments: ReadonlyMap<string, StemSegment[]>, of: ReadonlyMap<string, string>) {
  const parts = new Map<string, StemSegment[]>();
  for (const [id, list] of segments) {
    const part = of.get(id) ?? id;
    parts.set(part, [...(parts.get(part) ?? []), ...list]);
  }
  return parts;
}

/** When a sung voice is heard, in seconds from beat 0 (`seconds`: when a beat comes): `open` the stretches
 *  around its notes (a little before a syllable starting with a consonant, a little after), and
 *  `dips` the onsets of new syllables inside them, where the renderer slurs ("oh oh oh" sung as
 *  one) -- a short break is put there, before syllables starting with a vowel only. Rests stay silent.
 *  Where the part divides, each singer by themselves; no break into a note another one holds. */
export function stemGatePlan(score: Score, partId: string, seconds: (beat: number) => number) {
  const PRE_CONSONANT = 0.15, PRE_VOWEL = 0.04, POST = 0.07, JOIN = 0.12;
  const notes = score.notes
    .filter((n) => n.partId === partId && !n.unpitched && Number.isFinite(n.startBeat) && n.durationBeats > 0)
    .sort((a, b) => a.startBeat - b.startBeat);
  const vowel = (text?: string) => !!text && /^[aeiouyäöüàáâèéêìíîòóôùúû]/i.test(text.trim());
  // Ends on a sung vowel (oh, ah, la, the h of "oh" silent): what a new vowel syllable needs a break
  // after. After a consonant (fürs | er) the consonant parts them; a break there cut it off.
  const endsOpen = (text?: string) => !!text && /[aeiouyäöüàáâèéêìíîòóôùúû]h?$/i.test(text.replace(/[^\p{L}]+$/u, ''));
  const plans = singersOf(notes).map((line) => {
    const open: [number, number][] = [];
    const dips: { at: number; vowel: boolean }[] = [];
    let joined = false;
    let before: string | undefined;
    for (const { note: n, lyric, join } of line) {
      const start = seconds(n.startBeat), end = seconds(n.startBeat + n.durationBeats);
      const newSyllable = !!lyric && !joined;
      const afterOpen = endsOpen(before);
      if (lyric) {
        joined = join;
        before = lyric;
      }
      const on = start - (lyric && !vowel(lyric) ? PRE_CONSONANT : PRE_VOWEL);
      const last = open[open.length - 1];
      if (last && on - last[1] < JOIN) {
        // Only before vowels: before a consonant the break made fast "dm dm" sound like "deh ehm".
        if (newSyllable && vowel(lyric) && afterOpen && start >= last[1] - POST - 1e-6) dips.push({ at: start, vowel: true });
        last[1] = Math.max(last[1], end + POST);
      } else open.push([on, end + POST]);
    }
    return { open, dips, held: line.map(({ note: n }) => [seconds(n.startBeat), seconds(n.startBeat + n.durationBeats)]) };
  });
  if (plans.length === 1) return { open: plans[0].open, dips: plans[0].dips };
  const open: [number, number][] = [];
  for (const [from, to] of plans.flatMap((p) => p.open).sort((a, b) => a[0] - b[0])) {
    const last = open[open.length - 1];
    if (last && from - last[1] < JOIN) last[1] = Math.max(last[1], to);
    else open.push([from, to]);
  }
  const dips = plans.flatMap((p) => p.dips.filter((d) => plans.every((o) => o === p || !o.held.some(([from, to]) => from < d.at - 0.02 && to > d.at + 0.02))))
    .sort((a, b) => a.at - b.at)
    .filter((d, i, all) => !i || d.at - all[i - 1].at > 1e-6);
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

/** One sung phrase of a part (or the whole part): where it starts in the part's recording, in seconds. */
export interface StemSegment {
  start: number;
  buffer: AudioBuffer;
  /** Another singer of a part that divides (singers.ts), a little under the first. */
  under?: boolean;
}

/** The voices of one rendering sung so far: what audioEngine.ts plays. */
export interface Stems {
  /** Seconds of silence in every recording before beat 0. */
  offsetSec: number;
  /** The tempo and key it was sung at: played only at exactly these. */
  bpm: number;
  transpose: number;
  /** Balanced: the voices at one level, where the engine sets the melody apart (balance.ts). */
  balanced?: boolean;
  /**
   * Per part, its phrases as the service sings them, in the order of the music (a part the service
   * had finished before: one segment, the whole part, at 0). A phrase keeps its object as more arrive.
   */
  segments: ReadonlyMap<string, readonly StemSegment[]>;
}

export type SingingStatus = 'rendering' | 'ready' | 'failed' | 'cancelled';

export interface SingingEntry {
  status: SingingStatus;
  progress: number;
  /** Replaced (never changed in place) as voices arrive, so a new object means news. */
  stems: Stems | null;
  error?: string;
  /** Loaded from the service's store without asking (after a reload): no toasts. */
  quiet?: boolean;
}

/** A job the service still has to finish; mine: this page follows it (else it is left from before a reload). */
export interface PendingJob { id: string; key: string; title: string; state: string; progress: number; mine: boolean }

interface JobStatus {
  state: 'queued' | 'running' | 'done' | 'failed' | 'cancelled';
  progress: number;
  offsetSec: number;
  balanced?: boolean; // absent: a service from before the interpreter, which sings as it always did
  parts: Record<string, { name: string; state: string; url?: string; segments?: { start: number; url: string }[] }>;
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

/** What a job is asked with: the notes, and beside them the language. The service casts the voices by their names. */
const jobOf = (timeline: Timeline) => ({ timeline, language: timeline.language });

/** The renderings of this page's life, by singingKey(); listeners hear of every change. */
export class SingingStore {
  private entries = new Map<string, SingingEntry>();
  private listeners = new Set<(key: string, entry: SingingEntry) => void>();
  private quiet = new Set<string>();
  private looked = new Set<string>();
  /** The phrases in hand, by rendering: kept when it is stopped, so taking it up again goes on from them. */
  private hands = new Map<string, { segments: Map<string, StemSegment[]>; fetched: Set<string> }>();
  /** The service's job behind each rendering this page follows; stopped once cancelled or replaced. */
  private runs = new Map<string, { id?: string; stopped?: boolean; at?: number }>();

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

  /** How long rendering would take, whether the service has it already, or is rendering it (active). */
  estimate(timeline: Timeline, transpose: number) {
    return call<{ estimateSec: number; cached: boolean; active?: string | null }>('/v1/jobs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...jobOf(timeline), transpose, dryRun: true }),
    });
  }

  /**
   * Starts rendering (unless it runs or is done); the voices are fetched as they finish. A piece the
   * service is rendering already (asked for before a reload) is followed, not started again.
   */
  start(timeline: Timeline, transpose: number, ctx: BaseAudioContext, title = '', fromBeat = 0, quiet = false): string {
    const key = singingKey(timeline, transpose);
    const known = this.entries.get(key);
    if (known && (known.status === 'rendering' || known.status === 'ready')) {
      this.listen(key, timeline, fromBeat);
      return key;
    }
    if (quiet) this.quiet.add(key);
    else if (known) this.quiet.delete(key);
    this.set(key, { status: 'rendering', progress: known?.progress ?? 0, stems: known?.stems ?? null });
    void this.follow(key, timeline, transpose, ctx, title, fromBeat);
    return key;
  }

  /**
   * Where the listener is now (a jump, a Play from somewhere; `beat` as the timeline counts, steadyBeat): while the piece is being sung, the
   * service sings on from there once the phrases in hand are done, and the start after that.
   */
  listen(key: string, timeline: Timeline, beat: number) {
    const run = this.runs.get(key);
    if (!run || run.stopped || this.entries.get(key)?.status !== 'rendering' || !Number.isFinite(beat)) return;
    const at = Math.max(0, beat) * 60 / timeline.bpm;
    if (run.at !== undefined && Math.abs(run.at - at) < 0.05) return;
    run.at = at;
    if (run.id)
      void call(`/v1/jobs/${run.id}/listen`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ at }) }).catch(() => undefined);
  }

  /**
   * Picks up, without asking, what the service has for this piece: a singing it has made (kept on
   * disk), quietly; or one it is still rendering, asked for before the page reloaded, followed again (not with `madeOnly`).
   */
  async restore(timeline: Timeline, transpose: number, ctx: BaseAudioContext, title = '', fromBeat = 0, madeOnly = false) {
    const key = singingKey(timeline, transpose);
    if (this.entries.has(key) || this.looked.has(key)) return;
    this.looked.add(key);
    try {
      if (!(await this.available())) return;
      const { cached, active } = await this.estimate(timeline, transpose);
      if (this.entries.has(key) || !(cached || (active && !madeOnly))) return;
      if (cached) this.quiet.add(key);
      this.start(timeline, transpose, ctx, title, fromBeat);
    } catch {
      // Nothing there: "Gesang" offers to generate it as before.
    }
  }

  /** Lets go of finished singing beyond the last `keep` pieces, never of `key`: it is large, and the service still has it. */
  forget(key: string, keep = 2) {
    const done = [...this.entries].filter(([k, e]) => k !== key && e.status === 'ready').map(([k]) => k);
    for (const k of done.slice(0, Math.max(0, done.length - keep))) {
      this.entries.delete(k);
      this.hands.delete(k);
      this.looked.delete(k);
      this.quiet.delete(k);
    }
  }

  /** Stops rendering this piece; the voices already sung stay with the service (a new start is quicker). */
  cancel(key: string) {
    const run = this.runs.get(key);
    if (!run || this.entries.get(key)?.status !== 'rendering') return;
    run.stopped = true;
    if (run.id) void this.stop(run.id);
    this.quiet.delete(key);
    const { progress, stems } = this.entries.get(key)!;
    this.set(key, { status: 'cancelled', progress, stems });
  }

  /** The jobs the service still has to finish, the one rendering first. */
  async pending(): Promise<PendingJob[]> {
    const jobs = await call<Omit<PendingJob, 'mine'>[]>('/v1/jobs', { timeoutMs: 3000 });
    const mine = new Set([...this.runs.values()].filter((r) => !r.stopped).map((r) => r.id));
    return jobs.map((j) => ({ ...j, mine: mine.has(j.id) }));
  }

  /** Cancels a job of the service: one this page stopped following, or left from before a reload. */
  async stop(id: string) {
    await call(`/v1/jobs/${id}`, { method: 'DELETE' }).catch(() => undefined);
  }

  private set(key: string, entry: SingingEntry) {
    if (this.quiet.has(key)) entry = { ...entry, quiet: true };
    this.entries.set(key, entry);
    for (const l of this.listeners) l(key, entry);
  }

  private async follow(key: string, timeline: Timeline, transpose: number, ctx: BaseAudioContext, title: string, fromBeat = 0) {
    const run: { id?: string; stopped?: boolean; at?: number } = { at: Math.max(0, fromBeat) * 60 / timeline.bpm };
    const previousRun = this.runs.get(key);
    if (previousRun) previousRun.stopped = true;
    this.runs.set(key, run);
    const hand = this.hands.get(key) ?? { segments: new Map<string, StemSegment[]>(), fetched: new Set<string>() };
    this.hands.set(key, hand);
    const { segments, fetched } = hand;
    const of = new Map(timeline.parts.flatMap((p) => (p.of ? [[p.id, p.of] as const] : [])));
    const load = async (s: { start: number; url: string }, under: boolean): Promise<StemSegment> => {
      const res = await fetch(singingServiceUrl() + s.url);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return { start: s.start, buffer: await ctx.decodeAudioData(await res.arrayBuffer()), ...(under ? { under } : {}) };
    };
    try {
      const { id } = await call<{ id: string }>('/v1/jobs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...jobOf(timeline), transpose, title, from: run.at }),
      });
      run.id = id;
      if (run.stopped) return void this.stop(id);
      // Moved while the job was being asked for: told now.
      const asked = run.at;
      if (asked !== Math.max(0, fromBeat) * 60 / timeline.bpm)
        void call(`/v1/jobs/${id}/listen`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ at: asked }) }).catch(() => undefined);
      for (;;) {
        const job = await call<JobStatus>(`/v1/jobs/${id}`);
        let arrived = false;
        // All voices at once: one after the other, a finished piece took several times as long to be there.
        await Promise.all(Object.entries(job.parts).map(async ([partId, part]) => {
          let have = segments.get(partId) ?? [];
          // A part finished before this page followed it comes whole; else its phrases as they come.
          // (Taken up again, it may have been finished meanwhile and come without phrases: whole, in place of those in hand.)
          const name = (s: { start: number }) => `${partId}@${s.start.toFixed(3)}`;
          const whole = part.state === 'done' && part.url && (!have.length || (!part.segments?.length && !fetched.has(partId)));
          const wanted = whole ? [{ start: 0, url: part.url! }] : fetched.has(partId) ? [] : (part.segments ?? []).filter((s) => !fetched.has(name(s)));
          if (!wanted.length) return;
          const came = await Promise.all(wanted.map((s) => load(s, of.has(partId))));
          if (run.stopped) return;
          have = whole ? came : [...have, ...came];
          for (const s of wanted) fetched.add(whole ? partId : name(s));
          arrived = true;
          segments.set(partId, have);
        }));
        if (run.stopped) return;
        const stems = segments.size
          ? { offsetSec: job.offsetSec, bpm: timeline.bpm, transpose, balanced: !!job.balanced, segments: byPart(segments, of) }
          : null;
        // Cancelled elsewhere (another tab, or for a new piece): as if cancelled here.
        if (job.state === 'cancelled') return this.set(key, { status: 'cancelled', progress: 0, stems: null });
        if (job.state === 'failed') throw new Error(job.error || job.state);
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
      if (run.stopped) return;
      this.set(key, { status: 'failed', progress: 0, stems: null, error: err instanceof Error ? err.message : String(err) });
    }
  }
}

export const singing = new SingingStore();
