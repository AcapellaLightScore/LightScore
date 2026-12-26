// Real relief (D56): a shape in the card as a height, lit by the one warm lamp from the upper left.
//
// Embossed controls, the pits they sink into, the trays, the window the roll lies in, the windows on
// the song cards and the slots of the roll are all the same thing: card that rises or falls along an
// outline. Here that is worked out per pixel once -- the slope toward the lamp, the cut wall, the
// shadow a wall throws -- and used as a picture from then on: as a nine-slice border image (the CSS
// inputs printMaterial.ts publishes) or stamped into a pre-painted canvas. Nothing runs per frame.
//
// Only light and shade are drawn, on transparent: the paper beneath keeps its own grain and colour.
import type { Color } from './design-system/theme';

export interface Relief {
  /** The outline: a rounded rectangle, in CSS px. */
  w: number;
  h: number;
  r: number;
  /** Room around it, for the shadow it casts. */
  pad: number;
  /** Down into the card rather than up out of it. */
  sunk?: boolean;
  /** How far up or down (CSS px), and over what width the card bends there. */
  height: number;
  shoulder: number;
  /** How unevenly the edge runs (CSS px): paper is never cut or pressed quite straight. */
  wobble?: number;
  /** Cast shadow: how far it falls, and how dark. */
  cast?: number;
  castAlpha?: number;
  /** How strongly the slopes catch the lamp, or fall into shade. */
  light?: number;
  dark?: number;
  /** An even veil: of light on a raised face, of shade on a sunken floor. */
  face?: number;
  /** The width of a cut wall (CSS px), drawn in `paints.wall`: the card's own thickness, seen. */
  wall?: number;
  /**
   * Fill what lies outside a cut, in its lower half, in the card's own paint: there the card's edge
   * comes up into the picture. (Above and beside it the picture lies on the card itself.)
   */
  sheet?: boolean;
  /** Only what lies outside the outline, solid: to cut a picture to the same uneven edge. */
  outside?: boolean;
}
export interface ReliefPaints { light: Color; dark: Color; wall?: Color; sheet?: Color }

// Toward the lamp: straight up, and out of the page. The eye takes light to come from above, and from one
// place only (D78; until then it came from the upper left).
const LAMP = (() => {
  const v = [0, -0.88, 0.62];
  const n = Math.hypot(...v);
  return v.map((a) => a / n);
})();
const LAMP_FLAT = Math.hypot(LAMP[0], LAMP[1]);

const clamp01 = (v: number) => Math.max(0, Math.min(1, v));
const smooth = (from: number, to: number, v: number) => {
  const t = clamp01((v - from) / (to - from));
  return t * t * (3 - 2 * t);
};

/** Smooth noise around 0 (-0.5..0.5), the same on every visit; it repeats after `wrap` cells. */
const GRID = 64;
const CELL = 3.1; // CSS px per cell of the finer noise
/** An uneven edge repeats after this many CSS px: a straight stretch this long tiles seamlessly. */
export const EDGE_REPEAT = GRID * CELL;
const grid = (() => {
  let s = 1912;
  return Float32Array.from({ length: GRID * GRID }, () => (s = (s * 16807) % 2147483647) / 2147483647);
})();
function unevenness(x: number, y: number, wrap: number): number {
  const i = Math.floor(x);
  const j = Math.floor(y);
  const ease = (t: number) => t * t * (3 - 2 * t);
  const u = ease(x - i);
  const v = ease(y - j);
  const at = (a: number, b: number) => grid[(((b % wrap) + wrap) % wrap) * GRID + (((a % wrap) + wrap) % wrap)];
  return (at(i, j) * (1 - u) + at(i + 1, j) * u) * (1 - v) + (at(i, j + 1) * (1 - u) + at(i + 1, j + 1) * u) * v - 0.5;
}

/**
 * The relief as a picture of (w + 2 pad) x (h + 2 pad) CSS px at `scale` device px each. `cut` takes
 * the same outline, solid inside: a mask that fits the picture to the pixel.
 */
export function reliefPicture(shape: Relief, scale: number, paints: ReliefPaints, cut?: HTMLCanvasElement): HTMLCanvasElement {
  const { w, h, r, pad, sunk = false, height, shoulder, wobble = 0, cast = 0, castAlpha = 0, light = 0.5, dark = 1.15, face = 0, wall = 0 } = shape;
  const canvas = document.createElement('canvas');
  const W = (canvas.width = Math.max(1, Math.round((w + 2 * pad) * scale)));
  const H = (canvas.height = Math.max(1, Math.round((h + 2 * pad) * scale)));
  const ctx = canvas.getContext('2d')!;
  const img = ctx.createImageData(W, H);
  const mask = cut && ctx.createImageData(W, H);
  /** Distance to the outline: negative inside. */
  const outline = (x: number, y: number) => {
    const qx = Math.abs(x - w / 2) - w / 2 + r;
    const qy = Math.abs(y - h / 2) - h / 2 + r;
    return Math.hypot(Math.max(qx, 0), Math.max(qy, 0)) + Math.min(Math.max(qx, qy), 0) - r;
  };
  const edge = wobble ? (x: number, y: number) => outline(x, y) + (unevenness(x / CELL, y / CELL, GRID) * 0.5 + unevenness(x / CELL / 4, y / CELL / 4, GRID / 4)) * wobble : outline;
  const up = sunk ? -height : height;
  const heightAt = (x: number, y: number) => {
    const t = clamp01(-edge(x, y) / shoulder);
    return up * (1 - (1 - t) * (1 - t));
  };
  const D = 0.34;
  const aa = 0.5 / scale + 0.15;
  const { light: lamp, dark: shade, wall: wallPaint, sheet } = paints;
  const reach = Math.max(shoulder, cast * 2, wall) + 2;
  for (let j = 0; j < H; j++) {
    for (let i = 0; i < W; i++) {
      const x = (i + 0.5) / scale - pad;
      const y = (j + 0.5) / scale - pad;
      // Flat card, well inside the edge: only the even veil (and nothing to work out).
      const deep = outline(x, y) < -reach - wobble;
      if (mask && deep) mask.data[(j * W + i) * 4 + 3] = 255;
      if (deep && !face) continue;
      const q = deep ? -reach : edge(x, y);
      let lit = 0;
      let dim = 0;
      if (!deep && height) {
        const nx = -(heightAt(x + D, y) - heightAt(x - D, y)) / (2 * D);
        const ny = -(heightAt(x, y + D) - heightAt(x, y - D)) / (2 * D);
        const s = (nx * LAMP[0] + ny * LAMP[1] + LAMP[2]) / Math.hypot(nx, ny, 1) - LAMP[2];
        if (s > 0) lit = s * light;
        else dim = -s * dark;
      }
      const inside = smooth(aa, -aa, q);
      if (mask) mask.data[(j * W + i) * 4 + 3] = 255 * inside;
      if (sunk) {
        // The wall toward the lamp throws its shadow onto the floor.
        const shadow = cast && !deep ? smooth(-cast, 0.5, edge(x, y - cast * 0.8)) * inside * castAlpha : 0;
        dim = 1 - (1 - dim) * (1 - shadow) * (1 - inside * face);
      } else {
        // It stands on the card: a close, dark shadow where it touches, a wide faint one beyond.
        const beyond = 1 - inside;
        const close = smooth(cast * 0.55, -cast * 0.35, edge(x, y - cast * 0.35)) * castAlpha;
        const wide = smooth(cast * 1.8, -cast, edge(x, y - cast)) * castAlpha * 0.8;
        dim = 1 - (1 - dim) * (1 - beyond * close) * (1 - beyond * wide);
        lit = 1 - (1 - lit) * (1 - inside * face);
      }
      // Light over shade, as one colour and one alpha.
      let a = dim + lit * (1 - dim);
      let f = a > 0 ? (lit * (1 - dim)) / a : 0;
      let red = shade.r + (lamp.r - shade.r) * f;
      let green = shade.g + (lamp.g - shade.g) * f;
      let blue = shade.b + (lamp.b - shade.b) * f;
      if (wall && wallPaint && q > -wall - 1 && q < 1) {
        // The cut: which way its wall faces decides whether the lamp reaches it.
        const gx = outline(x + D, y) - outline(x - D, y);
        const gy = outline(x, y + D) - outline(x, y - D);
        const g = Math.hypot(gx, gy) || 1;
        const facing = (-gx * LAMP[0] - gy * LAMP[1]) / g / LAMP_FLAT; // 1: straight at the lamp
        const width = wall * (0.72 + 0.28 * facing);
        const on = inside * smooth(-width - aa, -width + aa, q) * wallPaint.a;
        // (Deeper down the wall less light arrives: it fades toward the floor rather than ending in a line.)
        const bright = smooth(-0.55, 1.05, facing) * (1 - 0.62 * smooth(0, -width, q));
        const mix = (paint: number, dark0: number) => dark0 + (paint - dark0) * (0.16 + 0.84 * bright);
        red += (mix(wallPaint.r, shade.r) - red) * on;
        green += (mix(wallPaint.g, shade.g) - green) * on;
        blue += (mix(wallPaint.b, shade.b) - blue) * on;
        a += (1 - a) * on;
      }
      if (shape.outside) a = 0;
      if (((shape.sheet && y > h / 2) || shape.outside) && sheet && inside < 1) {
        const on = 1 - inside;
        f = on / Math.max(on + a * (1 - on), 1e-6);
        red += (sheet.r - red) * f;
        green += (sheet.g - green) * f;
        blue += (sheet.b - blue) * f;
        a = on + a * (1 - on);
      }
      if (a <= 0.002) continue;
      const k = (j * W + i) * 4;
      img.data[k] = red;
      img.data[k + 1] = green;
      img.data[k + 2] = blue;
      img.data[k + 3] = Math.min(255, a * 255);
    }
  }
  ctx.putImageData(img, 0, 0);
  if (cut && mask) {
    cut.width = W;
    cut.height = H;
    cut.getContext('2d')!.putImageData(mask, 0, 0);
  }
  return canvas;
}
