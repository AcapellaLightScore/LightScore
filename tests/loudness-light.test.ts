import { expect, test } from 'vitest';
import { dynamicLevels } from '../src/dynamics';
import { loudnessLight } from '../src/loudnessLight';
import type { Score } from '../src/score';

const piece = (marks: Score['marks']) => ({ totalBeats: 32, parts: [{ id: 'S' }, { id: 'B' }], notes: [], marks }) as unknown as Score;
const dynamic = (partId: string, beat: number, text: string) => ({ kind: 'dynamic', partId, beat, text });
const marks = [
  dynamic('S', 0, 'pp'), { kind: 'wedge', partId: 'S', beat: 8, endBeat: 16, text: 'crescendo' }, dynamic('S', 16, 'ff'),
  dynamic('B', 0, 'pp'), dynamic('B', 24, 'mf'),
] as Score['marks'];

test('nothing printed leaves the light as it is', () => {
  expect(loudnessLight(piece([]))).toBeNull();
  expect(loudnessLight(piece(undefined))).toBeNull();
});

test('each voice shines by its own dynamics, gliding along a hairpin', () => {
  const light = loudnessLight(piece(marks))!;
  expect(light.voice('S', 2)).toBeCloseTo(-1);
  expect(light.voice('S', 16)).toBeCloseTo(1);
  expect(light.voice('S', 12)).toBeGreaterThan(light.voice('S', 9));
  expect(light.voice('B', 16)).toBeCloseTo(-1);
  expect(light.voice('B', 24)).toBeCloseTo(0);
});

test('the surface follows the voices shown, without a jump', () => {
  const light = loudnessLight(piece(marks))!;
  const both = light.surface(20);
  light.follow(['S']);
  expect(light.surface(20)).toBeCloseTo(1);
  expect(light.surface(20)).toBeGreaterThan(both);
  light.follow(['B']);
  let last = light.surface(0);
  for (let beat = 0; beat <= 32; beat += 0.05) {
    const now = light.surface(beat);
    expect(Math.abs(now - last)).toBeLessThan(0.03);
    last = now;
  }
  light.follow([]);
  expect(light.surface(20)).toBe(0);
});

test('a hairpin glides into the dynamic printed at its end, up and down', () => {
  const hairpin = (from: string, to: string, text: string) => dynamicLevels(piece([
    dynamic('S', 0, from), { kind: 'wedge', partId: 'S', beat: 8, endBeat: 16, text }, dynamic('S', 16, to),
  ] as Score['marks']));
  const up = hairpin('p', 'f', 'crescendo');
  expect([0, 8, 12, 16, 20].map((beat) => up('S', beat).toFixed(3))).toEqual(['0.750', '0.750', '0.935', '1.120', '1.120']);
  const down = hairpin('f', 'p', 'diminuendo');
  expect([0, 8, 12, 16, 20].map((beat) => down('S', beat).toFixed(3))).toEqual(['1.120', '1.120', '0.935', '0.750', '0.750']);
});
