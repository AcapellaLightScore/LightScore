import { describe, expect, it } from 'vitest';
import { PitchDetector, hzToMidi, type PitchReading } from '../src/voice/pitch';
import { OneEuro, VoiceTrace } from '../src/voice/trace';

/** A sung-like tone: a fundamental with falling harmonics, optional vibrato, at `rate`. */
function voice(rate: number, seconds: number, hz: (t: number) => number, level = 0.3): Float32Array {
  const out = new Float32Array(Math.round(rate * seconds));
  let phase = 0;
  for (let i = 0; i < out.length; i++) {
    const t = i / rate;
    phase += (2 * Math.PI * hz(t)) / rate;
    let v = 0;
    for (let k = 1; k <= 12; k++) v += Math.sin(k * phase) / k ** 1.1;
    out[i] = v * level * 0.4;
  }
  return out;
}

function read(rate: number, samples: Float32Array): PitchReading[] {
  const d = new PitchDetector(rate);
  const out: PitchReading[] = [];
  for (let i = 0; i < samples.length; i += 128) d.push(samples.subarray(i, i + 128), i / rate, (r) => out.push(r));
  return out;
}

describe('voice light: pitch detector', () => {
  for (const rate of [44100, 48000]) {
    for (const hz of [55, 82.41, 130.81, 220, 440, 880]) {
      it(`reads ${hz} Hz within 5 cents at ${rate} Hz`, () => {
        const readings = read(rate, voice(rate, 0.5, () => hz)).filter((r) => r.time > 0.1);
        expect(readings.length).toBeGreaterThan(50);
        const cents = readings.map((r) => (hzToMidi(r.hz) - hzToMidi(hz)) * 100);
        expect(Math.max(...cents.map(Math.abs))).toBeLessThan(5);
      });
    }
  }
  it('reports a reading every 5 ms, timed at the middle of its window', () => {
    const rate = 48000;
    const d = new PitchDetector(rate);
    const out: PitchReading[] = [];
    const s = voice(rate, 0.3, () => 200);
    for (let i = 0; i < s.length; i += 128) d.push(s.subarray(i, i + 128), 10 + i / rate, (r) => out.push(r));
    const steps = out.slice(1).map((r, i) => r.time - out[i].time);
    for (const step of steps) expect(step).toBeCloseTo(0.005, 3);
    expect(d.delay).toBeLessThan(0.025);
    expect(out[0].time).toBeCloseTo(10 + d.window / d.rate - d.delay, 2);
  });
  it('is silent on silence and on noise', () => {
    const rate = 48000;
    expect(read(rate, new Float32Array(rate / 2)).every((r) => r.hz === 0)).toBe(true);
    let seed = 7;
    const noise = new Float32Array(rate / 2).map(() => ((seed = (seed * 16807) % 2147483647) / 2147483647 - 0.5) * 0.3);
    const voiced = read(rate, noise).filter((r) => r.hz > 0).length;
    expect(voiced).toBeLessThan(5);
  });
  it('follows a leap within about 30 ms', () => {
    const rate = 48000;
    const readings = read(rate, voice(rate, 0.6, (t) => (t < 0.3 ? 110 : 165)));
    const settled = readings.find((r) => r.time > 0.3 && Math.abs(hzToMidi(r.hz) - hzToMidi(165)) < 0.3);
    expect(settled!.time - 0.3).toBeLessThan(0.03);
  });
});

describe('voice light: trace', () => {
  it('smooths jitter on a held note without lagging a leap', () => {
    const f = new OneEuro();
    let x = 0;
    let seed = 3;
    for (let i = 0; i < 200; i++) x = f.next(60 + ((seed = (seed * 16807) % 2147483647) / 2147483647 - 0.5) * 0.4, 0.005);
    expect(Math.abs(x - 60)).toBeLessThan(0.1);
    let y = x;
    for (let i = 0; i < 10; i++) y = f.next(67, 0.005);
    expect(67 - y).toBeLessThan(1.5);
  });
  it('places readings on the score and judges each note of the sung voice', () => {
    const notes = [{ startBeat: 0, durationBeats: 2, midi: 48 }, { startBeat: 2, durationBeats: 2, midi: 50 }];
    const trace = new VoiceTrace();
    trace.setTarget(notes, 0);
    const spb = 0.75;
    // First note in tune, second a quarter tone and more flat.
    for (let t = 0; t < 3; t += 0.005) {
      const beat = t / spb;
      const midi = beat < 2 ? 48.05 : 49.3;
      trace.add({ time: t, hz: 440 * 2 ** ((midi - 69) / 12), clarity: 0.95, level: 0.05 }, beat, spb);
    }
    expect(trace.isHit(notes[0])).toBe(true);
    expect(trace.isHit(notes[1])).toBe(false);
    expect(trace.stretches.length).toBe(1);
  });
  it('folds sudden octave slips back into the line and breaks the trace at breaths', () => {
    const trace = new VoiceTrace();
    const add = (t: number, midi: number) => trace.add({ time: t, hz: midi ? 440 * 2 ** ((midi - 69) / 12) : 0, clarity: 0.9, level: 0.05 }, t, 1);
    for (let t = 0; t < 0.5; t += 0.005) add(t, Math.abs(t - 0.25) < 0.01 ? 60 : 48);
    expect(Math.max(...trace.stretches.flat().map((p) => p.midi))).toBeLessThan(49);
    for (let t = 0.5; t < 0.7; t += 0.005) add(t, 0);
    for (let t = 0.7; t < 1; t += 0.005) add(t, 52);
    expect(trace.stretches.length).toBe(2);
  });
  it('compares pitch classes only when asked to', () => {
    const notes = [{ startBeat: 0, durationBeats: 4, midi: 72 }];
    const trace = new VoiceTrace({ anyOctave: true });
    trace.setTarget(notes, 0);
    for (let t = 0; t < 2; t += 0.005) trace.add({ time: t, hz: 440 * 2 ** ((60 - 69) / 12), clarity: 0.9, level: 0.05 }, t / 0.5, 0.5);
    expect(trace.isHit(notes[0])).toBe(true);
  });
});
