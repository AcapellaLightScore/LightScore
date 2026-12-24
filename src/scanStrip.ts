/** One printed system of a scan, as eval/scan (compare.py) hands it over. */
export interface ScanSystem {
  /** From 1; null: it could not be found on the page. */
  page: number | null;
  numbers: string[];
  /** Per measure, in staff spaces. */
  widths: number[];
  /** Per printed staff, 4 points per measure and one more: middle line x, y and the way 4 staff spaces down, fractions of the page. */
  staves: [number, number, number, number][][];
  /** Per staff line of the printed notes its printed staff. */
  of: (number | null)[];
  /** Per staff line and measure: [beat in quarters, place in the measure 0..1]. */
  notes: [number, number][][][];
}
/** What a staff shows above and below its middle line, in staff spaces. */
export interface Band { up: number; down: number }

const ABOVE = 5.6, BELOW = 9.2; // the outermost staves, in staff spaces
const CUT = 0.73; // between two staves, the lyrics belong to the upper one
const NEAR = 2.4; // so far around a staff its own lines alone say where a row lies

type Point = [number, number];
/** The page's point `v` staff spaces below the middle line of staff `k`, `u` points along it (4 to a measure). */
function on(system: ScanSystem, k: number, u: number, v: number): Point {
  const line = system.staves[k], i = Math.min(line.length - 2, Math.max(0, Math.floor(u))), t = u - i, a = line[i], b = line[i + 1];
  const at = (n: 0 | 1) => a[n] + (b[n] - a[n]) * t + ((a[n + 2] + (b[n + 2] - a[n + 2]) * t) * v) / 4;
  return [at(0), at(1)];
}

/** How far the middle lines of staff k and the next lie apart, in staff spaces. */
function gapBelow(system: ScanSystem, k: number, ratio: number): number {
  const gaps = system.staves[k].map((p, i) => {
    const q = system.staves[k + 1][i], along = Math.hypot(p[2] * ratio, p[3]) || 1e-6;
    return (4 * Math.hypot((q[0] - p[0]) * ratio, q[1] - p[1])) / along;
  }).sort((a, b) => a - b);
  return Math.max(2 * NEAR + 1, gaps[gaps.length >> 1]);
}

/** Between every two staves; ratio: width of the page by its height. */
export const gapsOf = (system: ScanSystem, ratio: number) => system.staves.slice(1).map((_, k) => gapBelow(system, k, ratio));

/** The bands of all staves lie below each other without a gap. */
export function bandsOf(system: ScanSystem, gaps: number[]): Band[] {
  const n = system.staves.length;
  return system.staves.map((_, k) => ({ up: k ? (1 - CUT) * gaps[k - 1] : ABOVE, down: k < n - 1 ? CUT * gaps[k] : BELOW }));
}

/** As `on`, but between two staves the rows run evenly from the one to the other, so nothing is cut or shown twice. */
export function pointAt(system: ScanSystem, k: number, u: number, v: number, gaps: number[]): Point {
  const next = v < 0 ? k - 1 : k + 1;
  if (Math.abs(v) <= NEAR || next < 0 || next >= system.staves.length) return on(system, k, u, v);
  const side = Math.sign(v), a = on(system, k, u, side * NEAR), b = on(system, next, u, -side * NEAR);
  const t = (Math.abs(v) - NEAR) / (gaps[Math.min(k, next)] - 2 * NEAR);
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
}

/** Where a place across the system (in staff spaces from its first barline) lies along the points of its staves. */
export function along(widths: number[], x: number): number {
  let m = 0, left = 0;
  while (m < widths.length - 1 && left + widths[m] <= x) left += widths[m++];
  return 4 * (m + Math.min(1, Math.max(0, (x - left) / Math.max(0.01, widths[m]))));
}

export interface Pixels { data: Uint8ClampedArray; width: number; height: number }
const GRID = 8; // px between the points that are worked out; the bend between them is straight enough

/**
 * A piece of one staff's band, laid straight: from..to in staff spaces across the system. The photo's own colours, only
 * the bends of the paper are taken out.
 */
export function straighten(page: Pixels, system: ScanSystem, k: number, band: Band, from: number, to: number, perSpace: number): Pixels {
  const { width: pw, height: ph, data } = page, gaps = gapsOf(system, pw / ph);
  const width = Math.max(1, Math.round((to - from) * perSpace)), height = Math.max(1, Math.round((band.up + band.down) * perSpace));
  const out = new Uint8ClampedArray(width * height * 4), columns = Math.ceil(width / GRID) + 1, rows = Math.ceil(height / GRID) + 1;
  const xs = new Float32Array(columns * rows), ys = new Float32Array(columns * rows);
  const total = system.widths.reduce((a, b) => a + b, 0);
  for (let j = 0; j < rows; j++) for (let i = 0; i < columns; i++) {
    const x = from + (i * GRID + 0.5) / perSpace, inner = Math.min(total, Math.max(0, x)), u = along(system.widths, inner), v = (j * GRID + 0.5) / perSpace - band.up;
    const p = pointAt(system, k, u, v, gaps);
    if (x !== inner) { // beyond the barlines the paper goes on as it was
      const end = x < 0 ? [0, 1] : [4 * system.widths.length, 4 * system.widths.length - 1];
      const a = on(system, k, end[0], 0), b = on(system, k, end[1], 0), one = system.widths[x < 0 ? 0 : system.widths.length - 1] / 4;
      for (const n of [0, 1] as const) p[n] += ((a[n] - b[n]) * Math.abs(x - inner)) / Math.max(0.01, one);
    }
    xs[j * columns + i] = p[0] * pw - 0.5;
    ys[j * columns + i] = p[1] * ph - 0.5;
  }
  for (let y = 0, o = 0; y < height; y++) {
    const j = Math.floor(y / GRID), t = y / GRID - j;
    for (let x = 0; x < width; x++, o += 4) {
      const i = Math.floor(x / GRID), s = x / GRID - i, a = j * columns + i, c = a + columns;
      const px = (xs[a] * (1 - s) + xs[a + 1] * s) * (1 - t) + (xs[c] * (1 - s) + xs[c + 1] * s) * t;
      const py = (ys[a] * (1 - s) + ys[a + 1] * s) * (1 - t) + (ys[c] * (1 - s) + ys[c + 1] * s) * t;
      const qx = Math.min(pw - 1.001, Math.max(0, px)), qy = Math.min(ph - 1.001, Math.max(0, py)), ix = qx | 0, iy = qy | 0, fx = qx - ix, fy = qy - iy;
      const q = (iy * pw + ix) * 4, r = q + pw * 4, w00 = (1 - fx) * (1 - fy), w10 = fx * (1 - fy), w01 = (1 - fx) * fy, w11 = fx * fy;
      for (let n = 0; n < 3; n++) out[o + n] = data[q + n] * w00 + data[q + 4 + n] * w10 + data[r + n] * w01 + data[r + 4 + n] * w11;
      out[o + 3] = 255;
    }
  }
  return { data: out, width, height };
}

/** The place (0..1) of a beat in a measure, between the notes of all voices. */
export function placeOfBeat(system: ScanSystem, measure: number, beat: number, length: number): number {
  const by = new Map<number, number[]>();
  for (const line of system.notes) for (const [on, x] of line[measure] ?? []) by.set(on, [...(by.get(on) ?? []), x]);
  const known = [...by].map(([on, x]) => [on, x.sort((a, b) => a - b)[x.length >> 1]] as Point).sort((a, b) => a[0] - b[0]);
  if (!known.length || known[0][0] > 0) known.unshift([0, 0.08]);
  known.push([Math.max(length, known[known.length - 1][0] + 0.01), 1]);
  const i = Math.max(1, known.findIndex((p) => p[0] > beat)), a = known[i - 1], b = known[i];
  return beat >= known[known.length - 1][0] ? 1 : a[1] + ((b[1] - a[1]) * (beat - a[0])) / (b[0] - a[0]);
}
