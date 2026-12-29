import type { Voice } from './audioEngine';

// The sampled grand piano: Salamander Grand Piano V3 (Alexander Holm, CC BY 3.0 -- see
// public/samples/piano/ATTRIBUTION.txt), one stereo recording every third semitone from A1 to C7, so no note
// is pitch-shifted by more than one and a half semitones, each struck in five strengths -- a soft note is not
// a quiet loud one, it sounds rounder -- and the sound of the key coming back up with the strings still
// ringing. All strengths are equally loud in the files (scripts/piano-samples.mjs).
//
// All of it, decoded, would take over 200 MB of memory: only what a piece plays is loaded, its most used first,
// and shared by every engine of the page (an AudioBuffer isn't tied to the context that decoded it). What isn't
// there (yet) is played from the nearest strength that is; with nothing near, the engine's synthesized piano plays.

const STRENGTHS = [6, 8, 10, 12, 14]; // the recordings' layers, of 16
const ROOTS = Array.from({ length: 22 }, (_, i) => 33 + i * 3);
const PER_PIECE = 48; // recordings at most for one piece (about 2 MB each, decoded): rarer ones are played from their neighbours
const HELD = 60; // ... and at most kept in memory, over several pieces
const AT_ONCE = 6; // files on their way at the same time
/** So that the piano is as loud as it was with one strength (measured over whole pieces). */
const LEVEL = 0.29;
const OFF_LEVEL = LEVEL / 4;
/** The strength an unmarked, unshaped note is struck with. */
export const PLAIN_STRENGTH = 70;
const HIGHEST_DAMPED = 90; // above, a grand piano's strings have no dampers
// Every recording starts with a few milliseconds of silence (and an MP3 decoder may add its own
// padding in front), which would put each note audibly behind the light that marks it. Playback
// starts each recording this little before its attack instead, fading in over that time: starting
// cold on the room noise before the attack clicked, most audibly on chords.
const PREROLL_SEC = 0.004;

type Sample = { root: number; buffer: AudioBuffer; onset: number };
const samples = new Map<string, Sample>(); // in the order they were last wanted
const loading = new Map<string, Promise<void>>();
let warned = false;

const rootOf = (midi: number) => ROOTS[Math.round((Math.min(96, Math.max(33, midi)) - 33) / 3)];
const nearestOf = (strength: number, from: readonly number[] = STRENGTHS) => {
  const layer = (strength / 127) * 16;
  return from.reduce((best, s) => (Math.abs(s - layer) < Math.abs(best - layer) ? s : best));
};
const keyOf = (strength: number | 'off', root: number) => `${strength === 'off' ? 'off' : `v${strength}`}/${root}`;

/** The recordings a piece needs, the most needed first: every pitch once, then its other strengths. */
export function recordingsFor(notes: Iterable<{ midi: number; strength: number }>): string[] {
  const uses = new Map<number, Map<number, number>>();
  for (const { midi, strength } of notes) {
    if (!Number.isFinite(midi)) continue;
    const root = rootOf(midi);
    const layers = uses.get(root) ?? uses.set(root, new Map()).get(root)!;
    const layer = nearestOf(strength);
    layers.set(layer, (layers.get(layer) ?? 0) + 1);
  }
  const first: { key: string; n: number }[] = [];
  const more: { key: string; n: number }[] = [];
  for (const [root, layers] of uses) {
    [...layers].sort((a, b) => b[1] - a[1]).forEach(([layer, n], i) => (i ? more : first).push({ key: keyOf(layer, root), n }));
  }
  for (const list of [first, more]) list.sort((a, b) => b.n - a.n);
  return [...first, ...more].slice(0, PER_PIECE).map((r) => r.key);
}

/** Loads these recordings (recordingsFor), where they aren't there yet. Resolves once they are; what couldn't be loaded is tried again next time. */
export async function loadPiano(ctx: BaseAudioContext, wanted: readonly string[]): Promise<void> {
  const offs = [...new Set(wanted.map((key) => keyOf('off', Number(key.split('/')[1]))))].filter((key) => Number(key.split('/')[1]) <= HIGHEST_DAMPED);
  const keys = [...wanted, ...offs];
  for (const key of keys) {
    const sample = samples.get(key);
    if (sample) samples.delete(key), samples.set(key, sample);
  }
  const waiting = keys.filter((key) => !samples.has(key) && !loading.has(key));
  const worker = async () => {
    for (let key = waiting.shift(); key; key = waiting.shift()) {
      const load = loadOne(ctx, key).finally(() => loading.delete(key!));
      loading.set(key, load);
      await load;
    }
  };
  await Promise.all([...Array.from({ length: AT_ONCE }, worker), ...keys.map((key) => loading.get(key))]);
  // Recordings of pieces played before, the longest unused first.
  let strengths = [...samples.keys()].filter((key) => !key.startsWith('off')).length;
  for (const key of [...samples.keys()]) {
    if (strengths <= HELD) break;
    if (key.startsWith('off') || keys.includes(key)) continue;
    samples.delete(key);
    strengths--;
  }
}

async function loadOne(ctx: BaseAudioContext, key: string): Promise<void> {
  try {
    const res = await fetch(`${import.meta.env.BASE_URL}samples/piano/${key}.mp3`);
    if (!res.ok) throw new Error(`${key}.mp3: ${res.status}`);
    const buffer = await ctx.decodeAudioData(await res.arrayBuffer());
    samples.set(key, { root: Number(key.split('/')[1]), buffer, onset: key.startsWith('off') ? 0 : attackOnset(buffer) });
  } catch (err) {
    if (!warned) console.warn('A piano recording is unavailable, another one (or the synthesized piano) stands in:', err);
    warned = true;
  }
}

/** Where the recording's attack begins, in seconds (the first sample above 2% of its peak). */
function attackOnset(buffer: AudioBuffer): number {
  const data = Array.from({ length: buffer.numberOfChannels }, (_, c) => buffer.getChannelData(c));
  const scan = Math.min(buffer.length, Math.round(buffer.sampleRate * 0.2));
  let peak = 0;
  for (const d of data) for (let i = 0; i < scan; i++) peak = Math.max(peak, Math.abs(d[i]));
  for (let i = 0; i < scan; i++) {
    if (data.some((d) => Math.abs(d[i]) > peak * 0.02)) return Math.max(0, i / buffer.sampleRate - PREROLL_SEC);
  }
  return 0;
}

/** The recording to play a note with: its own pitch (a neighbour's while that is on its way), the nearest strength there is. */
function pick(midi: number, strength: number): Sample | null {
  const root = rootOf(midi);
  for (const r of [root, root - 3, root + 3, root - 6, root + 6]) {
    const there = STRENGTHS.filter((s) => samples.has(keyOf(s, r)));
    if (there.length) return samples.get(keyOf(nearestOf(strength, there), r))!;
  }
  return null;
}

/** One note of the grand piano, struck with `strength` (1..127), with a damper at note-off and, if `ringsOn`, the
 *  strings heard after it; null while no recording near it is loaded. */
export function playPianoKey(ctx: AudioContext, destination: AudioNode, startTime: number, duration: number, midi: number, strength: number, ringsOn = true): Voice[] | null {
  const sample = pick(midi, strength);
  if (!sample) return null;
  const source = ctx.createBufferSource();
  source.buffer = sample.buffer;
  source.playbackRate.value = Math.pow(2, (midi - sample.root) / 12);
  const gain = ctx.createGain();
  const level = LEVEL * Math.pow(strength / 64, 1.55);
  const noteOff = Math.max(startTime + duration, startTime + PREROLL_SEC);
  const damper = midi < 48 ? 0.16 : midi < 60 ? 0.12 : 0.085; // long strings take longer to stop
  gain.gain.setValueAtTime(0, startTime);
  gain.gain.linearRampToValueAtTime(level, startTime + PREROLL_SEC);
  gain.gain.setValueAtTime(level, noteOff);
  gain.gain.setTargetAtTime(0, noteOff, damper);
  source.connect(gain).connect(destination);
  source.start(startTime, sample.onset);
  const stopTime = Math.min(noteOff + damper * 7, startTime + (sample.buffer.duration - sample.onset) / source.playbackRate.value);
  source.stop(stopTime);
  letGo(source, gain);
  const voices: Voice[] = [{ sources: [source], gain, until: stopTime }];

  const off = ringsOn && midi <= HIGHEST_DAMPED ? samples.get(keyOf('off', rootOf(midi))) : undefined;
  if (off) {
    const key = ctx.createBufferSource();
    key.buffer = off.buffer;
    key.playbackRate.value = Math.pow(2, (midi - off.root) / 12);
    const quiet = ctx.createGain();
    quiet.gain.value = (OFF_LEVEL * strength) / 70;
    key.connect(quiet).connect(destination);
    key.start(noteOff);
    letGo(key, quiet);
    voices.push({ sources: [key], gain: quiet, until: noteOff + off.buffer.duration / key.playbackRate.value });
  }
  return voices;
}

function letGo(source: AudioScheduledSourceNode, gain: GainNode) {
  source.addEventListener('ended', () => {
    try {
      source.disconnect();
      gain.disconnect();
    } catch {
      // already disconnected
    }
  });
}
