import { expect, test } from 'vitest';
import { placeWords } from '../src/rollWords';
import type { NoteEvent } from '../src/score';

const note = (lyric: string, startBeat: number, durationBeats: number, midi = 60) => ({ lyric, startBeat, durationBeats, midi }) as NoteEvent;
// 10 px a letter, 50 px a beat.
const place = (...voices: NoteEvent[][]) => placeWords(voices.map((notes) => ({ notes })), 50, 72, (t) => t.length * 10);

test('a word stands under its note', () => {
  const du = note('du', 1, 2);
  expect(place([du]).get(du)).toMatchObject({ x: 52, above: false, together: false });
});

test('voices singing one syllable together share the word', () => {
  const [s, a] = [note('du', 0, 2), note('du', 0, 4)];
  const p = place([s], [a]);
  expect(p.get(s)).toMatchObject({ above: false, together: true });
  expect(p.has(a)).toBe(false);
});

test('different words: the higher voice above the hole, the lower below', () => {
  const [s, a] = [note('da', 0, 2), note('du', 0, 2)];
  const p = place([s], [a]);
  expect(p.get(s)).toMatchObject({ x: 2, above: true });
  expect(p.get(a)).toMatchObject({ x: 2, above: false });
});

test('a higher voice coming in on a longer word goes above', () => {
  const [s, a] = [note('da', 0.5, 2), note('lange', 0, 4)];
  const p = place([s], [a]);
  expect(p.get(s)).toMatchObject({ x: 27, above: true });
  expect(p.get(a)).toMatchObject({ above: false });
});

test('where a note lies right above, the second word follows the first while its note lasts', () => {
  const [s, a, higher] = [note('da', 0, 2), note('du', 0, 2), note('', 0, 4, 61)];
  expect(place([s], [a], [higher]).get(a)).toMatchObject({ x: 26, above: false });
  const short = note('du', 0, 0.5);
  expect(place([s], [short], [higher]).has(short)).toBe(false);
});

test('a line under a held syllable ends before the next word', () => {
  const [a, s] = [note('du', 0, 4), note('da', 2, 4)];
  expect(place([s], [a]).get(a)!.until).toBe(99);
});

test('words crowded by their own voice are only shown while sung', () => {
  const [x, y] = [note('lang', 0, 0.25), note('sam', 0.25, 0.25)];
  expect(place([x, y]).get(y)).toMatchObject({ crowded: true });
});
