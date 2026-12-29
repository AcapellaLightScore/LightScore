import { dynamicLevels } from './dynamics';
import { playingOf } from './pianist';
import type { NoteEvent, Score } from './score';

// The interpreter: how the sung voices sing a score. Their model sings each phrase by itself, as it learnt from the
// recordings, and knows nothing of the piece; what the pianist (pianist.ts) reads from it by rule -- who has the
// melody, how phrases grow, which words count -- is told to it here, note by note. The render service makes colour
// and level of it (interpret.py on the `stimme-training` branch); how far the melody stands out is set at playback
// (audioEngine.ts), so a voice on Solo leads at once. The timing is the model's: the voices stay together.

/** How a note is to be sung; fields that say nothing are left out. */
export interface Singing {
  lead?: number; // 0..1: this voice carries the melody
  weight?: number; // -1..1: how much the note is leant on (its phrase, its place in the bar, the word)
  loud?: number; // -1..1: the printed dynamics, about pp..ff
  ends?: true; // a phrase, or a breath, ends with it
}

const QUIETEST = 0.6; // the gain at pp (dynamics.ts) ...
const LOUDEST = 1.24; // ... and at ff
const round = (x: number) => Math.round(x * 100) / 100;
const clamp = (x: number) => Math.max(-1, Math.min(1, x));

const kept = new WeakMap<Score, Map<NoteEvent, Singing>>();
/** How every sung note of the score is to be sung (worked out once per score). */
export function interpretationOf(score: Score): Map<NoteEvent, Singing> {
  const known = kept.get(score);
  if (known) return known;
  const gain = dynamicLevels(score);
  // The weights without the printed dynamics: those are told apart.
  const touches = playingOf({ ...score, marks: score.marks?.filter((m) => m.kind !== 'dynamic' && m.kind !== 'wedge') });
  const sung = score.notes.filter((n) => !n.unpitched && touches.has(n));
  const mean = sung.reduce((sum, n) => sum + touches.get(n)!.shape, 0) / (sung.length || 1);
  const all = new Map<NoteEvent, Singing>();
  for (const n of sung) {
    const touch = touches.get(n)!;
    const level = gain(n.partId, n.startBeat);
    const lead = round(touch.leads);
    const weight = round(clamp((touch.shape - mean) / 10.8));
    const loud = round(clamp(level < 1 ? (level - 1) / (1 - QUIETEST) : (level - 1) / (LOUDEST - 1)));
    all.set(n, {
      ...(lead ? { lead } : {}),
      ...(weight ? { weight } : {}),
      ...(loud ? { loud } : {}),
      ...(touch.release === 'phrase-end' || touch.release === 'breath' ? { ends: true } : {}),
    });
  }
  kept.set(score, all);
  return all;
}

const MELODY_DB = 5.2;
const BASS_DB = 1.2;
/** How much louder (a factor) a voice brought to the common level is played on a note: the melody forward, the bass a little. */
export function standingOut(leads: number, bass: boolean): number {
  return 10 ** ((leads ? MELODY_DB * leads : bass ? BASS_DB : 0) / 20);
}
