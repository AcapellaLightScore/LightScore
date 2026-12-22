// Starting tones ("Anfangstöne"): before the music, the first note of each voice, sung "du, du, du"
// from top to bottom, evenly and unhurried at every tempo, the last a little longer; then all of them
// together, softly, as the chord they make, so nobody loses their tone. Voices that start on the same
// note share one "du". Sung by the owner's voice (one recording per semitone, public/samples/du, made
// once with the voice model); until those are in, or where they can't be loaded, by the synthesized "du".

/** Seconds: from one tone to the next, how long a tone and the last one sound, the pause before the
 *  chord, the chord, and the breath before the count-in or the music. */
const SPACING = 1.1;
const TONE = 0.9;
const LAST_TONE = 1.6;
const BEFORE_CHORD = 0.25;
const CHORD = 2.8;
const BREATH = 0.6;
/** The chord, softer than a single tone, on top of being spread over its voices. */
const CHORD_LEVEL = 0.55;

/** The recordings there are: one per semitone. */
const LOWEST = 34;
const HIGHEST = 72;
/** Above this the leader gives the tone an octave lower, as a man leading a choir does. */
const TOP_TONE = 69;

export interface StartTone { midi: number; at: number; duration: number; level: number; soft: boolean }

/** The pitch the tone is given at: in the leader's range, by whole octaves. */
export function givenPitch(midi: number): number {
  let p = midi;
  while (p > TOP_TONE) p -= 12;
  while (p < LOWEST) p += 12;
  return p;
}

/** The notes without those already given: the same tone is sung once, for all voices that start on it. */
export function distinctTones(pitches: number[], transpose = 0): number[] {
  const given = new Set<number>();
  return pitches.filter((midi) => {
    const p = givenPitch(midi + transpose);
    return !given.has(p) && !!given.add(p);
  });
}

/** What is sung when, in seconds from the first tone. */
export function startTonePlan(pitches: number[], transpose = 0): StartTone[] {
  const tones = pitches.map((midi) => givenPitch(midi + transpose));
  const last = tones.length - 1;
  const single = tones.map((midi, i) => ({ midi, at: i * SPACING, duration: i === last ? LAST_TONE : TONE, level: 1, soft: false }));
  if (tones.length < 2) return single;
  const at = last * SPACING + LAST_TONE + BEFORE_CHORD;
  const level = CHORD_LEVEL / Math.sqrt(tones.length);
  return [...single, ...tones.map((midi) => ({ midi, at, duration: CHORD, level, soft: true }))];
}

/** How much extra lead time `count` starting tones (and their chord) need before the count-in/music. */
export function startTonesLeadSec(count: number): number {
  if (!count) return 0;
  return (count - 1) * SPACING + LAST_TONE + (count > 1 ? BEFORE_CHORD + CHORD : 0) + BREATH;
}

/** The breath at the end of that lead time. */
export const START_TONES_BREATH_SEC = BREATH;

let recordings: Map<number, AudioBuffer> | null = null;
let loading: Promise<void> | null = null;

export function loadDuSamples(ctx: BaseAudioContext): Promise<void> {
  loading ??= (async () => {
    const base = `${import.meta.env.BASE_URL}samples/du/`;
    const all = Array.from({ length: HIGHEST - LOWEST + 1 }, (_, i) => LOWEST + i);
    recordings = new Map(await Promise.all(all.map(async (midi) => {
      const res = await fetch(`${base}d${midi}.mp3`);
      if (!res.ok) throw new Error(`d${midi}.mp3: ${res.status}`);
      return [midi, await ctx.decodeAudioData(await res.arrayBuffer())] as const;
    })));
  })().catch((err) => {
    loading = null; // try again with the next song
    console.warn('Sung starting tones unavailable, using the synthesized ones:', err);
  });
  return loading;
}

/** Clearly heard over the room: a single tone about 6 dB above one piano note of the same pitch. */
const DU_LEVEL = 1.8;
const RELEASE = 0.12;

/** One sung "du", or null while the recordings aren't there. Soft: the vowel swells in, without the "d". */
export function playSungDu(ctx: AudioContext, destination: AudioNode, startTime: number, tone: StartTone) {
  const buffer = recordings?.get(Math.round(tone.midi));
  if (!buffer) return null;
  const source = ctx.createBufferSource();
  source.buffer = buffer;
  source.playbackRate.value = 2 ** ((tone.midi - Math.round(tone.midi)) / 12);
  const gain = ctx.createGain();
  const level = DU_LEVEL * tone.level;
  const end = startTime + tone.duration;
  const swell = tone.soft ? 0.3 : 0.005;
  const release = tone.soft ? RELEASE * 3 : RELEASE;
  gain.gain.setValueAtTime(0, startTime);
  gain.gain.linearRampToValueAtTime(level, startTime + swell);
  gain.gain.setValueAtTime(level, end - release);
  gain.gain.linearRampToValueAtTime(0, end);
  source.connect(gain).connect(destination);
  source.start(startTime);
  source.stop(end + 0.02);
  source.addEventListener('ended', () => {
    source.disconnect();
    gain.disconnect();
  });
  return { sources: [source], gain, until: end + 0.02 };
}
