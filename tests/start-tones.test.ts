import { describe, expect, it } from 'vitest';
import { distinctTones, givenPitch, startTonePlan, startTonesLeadSec, START_TONES_BREATH_SEC } from '../src/startTones';

describe('starting tones', () => {
  it('gives a tone that voices share once, in the voices’ order', () => {
    expect(distinctTones([67, 67, 60, 48])).toEqual([67, 60, 48]);
    expect(distinctTones([67, 60, 67, 48])).toEqual([67, 60, 48]);
    expect(distinctTones([])).toEqual([]);
  });

  it('gives high soprano tones an octave lower, and once if that is another voice’s tone', () => {
    expect(givenPitch(69)).toBe(69);
    expect(givenPitch(70)).toBe(58);
    expect(givenPitch(29)).toBe(41);
    expect(distinctTones([72, 60, 48])).toEqual([72, 48]);
    expect(distinctTones([69, 57], 2)).toEqual([69]); // both B3 in the new key
  });

  it('sings evenly, the last tone longer, then all softly together', () => {
    const plan = startTonePlan([67, 60, 48], 1);
    const [a, b, c, ...chord] = plan;
    expect([a, b, c].map((t) => t.midi)).toEqual([68, 61, 49]);
    expect(b.at - a.at).toBeCloseTo(c.at - b.at);
    expect(c.duration).toBeGreaterThan(b.duration);
    expect(chord.map((t) => t.midi)).toEqual([68, 61, 49]);
    expect(new Set(chord.map((t) => t.at)).size).toBe(1);
    expect(chord[0].at).toBeGreaterThan(c.at + c.duration);
    expect(chord[0].level * Math.sqrt(3)).toBeLessThan(0.7);
  });

  it('leaves exactly the time they take, and a breath', () => {
    for (const tones of [[60], [67, 60], [72, 67, 64, 60, 55, 48]]) {
      const end = Math.max(...startTonePlan(tones).map((t) => t.at + t.duration));
      expect(startTonesLeadSec(tones.length)).toBeCloseTo(end + START_TONES_BREATH_SEC);
    }
    expect(startTonesLeadSec(0)).toBe(0);
    expect(startTonePlan([60])).toHaveLength(1); // one tone needs no chord
  });
});
