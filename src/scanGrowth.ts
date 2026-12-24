import { cutWindow, prepareCanvas, smoothLine, type CoverData } from './artwork';
import { getThemeRevision, readTheme, subscribeTheme } from './design-system/theme';
import { colorForPart } from './palette';
import { NIGHT_PAPER, paintPaper, STILL } from './paper';
import { broadNib, type Pt } from './pen';
import { gouache, paintsGouache } from './printMaterial';
import { withAlpha } from './theme';
import type { Growth } from './transcription-model';

// A scan's progress as voice lines growing through a window in its card (owner, 24 Dec 2026): what
// has been read lies there as paint, like the lines on a song card; in front of it the lines are
// still light, the title screen's, and feel their way on. Paint never runs ahead of the pages
// that are really read. When the scan is done, the lines settle into the piece's own.

const SAMPLES = 64; // per line, as the covers have
const STAND_IN = 4; // voices drawn while nobody knows how many there are
const FEATHER = 44; // px over which light sets into paint
const SETTLE_SEC = 2.6; // the lines becoming the piece's own
const MARGIN = 16;

/** Lines as heights 0 (bottom) .. 1 (top) at SAMPLES + 1 even steps, the highest voice first. */
type Lines = number[][];

const smooth = (u: number) => (u <= 0 ? 0 : u >= 1 ? 1 : u * u * (3 - 2 * u));

/** The same few calm lines for the same scan, every time it is shown. */
function standIn(id: string): Lines {
  let seed = 7;
  for (const c of id) seed = (seed * 31 + c.charCodeAt(0)) >>> 0;
  const next = () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 2 ** 32);
  return Array.from({ length: STAND_IN }, (_, i) => {
    const waves = [2.2, 4.6, 8.3].map((f, k) => ({ f: f * (0.8 + next() * 0.5), phase: next() * 7, size: [0.1, 0.075, 0.04][k] }));
    const middle = 0.86 - (i / (STAND_IN - 1)) * 0.72;
    return Array.from({ length: SAMPLES + 1 }, (_, s) => middle + waves.reduce((sum, w) => sum + w.size * Math.sin((s / SAMPLES) * w.f * Math.PI + w.phase), 0));
  });
}

export function linesOf(data: CoverData): Lines {
  return data.contours.map((contour) => contour.map((midi) => (midi - data.lo) / (data.hi - data.lo)));
}

export interface GrowthPicture {
  lines: Lines;
  from: Lines | null; // what the lines are settling from, voice by voice; null: they are themselves
  solid: number; // how far they are paint (0..1)
  front: number; // how far they have felt their way (0..1)
  life: number; // how much the unset part moves (0..1)
  light: number; // how much it shines (0..1)
  pages: string[];
}

let painted = new WeakMap<Lines, { key: string; canvas: HTMLCanvasElement }>();

function lineAt(lines: Lines, i: number, w: number, h: number): Pt[] {
  const top = h * 0.17;
  const span = h * 0.66;
  return smoothLine(lines[i].map((y, k) => [MARGIN + (k / SAMPLES) * (w - 2 * MARGIN), top + (1 - y) * span]));
}
const nibWidth = (h: number) => Math.min(4.2, Math.max(2.8, h * 0.046));

/** The set lines, painted once per piece and size (see drawPenCover). */
function paint(ctx: CanvasRenderingContext2D, w: number, h: number, lines: Lines) {
  const key = `${ctx.canvas.width}|${ctx.canvas.height}|${getThemeRevision()}`;
  const known = painted.get(lines);
  if (known?.key === key) return known.canvas;
  const canvas = document.createElement('canvas');
  canvas.width = ctx.canvas.width;
  canvas.height = ctx.canvas.height;
  const on = canvas.getContext('2d')!;
  on.setTransform(ctx.getTransform());
  const theme = readTheme();
  const body = paintsGouache(theme);
  const alpha = body ? 1 : Number(theme.roles['artwork-cover-voice-alpha']);
  const write = (c: CanvasRenderingContext2D) => {
    lines.forEach((_, i) => {
      const stroke = new Path2D();
      broadNib(stroke, lineAt(lines, i, w, h), { w: nibWidth(h), angle: 35, floor: 0.3, taper: 0.02 });
      c.fillStyle = withAlpha(colorForPart(i, lines.length), alpha);
      c.fill(stroke, 'nonzero');
    });
  };
  if (body) gouache(on, write, theme);
  else write(on);
  painted.set(lines, { key, canvas });
  return canvas;
}

/** One picture at time t (seconds). */
export function drawGrowth(ctx: CanvasRenderingContext2D, w: number, h: number, t: number, g: GrowthPicture) {
  const theme = readTheme();
  const paper = theme.material.surface === 'paper';
  const role = (name: string) => Number(theme.roles[name]);
  ctx.clearRect(0, 0, w, h);
  if (paper) paintPaper(ctx, 0, 0, w, h, STILL, 'surface', NIGHT_PAPER);
  pageMarks(ctx, w, h, g.pages);

  const run = w - 2 * MARGIN;
  const set = MARGIN + g.solid * run;
  const ahead = MARGIN + g.front * run;
  const count = g.lines.length;
  const nib = nibWidth(h);
  const small = Math.min(1, w / 700);
  if (g.solid < 1) {
    const ramp = 120 * small + 40; // px from the set part to where the lines move freely
    ctx.save();
    ctx.beginPath();
    ctx.rect(set - FEATHER, 0, w, h);
    ctx.clip();
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    for (let i = 0; i < count; i++) {
      const color = colorForPart(i, count);
      const phase = i * 2.4 + 0.7;
      // Each line feels forward and draws back a little, in its own time.
      const reach = (Math.sin(t * 0.43 + phase) * 0.6 + Math.sin(t * 1.07 + phase * 1.9) * 0.4) * 42 * small * g.life;
      const tip = Math.min(w - MARGIN, ahead + reach);
      const own = lineAt(g.lines, i, w, h);
      const old = g.from ? lineAt(g.from, i, w, h) : null;
      const pts: Pt[] = [];
      for (let j = 0; j < own.length; j++) {
        const x = own[j][0];
        const y = old ? own[j][1] + (old[j][1] - own[j][1]) * smooth((x - set) / 170) : own[j][1];
        if (x > tip) {
          if (pts.length) {
            const [px, py] = pts[pts.length - 1];
            const k = (tip - px) / (x - px || 1);
            if (k > 0.02) pts.push([tip, py + (bend(i, tip, y) - py) * k]);
          }
          break;
        }
        pts.push([x, bend(i, x, y)]);
      }
      if (pts.length < 2) continue;

      function bend(voice: number, x: number, y: number) {
        const d = x - set;
        if (d <= 0 || !g.life) return y;
        const free = smooth(d / ramp) * g.life;
        // Waves running out to the tip, shorter and livelier than the title's: it is looking for something.
        const wave = Math.sin(d * 0.034 - t * 1.6 + phase) * 0.75 + Math.sin(d * 0.061 - t * 2.5 + phase * 2.1) * 0.32 + Math.sin(t * 0.55 + voice * 1.3) * 0.5;
        const curl = Math.max(0, 1 - (tip - x) / (64 * small)) ** 2 * Math.sin(t * 1.35 + phase * 1.4) * 1.5;
        // They fan out over the window as they search, and turn back before its edge.
        const lane = h * (0.24 + (0.52 * voice) / Math.max(1, count - 1));
        const off = (y + (lane - y) * 0.6 * free + (wave + curl) * h * 0.125 * free - h / 2) / (h * 0.36);
        return y + (h / 2 + (h * 0.36 * off) / (1 + off ** 4) ** 0.25 - y) * free;
      }

      const length = Math.max(1, tip - set);
      const along = (alpha: number) => {
        const fade = ctx.createLinearGradient(set, 0, tip, 0);
        fade.addColorStop(0, withAlpha(color, 0));
        fade.addColorStop(0.8, withAlpha(color, alpha));
        fade.addColorStop(1, withAlpha(color, alpha * 0.25));
        return fade;
      };
      const trace = () => {
        ctx.beginPath();
        pts.forEach(([x, y], j) => (j ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
      };
      if (g.light > 0) {
        ctx.globalCompositeOperation = 'lighter';
        for (const [width, alpha] of [[5, 0.16], [11, 0.09], [22, 0.05]] as const) {
          trace();
          ctx.strokeStyle = along(alpha * g.light);
          ctx.lineWidth = width * Math.min(1, h / 80);
          ctx.stroke();
        }
      }
      ctx.globalCompositeOperation = 'source-over';
      const stroke = new Path2D();
      broadNib(stroke, pts, { w: nib, angle: 35, floor: 0.3, taper: 0.02, press: (u) => 1 - 0.62 * smooth((MARGIN + u * (tip - MARGIN) - set) / length) });
      ctx.fillStyle = withAlpha(color, role('ribbon-ink-alpha'));
      ctx.fill(stroke, 'nonzero');
      if (g.light > 0) {
        const [px, py] = pts[pts.length - 1];
        const core = ctx.createLinearGradient(set, 0, tip, 0);
        core.addColorStop(0.35, theme.color('ribbon-highlight').rgba(0));
        core.addColorStop(1, theme.color('ribbon-highlight').rgba(role('ribbon-highlight-alpha') * g.light));
        trace();
        ctx.strokeStyle = core;
        ctx.lineWidth = Math.max(0.7, nib * 0.36);
        ctx.stroke();
        ctx.globalCompositeOperation = 'lighter';
        const r = paper ? nib * 5.2 : Math.max(1, Math.min(nib * 5.2, py, h - py)); // (nothing covers its rim without a window)
        const beat = 0.75 + 0.25 * Math.sin(t * 2.1 + phase * 1.7);
        const spot = ctx.createRadialGradient(px, py, 0, px, py, r);
        spot.addColorStop(0, withAlpha(color, role('ribbon-spot-alpha') * g.light * beat));
        spot.addColorStop(1, withAlpha(color, 0));
        ctx.fillStyle = spot;
        ctx.fillRect(px - r, py - r, 2 * r, 2 * r);
        ctx.fillStyle = theme.color('ribbon-nib').rgba(role('ribbon-nib-alpha') * g.light * beat);
        ctx.beginPath();
        ctx.arc(px, py, nib * 0.46, 0, Math.PI * 2);
        ctx.fill();
        ctx.globalCompositeOperation = 'source-over';
      }
    }
    ctx.restore();
  }

  if (g.solid > 0) {
    const picture = paint(ctx, w, h, g.lines);
    const scale = picture.width / w;
    const slice = (x: number, width: number) => width > 0 && ctx.drawImage(picture, x * scale, 0, width * scale, picture.height, x, 0, width, h);
    if (g.solid >= 1) slice(0, w);
    else {
      slice(0, set - FEATHER);
      const steps = 11;
      for (let k = 0; k < steps; k++) {
        ctx.globalAlpha = 1 - (k + 0.5) / steps;
        const x = set - FEATHER + (k * FEATHER) / steps;
        if (x >= 0) slice(x, FEATHER / steps);
      }
      ctx.globalAlpha = 1;
    }
  }
  if (Number(theme.roles['print-relief'])) cutWindow(ctx, w, h);
}

/** Where each page begins, as small as the marks on a ruler; a page that failed or was left out is underlined. */
function pageMarks(ctx: CanvasRenderingContext2D, w: number, h: number, pages: string[]) {
  const theme = readTheme();
  const run = w - 2 * MARGIN;
  const foot = h - 9;
  pages.forEach((state, i) => {
    const x = MARGIN + (i / pages.length) * run;
    if (i) {
      ctx.fillStyle = theme.color('ink-secondary').rgba(0.45);
      ctx.fillRect(Math.round(x) - 0.5, foot - 5, 1, 5);
    }
    if (state === 'failed' || state === 'skipped') {
      ctx.fillStyle = state === 'failed' ? theme.color('danger').rgba(0.85) : theme.color('ink-secondary').rgba(0.45);
      ctx.fillRect(x + 4, foot - 1.5, run / pages.length - 8, 1.5);
    }
  });
}

// ---- in the app ------------------------------------------------------------------------------------

const living = new Set<ScanGrowth>();
let raf = 0;
let last = 0;

/** One clock for all windows, about 30 pictures a second, stopped while none is in sight. */
function tick(now: number) {
  raf = 0;
  const moving = [...living].filter((growth) => growth.moving());
  if (!moving.length || document.hidden) return;
  raf = requestAnimationFrame(tick);
  if (now - last < 32) return;
  const dt = Math.min(0.1, (now - last) / 1000);
  last = now;
  for (const growth of moving) growth.step(dt);
}
function wake() {
  raf ||= requestAnimationFrame(tick);
}

/** The window of one scan. Its canvas moves on into the next card when the list is built anew. */
export class ScanGrowth {
  private lines: Lines;
  private from: Lines | null = null;
  private watched = false; // it grew before our eyes, so it also settles before them
  private known = false; // its own lines are here, or can't be had
  private growth: Growth | null = null;
  private solid = 0;
  private front = 0;
  private since = 0; // seconds since the pages being read last changed
  private t = 12;
  private life = 0;
  private light = 0;
  private seen = false;
  private readonly still = window.matchMedia('(prefers-reduced-motion: reduce)');
  private readonly sight: IntersectionObserver;
  private readonly resize: ResizeObserver;
  private readonly offTheme: () => void;
  private readonly redraw = () => this.draw();

  constructor(readonly canvas: HTMLCanvasElement, id: string) {
    this.lines = standIn(id);
    this.sight = new IntersectionObserver((entries) => {
      this.seen = entries[entries.length - 1].isIntersecting;
      if (!this.seen) return;
      this.draw();
      wake();
    });
    this.sight.observe(canvas);
    this.resize = new ResizeObserver(this.redraw);
    this.resize.observe(canvas);
    this.offTheme = subscribeTheme(this.redraw);
    document.addEventListener('visibilitychange', wake);
    living.add(this);
  }

  dispose() {
    living.delete(this);
    this.sight.disconnect();
    this.resize.disconnect();
    this.offTheme();
    document.removeEventListener('visibilitychange', wake);
  }

  update(next: Growth) {
    const before = this.growth;
    if (before?.solid !== next.solid || before.front !== next.front) this.since = 0;
    this.growth = next;
    if (next.mood !== 'done') this.watched = true;
    if (!before) {
      // Opened in the middle of it: what is read is there already.
      this.solid = next.solid;
      this.front = next.solid;
      this.life = LIFE[next.mood];
      this.light = LIGHT[next.mood];
    }
    if (this.still.matches) this.arrive();
    this.draw();
    wake();
  }

  /** The piece's own lines, once it has been read (null: they can't be had, the stand-ins stay). */
  become(data: CoverData | null) {
    if (this.known) return;
    this.known = true;
    const lines = data ? linesOf(data) : [];
    if (!lines.length) return this.draw();
    // The lines settle; several voices part from the same line.
    if (this.watched && !this.still.matches) {
      const old = this.lines;
      this.from = lines.map((_, i) => old[Math.min(old.length - 1, Math.floor((i * old.length) / lines.length))]);
      this.solid = 0;
      this.front = 1;
    }
    this.lines = lines;
    this.draw();
    wake();
  }

  moving() {
    if (!this.seen || !this.growth || this.still.matches) return false;
    return this.from !== null || this.light > 0.004 || LIFE[this.growth.mood] > 0 || Math.abs(this.growth.solid - this.solid) > 0.001;
  }

  step(dt: number) {
    const g = this.growth!;
    const toward = (from: number, to: number, sec: number) => to + (from - to) * Math.exp(-dt / sec);
    this.since += dt;
    this.life = toward(this.life, LIFE[g.mood], 1.2);
    this.light = toward(this.light, LIGHT[g.mood], 1);
    this.t += dt * (0.35 + 0.65 * this.life);
    if (this.from) {
      this.solid += dt / SETTLE_SEC;
      if (this.solid >= 1) this.from = null;
    } else this.solid = toward(this.solid, g.solid, 1.1);
    if (g.solid === 1 && this.solid > 0.995) this.solid = 1;
    // The tips feel their way through the pages being read, ever slower, and never claim the end.
    const target = g.solid + (g.front - g.solid) * 0.92 * (1 - Math.exp(-this.since / 30));
    this.front = this.from ? 1 : Math.max(this.solid, toward(this.front, target, 1.6));
    this.draw();
  }

  /** Without motion: where everything would have come to rest. */
  private arrive() {
    const g = this.growth!;
    this.solid = g.solid;
    this.front = g.solid + (g.front - g.solid) * 0.6;
    this.life = LIFE[g.mood] ? 0.6 : 0;
    this.light = LIGHT[g.mood];
  }

  private draw() {
    if (!this.growth) return;
    const ready = prepareCanvas(this.canvas);
    if (!ready) return;
    // However little has been read, some of each line shows.
    const lead = (LEAD[this.growth.mood] * Math.min(210, ready.w * 0.24)) / (ready.w - 2 * MARGIN);
    drawGrowth(ready.ctx, ready.w, ready.h, this.t, {
      lines: this.watched || this.known ? this.lines : [],
      from: this.from,
      solid: this.solid,
      front: Math.min(1, Math.max(this.front, this.solid + lead)),
      life: this.life,
      light: this.light,
      pages: this.growth.mood === 'done' ? [] : this.growth.pages,
    });
  }
}

const LIFE = { waiting: 0.45, growing: 1, resting: 0, stopped: 0, done: 0 } as const;
const LEAD = { waiting: 0.5, growing: 1, resting: 0.7, stopped: 0.3, done: 0 } as const;
const LIGHT = { waiting: 0.4, growing: 1, resting: 0.35, stopped: 0, done: 0 } as const;
