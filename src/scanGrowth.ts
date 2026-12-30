import { cutWindow, prepareCanvas, smoothLine, type CoverData } from './artwork';
import { getThemeRevision, readTheme, subscribeTheme } from './design-system/theme';
import { colorForPart } from './palette';
import { NIGHT_PAPER, paintPaper, STILL } from './paper';
import { broadNib, type Pt } from './pen';
import { gouache, paintsGouache } from './printMaterial';
import { withAlpha } from './theme';
import type { Growth } from './transcription-model';

// A scan's progress in the title screen's lights (owner, 30 Dec 2026): out of a golden point small lights
// fly, each trailing its voice's colour, toward a golden point on the other side. Where the music has
// been read they always take the same way, which lies there as paint, like the lines on a song card. Beyond
// it they play: they swing out, loop, circle each other; some come loose and end in nothing, some reach
// the golden point. So the melody is found bit by bit. Paint never runs ahead of the pages that are really
// read. When the scan is done, the lines settle into the piece's own.

const SAMPLES = 64; // per line, as the covers have
const STAND_IN = 4; // voices drawn while nobody knows how many there are
const FEATHER = 44; // px over which light sets into paint
const SETTLE_SEC = 2.6; // the lines becoming the piece's own
const MARGIN = 16;
const FLIGHT = 12; // seconds from one golden point to the other
const PAUSE = 3.5; // ... and until the same light sets off again
const TRAIL = 0.17; // how long a light's trail is, as a share of its flight
const LIGHTS = 14; // about so many under way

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
  life: number; // how playful the lights are where nothing is set yet (0..1)
  light: number; // how much it shines (0..1)
  pages: string[];
}

let painted = new WeakMap<Lines, { key: string; canvas: HTMLCanvasElement }>();

/** The lines gathered into one point at both ends, as the title screen's are. */
const gathered = new WeakMap<Lines, Lines>();
function gather(lines: Lines): Lines {
  let known = gathered.get(lines);
  if (!known) {
    known = lines.map((line) => line.map((y, k) => 0.5 + (y - 0.5) * smooth(Math.min(k, SAMPLES - k) / (SAMPLES * 0.16))));
    gathered.set(lines, known);
  }
  return known;
}
const heightOf = (y: number, h: number) => h * (0.17 + (1 - y) * 0.66);

function lineAt(lines: Lines, i: number, w: number, h: number): Pt[] {
  return smoothLine(gather(lines)[i].map((y, k) => [MARGIN + (k / SAMPLES) * (w - 2 * MARGIN), heightOf(y, h)]));
}
/** The same curve (smoothLine) at a share of the way. */
function wayAt(line: number[], u: number, h: number): number {
  const s = Math.min(1, Math.max(0, u)) * SAMPLES;
  const j = Math.min(SAMPLES - 1, Math.max(1, Math.round(s)));
  if (s < 0.5 || s > SAMPLES - 0.5) return heightOf(s < 0.5 ? line[0] + (line[1] - line[0]) * s : line[SAMPLES] + (line[SAMPLES - 1] - line[SAMPLES]) * (SAMPLES - s), h);
  const v = s - j + 0.5;
  return heightOf(((1 - v) ** 2 * (line[j - 1] + line[j])) / 2 + 2 * v * (1 - v) * line[j] + (v * v * (line[j] + line[j + 1])) / 2, h);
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

/** 0..1, the same for the same light on the same flight. */
function chance(...of: number[]): number {
  let x = 2166136261;
  for (const n of of) x = Math.imul(x ^ (n + 101), 16777619);
  x = Math.imul(x ^ (x >>> 15), 2246822507);
  return ((x ^ (x >>> 13)) >>> 0) / 2 ** 32;
}

/** A golden point: where the lights set out, and where they arrive (`warm`: one has just come in). */
function goldenPoint(ctx: CanvasRenderingContext2D, x: number, h: number, light: number, warm: number) {
  const theme = readTheme();
  const y = h / 2;
  const r = Math.min(26, h * 0.24) * (1 + 0.35 * warm);
  ctx.globalCompositeOperation = 'lighter';
  const glow = ctx.createRadialGradient(x, y, 0, x, y, r);
  glow.addColorStop(0, theme.color('gold-ink').rgba((0.3 + 0.4 * light) * (0.75 + 0.25 * warm)));
  glow.addColorStop(0.35, theme.color('gold-ink').rgba((0.08 + 0.14 * light) * (0.75 + 0.25 * warm)));
  glow.addColorStop(1, theme.color('gold-ink').rgba(0));
  ctx.fillStyle = glow;
  ctx.fillRect(x - r, y - r, 2 * r, 2 * r);
  ctx.globalCompositeOperation = 'source-over';
  ctx.fillStyle = theme.color('gold-ink-light').rgba(0.75 + 0.25 * light);
  ctx.beginPath();
  ctx.arc(x, y, Math.min(2.4, 1.5 + h * 0.006), 0, Math.PI * 2);
  ctx.fill();
}

/** The lights under way. Returns how much the golden point they fly to is lit by those that have just arrived. */
function drawLights(ctx: CanvasRenderingContext2D, w: number, h: number, t: number, g: GrowthPicture): number {
  const theme = readTheme();
  const ways = gather(g.lines);
  const count = ways.length;
  const run = w - 2 * MARGIN;
  const small = Math.min(1, h / 110);
  const each = Math.max(1, Math.round(LIGHTS / count));
  // The more is found, the less they stray.
  const wild = g.life * (1 - 0.35 * g.solid);
  // Fast enough round to close its loops while it flies on, however wide the window.
  const round = Math.min(6, Math.max(2.6, ((run / FLIGHT) * 2) / (h * 0.17)));
  let warm = 0;
  ctx.save();
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  for (let slot = 0; slot < each; slot++) {
    for (let i = 0; i < count; i++) {
      // Neighbours may fly as a pair: they set out together and circle each other.
      const pair = i >> 1;
      const other = i ^ 1;
      const clock = t / (FLIGHT + PAUSE) + slot / each + pair * 0.61803;
      const together = other < count && chance(pair, slot, Math.floor(clock)) < 0.4;
      const own = together ? clock : clock + (i % 2) * 0.23;
      const flight = Math.floor(own);
      const at = ((own - flight) * (FLIGHT + PAUSE)) / FLIGHT; // 1: arrived; beyond: the trail comes in
      if (at > 1 + TRAIL * 1.4) continue;
      const luck = (k: number) => chance(i, slot, flight, k);
      const loose = !together && luck(1) < 0.42;
      const loops = !together && luck(2) < 0.6;
      const turn = luck(3) * 7;
      const spin = luck(4) < 0.5 ? -1 : 1;
      const end = g.solid + (1 - g.solid) * (0.35 + 0.55 * luck(5)); // where a loose one goes out
      const pairTurn = chance(pair, slot, flight, 9) * 7;

      const place = (f: number): Pt => {
        const u = Math.min(1, Math.max(0, f));
        const way = wayAt(ways[i], u, h);
        const x = MARGIN + u * run;
        const free = smooth(((u - g.solid) * run) / (110 * small + 30)) * wild;
        if (free <= 0) return [x, way];
        const home = loose ? 1 : 1 - smooth((u - 0.74) / 0.26);
        const sec = u * FLIGHT;
        let dx = 0;
        let y = way;
        if (together) {
          const middle = (way + wayAt(ways[other], u, h)) / 2 + Math.sin(sec * 0.8 + pairTurn) * h * 0.14 * home;
          const angle = sec * round + pairTurn + (i % 2) * Math.PI;
          const r = h * 0.17 * home * (0.8 + 0.2 * Math.sin(sec * 0.9 + pairTurn));
          dx = Math.cos(angle) * r;
          y = middle + Math.sin(angle) * r;
        } else {
          const swing = Math.sin(sec * 0.95 + turn) * 0.24 + Math.sin(sec * 1.9 + turn * 1.7) * 0.1;
          y += swing * h * home;
          if (loops || loose) {
            // A loose one winds itself up, ever tighter, until it is gone.
            const tight = loose ? 1 - smooth((u - g.solid) / Math.max(0.01, end - g.solid)) : 1;
            const r = h * 0.17 * home * (loose ? 0.35 + 0.65 * tight : Math.max(0, Math.sin(sec * 0.75 + turn)));
            const angle = spin * sec * round * (loose ? 1.15 : 1) + turn;
            dx = Math.cos(angle) * r;
            y += Math.sin(angle) * r;
          }
        }
        // They turn back before the window's edge.
        const off = (y - h / 2) / (h * 0.37);
        return [Math.max(MARGIN, x + dx * free), way + (h / 2 + (h * 0.37 * off) / (1 + off ** 4) ** 0.25 - way) * free];
      };

      const gone = loose ? smooth((at - (end - 0.13)) / 0.13) * smooth((end - g.solid) * 20) : 0;
      if (!loose && at > 0.97) warm = Math.max(warm, smooth((at - 0.97) / 0.03) * (1 - smooth((at - 1) / (TRAIL * 1.2))));
      const alpha = g.light * (1 - gone);
      if (alpha < 0.01) continue;
      const steps = 52;
      const pts = Array.from({ length: steps + 1 }, (_, k) => place(at - TRAIL * (1 - k / steps)));
      const color = colorForPart(i, count);
      const from = (k: number) => {
        ctx.beginPath();
        for (let j = k; j <= steps; j++) (j > k ? ctx.lineTo : ctx.moveTo).call(ctx, pts[j][0], pts[j][1]);
      };
      ctx.globalCompositeOperation = 'lighter';
      // The trail: ever shorter pieces of it on top of each other, so that it swells toward the light.
      for (let k = 0; k < 8; k++) {
        from(Math.round((k / 8.6) * steps));
        ctx.strokeStyle = withAlpha(color, 0.15 * alpha);
        ctx.lineWidth = (0.7 + k * 0.24) * (0.7 + 0.3 * small);
        ctx.stroke();
      }
      for (const [k, width, strength] of [[12, 7, 0.07], [24, 13, 0.05]] as const) {
        from(k);
        ctx.strokeStyle = withAlpha(color, strength * alpha);
        ctx.lineWidth = width * small;
        ctx.stroke();
      }
      if (at < 1) {
        const [px, py] = pts[steps];
        const r = 11 * (0.6 + 0.4 * small);
        const spot = ctx.createRadialGradient(px, py, 0, px, py, r);
        spot.addColorStop(0, withAlpha(color, Number(theme.roles['ribbon-spot-alpha']) * alpha));
        spot.addColorStop(1, withAlpha(color, 0));
        ctx.fillStyle = spot;
        ctx.fillRect(px - r, py - r, 2 * r, 2 * r);
        ctx.fillStyle = theme.color('ribbon-nib').rgba(Number(theme.roles['ribbon-nib-alpha']) * alpha);
        ctx.beginPath();
        ctx.arc(px, py, 1 + 0.6 * small, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }
  ctx.restore();
  return warm * g.light;
}

/** One picture at time t (seconds). */
export function drawGrowth(ctx: CanvasRenderingContext2D, w: number, h: number, t: number, g: GrowthPicture) {
  const theme = readTheme();
  ctx.clearRect(0, 0, w, h);
  paintPaper(ctx, 0, 0, w, h, STILL, 'surface', NIGHT_PAPER);
  pageMarks(ctx, w, h, g.pages);

  const set = MARGIN + g.solid * (w - 2 * MARGIN);
  if (g.from && g.solid < 1) {
    // Read to the end: the lines of the wait become the piece's own.
    ctx.save();
    ctx.beginPath();
    ctx.rect(set - FEATHER / 2, 0, w, h);
    ctx.clip();
    for (let i = 0; i < g.lines.length; i++) {
      const old = lineAt(g.from, i, w, h);
      const pts = lineAt(g.lines, i, w, h).map(([x, y], j): Pt => [x, y + (old[j][1] - y) * smooth((x - set) / 170)]);
      const stroke = new Path2D();
      broadNib(stroke, pts, { w: nibWidth(h), angle: 35, floor: 0.3, taper: 0.02 });
      ctx.fillStyle = withAlpha(colorForPart(i, g.lines.length), Number(theme.roles['ribbon-ink-alpha']));
      ctx.fill(stroke, 'nonzero');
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
  if (g.lines.length) {
    const warm = g.light > 0 ? drawLights(ctx, w, h, t, g) : 0;
    goldenPoint(ctx, MARGIN, h, g.light, 0);
    goldenPoint(ctx, w - MARGIN, h, g.light, warm);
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
    this.growth = next;
    if (next.mood !== 'done') this.watched = true;
    if (!before) {
      // Opened in the middle of it: what is read is there already.
      this.solid = next.solid;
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
    this.life = toward(this.life, LIFE[g.mood], 1.2);
    this.light = toward(this.light, LIGHT[g.mood], 1);
    this.t += dt * (0.35 + 0.65 * this.life);
    if (this.from) {
      this.solid += dt / SETTLE_SEC;
      if (this.solid >= 1) this.from = null;
    } else this.solid = toward(this.solid, g.solid, 1.1);
    if (g.solid === 1 && this.solid > 0.995) this.solid = 1;
    this.draw();
  }

  /** Without motion: where everything would have come to rest. */
  private arrive() {
    const g = this.growth!;
    this.solid = g.solid;
    this.life = LIFE[g.mood] ? 0.6 : 0;
    this.light = LIGHT[g.mood];
  }

  private draw() {
    if (!this.growth) return;
    const ready = prepareCanvas(this.canvas);
    if (!ready) return;
    drawGrowth(ready.ctx, ready.w, ready.h, this.t, {
      lines: this.watched || this.known ? this.lines : [],
      from: this.from,
      solid: this.solid,
      life: this.life,
      light: this.light,
      pages: this.growth.mood === 'done' ? [] : this.growth.pages,
    });
  }
}

const LIFE = { waiting: 0.45, growing: 1, resting: 0, stopped: 0, done: 0 } as const;
const LIGHT = { waiting: 0.4, growing: 1, resting: 0.35, stopped: 0, done: 0 } as const;
