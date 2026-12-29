import { describe, expect, it } from 'vitest';
import type { NoteEvent, Score } from '../src/score';
import { singersOf } from '../src/singers';
import { stemGatePlan, timelineOf } from '../src/singing';

// A voice that divides (src/singers.ts), on small made-up staves: [beat, length, pitch, words, voice]; "-" at the end: the word goes on.
type Row = [number, number, number, string?, string?];
const notes = (rows: Row[]): NoteEvent[] => rows.map(([startBeat, durationBeats, midi, text, voice = '1']) => ({
  partId: 'T', midi, startBeat, durationBeats, voice, measureNumber: 1, ...(text ? { lyric: text.replace(/-$/, ''), lyricJoin: text.endsWith('-') } : {}),
}));
const sung = (rows: Row[]) => singersOf(notes(rows)).map((line) => line.map((s) => `${s.note.startBeat}:${s.note.midi}${s.lyric ? ` ${s.lyric}${s.join ? '-' : ''}` : ''}`));

describe('who sings what where a voice divides', () => {
  it('one singer where it does not', () => {
    expect(sung([[0, 1, 60, 'the'], [1, 1, 62, 'morn-'], [2, 1, 64, 'ing']])).toEqual([['0:60 the', '1:62 morn-', '2:64 ing']]);
  });

  it('a chord: the upper note first, both on its words', () => {
    expect(sung([[0, 1, 60, 'sun'], [2, 1, 64, 'and'], [2, 1, 60], [3, 1, 65, 'moon'], [3, 1, 62]])).toEqual([
      ['0:60 sun', '2:64 and', '3:65 moon'],
      ['2:60 and', '3:62 moon'],
    ]);
  });

  it('stems up and down: each its own rhythm and words', () => {
    expect(sung([[0, 1, 67, 'love', '1'], [1, 1, 69, 'me', '1'], [2, 2, 67, 'now', '1'], [0, 3.5, 55, 'ooh', '2']])).toEqual([
      ['0:67 love', '1:69 me', '2:67 now'],
      ['0:55 ooh'],
    ]);
  });

  it('inside a word the second sings all of it along, not half', () => {
    expect(sung([[0, 1, 60, 'hal-'], [1, 1, 64, 'le-'], [1, 1, 60], [2, 1, 62, 'lu-'], [3, 1, 60, 'ja'], [4, 1, 60, 'and']])[1]).toEqual(['0:60 hal-', '1:60 le-', '2:62 lu-', '3:60 ja']);
  });

  it('coming in without words, on the syllable being held', () => {
    expect(sung([[0, 4, 67, 'glow', '1'], [2, 2, 60, undefined, '2']])[1]).toEqual(['2:60 glow']);
  });

  it('a grace note and a unison need no second singer', () => {
    expect(sung([[0, 1, 60, 'oh'], [0.75, 0.25, 62], [1, 1, 64, 'my']])).toHaveLength(1);
    expect(sung([[0, 1, 60, 'oh', '1'], [0, 1, 60, 'oh', '2']])).toHaveLength(1);
  });

  it('without words (an instrument) it stays as it was', () => {
    expect(singersOf(notes([[0, 1, 60], [0, 1, 64]]))).toHaveLength(1);
  });

  it('no note is lost, and nobody has two at once', () => {
    const rows: Row[] = [[0, 2, 72, 'a'], [0, 2, 67], [0, 2, 64], [1, 3, 48, 'b', '2'], [2, 1, 71, 'c'], [3, 1, 69, 'd'], [3, 1, 65], [5, 1, 60, 'e']];
    const lines = singersOf(notes(rows));
    for (const [at, , midi] of rows) expect(lines.some((l) => l.some((s) => s.note.startBeat === at && s.note.midi === midi))).toBe(true);
    for (const l of lines) l.slice(1).forEach((s, i) => expect(s.note.startBeat).toBeGreaterThanOrEqual(l[i].note.startBeat + l[i].note.durationBeats));
  });
});

describe('a divided voice sung', () => {
  const score = (rows: Row[]): Score => ({ title: '', parts: [{ id: 'T', name: 'Tenor' }], notes: notes(rows), measures: [{ number: 1, startBeat: 0, beats: 8, beatType: 4, fifths: 0 }], slurs: [], totalBeats: 8, rehearsalMarks: [], tempo: 60 });
  it('asks for a part per singer, the further ones as of the first', () => {
    const parts = timelineOf(score([[0, 1, 64, 'sun'], [0, 1, 60]]), 60, 'en', true).parts;
    expect(parts.map((p) => [p.id, p.of, p.name, p.notes.map((n) => [n.midi, n.lyric])])).toEqual([['T', undefined, 'Tenor', [[64, 'sun']]], ['T~2', 'T', 'Tenor', [[60, 'sun']]]]);
  });
  it('makes no break into a note another one holds', () => {
    const s = score([[0, 4, 55, 'ooh', '2'], [0, 1, 67, 'oh', '1'], [1, 1, 69, 'oh', '1'], [2, 2, 67, 'oh', '1'], [4, 1, 67, 'oh', '1'], [4, 1, 60, 'oh', '2']]);
    const plan = stemGatePlan(s, 'T', (b) => b);
    expect(plan.dips.map((d) => d.at)).toEqual([4]);
    expect(plan.open).toHaveLength(1);
  });
});
