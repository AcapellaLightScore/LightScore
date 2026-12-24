import { subscribeTheme, type ThemeSnapshot } from './design-system/theme';

// The cloth the repertoire lies on (D67): plain-woven linen, its threads as uneven as spun flax, so
// that it reads as cloth and never as a grid. One tile, worked out once on the device (seeded, so
// the same everywhere) and laid over the ground's own colour as light and shade.

const N = 512; // the tile, in texture pixels: 256 CSS px wide, crisp on a 2x screen
const SLUBS = 32; // how often a thread swells and thins along the tile

function random(seed: number) {
  let s = seed;
  return () => (s = (s * 16807) % 2147483647) / 2147483647;
}

interface Thread {
  at: number;
  width: number;
  shade: number;
}

/** The threads across the tile, and which one lies at each pixel. */
function threads(rnd: () => number): { all: Thread[]; of: Int16Array } {
  const all: Thread[] = [];
  for (let at = 0; at < N; ) {
    let width = 3 + rnd() * 2.6;
    if (N - at - width < 3) width = N - at;
    all.push({ at, width, shade: rnd() });
    at += width;
  }
  const of = new Int16Array(N);
  all.forEach(({ at, width }, k) => {
    for (let i = Math.ceil(at); i < at + width && i < N; i++) of[i] = k;
  });
  return { all, of };
}

/** Paints the weave into `data` (RGBA, N x N): light and shade in the two paints, as strong as `weave`. */
export function weave(data: Uint8ClampedArray, weave: number, light: [number, number, number], shade: [number, number, number]) {
  const rnd = random(9);
  const warp = threads(rnd);
  const weft = threads(rnd);
  const nap = Float32Array.from({ length: N * N }, () => rnd() - 0.5);
  const knots = Array.from({ length: SLUBS + 1 }, rnd);
  knots[SLUBS] = knots[0];
  const slub = Float32Array.from({ length: N }, (_, i) => {
    const u = (i / N) * SLUBS;
    const k = Math.floor(u);
    return knots[k] + (knots[k + 1] - knots[k]) * (u - k);
  });
  for (let j = 0; j < N; j++) {
    for (let i = 0; i < N; i++) {
      const a = warp.of[i];
      const b = weft.of[j];
      const p = warp.all[a];
      const q = weft.all[b];
      const u = (i - p.at) / p.width - 0.5;
      const v = (j - q.at) / q.width - 0.5;
      // Over and under by turns; each thread is round, and dips where it goes under its neighbours.
      const over = (a + b) % 2 === 0;
      const round = over ? (1 - 4 * u * u) * (1 - 1.2 * v * v) : (1 - 4 * v * v) * (1 - 1.2 * u * u);
      const spun = over ? p.shade * 0.75 + slub[(j + a * 37) % N] * 0.5 : q.shade * 0.75 + slub[(i + b * 53) % N] * 0.5;
      const height = (round * 0.55 + spun + nap[j * N + i] * 0.45 - 0.85) * weave;
      const [red, green, blue] = height > 0 ? light : shade;
      const k = (j * N + i) * 4;
      data[k] = red;
      data[k + 1] = green;
      data[k + 2] = blue;
      data[k + 3] = height > 0 ? height * 255 : -height * 255 * SHADE;
    }
  }
}
// On so dark a ground, shade has to be laid on this much thicker than light to weigh the same.
const SHADE = 10;

function publish(theme: ThemeSnapshot) {
  const tile = document.createElement('canvas');
  tile.width = tile.height = N;
  const ctx = tile.getContext('2d')!;
  const image = ctx.createImageData(N, N);
  const paint = (role: 'print-relief-light' | 'print-relief-dark'): [number, number, number] => {
    const { r, g, b } = theme.color(role);
    return [r, g, b];
  };
  weave(image.data, Number(theme.roles['library-linen-weave']), paint('print-relief-light'), paint('print-relief-dark'));
  ctx.putImageData(image, 0, 0);
  document.documentElement.style.setProperty('--ds-library-linen-live', `url(${tile.toDataURL('image/png')})`);
}

let laid = false;
/** Lays the cloth under the repertoire (once; anew with another theme). */
export function layLinen() {
  if (laid) return;
  laid = true;
  subscribeTheme(publish, { immediate: true });
}
