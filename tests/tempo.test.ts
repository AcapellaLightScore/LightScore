import { describe, expect, it, vi } from 'vitest';
import { AudioEngine } from '../src/audioEngine';
import { parseMIDI } from '../src/midi';
import { parseMusicXML } from '../src/musicxml';
import { secondsAt, timingFromScore } from '../src/rehearsal/timeline';
import { perMinuteOf, type Score } from '../src/score';
import { singingKey, timelineOf } from '../src/singing';
import { tempoMapOf } from '../src/tempoMap';

const note = '<note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><type>whole</type><lyric><text>la</text></lyric></note>';
const metronome = (unit: string, perMinute: string, sound = '') =>
  `<direction><direction-type><metronome><beat-unit>${unit.replace('.', '')}</beat-unit>${unit.endsWith('.') ? '<beat-unit-dot/>' : ''}<per-minute>${perMinute}</per-minute></metronome></direction-type>${sound}</direction>`;
const words = (text: string) => `<direction><direction-type><words>${text}</words></direction-type></direction>`;
const sound = (bpm: number) => `<sound tempo="${bpm}"/>`;
const xml = (...bars: string[]) =>
  parseMusicXML(`<score-partwise><part-list><score-part id="P1"><part-name>Tenor</part-name></score-part></part-list><part id="P1">${bars
    .map((b, i) => `<measure number="${i + 1}">${i ? '' : '<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>'}${b}</measure>`)
    .join('')}</part></score-partwise>`);
const tempos = (s: Score) => timingFromScore(s).tempos.map((t) => [t.beat, t.bpm]);

describe('tempo changes in the score', () => {
  it('reads marks, with the dot of a compound beat, and a sound of its own', () => {
    expect(tempos(xml(metronome('quarter', '56') + note, metronome('quarter.', '80') + note, sound(90) + note))).toEqual([[0, 56], [4, 120], [8, 90]]);
  });

  it('a range is its middle; what a scan garbled is not believed, nor its reckoning', () => {
    expect(perMinuteOf('ca. 72-76')).toBe(74);
    expect(perMinuteOf('-12-76')).toBe(76);
    expect(perMinuteOf('72,5')).toBe(72.5);
    expect(perMinuteOf('schnell')).toBeNaN();
    const s = xml(note, metronome('quarter', '-12-76', sound(44)) + note);
    expect(s.tempo).toBe(76);
    expect(tempos(s)).toEqual([[0, 76], [4, 76]]);
    expect(tempos(xml(metronome('quarter', '72-76', sound(74)) + note))).toEqual([[0, 74]]);
  });

  it('"Tempo I" goes back to the start\'s', () => {
    expect(tempos(xml(metronome('quarter', '60') + note, metronome('quarter', '120') + note, words('Tempo I') + note))).toEqual([[0, 60], [4, 120], [8, 60]]);
    expect(tempos(xml(metronome('quarter', '60') + note, words('Tempo di Valse') + note))).toEqual([[0, 60]]);
  });

  it('a repeat goes back to the tempo written where it begins', () => {
    const back = '<barline location="right"><repeat direction="backward"/></barline>';
    const s = xml(metronome('quarter', '60') + note, metronome('quarter', '120') + note + back, note);
    expect(s.measures.map((m) => m.number)).toEqual([1, 2, 1, 2, 3]);
    expect(tempos(s)).toEqual([[0, 60], [4, 120], [8, 60], [12, 120]]);
  });

  it('reads the tempo changes of a MIDI file', () => {
    const track = [0, 0xff, 0x51, 3, 0x0f, 0x42, 0x40, 0, 0x90, 60, 80, 96, 0x80, 60, 0, 0, 0xff, 0x51, 3, 0x07, 0xa1, 0x20, 0, 0x90, 62, 80, 96, 0x80, 62, 0, 0, 0xff, 0x2f, 0];
    const s = parseMIDI(new Uint8Array([0x4d, 0x54, 0x68, 0x64, 0, 0, 0, 6, 0, 0, 0, 1, 0, 96, 0x4d, 0x54, 0x72, 0x6b, 0, 0, 0, track.length, ...track]).buffer);
    expect(s.tempo).toBe(60);
    expect(tempos(s)).toEqual([[0, 60], [1, 120]]);
  });
});

describe('tempo map', () => {
  const s = xml(metronome('quarter', '60') + note, metronome('quarter', '120') + note, note);
  const map = tempoMapOf(s);

  it('agrees with the rehearsals, scales as a whole, and goes both ways', () => {
    for (const beat of [0, 1, 4, 5.5, 8, 12]) {
      expect(map.seconds(beat, 60)).toBeCloseTo(secondsAt(beat, timingFromScore(s)), 9);
      expect(map.seconds(beat, 30)).toBeCloseTo(2 * map.seconds(beat, 60), 9);
      expect(map.beat(map.seconds(beat, 47), 47)).toBeCloseTo(beat, 9);
    }
    expect(map.seconds(-1, 60)).toBe(-1);
    expect([map.secPerBeat(3.9, 60), map.secPerBeat(4, 60)]).toEqual([1, 0.5]);
  });

  it('sends the singing the length its notes sound; a piece in one tempo is asked for as before', () => {
    expect(timelineOf(s, 60).parts[0].notes.map((n) => [n.start, n.dur])).toEqual([[0, 4], [4, 2], [6, 2]]);
    const steady = xml(metronome('quarter', '60') + note, note);
    expect(timelineOf(steady, 60).parts[0].notes.map((n) => [n.start, n.dur])).toEqual([[0, 4], [4, 4]]);
    expect(singingKey(timelineOf(s, 60), 0)).not.toBe(singingKey(timelineOf(steady, 60), 0));
  });

  it('plays the notes, clicks and count-in by it', () => {
    const engine = Object.create(AudioEngine.prototype) as AudioEngine;
    const played = vi.fn((..._a: unknown[]) => ({ sources: [], gain: {}, until: 1e9 }));
    const ctx = { currentTime: 10, state: 'running', baseLatency: 0, outputLatency: 0 };
    Object.assign(engine, { ctx, score: s, partGains: new Map([['P1', {}]]), stemGains: new Map(), stemInputs: new Map(), laidSegments: new Set(), alongGains: new Map(), scheduledVoices: [], beatMarkers: [], idleTimer: null, lightOffsetSec: 0, playNote: played, loadPiano: () => {}, dynamicLevel: () => 1, metronomeEnabled: false, layToken: 0, stems: null });
    engine.play(0, 60, 0);
    const at = 10.06;
    expect(engine.secondsPerBeatAt(2)).toBeCloseTo(1);
    expect(engine.secondsPerBeatAt(6)).toBeCloseTo(0.5);
    for (let i = 0; i < 40; i++) {
      ctx.currentTime += 0.2;
      engine.tick();
    }
    expect(played.mock.calls.map((c) => [Number(((c[1] as number) - at).toFixed(4)), Number((c[2] as number).toFixed(4))])).toEqual([[0, 4], [4, 2], [6, 2]]);
    expect(engine.beatAtContextTime(at + 3)).toBeCloseTo(3);
    expect(engine.beatAtContextTime(at + 5)).toBeCloseTo(6);
    expect(engine.contextTimeAtBeat(8)! - at).toBeCloseTo(6);
    expect(engine.getBpm()).toBeCloseTo(60); // the chosen tempo is the start's
  });
});
