import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { singingKey, singingServiceUrl, sungSpans, timelineOf } from '../src/singing';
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

describe('sung spans', () => {
  it('merges touching notes and leaves the rests out; claps are not sung', () => {
    expect(sungSpans(score, 'P1')).toEqual([[0, 2]]);
    expect(sungSpans(score, 'P2')).toEqual([[0, 2]]);
    expect(sungSpans(score, 'P3')).toEqual([]);
    const gap = { ...score, notes: [...score.notes, { partId: 'P1', midi: 60, startBeat: 3, durationBeats: 1, measureNumber: 1 }] } as unknown as Score;
    expect(sungSpans(gap, 'P1')).toEqual([[0, 2], [3, 4]]);
  });
});
