import { describe, expect, it } from 'vitest';
import { parseMusicXML } from '../src/musicxml';
import { heldFor, playingOf, soundSyllables, strengthOf } from '../src/pianist';
import { recordingsFor } from '../src/pianoSamples';
import type { NoteEvent, Score } from '../src/score';
import { printsSwing, swingMap, swingScore, swingZones } from '../src/swing';

// The pianist (src/pianist.ts): the rules the grand piano plays by, on small made-up scores.

type Written = { midi: number; beats?: number; lyric?: string; join?: boolean; articulations?: NoteEvent['articulations'] };
function piece(voices: Record<string, Written[]>, more: Partial<Score> = {}): Score {
  const notes: NoteEvent[] = [];
  let total = 0;
  for (const [partId, line] of Object.entries(voices)) {
    let beat = 0;
    for (const n of line) {
      const durationBeats = n.beats ?? 1;
      if (n.midi) notes.push({ partId, midi: n.midi, startBeat: beat, durationBeats, lyric: n.lyric, lyricJoin: n.join, articulations: n.articulations, measureNumber: Math.floor(beat / 4) + 1 });
      beat += durationBeats;
    }
    total = Math.max(total, beat);
  }
  notes.sort((a, b) => a.startBeat - b.startBeat);
  const measures = Array.from({ length: Math.ceil(total / 4) }, (_, i) => ({ number: i + 1, startBeat: i * 4, beats: 4, beatType: 4, fifths: 0 }));
  return { title: '', parts: Object.keys(voices).map((id) => ({ id, name: id })), notes, measures, slurs: [], totalBeats: total, rehearsalMarks: [], tempo: 100, ...more };
}
const line = (text: string, midi: number, beats = 1): Written[] => text.split(' ').map((w, i) => ({ midi: midi + (i % 3), beats, lyric: w.replace(/-$/, ''), join: w.endsWith('-') }));
const strengths = (s: Score, partId: string) => {
  const touches = playingOf(s);
  return s.notes.filter((n) => n.partId === partId).map((n) => strengthOf(touches.get(n)!));
};
const mean = (list: number[]) => list.reduce((a, b) => a + b, 0) / list.length;
const text = 'love the morning sun and all the birds that sing for me today my friend';
const doo = Array(15).fill('doo').join(' ');

describe('the pianist', () => {
  it('plays a piece the same way every time, never late or early by more than a hair', () => {
    const s = piece({ S: line(text, 67), A: line(text, 60) });
    const a = playingOf(s);
    const b = playingOf(s);
    expect([...a.values()]).toEqual([...b.values()]);
    for (const t of a.values()) {
      expect(Math.abs(t.shift)).toBeLessThan(0.025);
      expect(strengthOf(t)).toBeGreaterThanOrEqual(16);
      expect(strengthOf(t)).toBeLessThanOrEqual(118);
    }
  });

  it('brings the voice with the text forward, wherever it lies', () => {
    const s = piece({ S: line(doo, 70), A: line(text, 62), T: line(doo, 55) });
    expect(mean(strengths(s, 'A'))).toBeGreaterThan(mean(strengths(s, 'S')) + 8);
    expect(mean(strengths(s, 'A'))).toBeGreaterThan(mean(strengths(s, 'T')) + 3); // the bass carries
  });

  it('follows "Mel." in the score rather than its own guess', () => {
    const mel = (partId: string, beat: number) => ({ kind: 'words' as const, partId, beat, text: 'Mel.' });
    const voices = { S: line(text, 70), A: line(text, 60), T: line(text, 52) };
    const s = piece(voices, { marks: [mel('A', 0), mel('T', 8)] });
    const first = (id: string, from: number, to: number) => {
      const touches = playingOf(s);
      return mean(s.notes.filter((n) => n.partId === id && n.startBeat >= from && n.startBeat < to).map((n) => touches.get(n)!.balance));
    };
    expect(first('A', 0, 7)).toBeGreaterThan(first('S', 0, 7));
    expect(first('T', 8, 15)).toBeGreaterThan(first('A', 8, 15));
  });

  it('plays a voice someone practises as the leading one', () => {
    const s = piece({ S: line(text, 70), A: line(text, 60) });
    const touches = playingOf(s);
    for (const n of s.notes) {
      const t = touches.get(n)!;
      expect(strengthOf(t, true)).toBeGreaterThanOrEqual(strengthOf(t));
      if (n.partId === 'A') expect(strengthOf(t, true)).toBeGreaterThan(strengthOf(t) + 5);
    }
  });

  it('follows printed dynamics, accents and articulations', () => {
    const plain = piece({ S: line(text, 67) });
    const mark = (beat: number, t: string) => ({ kind: 'dynamic' as const, partId: 'S', beat, text: t });
    const loud = piece({ S: line(text, 67) }, { marks: [mark(0, 'p'), mark(8, 'f')] });
    const [a, b] = [strengths(plain, 'S'), strengths(loud, 'S')];
    expect(mean(b.slice(0, 8))).toBeLessThan(mean(a.slice(0, 8)) - 8);
    expect(mean(b.slice(8))).toBeGreaterThan(mean(a.slice(8)) + 8);

    const written = line(text, 67);
    written[5].articulations = ['accent'];
    written[6].articulations = ['staccato'];
    const s = piece({ S: written });
    expect(strengths(s, 'S')[5]).toBeCloseTo(a[5] + 11, 5);
    const touches = playingOf(s);
    expect(heldFor(touches.get(s.notes[6])!, 0.6)).toBeCloseTo(0.27);
    expect(heldFor(touches.get(s.notes[1])!, 0.6)).toBeGreaterThan(0.6);
  });

  it('holds every note for a moment at least, and none much longer than written', () => {
    const s = piece({ S: line('doo ba bap dm the sun, is up', 67, 0.25) });
    for (const t of playingOf(s).values()) {
      for (const seconds of [0.02, 0.1, 0.6, 3]) {
        expect(heldFor(t, seconds)).toBeGreaterThan(0.019);
        expect(heldFor(t, seconds)).toBeLessThanOrEqual(seconds + 0.071);
      }
    }
  });

  it('tells sounds from words by their neighbours', () => {
    const sounds = (words: string) => {
      const s = piece({ S: line(words, 60) });
      const set = soundSyllables(s.notes);
      return s.notes.filter((n) => set.has(n)).map((n) => n.lyric);
    };
    expect(sounds('du du du dip du du')).toHaveLength(6);
    expect(sounds('hast du den Mond ge- sehn mein Kind')).toEqual([]);
    expect(sounds('la la la la la')).toHaveLength(5);
    expect(sounds('no no with my heart')).toEqual([]);
  });

  it('manages empty, single and odd scores', () => {
    expect(playingOf(piece({})).size).toBe(0);
    expect(playingOf(piece({ S: [{ midi: 60 }] })).size).toBe(1);
    const odd = piece({ S: [{ midi: 60 }, { midi: 62 }] }, { measures: [] });
    odd.notes.push({ partId: 'S', midi: 60, startBeat: NaN, durationBeats: 1, measureNumber: 1 });
    expect([...playingOf(odd).values()].every((t) => Number.isFinite(t.shape + t.balance + t.shift))).toBe(true);
  });

  it('gives drums the weight of their place in the bar', () => {
    const s = piece({ S: line(text, 67) });
    s.parts.push({ id: 'D', name: 'Drums' });
    for (const startBeat of [0, 0.5, 1]) s.notes.push({ partId: 'D', midi: 72, startBeat, durationBeats: 0.5, unpitched: true, measureNumber: 1 });
    const touches = playingOf(s);
    const [one, and, two] = s.notes.filter((n) => n.unpitched).map((n) => touches.get(n)!.shape);
    expect(two).toBeGreaterThan(one);
    expect(one).toBeGreaterThan(and);
  });
});

describe('the recordings a piece needs', () => {
  it('are each pitch once first, then the other strengths, and never too many', () => {
    const list = recordingsFor([{ midi: 60, strength: 64 }, { midi: 61, strength: 64 }, { midi: 60, strength: 110 }, { midi: 72, strength: 50 }]);
    expect(list).toEqual(['v8/60', 'v6/72', 'v14/60']);
    const all = Array.from({ length: 60 }, (_, i) => [45, 64, 80, 95, 115].map((strength) => ({ midi: 36 + i, strength }))).flat();
    const many = recordingsFor(all);
    expect(many.length).toBeLessThanOrEqual(48);
    expect(new Set(many.map((k) => k.split('/')[1])).size).toBe(21);
  });
});

describe('printed swing', () => {
  const eighths = '<note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration></note>'.repeat(8);
  const says = (words: string, swing = '') => `<direction><direction-type><words>${words}</words></direction-type>${swing && `<sound><swing>${swing}</swing></sound>`}</direction>`;
  const xml = (...bars: string[]) => parseMusicXML(`<score-partwise><part-list><score-part id="P1"><part-name>Tenor</part-name></score-part></part-list><part id="P1">${bars
    .map((b, i) => `<measure number="${i + 1}">${i ? '' : '<attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>'}${b}</measure>`).join('')}</part></score-partwise>`);

  it('swings from "Swing" to "Straight", as printed, without being chosen', () => {
    const s = xml(eighths, says('Swing feel') + eighths, says('Straight') + eighths);
    expect(printsSwing(s)).toBe(true);
    const at = swingMap(s, swingZones(s, false));
    expect([at(0.5), at(8.5)]).toEqual([0.5, 8.5]);
    expect(at(4.5)).toBeCloseTo(4 + 2 / 3);
    expect(at(8)).toBe(8);
    expect(swingScore(s, swingZones(s, false)).notes.map((n) => n.startBeat).every((b, i, l) => !i || b > l[i - 1])).toBe(true);
  });

  it('takes the ratio and the sixteenths from the file where it says them', () => {
    const s = xml(says('Swing 16ths', '<first>5</first><second>3</second><swing-type>16th</swing-type>') + eighths);
    const at = swingMap(s, swingZones(s, false));
    expect(at(0.25)).toBeCloseTo(0.3125);
    expect(at(0.5)).toBe(0.5);
  });

  it('is not a song about swinging, and otherwise the choice made for the song', () => {
    for (const words of ['Swing low', 'Straight tone', 'even softer', 'no swing']) expect(printsSwing(xml(says(words) + eighths))).toBe(false);
    const s = xml(eighths);
    expect(swingZones(s, false)).toEqual([]);
    expect(swingMap(s, swingZones(s, true))(0.5)).toBeCloseTo(2 / 3);
  });

  it('is again as printed after a jump back', () => {
    const repeat = '<barline location="right"><repeat direction="backward"/></barline>';
    const s = xml(eighths, says('Swing') + eighths + repeat);
    const at = swingMap(s, swingZones(s, false));
    expect([at(0.5), at(8.5)]).toEqual([0.5, 8.5]);
    expect(at(12.5)).toBeCloseTo(12 + 2 / 3);
  });

  it('reads printed articulations', () => {
    const s = xml('<note><pitch><step>C</step><octave>4</octave></pitch><duration>16</duration><notations><articulations><accent/><staccato/><scoop/></articulations></notations></note>');
    expect(s.notes[0].articulations).toEqual(['accent', 'staccato']);
  });
});
