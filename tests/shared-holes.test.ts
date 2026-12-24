import { expect, test } from 'vitest';
import { blendStrands, sharedHoles } from '../src/sharedHoles';
import type { NoteEvent } from '../src/score';

const note = (partId: string, startBeat: number, durationBeats: number, midi = 60) => ({ partId, startBeat, durationBeats, midi }) as NoteEvent;
const parts = (...notes: NoteEvent[]) => ['S', 'A', 'T'].map((id) => ({ id, notes: notes.filter((n) => n.partId === id) }));
const look = (hole: ReturnType<typeof sharedHoles>[number]) => hole.panes.map((p) => `${p.partId} ${p.from}-${p.to} ${p.top}-${p.bottom}`);

test('notes one after the other, or on other pitches, keep a hole each', () => {
  expect(sharedHoles(parts(note('S', 0, 2), note('A', 2, 2), note('T', 0, 4, 62)))).toEqual([]);
  expect(sharedHoles(parts(note('S', 0, 2.02), note('A', 2, 2)))).toEqual([]);
});

test('a voice joining on the same pitch takes its half; alone again, the other fills the hole', () => {
  const [hole] = sharedHoles(parts(note('A', 0, 4), note('S', 2, 4)));
  expect([hole.from, hole.to]).toEqual([0, 6]);
  expect(look(hole)).toEqual(['A 0-2 0-1', 'S 2-4 0-0.5', 'A 2-4 0.5-1', 'S 4-6 0-1']);
});

test('a voice repeating its note under a held one shows each beginning', () => {
  const [hole] = sharedHoles(parts(note('S', 0, 4), note('A', 0, 2), note('A', 2, 2)));
  expect(look(hole)).toEqual(['S 0-4 0-0.5', 'A 0-2 0.5-1', 'A 2-4 0.5-1']);
});

test('three voices in unison are three panes', () => {
  const [hole] = sharedHoles(parts(note('S', 0, 2), note('A', 0, 2), note('T', 0, 2)));
  expect(look(hole)).toEqual([`S 0-2 0-${1 / 3}`, `A 0-2 ${1 / 3}-${2 / 3}`, `T 0-2 ${2 / 3}-1`]);
});

test('the light in a shared hole: each voice in its own colour, running into the other, from edge to edge', () => {
  const [red, blue] = [[200, 0, 0], [0, 0, 200]] as const;
  // Red all along; blue below it from x = 50 on.
  const { data, width, height } = blendStrands([[{ from: 0, to: 100, begin: red, end: red }], [{ from: 50, to: 100, begin: blue, end: blue }]], 100, 10, 0, 1, 0);
  const at = (x: number, y: number) => [...data.slice((y * width + x) * 4, (y * width + x) * 4 + 4)];
  expect([width, height]).toEqual([100, 10]);
  expect(at(20, 0)).toEqual([200, 0, 0, 255]);
  expect(at(20, 9)).toEqual([200, 0, 0, 255]);
  expect(at(99, 0)[0]).toBeGreaterThan(190);
  expect(at(99, 9)[2]).toBeGreaterThan(190);
  // Both in the middle, and no brighter or darker than the two are.
  const [r, , b] = at(99, 5);
  expect(r).toBeGreaterThan(100);
  expect(b).toBeGreaterThan(100);
  // Coming in, blue is a sliver at the bottom before it has its half.
  expect(at(51, 9)[2]).toBeGreaterThan(0);
  expect(at(51, 9)[2]).toBeLessThan(at(70, 9)[2]);
});
