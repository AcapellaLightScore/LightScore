import type { Score } from './score';

// A piece's voices as the lines on its booklet (booklet.ts draws them): the pitch of each at even
// steps through the whole piece, smoothed into one bend, and whether it sings there.

export const SAMPLES = 150; // over the whole piece
const SMOOTHING = 26; // passes
const REST = 0.028; // of the piece: a shorter rest is only a breath, the line goes on

export interface Strands {
  voices: { pitch: number[]; sings: boolean[] }[];
  lo: number;
  hi: number;
}

export function strandsFromScore(score: Score): Strands {
  const total = Math.max(1, score.totalBeats);
  const step = total / SAMPLES;
  const voices: Strands['voices'] = [];
  let lo = Infinity;
  let hi = -Infinity;
  for (const part of score.parts) {
    const notes = score.notes.filter((n) => n.partId === part.id).sort((a, b) => a.startBeat - b.startBeat);
    if (!notes.length) continue;
    let pitch: number[] = [];
    const sings: boolean[] = [];
    for (let k = 0, j = 0; k <= SAMPLES; k++) {
      const at = k * step;
      while (j + 1 < notes.length && notes[j + 1].startBeat <= at) j++;
      pitch.push(notes[j].midi);
      sings.push(at >= notes[j].startBeat - 0.01 && at <= notes[j].startBeat + notes[j].durationBeats + step * 0.6);
    }
    for (let k = 0; k <= SAMPLES; k++) {
      if (sings[k]) continue;
      let end = k;
      while (end <= SAMPLES && !sings[end]) end++;
      if (end - k < SAMPLES * REST) sings.fill(true, k, end);
      k = end;
    }
    for (let pass = 0; pass < SMOOTHING; pass++) pitch = pitch.map((m, k) => ((pitch[k - 1] ?? m) + 2 * m + (pitch[k + 1] ?? m)) / 4);
    for (const m of pitch) {
      lo = Math.min(lo, m);
      hi = Math.max(hi, m);
    }
    voices.push({ pitch, sings });
  }
  return voices.length ? { voices, lo: lo - 1, hi: Math.max(hi + 1, lo + 8) } : { voices, lo: 60, hi: 72 };
}

export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** Where the lines lie on a cover (w x h): from the fold off its edge, below the title, the same on all. */
export function coverBox(w: number, h: number, titleFoot: number): Box {
  const top = Math.min(h * 0.72, Math.max(h * 0.46, titleFoot + 14));
  return { x: 12, y: top, w: w - 11, h: h * 0.87 - top };
}
export const coverNib = (w: number) => Math.max(2.2, w / 64);
