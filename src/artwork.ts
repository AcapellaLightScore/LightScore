import { memoizeByTheme, readTheme, subscribeTheme } from './design-system/theme';
import type { Score } from './score';
import { colorForPart } from './palette';
import { withAlpha } from './theme';
import { NIGHT_PAPER, paintPaper, STILL } from './paper';
import { drawLightRibbons, RibbonField } from './lightRibbons';
import { broadNib, pointedPen, type Pt } from './pen';
import { gouache, paintsGouache } from './printMaterial';
import { reliefPicture } from './relief';

export interface RibbonOptions {
  voices: number;
  x0: number;
  x1: number;
  cy: number;
  gap: number;
  amp: number;
  line?: number;
  halo?: number;
  bead?: number;
}

/** One voice's ribbon at time t: parting from the others in the middle, meeting them at both ends. */
export function ribbonPoints(i: number, o: RibbonOptions, t: number, steps: number, swing = 1): Pt[] {
  const k = i - (o.voices - 1) / 2;
  const pts: Pt[] = [];
  const amp = o.amp * swing;
  for (let s = 0; s <= steps; s++) {
    const u = s / steps;
    const env = Math.pow(Math.sin(Math.PI * u), 1.25);
    const wave = Math.sin(u * (2.3 + i * 0.31) * Math.PI + t * (0.42 + i * 0.05) + i * 1.7) * amp;
    const swell = Math.sin(u * Math.PI * 1.15 + t * 0.23) * amp * 0.55;
    const breathe = 1 + Math.sin(t * 0.3 + i * 0.8) * 0.12;
    pts.push([o.x0 + (o.x1 - o.x0) * u, o.cy + k * o.gap * env * breathe + wave * env * 0.8 + swell * (0.3 + env * 0.7)]);
  }
  return pts;
}

/** Lets the ribbons melt into the ground at both ends. */
export function fadeEnds(ctx: CanvasRenderingContext2D, w: number, h: number, o: RibbonOptions, left: number, right: number) {
  ctx.save();
  ctx.globalCompositeOperation = 'destination-out';
  const span = o.x1 - o.x0;
  const fadeL = ctx.createLinearGradient(o.x0, 0, o.x0 + span * left, 0);
  fadeL.addColorStop(0, readTheme().color('canvas-mask').rgba(1));
  fadeL.addColorStop(1, readTheme().color('canvas-mask').rgba(0));
  ctx.fillStyle = fadeL;
  ctx.fillRect(0, 0, o.x0 + span * left, h);
  const fadeR = ctx.createLinearGradient(o.x1 - span * right, 0, o.x1, 0);
  fadeR.addColorStop(0, readTheme().color('canvas-mask').rgba(0));
  fadeR.addColorStop(1, readTheme().color('canvas-mask').rgba(1));
  ctx.fillStyle = fadeR;
  ctx.fillRect(o.x1 - span * right, 0, w, h);
  ctx.restore();
}

/** How far each voice has been written `sec` seconds into the title animation, and when all are done. */
function writing(voices: number, sec: number): { progress: number[]; done: number } {
  const start = (i: number) => i * 0.42;
  const dur = 1.35;
  const ease = (u: number) => 0.35 * u * u * (3 - 2 * u) + 0.65 * u;
  const progress = Array.from({ length: voices }, (_, i) => ease(Math.min(1, Math.max(0, (sec - start(i)) / dur))));
  return { progress, done: start(voices - 1) + dur };
}

/** The app mark: four voice lines that part and meet again. `withTile` adds the app-icon tile. */
export function drawMark(ctx: CanvasRenderingContext2D, size: number, withTile: boolean) {
  ctx.clearRect(0, 0, size, size);
  if (withTile) {
    const r = size * 0.24;
    ctx.fillStyle = readTheme().color('brand-mark-tile').css;
    ctx.beginPath();
    ctx.moveTo(r, 0);
    ctx.arcTo(size, 0, size, size, r);
    ctx.arcTo(size, size, 0, size, r);
    ctx.arcTo(0, size, 0, 0, r);
    ctx.arcTo(0, 0, size, 0, r);
    ctx.fill();
  }
  const x0 = size * (withTile ? 0.19 : 0.06);
  const x1 = size * (withTile ? 0.81 : 0.94);
  // Written with a pointed pen, as in the title animation (and the app icon, public/icon-*.png).
  for (let i = 0; i < 4; i++) {
    const k = i - 1.5;
    const pts: Pt[] = [];
    for (let s = 0; s <= 48; s++) {
      const u = s / 48;
      const env = Math.sin(Math.PI * u);
      pts.push([x0 + (x1 - x0) * u, size * 0.5 + k * size * (withTile ? 0.105 : 0.12) * env + Math.sin(u * Math.PI * 2 + i * 0.9) * size * 0.03 * env]);
    }
    const stroke = new Path2D();
    pointedPen(stroke, pts, { w: Math.max(2, size * (withTile ? 0.052 : 0.07)), hair: Math.max(0.9, size * 0.018), taper: 0.12 });
    ctx.fillStyle = colorForPart(i, 4);
    ctx.fill(stroke, 'nonzero');
  }
}

/** Per-voice pitch contour, sampled at even time steps and smoothed -- the input to a cover. */
export type CoverData = { contours: number[][]; lo: number; hi: number };

export function coverDataFromScore(score: Score): CoverData {
  const samples = 64;
  const total = Math.max(1, score.totalBeats);
  const contours: number[][] = [];
  let lo = Infinity;
  let hi = -Infinity;
  for (const part of score.parts) {
    const notes = score.notes.filter((n) => n.partId === part.id).sort((a, b) => a.startBeat - b.startBeat);
    if (!notes.length) continue;
    let raw: number[] = [];
    for (let k = 0, j = 0; k <= samples; k++) {
      const at = (k / samples) * total;
      while (j + 1 < notes.length && notes[j + 1].startBeat <= at) j++;
      raw.push(notes[j].midi);
    }
    for (let pass = 0; pass < 3; pass++) raw = raw.map((m, k) => (k === 0 || k === raw.length - 1 ? m : (raw[k - 1] + 2 * m + raw[k + 1]) / 4));
    for (const m of raw) {
      lo = Math.min(lo, m);
      hi = Math.max(hi, m);
    }
    contours.push(raw);
  }
  if (!contours.length) return { contours: [], lo: 60, hi: 72 };
  return { contours, lo: lo - 2, hi: Math.max(hi + 2, lo + 6) };
}

/**
 * A song's cover: its own voice lines, smoothed into ribbons in the voice colours over two soft
 * glows (top voice and bottom voice). Same piece, same picture, on every device.
 */
export function drawCover(ctx: CanvasRenderingContext2D, w: number, h: number, data: CoverData) {
  drawPenCover(ctx, w, h, data);
}

/** The covers' smoothing (quadratic curves through the midpoints), sampled. */
export function smoothLine(at: Pt[]): Pt[] {
  const pts: Pt[] = [at[0]];
  for (let j = 1; j < at.length; j++) {
    const [px, py] = at[j - 1];
    const from = pts[pts.length - 1];
    const to: Pt = j === at.length - 1 ? at[j] : [(px + at[j][0]) / 2, (py + at[j][1]) / 2];
    for (let s = 1; s <= 6; s++) {
      const u = s / 6;
      pts.push([(1 - u) * (1 - u) * from[0] + 2 * u * (1 - u) * px + u * u * to[0], (1 - u) * (1 - u) * from[1] + 2 * u * (1 - u) * py + u * u * to[1]]);
    }
  }
  return pts;
}

/** Paper design: the song's voice lines written with a broad nib in the voice colours on night paper. */
function drawPenCover(ctx: CanvasRenderingContext2D, w: number, h: number, data: CoverData) {
  const count = data.contours.length;
  paintPaper(ctx, 0, 0, w, h, STILL, 'surface', NIGHT_PAPER);
  if (!count) return;
  const scale = Math.max(0.6, Math.min(1.4, w / 260));
  const strokes: [Path2D, string][] = [];
  data.contours.forEach((contour, i) => {
    const n = contour.length - 1;
    const at = contour.map((m, k) => [w * 0.05 + (k / n) * w * 0.9, h * 0.86 - ((m - data.lo) / (data.hi - data.lo)) * h * 0.72] as Pt);
    const pts = smoothLine(at);
    const stroke = new Path2D();
    broadNib(stroke, pts, { w: 3.6 * scale, angle: 35, floor: 0.22, taper: 0.05 });
    strokes.push([stroke, colorForPart(i, count)]);
  });
  // D51: where the theme paints in gouache (night paper), the lines are paint with a body, laid
  // opaquely on the card (printMaterial.ts); otherwise ink in the theme's alpha, as before.
  const theme = readTheme();
  const body = paintsGouache(theme);
  const alpha = body ? 1 : Number(theme.roles['artwork-cover-voice-alpha']);
  const write = (c: CanvasRenderingContext2D) => {
    for (const [stroke, color] of strokes) {
      c.fillStyle = withAlpha(color, alpha);
      c.fill(stroke, 'nonzero');
    }
  };
  if (body) gouache(ctx, write, theme);
  else write(ctx);
  if (Number(theme.roles['print-relief'])) cutWindow(ctx, w, h);
}

/**
 * The song card is thick paper with a window cut into it, and the lines are painted on the sheet
 * behind (D56): the wall of the cut and the shadow it throws, its corners as round and its edge as
 * uneven as a knife leaves them. The same picture for every cover of a size.
 */
const windowCuts = memoizeByTheme(() => new Map<string, { relief: HTMLCanvasElement; outside: HTMLCanvasElement }>());
export function cutWindow(ctx: CanvasRenderingContext2D, w: number, h: number) {
  const { a, b } = ctx.getTransform();
  const scale = Math.hypot(a, b);
  const cuts = windowCuts();
  const key = `${w}|${h}|${scale}`;
  let cut = cuts.get(key);
  if (!cut) {
    if (cuts.size > 12) cuts.clear(); // (a window being resized goes through many)
    const theme = readTheme();
    const paints = { light: theme.color('print-relief-light'), dark: theme.color('print-relief-dark'), wall: theme.color('print-card-cut'), sheet: theme.color('canvas-mask') };
    const small = Math.min(1, h / 110); // the phone's little windows: a finer cut
    const pad = 2;
    const shape = { w: w - 2 * pad, h: h - 2 * pad, r: 10 * Math.max(0.7, small), pad, sunk: true, height: 2.4 * small, shoulder: 3.2 * small, wobble: 1, light: 0.4, dark: 0.9, cast: 9 * small, castAlpha: 0.6, wall: 3.4 * Math.max(0.6, small) };
    cut = { relief: reliefPicture(shape, scale, paints), outside: reliefPicture({ ...shape, outside: true }, scale, paints) };
    cuts.set(key, cut);
  }
  ctx.drawImage(cut.relief, 0, 0, w, h);
  ctx.save();
  ctx.globalCompositeOperation = 'destination-out';
  ctx.drawImage(cut.outside, 0, 0, w, h);
  ctx.restore();
}

/**
 * Draws the voice lines on `canvas` every frame (~30fps) until the returned stop function is called.
 * Draws a single still frame for people who ask for reduced motion, and skips frames while the
 * tab is hidden.
 */
export interface RibbonTiming {
  after?: Promise<void>; // start writing the lines once this resolves
  pace?: number; // below 1: written, and swaying, more slowly and calmly
  swarm?: boolean; // all lines set off almost together, loosely staggered, instead of one by one
  onFront?: (x: number) => void; // each frame while writing: how far the foremost tip has come (canvas px)
}

// The swarm's stagger per line, in seconds of writing time.
const SWARM_DELAY = [0, 0.1, 0.04, 0.15, 0.07, 0.12, 0.02];
const SWARM_DUR = 2.4;

export function animateRibbons(canvas: HTMLCanvasElement, layout: (w: number, h: number) => RibbonOptions, timing: RibbonTiming = {}): () => void {
  const { after, pace = 1, swarm = false, onFront } = timing;
  // (The lines are first written by a pen, then turned into light -- see lightRibbons.ts.)
  const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let raf = 0;
  let last = 0;
  // The lines are written from `after` on (at once when there is nothing to wait for).
  let start = after ? Infinity : performance.now();
  void after?.then(() => (start = performance.now()));
  // Lines of light that answer the pointer (see lightRibbons.ts).
  const field = !still && canvas.parentElement ? new RibbonField(canvas.parentElement, canvas) : null;
  const frame = (now: number) => {
    raf = still ? 0 : requestAnimationFrame(frame);
    // About 30 frames a second; the interactive lines run at the full rate (strings, sparks).
    if (!still && (document.hidden || now - last < (field ? 0 : 32))) return;
    field?.step(Math.min(0.1, (now - last) / 1000), now / 1000);
    last = now;
    const prepared = prepareCanvas(canvas);
    if (!prepared) return;
    // `pace` below 1: the lines are written, and sway, more slowly and calmly.
    const sec = still ? 99 : Math.max(0, (now - start) / 1000) * pace;
    const o = layout(prepared.w, prepared.h);
    const { progress, done } = swarm ? swarmWriting(o.voices, sec) : writing(o.voices, sec);
    if (onFront && sec > 0 && sec < done) onFront(o.x0 + Math.max(...progress) * (o.x1 - o.x0));
    const lit = Math.min(1, Math.max(0, (sec - done) / 1.4));
    drawLightRibbons(prepared.ctx, prepared.w, prepared.h, 12 + sec, o, progress, lit * lit * (3 - 2 * lit), field, now / 1000);
  };
  raf = requestAnimationFrame(frame);
  const onResize = () => {
    if (still) requestAnimationFrame(frame);
  };
  window.addEventListener('resize', onResize);
  const stopTheme = subscribeTheme(onResize);
  return () => {
    stopTheme();
    cancelAnimationFrame(raf);
    window.removeEventListener('resize', onResize);
    field?.dispose();
  };
}

/** Lines written almost together, loosely staggered (see RibbonTiming.swarm). */
function swarmWriting(voices: number, sec: number): { progress: number[]; done: number } {
  const ease = (u: number) => 0.35 * u * u * (3 - 2 * u) + 0.65 * u;
  const delay = (i: number) => SWARM_DELAY[i % SWARM_DELAY.length];
  const progress = Array.from({ length: voices }, (_, i) => ease(Math.min(1, Math.max(0, (sec - delay(i)) / SWARM_DUR))));
  return { progress, done: Math.max(...Array.from({ length: voices }, (_, i) => delay(i))) + SWARM_DUR };
}

/** Sizes a canvas's backing store to its laid-out CSS size × devicePixelRatio (capped) and returns a ready context. */
export function prepareCanvas(canvas: HTMLCanvasElement): { ctx: CanvasRenderingContext2D; w: number; h: number } | null {
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  if (!w || !h) return null;
  const ratio = Math.min(2, window.devicePixelRatio || 1);
  const pw = Math.round(w * ratio);
  const ph = Math.round(h * ratio);
  if (canvas.width !== pw || canvas.height !== ph) {
    canvas.width = pw;
    canvas.height = ph;
  }
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  return { ctx, w, h };
}
