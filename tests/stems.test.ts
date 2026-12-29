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
    stemGains: new Map(), stemInputs: new Map(), laidSegments: new Set(), alongGains: new Map(), underGains: new WeakMap(), scheduledVoices: [],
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

  it('of a further singer sound in the same voice, a little under the first', () => {
    const { e, ctx } = engine();
    const into: unknown[] = [], gains: { gain: { value: number } }[] = [];
    const gain = ctx.createGain, source = ctx.createBufferSource;
    ctx.createGain = () => { const g = gain(); gains.push(g); return g; };
    ctx.createBufferSource = () => Object.assign(source(), { connect(to: unknown) { into.push(to); return this; } }) as ReturnType<typeof source>;
    e.setStems(stems({ a: [seg(0), { ...seg(0), under: true }, { ...seg(4), under: true }] }));
    expect(into).toHaveLength(3);
    expect(into[1]).not.toBe(into[0]);
    expect(into[2]).toBe(into[1]);                                                // one way in for all of them
    expect((into[1] as typeof gains[0]).gain.value).toBeLessThan(1);
    expect(gains).toContain(into[1]);
  });

  it('are joined by the piano only with both at once, through a way of its own', () => {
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
    expect(both.along[0]).not.toBe(both.channel);
  });

  it('balanced: the melody ahead, and a voice on Solo at once', () => {
    const at = (balanced: boolean, chosen: string[] = []) => {
      const { e } = engine();
      const note = (partId: string) => ({ partId, midi: 60, startBeat: 0, durationBeats: 1 });
      Object.assign(e, { stems: { ...stems({ a: [seg(0)] }), balanced }, chosen: new Set(chosen), dynamicLevel: () => 0.8, touchOf: (n: { partId: string }) => ({ leads: n.partId === 'a' ? 1 : 0, bass: false }) });
      const level = (e as unknown as { stemLevel(n: unknown): number }).stemLevel.bind(e);
      return [level(note('a')), level(note('b'))];
    };
    expect(at(false)).toEqual([0.8, 0.8]);
    const [a, b] = at(true);
    expect(b).toBe(0.8);
    expect(a / b).toBeGreaterThan(1.5);
    expect(at(true, ['b'])).toEqual([a, a]);
  });

  it('of a voice that was not singing yet join without a break, and the piano standing in makes way', () => {
    const { e, play, starts } = engine();
    const first = seg(0), way: [number, number][] = [];
    const inside = e as unknown as { stems: Stems; layStems(): void; alongGains: Map<string, unknown> };
    inside.stems = stems({ a: [first] });
    inside.layStems();
    inside.alongGains.set('b', { gain: { setTargetAtTime: (to: number, at: number) => way.push([to, at]) } });
    e.setStems(stems({ a: [first], b: [seg(0.4)] }));
    expect(play).not.toHaveBeenCalled();
    expect(starts).toHaveLength(2);
    expect(way).toEqual([[0, 10], [1, 12]]);
    e.setStems(stems({ b: [seg(0)] }));                                           // another singing: anew
    expect(play).toHaveBeenCalledTimes(1);
  });

  it('leave the piano to play what is not sung yet', () => {
    const { e } = engine();
    const inside = e as unknown as { stems: Stems; isSung(n: object): boolean };
    Object.assign(e, { secondsAt: (b: number) => b / 2 });
    inside.stems = stems({ a: [seg(0)] });
    expect(inside.isSung({ partId: 'a', startBeat: 1 })).toBe(true);
    expect(inside.isSung({ partId: 'a', startBeat: 6 })).toBe(false);
    expect(inside.isSung({ partId: 'b', startBeat: 1 })).toBe(false);
  });

  it('are not played at another tempo than they were sung at', () => {
    const { e, starts } = engine();
    (e as unknown as { stems: Stems }).stems = stems({ a: [seg(0)] }, 100);
    (e as unknown as { layStems(): void }).layStems();
    expect(starts).toEqual([]);
  });
});
