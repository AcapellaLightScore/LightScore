import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { singingKey, singingServiceUrl, stemGatePlan, timelineOf } from '../src/singing';
import type { Score } from '../src/score';

// A two-voice fragment: a word over two notes with a melisma, a clap, and a voice without notes.
const score = {
  title: 'Test',
  parts: [{ id: 'P1', name: 'Tenor' }, { id: 'P2', name: 'Bass' }, { id: 'P3', name: 'Empty' }],
  notes: [
    { partId: 'P1', midi: 60, startBeat: 0, durationBeats: 1, lyric: 'Eve', lyricJoin: true, measureNumber: 1 },
    { partId: 'P1', midi: 62, startBeat: 1, durationBeats: 0.5, lyric: 'ning', measureNumber: 1 },
    { partId: 'P1', midi: 64, startBeat: 1.5, durationBeats: 0.5, measureNumber: 1 },
    { partId: 'P2', midi: 48, startBeat: 0, durationBeats: 2, lyric: 'dm', measureNumber: 1 },
    { partId: 'P2', midi: 38, startBeat: 2, durationBeats: 1, unpitched: true, measureNumber: 1 },
  ],
  measures: [],
  slurs: [],
  totalBeats: 4,
  rehearsalMarks: [],
} as unknown as Score;

describe('singing timeline', () => {
  it("sends the played notes per voice: syllables with their joins, melismas without, no claps", () => {
    const tl = timelineOf(score, 90);
    expect(tl.bpm).toBe(90);
    expect(tl.parts.map((p) => p.id)).toEqual(['P1', 'P2']);
    expect(tl.parts[0].notes).toEqual([
      { start: 0, dur: 1, midi: 60, lyric: 'Eve', join: true },
      { start: 1, dur: 0.5, midi: 62, lyric: 'ning', join: false },
      { start: 1.5, dur: 0.5, midi: 64 },
    ]);
    expect(tl.parts[1].notes).toEqual([{ start: 0, dur: 2, midi: 48, lyric: 'dm', join: false }]);
  });

  it('keys a rendering by notes, tempo and key', () => {
    const a = singingKey(timelineOf(score, 90), 0);
    expect(singingKey(timelineOf(score, 90), 0)).toBe(a);
    expect(singingKey(timelineOf(score, 91), 0)).not.toBe(a);
    expect(singingKey(timelineOf(score, 90), -2)).not.toBe(a);
    expect(timelineOf(score, 90, 'en').language).toBe('en');
    expect(singingKey(timelineOf(score, 90, 'en'), 0)).not.toBe(a);
  });
});

describe('singing render service', () => {
  it("is allowed by the app's Content-Security-Policy (connect-src)", () => {
    const source = readFileSync('server/http.server.ts', 'utf8');
    const connect = /connect-src ([^;\n]+);/.exec(source)?.[1].split(' ') ?? [];
    expect(connect).toContain(new URL(singingServiceUrl()).origin);
  });
});

describe('stem gate', () => {
  const note = (startBeat: number, durationBeats: number, lyric?: string, lyricJoin?: boolean) =>
    ({ partId: 'X', midi: 60, startBeat, durationBeats, lyric, lyricJoin, measureNumber: 1 });
  const plan = (notes: object[]) => stemGatePlan({ ...score, notes } as unknown as Score, 'X', 1);
  it('closes in rests, opens earlier for a consonant', () => {
    const { open } = plan([note(0, 1, 'oh'), note(3, 1, 'dm')]);
    expect(open.map(([a, b]) => [+a.toFixed(2), +b.toFixed(2)])).toEqual([[-0.04, 1.07], [2.85, 4.07]]);
  });
  it('breaks before each new syllable, not inside a word or a melisma', () => {
    const { open, dips } = plan([note(0, 0.5, 'oh'), note(0.5, 0.5, 'oh'), note(1, 0.5, 'ev', true), note(1.5, 0.5, 'er'), note(2, 0.5), note(2.5, 0.25, 'dm')]);
    expect(open).toHaveLength(1);
    expect(dips).toEqual([{ at: 0.5, vowel: true }, { at: 1, vowel: true }, { at: 2.5, vowel: false }]);
  });
});
