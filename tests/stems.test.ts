import { describe, expect, it, vi } from 'vitest';
import { AudioEngine } from '../src/audioEngine';
import type { StemSegment, Stems } from '../src/singing';

// The sung voices arrive phrase by phrase (the render service sings them in the order of the music):
// each phrase is laid where it belongs, a late one joins where the music is, and the playback is
// not laid anew for them -- only when a voice joins whose stand-in notes have to make way.
function engine() {
  const e = Object.create(AudioEngine.prototype) as AudioEngine;
  const starts: { buffer: unknown; at: number; into: number }[] = [];
  const param = () => ({ value: 0, setValueAtTime() {}, linearRampToValueAtTime() {}, setTargetAtTime() {}, cancelAndHoldAtTime() {} });
  const ctx = {
    currentTime: 9,
    createGain: () => ({ gain: param(), connect() { return this; } }),
    createBufferSource: () => {
      const source = { buffer: null as unknown, connect() { return this; }, start: (at: number, into: number) => starts.push({ buffer: source.buffer, at, into }), stop() {} };
      return source;
    },
  };
  const play = vi.fn();
  Object.assign(e, {
    ctx, score: { parts: [], notes: [] }, sound: 'sung', canonical: null, playing: true, waiting: false, secPerBeat: 0.5, lastTranspose: 0,
    playStartCtxTime: 10, playStartBeat: 0, partGains: new Map([['a', {}], ['b', {}]]), stems: null,
    stemGains: new Map(), stemInputs: new Map(), laidSegments: new Set(), scheduledVoices: [],
    dynamicLevel: () => 1, stemGate: (_id: string, gain: unknown) => gain, isCountingIn: () => false,
    scheduledBeat: () => 0, play,
  });
  return { e, ctx, starts, play };
}
const seg = (start: number, seconds = 2): StemSegment => ({ start, buffer: { duration: seconds } as AudioBuffer });
const stems = (parts: Record<string, StemSegment[]>, bpm = 120): Stems =>
  ({ offsetSec: 0.4, bpm, transpose: 0, segments: new Map(Object.entries(parts)) });

describe('sung phrases', () => {
  it('are laid where they belong, and more of them join without laying the playback anew', () => {
    const { e, ctx, starts, play } = engine();
    const first = seg(0), second = seg(4), third = seg(6.5);
    (e as unknown as { stems: Stems }).stems = stems({ a: [first] });
    (e as unknown as { layStems(): void }).layStems();
    expect(starts).toHaveLength(1);
    expect(starts[0].buffer).toBe(first.buffer);
    expect(starts[0].at).toBeCloseTo(10);
    expect(starts[0].into).toBeCloseTo(0.4);                                      // beat 0 is 0.4 s in
    e.setStems(stems({ a: [first, second] }));
    expect(play).not.toHaveBeenCalled();
    expect(starts[1].buffer).toBe(second.buffer);
    expect(starts[1].at).toBeCloseTo(13.6);
    expect(starts[1].into).toBeCloseTo(0);
    ctx.currentTime = 16.5;                                                       // sung late: joins inside
    e.setStems(stems({ a: [first, second, third] }));
    expect(starts[2].at).toBeCloseTo(16.52);
    expect(starts[2].into).toBeCloseTo(0.42);
    expect(starts).toHaveLength(3);                                               // none laid twice
    expect(play).not.toHaveBeenCalled();
  });

  it('are joined by the piano only with both at once, a little under them', () => {
    const played = (sound: 'sung' | 'both') => {
      const { e, starts } = engine();
      const along: unknown[] = [], note = { partId: 'a', midi: 60, startBeat: 0, durationBeats: 1 };
      const channel = {};
      Object.assign(e, {
        sound, stems: stems({ a: [seg(0)] }), alongGains: new Map(), partGains: new Map([['a', channel]]), notesInOrder: () => [note], firstNoteFrom: () => 0,
        secondsAt: (b: number) => b / 2, playNote: (to: unknown) => { along.push(to); return []; }, scheduleMetronomeInRange() {},
      });
      const inside = e as unknown as { layStems(): void; scheduleNotesInRange(a: number, b: number): void };
      inside.layStems();
      inside.scheduleNotesInRange(0, 4);
      return { sung: starts.length, along, channel };
    };
    expect(played('sung')).toMatchObject({ sung: 1, along: [] });
    const both = played('both');
    expect(both.sung).toBe(1);
    expect(both.along).toHaveLength(1);
    expect(both.along[0]).not.toBe(both.channel);                                 // through its own, softer way
    expect((both.along[0] as GainNode).gain.value).toBeLessThan(1);
  });

  it('sung with expression: the melody ahead, and a voice on Solo at once', () => {
    const at = (interpreted: boolean, chosen: string[] = []) => {
      const { e } = engine();
      const note = (partId: string) => ({ partId, midi: 60, startBeat: 0, durationBeats: 1 });
      Object.assign(e, { stems: { ...stems({ a: [seg(0)] }), interpreted }, chosen: new Set(chosen), dynamicLevel: () => 0.8, touchOf: (n: { partId: string }) => ({ leads: n.partId === 'a' ? 1 : 0, bass: false }) });
      const level = (e as unknown as { stemLevel(n: unknown): number }).stemLevel.bind(e);
      return [level(note('a')), level(note('b'))];
    };
    expect(at(false)).toEqual([0.8, 0.8]);
    const [a, b] = at(true);
    expect(b).toBe(0.8);
    expect(a / b).toBeGreaterThan(1.5);
    expect(at(true, ['b'])).toEqual([a, a]);
  });

  it('of a voice that was not singing yet lay the playback anew from where the music is', () => {
    const { e, play } = engine();
    const first = seg(0);
    (e as unknown as { stems: Stems }).stems = stems({ a: [first] });
    (e as unknown as { layStems(): void }).layStems();
    e.setStems(stems({ a: [first], b: [seg(0)] }));
    expect(play).toHaveBeenCalledTimes(1);
  });

  it('are not played at another tempo than they were sung at', () => {
    const { e, starts } = engine();
    (e as unknown as { stems: Stems }).stems = stems({ a: [seg(0)] }, 100);
    (e as unknown as { layStems(): void }).layStems();
    expect(starts).toEqual([]);
  });
});
