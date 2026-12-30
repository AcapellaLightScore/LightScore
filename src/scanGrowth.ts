import { cutWindow, prepareCanvas, smoothLine, type CoverData } from './artwork';
import { getThemeRevision, readTheme, subscribeTheme } from './design-system/theme';
import { colorForPart } from './palette';
import { NIGHT_PAPER, paintPaper, STILL } from './paper';
import { broadNib, type Pt } from './pen';
import { gouache, paintsGouache } from './printMaterial';
import { withAlpha } from './theme';
import { Lights, type World } from './scanLights';
import type { Growth } from './transcription-model';

// A scan's progress in the title screen's lights (owner, 30 Dec 2026), as four states of the same lines:
//  looked for  out of a golden point small lights fly and look for the melody, each with a little life of
//              its own (scanLights.ts);
//  found       the reader reports each line of music it has read. Then one light a voice is called to the edge,
//              and together they draw that stretch: a line of light, which sways -- nothing is certain yet;
//  checked     all is found, from golden point to golden point; lights run along it, it still sways, and so it
//              does, calmly, for as long as nobody has said yes;
//  firm        someone takes it over: the lines draw taut like strings, and gold turns light into paint.
// Nothing is ever drawn as found that hasn't been read.

const SAMPLES = 64; // per line, as the covers have
const STAND_IN = 4; // voices drawn while nobody knows how many there are
const FEATHER = 44; // px over which a found line ends in nothing
const SETTLE_SEC = 2.6; // the lines becoming the piece's own
const CALL_SEC = 1.6; // how long those who draw a stretch are waited for
const FIRM_SEC = 1.9; // the moment it becomes firm
const MARGIN = 16;

/** Lines as heights 0 (bottom) .. 1 (top) at SAMPLES + 1 even steps, the highest voice first. */
type Lines = number[][];

const smooth = (u: number) => (u <= 0 ? 0 : u >= 1 ? 1 : u * u * (3 - 2 * u));

function seedOf(id: string): number {
  let seed = 7;
  for (const c of id) seed = (seed * 31 + c.charCodeAt(0)) >>> 0;
  return seed;
}

/** The same few calm lines for the same scan, every time it is shown. */
function standIn(id: string): Lines {
  let seed = seedOf(id);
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
  t: number; // seconds, for the swaying
  lines: Lines;
  from: Lines | null; // what the lines are settling from, voice by voice; null: they are themselves
  settled: number; // how far they have (0..1)
  found: number; // how much is found (0..1)
  fresh: { from: number; to: number; k: number }; // the stretch found last, and how new it still is (0..1)
  sway: number; // how much the found lines move (0..1)
  shine: number; // how much they shine (0..1)
  life: number; // how playful the lights are (0..1)
  light: number; // how much those shine (0..1)
  calling: boolean;
  firm: number | null; // seconds since someone said yes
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

/** Where voice i is at a share of the way, at this moment. */
function wayOf(g: GrowthPicture, h: number): (i: number, u: number) => number {
  const ways = gather(g.lines);
  const old = g.from && gather(g.from);
  // Said yes: the swaying stops, the lines spring taut and ring out.
  const loose = g.sway * (g.firm === null ? 1 : Math.exp(-g.firm * 9));
  const ring = g.firm === null ? 0 : h * 0.06 * Math.sin(g.firm * 26) * Math.exp(-g.firm * 5);
  return (i, u) => {
    let y = wayAt(ways[i], u, h);
    if (old) y += (wayAt(old[i], u, h) - y) * (1 - smooth((g.settled * 1.35 - u) / 0.35));
    const middle = Math.sin(Math.PI * Math.min(1, Math.max(0, u)));
    if (loose) y += h * 0.05 * loose * Math.min(1, middle * 1.6) * (Math.sin(u * 7.5 - g.t * 0.95 + i * 2.1) * 0.6 + Math.sin(u * 13 + g.t * 0.62 + i * 1.3) * 0.4);
    const { from, to, k } = g.fresh;
    if (k > 0.01 && loose) y += h * 0.035 * k * loose * smooth((u - from) * 30) * smooth((to - u) * 30) * Math.sin(u * 46 - g.t * 6 + i * 1.9);
    if (ring) y += ring * middle * (i % 2 ? -1 : 1);
    return y;
  };
}

/** The window as the lights know it. */
export function worldOf(w: number, h: number, g: GrowthPicture): World {
  const run = w - 2 * MARGIN;
  const way = wayOf(g, h);
  return {
    left: MARGIN,
    right: w - MARGIN,
    h,
    set: MARGIN + g.found * run,
    voices: g.lines.length,
    way: (voice, x) => way(voice % g.lines.length, (x - MARGIN) / run),
    wild: g.life * (1 - 0.5 * g.found), // the more is found, the less they stray
    calling: g.calling,
  };
}

/** What is found and not firm yet: the title screen's lines of light. */
function drawFound(ctx: CanvasRenderingContext2D, w: number, h: number, g: GrowthPicture, start: number) {
  const theme = readTheme();
  const run = w - 2 * MARGIN;
  const end = MARGIN + g.found * run;
  const way = wayOf(g, h);
  const nib = nibWidth(h);
  const count = g.lines.length;
  if (end - start < 1) return;
  // Out of the golden point; at the other end into the golden point, into those who draw it, or into nothing.
  const long = end - MARGIN;
  const fading = (color: (alpha: number) => string, alpha: number) => {
    const fade = ctx.createLinearGradient(MARGIN, 0, end, 0);
    const soft = Math.min(0.45, 34 / long);
    fade.addColorStop(0, color(0));
    fade.addColorStop(soft, color(alpha));
    fade.addColorStop(1 - Math.min(0.5, (g.found >= 1 ? 34 : FEATHER) / long), color(alpha));
    fade.addColorStop(1, color(g.calling ? alpha * 0.8 : 0));
    return fade;
  };
  const { from, to, k } = g.fresh;
  ctx.save();
  ctx.beginPath();
  ctx.rect(start, 0, w, h);
  ctx.clip();
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  for (let i = 0; i < count; i++) {
    const color = colorForPart(i, count);
    const steps = Math.max(2, Math.ceil((end - MARGIN) / 7));
    const pts = Array.from({ length: steps + 1 }, (_, j): Pt => {
      const x = MARGIN + (j / steps) * (end - MARGIN);
      return [x, way(i, (x - MARGIN) / run)];
    });
    const trace = () => {
      ctx.beginPath();
      pts.forEach(([x, y], j) => (j ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    };
    ctx.globalCompositeOperation = 'lighter';
    for (const [width, alpha] of [[5, 0.14], [12, 0.07]] as const) {
      trace();
      ctx.strokeStyle = fading((a) => withAlpha(color, a), alpha * g.shine);
      ctx.lineWidth = width * Math.min(1, h / 90);
      ctx.stroke();
    }
    ctx.globalCompositeOperation = 'source-over';
    const stroke = new Path2D();
    broadNib(stroke, pts, { w: nib * 0.8, angle: 35, floor: 0.3, taper: 0.02 });
    ctx.fillStyle = fading((a) => withAlpha(color, a), Number(theme.roles['ribbon-ink-alpha']) * (0.45 + 0.55 * g.shine));
    ctx.fill(stroke, 'nonzero');
    trace();
    ctx.strokeStyle = fading((a) => theme.color('ribbon-highlight').rgba(a), Number(theme.roles['ribbon-highlight-alpha']) * 0.8 * g.shine);
    ctx.lineWidth = Math.max(0.6, nib * 0.22);
    ctx.stroke();
    if (k > 0.01) {
      // Just found: that stretch still glows with it.
      const a = MARGIN + from * run, b = Math.min(end, MARGIN + to * run);
      const glow = ctx.createLinearGradient(a - 14, 0, Math.max(a, b) + 14, 0);
      for (const [stop, strength] of [[0, 0], [0.25, 0.42], [0.85, 0.42], [1, 0]] as const) glow.addColorStop(stop, withAlpha(color, strength * k * g.shine));
      ctx.globalCompositeOperation = 'lighter';
      ctx.strokeStyle = glow;
      ctx.lineWidth = nib * 0.9;
      trace();
      ctx.stroke();
      ctx.globalAlpha = 0.4;
      ctx.lineWidth = nib * 3;
      ctx.stroke();
      ctx.globalAlpha = 1;
      ctx.globalCompositeOperation = 'source-over';
    }
  }
  ctx.restore();
}

/** The gold that runs along the lines and leaves them firm. */
function drawGild(ctx: CanvasRenderingContext2D, w: number, h: number, g: GrowthPicture, at: number) {
  const theme = readTheme();
  const reach = 46 + w * 0.05;
  const gold = ctx.createLinearGradient(at - reach, 0, at + reach * 0.35, 0);
  gold.addColorStop(0, theme.color('gold-ink').rgba(0));
  gold.addColorStop(0.72, theme.color('gold-ink').rgba(1));
  gold.addColorStop(1, theme.color('gold-ink').rgba(0));
  ctx.save();
  ctx.strokeStyle = gold;
  ctx.lineJoin = 'round';
  for (let i = 0; i < g.lines.length; i++) {
    const pts = lineAt(g.lines, i, w, h);
    for (const [width, alpha] of [[18, 0.1], [9, 0.2], [nibWidth(h) * 0.85, 1]] as const) {
      ctx.beginPath();
      pts.forEach(([x, y], j) => (j ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
      ctx.globalAlpha = alpha < 1 ? alpha * Math.min(1, 4 / g.lines.length) : 1; // (many voices: no block of gold)
      ctx.lineWidth = width;
      ctx.stroke();
    }
  }
  ctx.restore();
}

/** The lights and their trails. */
function drawLights(ctx: CanvasRenderingContext2D, h: number, lights: Lights, g: GrowthPicture) {
  const theme = readTheme();
  const count = g.lines.length;
  const small = Math.min(1, h / 110);
  ctx.save();
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.globalCompositeOperation = 'lighter';
  for (const { voice, trail, glow, x, y } of lights.all) {
    const color = colorForPart(voice % count, count);
    if (trail.length > 1) {
      /** The trail as far back as `share` of its time, through the middles between its points. */
      const strokeFrom = (share: number, width: number, alpha: number) => {
        let k = trail.findIndex((p) => lights.now - p.at < lights.trailSec * share);
        if (k < 0) return;
        k = Math.max(0, k - 1);
        if (k >= trail.length - 1) return;
        ctx.beginPath();
        ctx.moveTo(trail[k].x, trail[k].y);
        for (let j = k + 1; j < trail.length - 1; j++) ctx.quadraticCurveTo(trail[j].x, trail[j].y, (trail[j].x + trail[j + 1].x) / 2, (trail[j].y + trail[j + 1].y) / 2);
        if (glow) ctx.lineTo(x, y);
        else ctx.lineTo(trail[trail.length - 1].x, trail[trail.length - 1].y);
        ctx.strokeStyle = withAlpha(color, alpha * g.light);
        ctx.lineWidth = width;
        ctx.stroke();
      };
      // Ever shorter pieces of it on top of each other, so that it swells toward the light.
      for (let k = 0; k < 9; k++) strokeFrom(1 - k / 9.6, (0.6 + k * 0.23) * (0.7 + 0.3 * small), 0.135);
      strokeFrom(0.7, 7 * small, 0.06);
      strokeFrom(0.4, 13 * small, 0.05);
    }
    const alpha = glow * g.light;
    if (alpha < 0.01) continue;
    const r = 11 * (0.6 + 0.4 * small);
    const spot = ctx.createRadialGradient(x, y, 0, x, y, r);
    spot.addColorStop(0, withAlpha(color, Number(theme.roles['ribbon-spot-alpha']) * alpha));
    spot.addColorStop(1, withAlpha(color, 0));
    ctx.fillStyle = spot;
    ctx.fillRect(x - r, y - r, 2 * r, 2 * r);
    ctx.fillStyle = theme.color('ribbon-nib').rgba(Number(theme.roles['ribbon-nib-alpha']) * alpha);
    ctx.beginPath();
    ctx.arc(x, y, 1 + 0.6 * small, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.restore();
}

/** One picture. */
export function drawGrowth(ctx: CanvasRenderingContext2D, w: number, h: number, lights: Lights, g: GrowthPicture) {
  const theme = readTheme();
  ctx.clearRect(0, 0, w, h);
  paintPaper(ctx, 0, 0, w, h, STILL, 'surface', NIGHT_PAPER);
  pageMarks(ctx, w, h, g.pages);
  if (g.lines.length) {
    // Firm from the left up to here: the piece's own lines, painted, as on a song card.
    const gild = g.firm === null ? 0 : smooth((g.firm - 0.5) / 1);
    const at = gild * (w + 60);
    if (gild < 1) drawFound(ctx, w, h, g, Math.max(0, at));
    if (gild > 0) {
      const picture = paint(ctx, w, h, g.lines);
      const width = Math.min(w, at), scale = picture.width / w;
      ctx.drawImage(picture, 0, 0, width * scale, picture.height, 0, 0, width, h);
      if (gild < 1) drawGild(ctx, w, h, g, at);
    }
    if (g.light > 0.004) drawLights(ctx, h, lights, g);
    const bell = (sec: number) => (g.firm === null || g.firm < sec ? 0 : Math.exp(-(g.firm - sec) * 3) * 1.6);
    goldenPoint(ctx, MARGIN, h, Math.max(g.light, g.shine * 0.6), bell(0.35));
    goldenPoint(ctx, w - MARGIN, h, Math.max(g.light, g.shine * 0.6), lights.warm * g.light + bell(1.3));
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
  private settled = 0;
  private watched = false; // it grew before our eyes, so it also settles before them
  private known = false; // its own lines are here, or can't be had
  private growth: Growth | null = null;
  private found = 0;
  private fresh = { from: 0, to: 0, k: 0 };
  private calling = false;
  private waited = 0; // seconds since they were called
  private drawn = 0; // seconds they have been drawing this stretch
  private firm: number | null = null;
  private said: (() => void) | null = null;
  private readonly lights: Lights;
  private t = 0;
  private pass = 0; // seconds the lights still have to live through
  private feel = { ...FEEL.waiting };
  private seen = false;
  private readonly still = window.matchMedia('(prefers-reduced-motion: reduce)');
  private readonly sight: IntersectionObserver;
  private readonly resize: ResizeObserver;
  private readonly offTheme: () => void;
  private readonly redraw = () => this.draw();

  constructor(readonly canvas: HTMLCanvasElement, id: string) {
    this.lines = standIn(id);
    this.lights = new Lights(seedOf(id));
    this.sight = new IntersectionObserver((entries) => {
      this.seen = entries[entries.length - 1].isIntersecting;
      if (!this.seen) return this.finish();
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
    this.finish();
    living.delete(this);
    this.sight.disconnect();
    this.resize.disconnect();
    this.offTheme();
    document.removeEventListener('visibilitychange', wake);
  }

  update(next: Growth) {
    const before = this.growth;
    this.growth = next;
    if (next.mood !== 'ready' && next.mood !== 'kept') this.watched = true;
    if (!before) {
      // Opened in the middle of it: what is read is there already.
      this.found = next.found;
      this.feel = { ...FEEL[next.mood] };
    }
    // Another try: from the start again.
    if (next.found < this.found) {
      this.found = next.found;
      this.calling = false;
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
      this.settled = 0;
    }
    this.lines = lines;
    this.draw();
    wake();
  }

  /** Someone said yes to it: it becomes firm. Resolves when that has been seen (at once where nobody can see it). */
  confirm(): Promise<void> {
    if (!this.seen || document.hidden || this.still.matches || this.firm !== null) return Promise.resolve();
    this.firm = 0;
    this.found = 1;
    this.calling = false;
    wake();
    return new Promise((done) => {
      this.said = done;
      // (Should the pictures stop coming, nobody is kept waiting.)
      window.setTimeout(() => this.finish(), FIRM_SEC * 1000 + 600);
    });
  }
  private finish() {
    this.said?.();
    this.said = null;
  }

  moving() {
    if (!this.seen || !this.growth || this.still.matches) return false;
    if (this.firm !== null) return this.firm < FIRM_SEC + 1.5;
    const to = FEEL[this.growth.mood];
    return this.from !== null || to.life > 0 || this.feel.light > 0.004 || Math.abs(to.sway - this.feel.sway) > 0.004 || this.found < this.growth.found;
  }

  step(dt: number) {
    const g = this.growth!;
    const to = FEEL[g.mood];
    for (const key of ['life', 'light', 'sway', 'shine'] as const) this.feel[key] = to[key] + (this.feel[key] - to[key]) * Math.exp(-dt / 1.1);
    this.t += dt * (0.25 + 0.75 * Math.min(1, this.feel.life * 1.2));
    this.pass += dt * (0.35 + 0.65 * this.feel.life);
    this.fresh.k *= Math.exp(-dt / 1.7);
    if (this.firm !== null) {
      this.firm += dt;
      this.feel.light *= Math.exp(-dt * 5);
      if (this.firm >= FIRM_SEC) this.finish();
    }
    if (this.from) {
      this.settled += dt / SETTLE_SEC;
      if (this.settled >= 1) this.from = null;
    }
    this.find(dt, g.found);
    this.draw();
  }

  /** A stretch has been read: they are called, come together, draw it, and part again. */
  private find(dt: number, goal: number) {
    if (this.found >= goal) {
      this.calling = false;
      return;
    }
    if (!this.calling) {
      this.calling = true;
      this.waited = this.drawn = 0;
      this.fresh = { from: this.found, to: this.found, k: 0 };
    }
    this.waited += dt;
    if (!this.lights.met && !this.drawn && this.waited < CALL_SEC) return;
    this.drawn += dt;
    // About as fast as a hand would draw it; whatever comes meanwhile is drawn along with it.
    const speed = Math.min(0.17, Math.max(0.035, (goal - this.fresh.from) / 2.4)) * smooth(this.drawn / 0.5 + 0.15);
    this.found = Math.min(goal, this.found + speed * dt);
    this.fresh.to = this.found;
    this.fresh.k = 1;
  }

  /** Without motion: where everything would have come to rest. */
  private arrive() {
    const g = this.growth!;
    this.found = g.found;
    this.feel = { ...FEEL[g.mood] };
  }

  private draw() {
    if (!this.growth) return;
    const ready = prepareCanvas(this.canvas);
    if (!ready) return;
    const over = this.growth.mood === 'ready' || this.growth.mood === 'kept';
    const picture: GrowthPicture = {
      ...this.feel,
      t: this.t,
      lines: this.watched || this.known ? this.lines : [],
      from: this.from,
      settled: this.settled,
      found: this.found,
      fresh: this.fresh,
      calling: this.calling,
      firm: this.firm,
      pages: over ? [] : this.growth.pages,
    };
    if (picture.lines.length && this.feel.light > 0.004) this.lights.live(this.pass, worldOf(ready.w, ready.h, picture));
    this.pass = 0;
    drawGrowth(ready.ctx, ready.w, ready.h, this.lights, picture);
  }
}

/** How it feels in each state: the lights' playfulness and brightness, the lines' swaying and shining. */
const FEEL: Record<Growth['mood'], { life: number; light: number; sway: number; shine: number }> = {
  waiting: { life: 0.45, light: 0.4, sway: 0.5, shine: 0.5 },
  reading: { life: 1, light: 1, sway: 0.75, shine: 0.85 },
  checking: { life: 0.8, light: 0.9, sway: 1, shine: 1 },
  ready: { life: 0.3, light: 0, sway: 0.7, shine: 0.75 },
  resting: { life: 0, light: 0.35, sway: 0.4, shine: 0.4 },
  stopped: { life: 0, light: 0, sway: 0.3, shine: 0.15 },
  kept: { life: 0, light: 0, sway: 0.7, shine: 0.75 },
};
