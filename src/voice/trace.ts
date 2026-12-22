/**
 * The singer's trace on the score: readings from the detector (pitch.ts), smoothed, kept in one
 * octave, placed on the score's beats, and held against the notes of the voice being sung.
 * Pure state, no audio and no drawing: voiceLight.ts feeds it, pianoRoll.ts draws it.
 */
import { hzToMidi, type PitchReading } from './pitch';

/** One point of the trace: where on the score (beat), at which pitch, how loud (0–1). */
export type TracePoint = { beat: number; midi: number; level: number; time: number };

/** A note of the sung voice as the trace sees it: start and length in beats, its written pitch. */
export type TargetNote = { readonly startBeat: number; readonly durationBeats: number; readonly midi: number };

/** How a note was sung: seconds in tune, seconds voiced at all. */
export type NoteResult = { inTune: number; voiced: number; hit: boolean };

/**
 * The one-euro filter (Casiez et al. 2012): a lowpass whose cutoff rises with the speed of change,
 * so a held note is steady (no jitter) and a leap is followed at once (no lag).
 */
export class OneEuro {
  private x: number | null = null;
  private dx = 0;
  constructor(private minCutoff = 1.2, private beta = 0.35, private dCutoff = 1.0) {}
  private static alpha(cutoff: number, dt: number) {
    const tau = 1 / (2 * Math.PI * cutoff);
    return 1 / (1 + tau / dt);
  }
  reset() {
    this.x = null;
    this.dx = 0;
  }
  next(value: number, dt: number): number {
    if (this.x === null || dt <= 0) {
      this.x = value;
      this.dx = 0;
      return value;
    }
    const rawDx = (value - this.x) / dt;
    this.dx += OneEuro.alpha(this.dCutoff, dt) * (rawDx - this.dx);
    const cutoff = this.minCutoff + this.beta * Math.abs(this.dx);
    this.x += OneEuro.alpha(cutoff, dt) * (value - this.x);
    return this.x;
  }
}

export type TraceOptions = {
  /** Cents from the note that still count as in tune. */
  tolerance?: number;
  /** Compare pitch classes only (a voice practised an octave away). */
  anyOctave?: boolean;
  /** Seconds at the start of each note that are not judged (the onset, the scoop into it). */
  onsetGrace?: number;
};

/** A gap in the voice longer than this (seconds) ends one stretch of the trace and starts the next. */
const GAP = 0.06;

export class VoiceTrace {
  /** The trace, in stretches of continuous singing. */
  readonly stretches: TracePoint[][] = [];
  /** The latest reading, smoothed, for the light at the reading line (null while nothing is sung). */
  live: { midi: number; level: number; time: number } | null = null;
  readonly results = new Map<TargetNote, NoteResult>();
  private filter = new OneEuro();
  private lastSung: { midi: number; time: number } | null = null;
  private lastTime = 0;
  private notes: readonly TargetNote[] = [];
  private transpose = 0;
  private tolerance: number;
  private anyOctave: boolean;
  private onsetGrace: number;

  constructor(options: TraceOptions = {}) {
    this.tolerance = options.tolerance ?? 50;
    this.anyOctave = options.anyOctave ?? false;
    this.onsetGrace = options.onsetGrace ?? 0.1;
  }

  /** The notes of the voice being sung, in order, and the transposition they sound in. */
  setTarget(notes: readonly TargetNote[], transpose: number) {
    if (notes === this.notes && transpose === this.transpose) return;
    this.notes = notes;
    this.transpose = transpose;
    this.results.clear();
  }

  /** A new run: the old trace and results go. */
  clear() {
    this.stretches.length = 0;
    this.results.clear();
    this.live = null;
    this.lastSung = null;
    this.filter.reset();
  }

  /**
   * Adds one reading. `beat` is where on the score it was sung (null while the music stands still:
   * then only the live light follows the voice). `secPerBeat` turns beats into seconds for judging.
   */
  add(reading: PitchReading, beat: number | null, secPerBeat: number) {
    const dt = this.lastTime ? reading.time - this.lastTime : 0;
    this.lastTime = reading.time;
    if (!reading.hz) {
      if (this.live && reading.time - this.live.time > GAP) this.live = null;
      return;
    }
    let midi = hzToMidi(reading.hz);
    // Octave slips: a jump of about an octave out of a held line, with nothing between, is the
    // detector picking a harmonic or a subharmonic; the voice itself does not leap there in 5 ms.
    const prev = this.lastSung;
    if (prev && reading.time - prev.time < GAP) {
      const octaves = Math.round((midi - prev.midi) / 12);
      if (octaves !== 0 && Math.abs(midi - 12 * octaves - prev.midi) < 1.5) midi -= 12 * octaves;
    } else {
      this.filter.reset();
    }
    const fresh = !prev || reading.time - prev.time >= GAP;
    const smooth = this.filter.next(midi, dt);
    this.lastSung = { midi, time: reading.time };
    const level = Math.min(1, reading.level * 12);
    this.live = { midi: smooth, level, time: reading.time };
    if (beat === null) return;
    const point = { beat, midi: smooth, level, time: reading.time };
    const last = this.stretches.at(-1);
    if (fresh || !last || beat < last[last.length - 1].beat) this.stretches.push([point]);
    else last.push(point);
    this.judge(point, dt, secPerBeat);
  }

  private judge(point: TracePoint, dt: number, secPerBeat: number) {
    const note = this.noteAt(point.beat);
    if (!note || dt <= 0 || dt > GAP) return;
    if ((point.beat - note.startBeat) * secPerBeat < this.onsetGrace) return;
    const result = this.results.get(note) ?? { inTune: 0, voiced: 0, hit: false };
    result.voiced += dt;
    let cents = (point.midi - note.midi - this.transpose) * 100;
    if (this.anyOctave) cents = ((((cents + 600) % 1200) + 1200) % 1200) - 600;
    if (Math.abs(cents) <= this.tolerance) result.inTune += dt;
    // Hit: in tune for 40 % of the note's judged length (at least 0.12 s; all of a very short note).
    const judged = Math.max(0.02, note.durationBeats * secPerBeat - this.onsetGrace);
    result.hit = result.inTune >= Math.min(judged * 0.9, Math.max(0.12, judged * 0.4));
    this.results.set(note, result);
  }

  /** The note of the sung voice sounding at `beat`, if any. */
  noteAt(beat: number): TargetNote | null {
    const notes = this.notes;
    let lo = 0;
    let hi = notes.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (notes[mid].startBeat <= beat) lo = mid + 1;
      else hi = mid;
    }
    for (let i = lo - 1; i >= Math.max(0, lo - 4); i--) {
      const n = notes[i];
      if (n.startBeat + n.durationBeats > beat) return n;
    }
    return null;
  }

  /** The beat of the last point of the trace (null when there is none). */
  lastBeat(): number | null {
    const last = this.stretches.at(-1);
    return last ? last[last.length - 1].beat : null;
  }

  /** Whether `note` has been hit in this run. */
  isHit(note: TargetNote): boolean {
    return this.results.get(note)?.hit ?? false;
  }
}
