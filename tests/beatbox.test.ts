import { afterEach, describe, expect, it, vi } from 'vitest';
import { AudioEngine } from '../src/audioEngine';
import { BeatboxKit, beatboxKit, beatboxSoundAt, loadBeatboxSamples, resetBeatboxForTests, type BeatboxSound } from '../src/beatbox';
import { RATE, findHits, shape, soundOf, steadyHits } from '../scripts/beatbox-samples.mjs';

const buf = (name: string) => ({ duration: 0.2, name }) as unknown as AudioBuffer;
const kit = (sounds: Partial<Record<BeatboxSound, string[]>>) =>
  new BeatboxKit(new Map(Object.entries(sounds).map(([s, names]) => [s as BeatboxSound, names!.map(buf)])));
const nameOf = (b: AudioBuffer | null) => (b as unknown as { name: string } | null)?.name ?? null;

describe('beatbox sounds', () => {
  it('are chosen by where percussion notation prints the instrument', () => {
    expect([65, 69, 72, 74, 76, 77, 79, 81].map(beatboxSoundAt)).toEqual(['kick', 'tomlow', 'snare', 'tomhigh', 'clap', 'openhat', 'hihat', 'crash']);
  });

  it('take turns, and a sound not recorded is played by the nearest one that was', () => {
    const k = kit({ kick: ['k1', 'k2'], snare: ['s1'], hihat: ['h1'] });
    expect([65, 65, 65].map((m) => nameOf(k.pick(m)))).toEqual(['k1', 'k2', 'k1']);
    expect(nameOf(k.pick(76))).toBe('s1'); // clap -> snare
    expect(nameOf(k.pick(81))).toBe('h1'); // crash -> open hat -> hi-hat
    expect(nameOf(kit({ snare: ['s1'] }).pick(65))).toBeNull(); // nothing near a kick
  });
});

describe('loading the recordings', () => {
  afterEach(() => {
    resetBeatboxForTests();
    vi.unstubAllGlobals();
  });

  it('decodes what the manifest lists', async () => {
    const fetches: string[] = [];
    vi.stubGlobal('fetch', async (url: string) => {
      fetches.push(url);
      if (url.endsWith('manifest.json')) return new Response(JSON.stringify({ sounds: { kick: ['kick-1.wav'], bogus: ['x.wav'] } }));
      return new Response(new ArrayBuffer(8));
    });
    const ctx = { decodeAudioData: async () => buf('decoded') } as unknown as BaseAudioContext;
    await loadBeatboxSamples(ctx, '/b/');
    expect(fetches).toEqual(['/b/manifest.json', '/b/kick-1.wav']);
    expect(nameOf(beatboxKit()!.pick(65))).toBe('decoded');
  });

  it('leaves the synthesized taps when nothing was recorded', async () => {
    vi.stubGlobal('fetch', async () => new Response(JSON.stringify({ sounds: {} })));
    await loadBeatboxSamples({} as BaseAudioContext, '/b/');
    expect(beatboxKit()).toBeNull();
  });
});

describe('a percussion note in the engine', () => {
  afterEach(() => {
    resetBeatboxForTests();
    vi.unstubAllGlobals();
  });

  function engine(sound: string) {
    const e = Object.create(AudioEngine.prototype) as AudioEngine;
    const started: unknown[] = [];
    const node = () => ({ connect() { return this; }, disconnect() {} });
    const param = () => ({ value: 0, setValueAtTime() {}, exponentialRampToValueAtTime() {} });
    const ctx = {
      sampleRate: 100,
      createGain: () => ({ ...node(), gain: param() }),
      createBiquadFilter: () => ({ ...node(), frequency: param(), Q: param() }),
      createBuffer: () => ({ getChannelData: () => new Float32Array(100) }),
      createBufferSource: () => {
        const s = { ...node(), buffer: null as unknown, start: () => started.push(s.buffer), stop() {}, addEventListener() {} };
        return s;
      },
    };
    Object.assign(e, { ctx, sound });
    const play = (midi: number) => (e as unknown as { playPercussion(d: unknown, t: number, m: number, l: number): unknown }).playPercussion(node(), 1, midi, 1);
    return { play, started };
  }

  it('is beatboxed with the sung voices, and a tap with the other sounds', async () => {
    vi.stubGlobal('fetch', async (url: string) =>
      url.endsWith('manifest.json') ? new Response(JSON.stringify({ sounds: { snare: ['snare-1.wav'] } })) : new Response(new ArrayBuffer(8)));
    await loadBeatboxSamples({ decodeAudioData: async () => buf('pf') } as unknown as BaseAudioContext, '/b/');
    const sung = engine('sung');
    sung.play(72);
    expect(nameOf(sung.started[0] as AudioBuffer)).toBe('pf');
    const both = engine('both');
    both.play(72);
    expect(nameOf(both.started[0] as AudioBuffer)).toBe('pf');
    const piano = engine('piano');
    piano.play(72);
    expect(nameOf(piano.started[0] as AudioBuffer)).toBeNull(); // the noise of the synthesized tap
  });
});

describe('cutting a recording into hits', () => {
  // Takes of a decaying noise burst every 0.7 s over a quiet room, the last one cut off by the end.
  function recording(takes: number[], seconds = 3) {
    const s = new Float32Array(RATE * seconds);
    let seed = 1;
    const noise = () => ((seed = (seed * 16807) % 2147483647) / 2147483647) * 2 - 1;
    for (let i = 0; i < s.length; i++) s[i] = noise() * 0.001;
    takes.forEach((level, n) => {
      const at = Math.round(RATE * (0.3 + n * 0.7));
      for (let i = 0; i < RATE * 0.5 && at + i < s.length; i++) s[at + i] += noise() * level * Math.exp((-i / RATE) * 30);
    });
    return s;
  }

  it('finds each take from its attack, and leaves out one the recording stops in', () => {
    const hits = findHits(recording([0.5, 0.5, 0.5, 0.5], 2.5), 'snare');
    expect(hits).toHaveLength(3);
    hits.forEach((h: { start: number }, n: number) => expect(Math.abs(h.start / RATE - (0.3 + n * 0.7))).toBeLessThan(0.008));
    const sizes = hits.map((h: { start: number; end: number }) => (h.end - h.start) / RATE);
    for (const s of sizes) expect(s).toBeGreaterThan(0.1);
  });

  it('leaves out a take far quieter than the others', () => {
    const hits = steadyHits(findHits(recording([0.5, 0.04, 0.5, 0.5], 3.4), 'snare'));
    expect(hits).toHaveLength(3);
    expect(Math.round(hits[1].start / RATE * 10) / 10).toBe(1.7);
  });

  it('fades each hit in and out, its peak at -1 dBFS', () => {
    const s = recording([0.3], 1.2);
    const [hit] = findHits(s, 'snare');
    const out = shape(s, hit);
    expect(Math.max(...out.map(Math.abs))).toBeCloseTo(0.891, 2);
    expect(out[0]).toBeCloseTo(0, 6);
    expect(out[out.length - 1]).toBeCloseTo(0, 6);
  });

  it('knows a sound by its file name, German or English', () => {
    expect(['kick.wav', 'Hi-Hat.m4a', 'Snare 2.mp3', 'becken.wav', 'Tom tief.wav', 'notes.txt'].map(soundOf)).toEqual(['kick', 'hihat', 'snare', 'crash', 'tomlow', null]);
  });
});
