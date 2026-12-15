// Beatbox: with the sung voices (Sound 'sung'), percussion notes (NoteEvent.unpitched) are played by
// one-shot recordings of a beatboxer instead of the synthesized taps -- a kick "b", a snare "pf", a
// hi-hat "ts" ... Recorded by the owner, cut into single hits by scripts/beatbox-samples.mjs, which
// writes public/samples/beatbox/manifest.json: { "sounds": { "kick": ["kick-1.mp3", ...], ... } }.
// Loaded once per page, the first time the sung sound is chosen; without the manifest (or a sound
// in it) the synthesized taps play, as with the other sounds.

export const BEATBOX_SOUNDS = ['kick', 'snare', 'clap', 'hihat', 'openhat', 'crash', 'tomlow', 'tomhigh'] as const;
export type BeatboxSound = (typeof BEATBOX_SOUNDS)[number];

/** Which sound a percussion note is, by where it is printed (see percussion.ts for the places). */
export function beatboxSoundAt(staffMidi: number): BeatboxSound {
  if (staffMidi <= 66) return 'kick'; // F4: bass drum, stamping
  if (staffMidi <= 70) return 'tomlow'; // A4: low tom, a pat on the thighs
  if (staffMidi <= 73) return 'snare'; // C5
  if (staffMidi <= 75) return 'tomhigh'; // D5: toms
  if (staffMidi === 76) return 'clap'; // E5x
  if (staffMidi <= 78) return 'openhat'; // F5x: ride
  if (staffMidi <= 80) return 'hihat'; // G5x: hi-hat, a snap
  return 'crash'; // A5x
}

// When a sound wasn't recorded, the nearest one that was.
const STAND_INS: Record<BeatboxSound, BeatboxSound[]> = {
  kick: ['tomlow'],
  snare: ['clap'],
  clap: ['snare'],
  hihat: ['openhat'],
  openhat: ['hihat'],
  crash: ['openhat', 'hihat'],
  tomlow: ['tomhigh', 'kick'],
  tomhigh: ['tomlow', 'snare'],
};

export type BeatboxManifest = { sounds: Partial<Record<string, string[]>> };

/** The recorded hits of each sound, and which one plays next (they take turns, so a groove doesn't
 *  sound like a machine repeating one hit). */
export class BeatboxKit {
  private next = new Map<BeatboxSound, number>();
  constructor(private hits: ReadonlyMap<BeatboxSound, readonly AudioBuffer[]>) {}

  get size() {
    return this.hits.size;
  }

  /** The next hit for a note printed at staffMidi, or null when nothing near it was recorded. */
  pick(staffMidi: number): AudioBuffer | null {
    const wanted = beatboxSoundAt(staffMidi);
    for (const sound of [wanted, ...STAND_INS[wanted]]) {
      const list = this.hits.get(sound);
      if (!list || !list.length) continue;
      const i = this.next.get(sound) ?? 0;
      this.next.set(sound, (i + 1) % list.length);
      return list[i % list.length];
    }
    return null;
  }
}

let kit: BeatboxKit | null = null;
let kitLoad: Promise<void> | null = null;

/** The loaded kit (null until loaded, or when there are no recordings). */
export function beatboxKit(): BeatboxKit | null {
  return kit;
}

/** Loads the recordings once per page; a missing manifest means no beatbox (quietly). */
export function loadBeatboxSamples(ctx: BaseAudioContext, base = `${import.meta.env.BASE_URL}samples/beatbox/`): Promise<void> {
  kitLoad ??= (async () => {
    const res = await fetch(`${base}manifest.json`);
    if (res.status === 404) return; // nothing recorded yet
    if (!res.ok) throw new Error(`manifest.json: ${res.status}`);
    const manifest = (await res.json()) as BeatboxManifest;
    const hits = new Map<BeatboxSound, AudioBuffer[]>();
    await Promise.all(
      BEATBOX_SOUNDS.map(async (sound) => {
        const files = manifest.sounds?.[sound] ?? [];
        const buffers = await Promise.all(
          files.map(async (file) => {
            const r = await fetch(`${base}${file}`);
            if (!r.ok) throw new Error(`${file}: ${r.status}`);
            return ctx.decodeAudioData(await r.arrayBuffer());
          }),
        );
        if (buffers.length) hits.set(sound, buffers);
      }),
    );
    if (hits.size) kit = new BeatboxKit(hits);
  })().catch((err) => {
    kitLoad = null; // try again with the next song
    console.warn('Beatbox samples unavailable, using the synthesized taps:', err);
  });
  return kitLoad;
}

/** For tests: forget the loaded kit. */
export function resetBeatboxForTests() {
  kit = null;
  kitLoad = null;
}
