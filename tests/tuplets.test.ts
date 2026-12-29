import { beforeAll, describe, expect, it, vi } from 'vitest';
import { parseMusicXML } from '../src/musicxml';
import type { NoteEvent } from '../src/score';
import { guessTriplets, restsInTuplets } from '../src/tuplets';

const DIVISIONS = 60;
interface Spec { beats: number; type: string; dot?: boolean; of?: [number, number]; mark?: 'start' | 'stop'; none?: boolean; rest?: boolean; tie?: 'start' | 'stop'; chord?: boolean; extra?: string }
const note = (s: Spec) =>
  `<note>${s.chord ? '<chord/>' : ''}${s.rest ? '<rest/>' : `<pitch><step>${s.chord ? 'E' : 'C'}</step><octave>5</octave></pitch>`}<duration>${s.beats * DIVISIONS}</duration>${s.tie ? `<tie type="${s.tie}"/>` : ''}<voice>1</voice><type>${s.type}</type>${s.dot ? '<dot/>' : ''}` +
  `${s.of ? `<time-modification><actual-notes>${s.of[0]}</actual-notes><normal-notes>${s.of[1]}</normal-notes></time-modification>` : ''}` +
  `<notations>${s.mark ? `<tuplet type="${s.mark}"${s.none ? ' show-number="none"' : ''}/>` : ''}${s.extra ?? ''}</notations></note>`;
const score = (...bars: Spec[][]) =>
  parseMusicXML(
    `<score-partwise><part-list><score-part id="P"><part-name>P</part-name></score-part></part-list><part id="P">${bars
      .map((bar, i) => `<measure number="${i + 1}">${i ? '' : `<attributes><divisions>${DIVISIONS}</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>`}${bar.map(note).join('')}</measure>`)
      .join('')}</part></score-partwise>`,
  );
/** Per written note: what it looks like, and its tuplet as "number: from to" in beats. */
const figures = (notes: NoteEvent[]) =>
  notes.map((n) =>
    (n.figures ?? []).map((f, k) => {
      const at = n.startBeat + (n.tieSegments ?? []).slice(0, k).reduce((a, b) => a + b, 0);
      const t = f?.tuplet;
      return f && `${+f.beats.toFixed(4)}${t ? ` ${t.count}${t.silent ? '-' : ''}: ${+(at + t.from).toFixed(3)} ${+(at + t.from + t.beats).toFixed(3)}` : ''}`;
    }),
  );
const eighth: Spec = { beats: 1 / 3, type: 'eighth', of: [3, 2] };
const quarter: Spec = { beats: 2 / 3, type: 'quarter', of: [3, 2] };
const plain = (beats: number, type: string): Spec => ({ beats, type });

beforeAll(async () => {
  const { JSDOM } = await import('jsdom');
  vi.stubGlobal('DOMParser', new JSDOM('').window.DOMParser);
});

describe('tuplets as the file writes them', () => {
  it('an eighth of a triplet looks like an eighth, and still sounds a third of a beat', () => {
    const { notes } = score([plain(1, 'quarter'), { ...eighth, mark: 'start' }, eighth, { ...eighth, mark: 'stop' }, plain(2, 'half')]);
    expect(figures(notes)).toEqual([[], ['0.5 3: 1 2'], ['0.5 3: 1 2'], ['0.5 3: 1 2'], []]);
    expect(notes[2].durationBeats).toBeCloseTo(1 / 3);
    expect(notes[2].startBeat).toBeCloseTo(4 / 3);
  });

  it('without the file marking where they begin and end: as many as fill the plain notes they stand for', () => {
    const six: Spec = { beats: 1 / 6, type: '16th', of: [6, 4] };
    const five: Spec = { beats: 0.2, type: '16th', of: [5, 4] };
    const { notes } = score(
      [quarter, eighth, eighth, eighth, eighth, quarter, quarter, quarter].slice(0, 5).concat([quarter, quarter, quarter]),
      [six, six, six, six, six, six, five, five, five, five, five, { beats: 0.5, type: 'eighth', dot: true, of: [3, 2] }, { beats: 1 / 6, type: '16th', of: [3, 2] }, eighth, plain(1, 'quarter')],
    );
    const all = figures(notes).flat();
    expect(all.slice(0, 8)).toEqual(['1 3: 0 1', '0.5 3: 0 1', '0.5 3: 1 2', '0.5 3: 1 2', '0.5 3: 1 2', '1 3: 2 4', '1 3: 2 4', '1 3: 2 4']);
    expect(all.slice(8)).toEqual([...Array(6).fill('0.25 6: 4 5'), ...Array(5).fill('0.25 5: 5 6'), '0.75 3: 6 7', '0.25 3: 6 7', '0.5 3: 6 7']);
  });

  it('rests, chords and ties belong to it; a number the file leaves out stays out', () => {
    const { notes } = score([
      { ...eighth, rest: true, mark: 'start' }, eighth, { ...eighth, chord: true }, { ...eighth, mark: 'stop' },
      { ...eighth, mark: 'start', none: true }, eighth, { ...eighth, mark: 'stop', tie: 'start' },
      { ...eighth, mark: 'start', tie: 'stop' }, eighth, { ...eighth, mark: 'stop' }, plain(1, 'quarter'),
    ]);
    const all = figures(notes);
    expect(all.slice(0, 3)).toEqual(Array(3).fill(['0.5 3: 0 1']));
    expect(all[3]).toEqual(['0.5 3-: 1 2']);
    expect(all[5]).toEqual(['0.5 3-: 1 2', '0.5 3: 2 3']); // two written notes, tied over from one triplet to the next
    expect(notes[5].durationBeats).toBeCloseTo(2 / 3);
  });

  it('a start without its stop does not take in the rest of the bar, and a tremolo is no tuplet', () => {
    const { notes } = score([{ ...eighth, mark: 'start' }, eighth, eighth, eighth, eighth, eighth, plain(2, 'half')]);
    expect(figures(notes).flat()).toEqual([...Array(3).fill('0.5 3: 0 1'), ...Array(3).fill('0.5 3: 1 2')]);
    const tremolo: Spec = { beats: 1, type: 'half', of: [2, 1], extra: '<ornaments><tremolo type="start">3</tremolo></ornaments>' };
    expect(figures(score([tremolo, { ...tremolo, extra: tremolo.extra!.replace('start', 'stop') }, plain(2, 'half')]).notes).flat()).toEqual([]);
  });

  it('comes again with a repeat, and plain bars carry nothing', () => {
    const { notes } = score([plain(4, 'whole')], [{ ...eighth, mark: 'start' }, eighth, { ...eighth, mark: 'stop', extra: '' }, plain(3, 'half')]);
    expect(notes[0].figures).toBeUndefined();
    const xml = `<score-partwise><part-list><score-part id="P"><part-name>P</part-name></score-part></part-list><part id="P"><measure number="1"><attributes><divisions>${DIVISIONS}</divisions><time><beats>1</beats><beat-type>4</beat-type></time></attributes>${[eighth, eighth, eighth].map(note).join('')}<barline><repeat direction="backward"/></barline></measure></part></score-partwise>`;
    expect(figures(parseMusicXML(xml).notes).flat()).toEqual([...Array(3).fill('0.5 3: 0 1'), ...Array(3).fill('0.5 3: 1 2')]);
  });

  it('a voice that overfills its bar is fitted into it and keeps its written values', () => {
    const bar = (specs: Spec[]) => `<measure number="1"><attributes><divisions>${DIVISIONS}</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>${specs.map(note).join('')}</measure>`;
    const over = [...Array(3).fill(plain(0.5, 'eighth')), plain(1, 'quarter'), plain(2, 'half')];
    const { notes } = parseMusicXML(`<score-partwise><part-list><score-part id="A"><part-name>A</part-name></score-part><score-part id="B"><part-name>B</part-name></score-part></part-list><part id="A">${bar(over)}</part><part id="B">${bar([plain(4, 'whole')])}</part></score-partwise>`);
    const a = notes.filter((n) => n.partId === 'A');
    expect(figures(a).flat()).toEqual(['0.5', '0.5', '0.5', '1', '2']);
    expect(a[4].startBeat + a[4].durationBeats).toBeCloseTo(4);
    expect(notes.find((n) => n.partId === 'B')!.figures).toBeUndefined();
  });
});

const played = (startBeat: number, durationBeats: number) => ({ partId: 'P', midi: 60, startBeat, durationBeats }) as NoteEvent;
const bars = [0, 4].map((startBeat, i) => ({ number: i + 1, startBeat, beats: 4, beatType: 4, fifths: 0 }));

describe('tuplets no file names', () => {
  it('finds a MIDI file’s triplets by their length and place', () => {
    const notes = [played(0, 1), played(1, 1 / 3), played(4 / 3, 1 / 3), played(5 / 3, 1 / 3), played(2, 2 / 3), played(8 / 3, 1 / 3), played(3, 0.5), played(4, 2 / 3), played(14 / 3, 2 / 3), played(16 / 3, 2 / 3), played(6, 1 / 6)];
    const found = guessTriplets(notes, bars);
    const as = notes.map((n) => {
      const f = found.get(n);
      return f && `${+f.beats.toFixed(3)}: ${+(n.startBeat + f.tuplet!.from).toFixed(3)} ${f.tuplet!.beats}`;
    });
    expect(as).toEqual([undefined, '0.5: 1 1', '0.5: 1 1', '0.5: 1 1', '1: 2 1', '0.5: 2 1', undefined, '1: 4 2', '1: 4 2', '1: 4 2', '0.25: 6 0.5']);
  });

  it('leaves freely played notes and those the file names alone', () => {
    const named = { ...played(1, 1 / 3), figures: [{ beats: 0.5 }] };
    expect(guessTriplets([played(0.02, 1 / 3), played(0.5, 0.31), named], bars).size).toBe(0);
  });
});

describe('rests', () => {
  it('are cut at a tuplet’s ends and look longer within it', () => {
    const triplet = { startBeat: 1, beats: 1, stretch: 1.5 };
    expect(restsInTuplets([{ startBeat: 0, durationBeats: 4 / 3 }, { startBeat: 5 / 3, durationBeats: 7 / 3 }], [triplet])).toEqual([
      { startBeat: 0, durationBeats: 1 },
      { startBeat: 1, durationBeats: expect.closeTo(1 / 3), stretch: 1.5 },
      { startBeat: 5 / 3, durationBeats: expect.closeTo(1 / 3), stretch: 1.5 },
      { startBeat: 2, durationBeats: expect.closeTo(2) },
    ]);
  });
});
