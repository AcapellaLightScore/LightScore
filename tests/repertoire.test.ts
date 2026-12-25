import { describe, expect, it } from 'vitest';
import { coverBox, strandsFromScore } from '../src/strands';
import { composerName, composerOrder, voicing } from '../src/pieceFacts';
import type { Score } from '../src/score';

describe('what a booklet says about its piece', () => {
  it('names the composer as a cover prints it', () => {
    expect(composerName('Anton Bruckner')).toBe('Anton Bruckner');
    expect(composerName(' W. A. Mozart (1756-1791) ')).toBe('W. A. Mozart');
    expect(composerName('Johannes Brahms, 1833–1897')).toBe('Johannes Brahms');
    expect(composerName('Musik: Vince Clarke\nText: jemand')).toBe('Vince Clarke');
    expect(composerName('Music by Ola Gjeilo (*1978)')).toBe('Ola Gjeilo');
    expect(composerName('Arr. James Erb')).toBe('Arr. James Erb');
  });
  it('leaves the place empty where nobody is named', () => {
    for (const nobody of [undefined, null, '', '  ', 'Composer', 'Komponist', 'Composer / arranger', 'Music21']) expect(composerName(nobody)).toBe('');
  });
  it('sorts composers by their last name', () => {
    const names = ['Johannes Brahms', 'J. S. Bach', 'Zoltán Kodály', 'Bach, Johann Christian'];
    expect([...names].sort((a, b) => composerOrder(a).localeCompare(composerOrder(b), 'de'))).toEqual(['J. S. Bach', 'Bach, Johann Christian', 'Johannes Brahms', 'Zoltán Kodály']);
  });
  it('writes the voices as a choral edition does', () => {
    expect(voicing(['Sopran', 'Alt', 'Tenor', 'Bass'])).toBe('SATB');
    expect(voicing(['Soprano 1', 'Soprano 2', 'Mezzo', 'Alto', 'Tenor I', 'Baritone', 'Bass'])).toBe('SSMATBB');
    expect(voicing(['1. Sopran', '2. Sopran', 'Alt'])).toBe('SSA');
    expect(voicing(['Sopran / Alt', 'Tenor / Bass'])).toBe('SATB');
    expect(voicing(['S', 'A', 'T', 'B'])).toBe('SATB');
  });
  it('does not take an instrument or a singer for a voice', () => {
    for (const names of [[], ['Klavier'], ['Sopran', 'Klavier'], ['Stimme 1', 'Stimme 2'], ['Bassgitarre'], ['Anna', 'Tim'], ['Altsaxophon'], ['Solo']]) expect(voicing(names)).toBe('');
  });
});

const score = (notes: [string, number, number, number][], totalBeats: number): Score =>
  ({
    title: '',
    parts: [...new Set(notes.map(([p]) => p))].map((id) => ({ id, name: id })),
    notes: notes.map(([partId, startBeat, durationBeats, midi]) => ({ partId, startBeat, durationBeats, midi })),
    measures: [],
    totalBeats,
  }) as unknown as Score;

describe('the voices on the cover', () => {
  it('stop where a voice rests, but not for a breath', () => {
    const { voices } = strandsFromScore(score([['A', 0, 40, 60], ['A', 41, 9, 62], ['A', 80, 20, 64]], 100));
    const sings = (beat: number) => voices[0].sings[Math.round(beat * 1.5)];
    expect([sings(10), sings(40.6), sings(45), sings(65), sings(90)]).toEqual([true, true, true, false, true]);
  });
  it('lie as high as they sing', () => {
    const { voices, lo, hi } = strandsFromScore(score([['A', 0, 8, 72], ['B', 0, 8, 48]], 8));
    expect(voices.map((v) => v.pitch[70])).toEqual([72, 48]);
    expect([lo, hi]).toEqual([47, 73]);
  });
  it('stand at the same place on every cover, unless a long title needs the room', () => {
    expect(coverBox(180, 252, 60).y).toBe(coverBox(180, 252, 90).y);
    expect(coverBox(180, 252, 130).y).toBe(144);
    expect(coverBox(180, 252, 400).h).toBeGreaterThan(30);
  });
});
