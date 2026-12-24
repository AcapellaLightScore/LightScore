import { temposFromScore } from './rehearsal/timeline';
import type { Score } from './score';

/**
 * Where the beats of a piece lie in time, with every tempo change the score states (temposFromScore: the
 * map the shared rehearsals use too). The tempo chosen in the player is the one the piece starts with;
 * another one speeds up or slows down the whole piece, its changes with it.
 */
export class TempoMap {
  private readonly from: number[]; // the beats a tempo begins at, the first 0
  private readonly bpm: number[];
  private readonly at: number[]; // ... and when, in seconds at the written tempo
  readonly baseBpm: number;

  constructor(score: Pick<Score, 'tempo' | 'marks' | 'tempoChanges'>) {
    const { baseBpm, tempos } = temposFromScore(score);
    this.baseBpm = baseBpm;
    this.from = tempos.map((t) => t.beat);
    this.bpm = tempos.map((t) => t.bpm);
    this.at = [0];
    for (let i = 1; i < tempos.length; i++) this.at.push(this.at[i - 1] + ((this.from[i] - this.from[i - 1]) * 60) / this.bpm[i - 1]);
  }

  /** One tempo from start to end. */
  get steady(): boolean {
    return this.bpm.every((b) => b === this.bpm[0]);
  }

  private find(list: number[], value: number): number {
    let lo = 0;
    let hi = list.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (list[mid] <= value) lo = mid;
      else hi = mid - 1;
    }
    return lo;
  }

  /** Seconds from beat 0 to `beat` (before it: negative), when the piece starts at `bpm`. */
  seconds(beat: number, bpm: number): number {
    const i = this.find(this.from, beat);
    return (this.at[i] + ((beat - this.from[i]) * 60) / this.bpm[i]) * (this.baseBpm / bpm);
  }

  /** The beat `seconds` after beat 0, when the piece starts at `bpm`. */
  beat(seconds: number, bpm: number): number {
    const written = seconds / (this.baseBpm / bpm);
    const i = this.find(this.at, written);
    return this.from[i] + ((written - this.at[i]) * this.bpm[i]) / 60;
  }

  /** Seconds per beat at `beat`, when the piece starts at `bpm`. */
  secPerBeat(beat: number, bpm: number): number {
    return (60 / this.bpm[this.find(this.from, beat)]) * (this.baseBpm / bpm);
  }

  /** `beat` as a piece in one steady tempo would count it: what lies equally long after the start. */
  steadyBeat(beat: number): number {
    return this.steady ? beat : (this.seconds(beat, this.baseBpm) * this.baseBpm) / 60;
  }
}

const maps = new WeakMap<object, TempoMap>();
/** The score's tempo map, made once. */
export function tempoMapOf(score: Pick<Score, 'tempo' | 'marks' | 'tempoChanges'>): TempoMap {
  let map = maps.get(score);
  if (!map) maps.set(score, (map = new TempoMap(score)));
  return map;
}
