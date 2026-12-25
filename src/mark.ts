// The app's mark (D75): four voices that open like a singing mouth and meet again, each written with one
// swing of a pointed pen. Its shape alone, without colour or canvas: the header, the waiting picture and
// the app's symbol (scripts/app-icons.mjs) are all made of it.

/** The tokens of its voices, from the highest to the lowest: those of a piece for four. */
export const MARK_VOICES = [1, 3, 6, 8] as const;

export interface MarkShape {
  /** Side of the square it stands in, also the unit of the paths. */
  size: number;
  /** Room left and right, as a share of the side. */
  margin?: number;
}

/** 1 at `at`, 0 at both ends, round in between. */
const swell = (u: number, at: number, round: number) => Math.sin(Math.PI * u ** (Math.log(0.5) / Math.log(at))) ** round;

/** The upper two; the lower two are the same, turned round. How far a voice opens, where it is furthest, how much it sways, and how broad the pen gets where. */
const UPPER = [
  { open: 0.2, at: 0.545, sway: 0.0143, broad: 0.058, press: 0.715 },
  { open: 0.09, at: 0.555, sway: 0.0325, broad: 0.043, press: 0.7 },
];
const HAIR = 0.01;
const STEPS = 40;

/** One closed path a voice. The smaller the mark, the stronger the pen, so that it stays legible as an icon. */
export function markPaths({ size, margin = 0.03 }: MarkShape): string[] {
  const pen = 1 + 1.3 * Math.max(0, 1 - size / 160) ** 2;
  const width = 1 - 2 * margin;
  const at = ([x, y]: number[]) => `${(x * size).toFixed(2)} ${(y * size).toFixed(2)}`;
  /** Through the middles between the points, which are the handles. */
  const along = (points: number[][]) =>
    points.slice(1, -1).map((p, i) => `Q${at(p)} ${at([(p[0] + points[i + 2][0]) / 2, (p[1] + points[i + 2][1]) / 2])}`).join('') + `L${at(points[points.length - 1])}`;
  return [...UPPER.map((v) => ({ v, turned: false })), ...[...UPPER].reverse().map((v) => ({ v, turned: true }))].map(({ v, turned }) => {
    const line = Array.from({ length: STEPS + 1 }, (_, i) => {
      const u = i / STEPS, t = turned ? 1 - u : u, up = v.open * swell(t, v.at, 1) - v.sway * Math.sin(2 * Math.PI * t) * Math.sin(Math.PI * t);
      return [margin + width * u, 0.5 + width * 1.22 * (turned ? up : -up)];
    });
    const above: number[][] = [], below: number[][] = [];
    line.forEach((p, i) => {
      const u = i / STEPS, a = line[Math.max(0, i - 1)], b = line[Math.min(STEPS, i + 1)], long = Math.hypot(b[0] - a[0], b[1] - a[1]);
      const tip = 0.03 + 0.97 * Math.tanh(Math.min(u, 1 - u) / 0.1);
      const half = (width * pen * (HAIR + (v.broad - HAIR) * swell(turned ? 1 - u : u, v.press, 1.9)) * 1.22 * tip) / 2;
      const nx = (-(b[1] - a[1]) / long) * half, ny = ((b[0] - a[0]) / long) * half;
      above.push([p[0] + nx, p[1] + ny]);
      below.unshift([p[0] - nx, p[1] - ny]);
    });
    return `M${at(above[0])}${along(above)}L${at(below[0])}${along(below)}Z`;
  });
}

/** Where the voices meet they become light: how much of it (0 to 1) at which share of the mark's side. */
const FADE = [[0, 1], [0.05, 0.66], [0.1, 0.32], [0.15, 0.1], [0.21, 0]] as const;
export const MARK_LIGHT: readonly (readonly [at: number, strength: number])[] = [...FADE, ...FADE.map(([at, strength]) => [1 - at, strength] as const).reverse()];
