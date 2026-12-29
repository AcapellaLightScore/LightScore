import { describe, expect, it } from 'vitest';
import { dynamicLevels } from '../src/dynamics';
import { balanceOf, standingOut } from '../src/balance';
import { playingOf } from '../src/pianist';
import type { NoteEvent, Score, ScoreMark } from '../src/score';
import { singingKey, timelineOf } from '../src/singing';

// The balance (src/balance.ts): what the singing service is told about every note, on small made-up scores.

const text = 'love the morning sun and all the birds that sing for me today my friend'.split(' ');
const doo = Array<string>(15).fill('doo');
function piece(voices: Record<string, { midi: number; words: string[] }>, marks: ScoreMark[] = []): Score {
  const notes: NoteEvent[] = Object.entries(voices).flatMap(([partId, v]) => v.words.map((lyric, i) => ({ partId, midi: v.midi + (i % 3), startBeat: i, durationBeats: 1, lyric, measureNumber: (i >> 2) + 1 })));
  notes.sort((a, b) => a.startBeat - b.startBeat);
  const measures = Array.from({ length: 4 }, (_, i) => ({ number: i + 1, startBeat: i * 4, beats: 4, beatType: 4, fifths: 0 }));
  return { title: '', parts: Object.keys(voices).map((id) => ({ id, name: id })), notes, measures, slurs: [], totalBeats: 16, rehearsalMarks: [], tempo: 100, marks };
}
const mark = (kind: ScoreMark['kind'], partId: string, beat: number, t: string) => ({ kind, partId, beat, text: t }) as ScoreMark;
const of = (s: Score, partId: string) => s.notes.filter((n) => n.partId === partId).map((n) => balanceOf(s).get(n)!);

describe('the balance', () => {
  it('knows who has the melody: surely with text over "doo", less so where all sing alike', () => {
    const leads = (score: Score, partId: string) => score.notes.filter((n) => n.partId === partId).map((n) => playingOf(score).get(n)!.leads);
    const lead = piece({ S: { midi: 70, words: doo }, A: { midi: 62, words: text } });
    expect(leads(lead, 'A').every((x) => x === 1)).toBe(true);
    expect(leads(lead, 'S').every((x) => x === 0)).toBe(true);
    const hymn = piece({ S: { midi: 70, words: text }, A: { midi: 62, words: text } });
    expect(leads(hymn, 'S').every((x) => x > 0.3 && x < 0.8)).toBe(true);
  });

  it('tells how a note is leant on, whatever dynamics are printed (those are set at playback)', () => {
    const plain = piece({ S: { midi: 67, words: text } });
    const loud = piece({ S: { midi: 67, words: text } }, [mark('dynamic', 'S', 0, 'p'), mark('dynamic', 'S', 8, 'ff')]);
    expect(of(loud, 'S')).toEqual(of(plain, 'S'));
    expect(new Set(of(plain, 'S').map((n) => n.weight)).size).toBeGreaterThan(1);
    for (const n of of(plain, 'S')) expect(Math.abs(n.weight ?? 0)).toBeLessThanOrEqual(1);
    expect(of(plain, 'S').at(-1)!.ends).toBe(true);
  });

  it('goes with the timeline only when asked for', () => {
    const s = piece({ S: { midi: 67, words: text } });
    const plain = timelineOf(s, 90, 'en');
    const balanced = timelineOf(s, 90, 'en', true);
    expect(plain.parts[0].notes.some((n) => 'sing' in n)).toBe(false);
    expect(balanced.parts[0].notes.every((n) => 'sing' in n)).toBe(true);
    expect(balanced.parts[0].notes.map(({ sing: _, ...n }) => n)).toEqual(plain.parts[0].notes);
    expect(singingKey(balanced, 0)).not.toBe(singingKey(plain, 0));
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
