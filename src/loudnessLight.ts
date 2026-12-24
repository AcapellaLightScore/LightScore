import { dynamicLevels } from './dynamics';
import type { Score } from './score';

/**
 * The light breathes with the dynamics (D58): what is sung softly only glimmers, what is sung loudly
 * shines, and the whole surface follows a little, slowly -- from the same curve the sound follows
 * (dynamics.ts). All values run from -1 (pp and below) over 0 (mf, or nothing printed) to 1 (ff).
 */
export type LoudnessLight = {
  /** One voice at a beat: steps at a printed dynamic, glides along a hairpin. */
  voice(partId: string, beat: number): number;
  /** The whole surface at a beat, from the voices named by follow(): no steps, only slow swells. */
  surface(beat: number): number;
  /** Which voices the surface follows (those shown). */
  follow(partIds: readonly string[]): void;
};

const SAMPLES_PER_BEAT = 4;
// The surface takes this long before and after a change to follow it (beats).
const SURFACE_REACH_BEATS = 2;

const QUIETEST = 0.6; // the gain at pp...
const LOUDEST = 1.24; // ...and at ff (dynamics.ts)
const lightOf = (gain: number) => (gain < 1 ? Math.max(-1, (gain - 1) / (1 - QUIETEST)) : Math.min(1, (gain - 1) / (LOUDEST - 1)));

/** null where nothing is printed: the light then stays exactly as it is. */
export function loudnessLight(score: Score): LoudnessLight | null {
  if (!score.marks?.some((m) => m.kind === 'dynamic' || m.kind === 'wedge')) return null;
  const gain = dynamicLevels(score, { glideIntoMarks: true });
  const voice = (partId: string, beat: number) => lightOf(gain(partId, beat));
  const count = Math.ceil(score.totalBeats * SAMPLES_PER_BEAT) + 1;
  const curves = new Map(score.parts.map((p) => [p.id, Float32Array.from({ length: count }, (_, i) => voice(p.id, i / SAMPLES_PER_BEAT))]));
  let smooth = new Float32Array(count);

  const follow = (partIds: readonly string[]) => {
    const chosen = partIds.map((id) => curves.get(id)).filter((c) => c !== undefined);
    const mean = new Float32Array(count);
    for (const c of chosen) for (let i = 0; i < count; i++) mean[i] += c[i] / chosen.length;
    const reach = SURFACE_REACH_BEATS * SAMPLES_PER_BEAT;
    const weights = Array.from({ length: reach * 2 + 1 }, (_, k) => 1 + Math.cos(((k - reach) / (reach + 1)) * Math.PI));
    const total = weights.reduce((a, b) => a + b, 0);
    smooth = mean.map((_, i) => weights.reduce((sum, w, k) => sum + w * mean[Math.max(0, Math.min(count - 1, i + k - reach))], 0) / total);
  };
  follow(score.parts.map((p) => p.id));

  return {
    voice,
    follow,
    surface(beat) {
      const at = Math.max(0, Math.min(count - 1, beat * SAMPLES_PER_BEAT));
      const i = Math.floor(at);
      const next = smooth[Math.min(count - 1, i + 1)];
      return smooth[i] + (next - smooth[i]) * (at - i);
    },
  };
}
