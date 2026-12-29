import { describe, expect, it } from 'vitest';
import { dynamicLevels } from '../src/dynamics';
import { interpretationOf, standingOut } from '../src/interpreter';
import type { NoteEvent, Score, ScoreMark } from '../src/score';
import { singingKey, timelineOf } from '../src/singing';

// The interpreter (src/interpreter.ts): what the singing service is told about every note, on small made-up scores.

const text = 'love the morning sun and all the birds that sing for me today my friend'.split(' ');
const doo = Array<string>(15).fill('doo');
function piece(voices: Record<string, { midi: number; words: string[] }>, marks: ScoreMark[] = []): Score {
  const notes: NoteEvent[] = Object.entries(voices).flatMap(([partId, v]) => v.words.map((lyric, i) => ({ partId, midi: v.midi + (i % 3), startBeat: i, durationBeats: 1, lyric, measureNumber: (i >> 2) + 1 })));
  notes.sort((a, b) => a.startBeat - b.startBeat);
  const measures = Array.from({ length: 4 }, (_, i) => ({ number: i + 1, startBeat: i * 4, beats: 4, beatType: 4, fifths: 0 }));
  return { title: '', parts: Object.keys(voices).map((id) => ({ id, name: id })), notes, measures, slurs: [], totalBeats: 16, rehearsalMarks: [], tempo: 100, marks };
}
const mark = (kind: ScoreMark['kind'], partId: string, beat: number, t: string) => ({ kind, partId, beat, text: t }) as ScoreMark;
const of = (s: Score, partId: string) => s.notes.filter((n) => n.partId === partId).map((n) => interpretationOf(s).get(n)!);

describe('the interpreter', () => {
  it('tells who has the melody: surely with text over "doo", less so where all sing alike', () => {
    const lead = piece({ S: { midi: 70, words: doo }, A: { midi: 62, words: text } });
    expect(of(lead, 'A').every((n) => n.lead === 1)).toBe(true);
    expect(of(lead, 'S').every((n) => n.lead === undefined)).toBe(true);
    const hymn = piece({ S: { midi: 70, words: text }, A: { midi: 62, words: text } });
    expect(of(hymn, 'S').every((n) => n.lead! > 0.3 && n.lead! < 0.8)).toBe(true);
  });

  it('tells the printed dynamics apart from how a note is leant on, all within -1..1', () => {
    const plain = piece({ S: { midi: 67, words: text } });
    const loud = piece({ S: { midi: 67, words: text } }, [mark('dynamic', 'S', 0, 'p'), mark('dynamic', 'S', 8, 'ff')]);
    expect(of(loud, 'S').map((n) => n.weight)).toEqual(of(plain, 'S').map((n) => n.weight));
    expect(of(plain, 'S').every((n) => n.loud === undefined)).toBe(true);
    expect(of(loud, 'S')[0].loud).toBeLessThan(-0.4);
    expect(of(loud, 'S')[9].loud).toBe(1);
    for (const n of of(loud, 'S')) for (const v of [n.lead ?? 0, n.weight ?? 0, n.loud ?? 0]) expect(Math.abs(v)).toBeLessThanOrEqual(1);
    expect(of(plain, 'S').at(-1)!.ends).toBe(true);
  });

  it('goes with the timeline only when asked for, as another singing', () => {
    const s = piece({ S: { midi: 67, words: text } });
    const plain = timelineOf(s, 90, 'en');
    const expressive = timelineOf(s, 90, 'en', true);
    expect(plain.parts[0].notes.some((n) => 'sing' in n)).toBe(false);
    expect(expressive.parts[0].notes.every((n) => 'sing' in n)).toBe(true);
    expect(expressive.parts[0].notes.map(({ sing: _, ...n }) => n)).toEqual(plain.parts[0].notes);
    expect(singingKey(expressive, 0)).not.toBe(singingKey(plain, 0));
  });

  it('sets the melody apart at playback, and the bass a little', () => {
    expect(standingOut(0, false)).toBe(1);
    expect(standingOut(0, true)).toBeGreaterThan(1);
    expect(standingOut(0.6, false)).toBeGreaterThan(standingOut(0, true));
    expect(standingOut(1, false)).toBeGreaterThan(standingOut(0.6, false));
    expect(standingOut(1, true)).toBeLessThan(2);
  });
});

describe('a voice whose only dynamics are accents', () => {
  const voices = { T1: { midi: 65, words: text }, T2: { midi: 60, words: text }, B: { midi: 50, words: text } };
  it('goes on at the levels printed for all, not at the accent’s', () => {
    const level = dynamicLevels(piece(voices, [mark('dynamic', 'T1', 2, 'sfp'), mark('dynamic', 'T2', 0, 'p'), mark('dynamic', 'T2', 8, 'f')]));
    expect(level('T1', 10)).toBe(level('T2', 10));
    expect(level('T1', 10)).toBeGreaterThan(1);
  });
  it('but keeps its own where it has any', () => {
    const level = dynamicLevels(piece(voices, [mark('dynamic', 'T1', 0, 'p'), mark('dynamic', 'T1', 2, 'sfz'), mark('dynamic', 'T1', 3, 'p'), mark('dynamic', 'T2', 8, 'f')]));
    expect(level('T1', 10)).toBeLessThan(1);
    expect(level('B', 10)).toBeGreaterThan(1);
  });
});
