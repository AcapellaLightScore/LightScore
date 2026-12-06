/**
 * The singer's pitch, as it is sung: a YIN detector fed sample by sample (in the audio worklet,
 * voice-worklet.ts), reporting every few milliseconds. Pure and synchronous, so it is tested on
 * synthetic and recorded voices without a microphone.
 *
 * The voice is first lowpassed and decimated to about 16 kHz (a sung fundamental stays below
 * 1.1 kHz, so nothing it needs is lost), which makes each analysis cheap enough to run 200 times a
 * second. The window is 40 ms: two periods of the lowest bass note it reads (50 Hz, below Contra-A).
 */

export type PitchReading = {
  /** Audio-clock time of the middle of the analysed window, in seconds. */
  time: number;
  /** Fundamental in Hz, or 0 where nothing is sung (breath, consonant, silence). */
  hz: number;
  /** 0–1: how periodic the window is (1 - YIN's normalised difference at the chosen lag). */
  clarity: number;
  /** Root-mean-square level of the window, 0–1 full scale. */
  level: number;
};

export type PitchOptions = {
  minHz?: number;
  maxHz?: number;
  /** Seconds between readings. */
  hop?: number;
  /** YIN's threshold: the first dip of the normalised difference below it is the period. */
  threshold?: number;
  /** Below this clarity a reading counts as unsung. */
  minClarity?: number;
  /** Below this level (full scale RMS) a reading counts as unsung. */
  minLevel?: number;
};

const TARGET_RATE = 16000;

/** A second-order Butterworth lowpass (one biquad section), for the decimation. */
class Lowpass {
  private b0: number;
  private b1: number;
  private b2: number;
  private a1: number;
  private a2: number;
  private x1 = 0;
  private x2 = 0;
  private y1 = 0;
  private y2 = 0;
  constructor(rate: number, cutoff: number) {
    const w = Math.tan((Math.PI * cutoff) / rate);
    const n = 1 / (1 + Math.SQRT2 * w + w * w);
    this.b0 = w * w * n;
    this.b1 = 2 * this.b0;
    this.b2 = this.b0;
    this.a1 = 2 * (w * w - 1) * n;
    this.a2 = (1 - Math.SQRT2 * w + w * w) * n;
  }
  next(x: number): number {
    const y = this.b0 * x + this.b1 * this.x1 + this.b2 * this.x2 - this.a1 * this.y1 - this.a2 * this.y2;
    this.x2 = this.x1;
    this.x1 = x;
    this.y2 = this.y1;
    this.y1 = y;
    return y;
  }
}

export class PitchDetector {
  readonly rate: number;
  readonly window: number;
  private readonly factor: number;
  private readonly lags: [number, number];
  private readonly hopSamples: number;
  private readonly threshold: number;
  private readonly minClarity: number;
  private readonly minLevel: number;
  private readonly filters: [Lowpass, Lowpass];
  private readonly ring: Float32Array;
  private readonly frame: Float32Array;
  private readonly diff: Float32Array;
  private written = 0;
  private phase = 0;
  private sinceHop = 0;

  /** `inputRate`: the audio context's sample rate. */
  constructor(readonly inputRate: number, options: PitchOptions = {}) {
    this.factor = Math.max(1, Math.round(inputRate / TARGET_RATE));
    this.rate = inputRate / this.factor;
    const minHz = options.minHz ?? 50;
    const maxHz = options.maxHz ?? 1100;
    const maxLag = Math.ceil(this.rate / minHz);
    this.lags = [Math.max(2, Math.floor(this.rate / maxHz)), maxLag];
    this.window = maxLag * 2;
    this.hopSamples = Math.max(1, Math.round((options.hop ?? 0.005) * this.rate));
    this.threshold = options.threshold ?? 0.15;
    this.minClarity = options.minClarity ?? 0.72;
    this.minLevel = options.minLevel ?? 0.004;
    const cutoff = Math.min(0.45 * this.rate, 4000);
    this.filters = [new Lowpass(inputRate, cutoff), new Lowpass(inputRate, cutoff)];
    this.ring = new Float32Array(this.window);
    this.frame = new Float32Array(this.window);
    this.diff = new Float32Array(maxLag + 2);
  }

  /** Seconds from a sample entering to the middle of the window it is read in (the reading's lag). */
  get delay(): number {
    return this.window / 2 / this.rate;
  }

  /**
   * Feeds samples that start at audio-clock `time` (seconds); calls `emit` for every reading due
   * within them.
   */
  push(samples: Float32Array, time: number, emit: (r: PitchReading) => void) {
    const [lp1, lp2] = this.filters;
    for (let i = 0; i < samples.length; i++) {
      const y = lp2.next(lp1.next(samples[i]));
      if (++this.phase < this.factor) continue;
      this.phase = 0;
      this.ring[this.written % this.window] = y;
      this.written++;
      if (++this.sinceHop < this.hopSamples || this.written < this.window) continue;
      this.sinceHop = 0;
      // The window ends with sample i: its middle lies half a window earlier.
      emit(this.analyse(time + (i + 1) / this.inputRate - this.delay));
    }
  }

  private analyse(time: number): PitchReading {
    const w = this.window;
    const frame = this.frame;
    const start = this.written % w;
    let energy = 0;
    for (let j = 0; j < w; j++) {
      const v = this.ring[(start + j) % w];
      frame[j] = v;
      energy += v * v;
    }
    const level = Math.sqrt(energy / w);
    if (level < this.minLevel) return { time, hz: 0, clarity: 0, level };
    const [minLag, maxLag] = this.lags;
    const half = w - maxLag;
    const d = this.diff;
    // YIN: the squared difference of the window with itself, shifted by each lag, then normalised by
    // its running mean (so the first true dip stands out from the zero at lag 0).
    d[0] = 1;
    let running = 0;
    let best = -1;
    for (let tau = 1; tau <= maxLag; tau++) {
      let sum = 0;
      for (let j = 0; j < half; j++) {
        const delta = frame[j] - frame[j + tau];
        sum += delta * delta;
      }
      running += sum;
      d[tau] = running > 0 ? (sum * tau) / running : 1;
    }
    for (let tau = minLag; tau <= maxLag; tau++) {
      if (d[tau] < this.threshold) {
        while (tau + 1 <= maxLag && d[tau + 1] < d[tau]) tau++;
        best = tau;
        break;
      }
    }
    if (best < 0) {
      // No dip under the threshold: the deepest one, which may still be a weak but real pitch.
      let min = Infinity;
      for (let tau = minLag; tau <= maxLag; tau++) {
        if (d[tau] < min) {
          min = d[tau];
          best = tau;
        }
      }
    }
    const clarity = 1 - d[best];
    if (clarity < this.minClarity) return { time, hz: 0, clarity, level };
    // Parabolic interpolation around the dip, for a fraction of a sample (a few cents).
    let lag = best;
    if (best > 1 && best < maxLag) {
      const a = d[best - 1];
      const b = d[best];
      const c = d[best + 1];
      const den = a - 2 * b + c;
      if (den > 0) lag = best + (0.5 * (a - c)) / den;
    }
    return { time, hz: this.rate / lag, clarity, level };
  }
}

/** Hz to a MIDI number with fraction (A4 = 69). */
export function hzToMidi(hz: number): number {
  return 69 + 12 * Math.log2(hz / 440);
}
