// The small keyboard before beat 0 as a real one (D56): ivory with its grain, a nose that rounds
// away from the lamp, ebony standing above it and throwing its shadow onto the keys beside it.
// Painted once per size and theme and stamped into the roll's pre-painted content.
import { getThemeRevision, readTheme } from './design-system/theme';

/** Room around the keys in the picture, for the shadow of the whole keyboard on the paper. */
export const KEYS_PAD = 16;
const BLACK = new Set([1, 3, 6, 8, 10]);
const pitchClass = (midi: number) => ((midi % 12) + 12) % 12;
const isBlack = (midi: number) => BLACK.has(pitchClass(midi));

export interface KeysShape { lo: number; hi: number; rowHeight: number; width: number; dpr: number; label: (midi: number) => string }

let picture: { key: string; canvas: HTMLCanvasElement } | null = null;

/** The keys lo..hi, highest on top, one row each; (KEYS_PAD, KEYS_PAD) is the top left key's corner. */
export function pianoKeys(shape: KeysShape): HTMLCanvasElement {
  const key = [getThemeRevision(), shape.lo, shape.hi, shape.rowHeight, shape.width, shape.dpr].join('|');
  if (picture?.key !== key) picture = { key, canvas: paint(shape) };
  return picture.canvas;
}

function paint({ lo, hi, rowHeight, width, dpr, label }: KeysShape): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  const height = (hi - lo + 1) * rowHeight;
  canvas.width = Math.ceil((width + 2 * KEYS_PAD) * dpr);
  canvas.height = Math.ceil((height + 2 * KEYS_PAD) * dpr);
  const ctx = canvas.getContext('2d')!;
  ctx.scale(dpr, dpr);
  ctx.translate(KEYS_PAD, KEYS_PAD);
  const theme = readTheme();
  const ivory = theme.color('score-key-ivory');
  const worn = theme.color('score-key-ivory-worn');
  const gloss = theme.color('score-key-gloss');
  const grain = theme.color('score-key-grain');
  const nose = theme.color('score-key-nose');
  const ebony = theme.color('score-key-ebony');
  const ebonyLit = theme.color('score-key-ebony-lit');
  const lamp = theme.color('print-relief-light');
  const shade = theme.color('print-relief-dark');
  const top = (midi: number) => (hi - midi) * rowHeight;
  const small = Math.min(1, rowHeight / 20); // low rows: smaller bevels and shadows
  let seed = 5;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const across = (x0: number, x1: number, stops: [number, string][]) => {
    const g = ctx.createLinearGradient(x0, 0, x1, 0);
    for (const [at, color] of stops) g.addColorStop(at, color);
    return g;
  };
  const cast = (alpha: number, blur: number, dx: number, dy: number) => {
    ctx.shadowColor = shade.rgba(alpha);
    ctx.shadowBlur = blur * dpr; // (shadows are measured in device px, whatever the scale)
    ctx.shadowOffsetX = dx * dpr;
    ctx.shadowOffsetY = dy * dpr;
  };

  // The bed: what shows in the gaps between the keys, and the keyboard's shadow on the paper.
  ctx.save();
  cast(0.85, 11, 4, 4);
  ctx.fillStyle = shade.css;
  ctx.fillRect(-1, 0, width, height);
  ctx.restore();

  // Between two white keys with a black one in between, the join sits mid-way through its row.
  const upper = (m: number) => (m < hi && isBlack(m + 1) ? top(m + 1) + rowHeight / 2 : top(m));
  const lower = (m: number) => (m > lo && isBlack(m - 1) ? top(m - 1) + rowHeight / 2 : top(m) + rowHeight);
  for (let midi = lo; midi <= hi; midi++) {
    if (isBlack(midi)) continue;
    const y0 = upper(midi) + 0.6;
    const y1 = lower(midi) - 0.6;
    const h = y1 - y0;
    ctx.save();
    ctx.beginPath();
    ctx.roundRect(0, y0, width, h, [0, 3, 3, 0]);
    ctx.clip();
    const body = ctx.createLinearGradient(0, y0, width, y1);
    body.addColorStop(0, worn.css);
    body.addColorStop(0.4, ivory.css);
    body.addColorStop(1, ivory.css);
    ctx.fillStyle = body;
    ctx.fillRect(0, y0, width, h);
    for (let y = y0; y < y1; y += 0.5 + random() * 1.1) {
      ctx.fillStyle = random() < 0.5 ? grain.rgba(0.02 + random() * 0.07) : gloss.rgba(random() * 0.16);
      ctx.fillRect(0, y, width, 0.4);
    }
    // The nose rounds away from the lamp; the upper edge catches it, the lower one falls into shade.
    ctx.fillStyle = across(width - 7, width, [[0, nose.rgba(0)], [0.45, gloss.rgba(0.5)], [0.62, nose.rgba(0.28)], [1, nose.rgba(0.75)]]);
    ctx.fillRect(width - 7, y0, 7, h);
    ctx.fillStyle = gloss.rgba(0.85);
    ctx.fillRect(0, y0, width - 4, 0.8);
    const under = Math.min(4, h * 0.25);
    const foot = ctx.createLinearGradient(0, y1 - under, 0, y1);
    foot.addColorStop(0, nose.rgba(0));
    foot.addColorStop(1, nose.rgba(0.5));
    ctx.fillStyle = foot;
    ctx.fillRect(0, y1 - under, width, under);
    ctx.restore();
    if (pitchClass(midi) === 0) {
      // Engraved: dark in the cut, its lower lip catching the lamp.
      ctx.font = `600 9px ${theme.fonts['canvas-mono']}`;
      ctx.textBaseline = 'middle';
      const y = top(midi) + rowHeight / 2;
      ctx.fillStyle = gloss.rgba(0.8);
      ctx.fillText(label(midi), width - 23, y + 0.8);
      ctx.fillStyle = nose.rgba(0.82);
      ctx.fillText(label(midi), width - 23, y);
    }
  }
  // The keys disappear under the fall board on the left.
  ctx.fillStyle = across(0, 14, [[0, shade.rgba(0.7)], [1, shade.rgba(0)]]);
  ctx.fillRect(0, 0, width, height);

  const length = width * 0.62;
  for (let midi = lo; midi <= hi; midi++) {
    if (!isBlack(midi)) continue;
    const y = top(midi) + rowHeight * 0.13;
    const h = rowHeight * 0.74;
    const key = new Path2D();
    key.roundRect(-3, y, length + 3, h, [0, 2.5, 2.5, 0]);
    ctx.save();
    ctx.beginPath();
    ctx.rect(0, 0, width, height);
    ctx.clip(); // its shadow falls on the keys, not on the paper beside them
    cast(0.85, 5 * small, 3 * small, 4 * small);
    ctx.fillStyle = ebony.css;
    ctx.fill(key);
    ctx.restore();
    ctx.save();
    ctx.clip(key);
    ctx.fillStyle = ebony.css;
    ctx.fillRect(-3, y, length + 3, h);
    // Its upper face, narrower than its foot: the slope below it stays dark.
    const face = new Path2D();
    face.roundRect(-3, y + 1.6 * small, length - 0.5 - 3 * small, h - 5.2 * small, [0, 2, 2, 0]);
    const sheen = ctx.createLinearGradient(0, y, 6, y + h);
    sheen.addColorStop(0, ebonyLit.css);
    sheen.addColorStop(1, ebonyLit.rgba(0.25));
    ctx.fillStyle = sheen;
    ctx.fill(face);
    ctx.fillStyle = across(0, length, [[0, lamp.rgba(0.12)], [0.55, lamp.rgba(0.6)], [0.9, lamp.rgba(0.25)]]);
    ctx.fillRect(0, y + 1.5 * small, length - 5, 0.9);
    ctx.fillStyle = across(length - 6, length, [[0, lamp.rgba(0)], [0.3, lamp.rgba(0.2)], [1, lamp.rgba(0.02)]]);
    ctx.fillRect(length - 6, y + 1, 6, h - 3);
    ctx.restore();
  }
  return canvas;
}
