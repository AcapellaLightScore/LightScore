import { playingOf } from './pianist';
import type { NoteEvent, Score } from './score';

// The balance of the sung voices. Their model sings each phrase by itself and knows nothing of the piece: which
// voice has the melody, where a phrase grows and ends, which words count. The pianist (pianist.ts) reads that by
// rule. The render service brings every voice near one level and gives the phrases their shape from what is told
// here note by note (balance.py on the `stimme-training` branch), over the finished singing: nothing is sung anew
// for it. How far the melody stands out is set at playback (audioEngine.ts), so a voice on Solo leads at once.

/** What the service is told of a note; fields that say nothing are left out. */
export interface Singing {
  weight?: number; // -1..1: how much the note is leant on (its phrase, its place in the bar, the word)
  ends?: true; // a phrase, or a breath, ends with it
}

const round = (x: number) => Math.round(x * 100) / 100;
const clamp = (x: number) => Math.max(-1, Math.min(1, x));

const kept = new WeakMap<Score, Map<NoteEvent, Singing>>();
/** What every sung note of the score carries (worked out once per score). */
export function balanceOf(score: Score): Map<NoteEvent, Singing> {
  const known = kept.get(score);
  if (known) return known;
  // The weights without the printed dynamics: those are set at playback.
  const touches = playingOf({ ...score, marks: score.marks?.filter((m) => m.kind !== 'dynamic' && m.kind !== 'wedge') });
  const sung = score.notes.filter((n) => !n.unpitched && touches.has(n));
  const mean = sung.reduce((sum, n) => sum + touches.get(n)!.shape, 0) / (sung.length || 1);
  const all = new Map<NoteEvent, Singing>();
  for (const n of sung) {
    const touch = touches.get(n)!;
    const weight = round(clamp((touch.shape - mean) / 10.8));
    all.set(n, {
      ...(weight ? { weight } : {}),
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
