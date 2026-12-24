import { readTheme, memoizeByTheme, type Color } from './design-system/theme';
// The piano roll's "lantern" look: the roll is dark paper with round holes, and a lamp some way
// behind it shines through them from the reading line. Two passes per frame, both composed at a
// fraction of the screen's resolution (light is soft; the crisp hole edges come from the
// full-resolution paper drawn between them):
//
//   under(): what is seen through the holes -- each hole's colour filter (the voice colour), lit by
//            the lamp: full colour in its spot, dimmer with distance but never unreadable (coming
//            notes must stay clear), and white-hot right at the reading line, where the notes
//            sound. It also composes the light in front of the paper (below), part of which is
//            added back into the holes, so those near the lamp glow brighter than their colour.
//   over():  that light in front of the paper -- the lamp's faint glow through the paper itself,
//            and a halo of each hole's light on the paper around it (in the voice's colour for a
//            note that is sounding). Both stay in a narrow strip along the reading line.
//
// Behind the paper the lamp's spot is egg-shaped, as from a light aimed obliquely: the hot end on
// the reading line, falling off quickly over the music already played and reaching far ahead over
// the music to come.



export type Flare = { x: number; y: number; w: number; h: number; color: string; level: number /* 1 sounding, less as its light fades */; loud?: number /* -1 pp .. 0 mf .. 1 ff (loudnessLight.ts) */ };

/** A note's hole near the reading line, sounding or not, and how loudly it is sung (-1 pp .. 1 ff). */
export type Hole = { x: number; y: number; w: number; h: number; loud: number };

type Cone = { x: number; y: number; d: number; r: number; sy: number };

// Fractions of the screen's (CSS pixel) size the passes are composed at.
const LIGHT_SCALE = 0.5;
const HALO_SCALE = 0.25;
const WIDE_SCALE = 0.125;
const WIDEST_SCALE = 0.0625;

// Through the holes, along the lamp's spot (0 = its hot end, 1 = its rim and beyond): full colour
// in the spot, darkening with distance.
// The reading line itself: a narrow band where the holes go white-hot (px before and after it).
const HOT_BEHIND_PX = 22;
const HOT_AHEAD_PX = 34;
export const HOT_REACH = { behind: HOT_BEHIND_PX, ahead: HOT_AHEAD_PX };
// In front of the paper the light stays close to the reading line: a tall, narrow strip along it
// (half-widths below, as a fraction of the roll's width, with limits in px), fading fast to the
// sides and a little toward the top and bottom.
const STRIP_HEIGHT = 1.2; // vertical reach of the strip, as a multiple of the roll's height
// How much of the holes' light spills onto the paper around them.
const HALO_REACH = [0.16, 110, 240] as const;
// The lamp seen through the paper itself: faint, as light from behind is.
const PAPER_GLOW_REACH = [0.08, 64, 130] as const;


/** Gradient stops for a bell-shaped fall-off (no visible edge), from `peak` opacity down to none. */
function bell(color: Color, peak: number): [number, string][] {
  return [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1].map((t) => {
    const a = t === 1 ? 0 : peak * Math.exp(-((t / 0.4) ** 2));
    return [t, color.rgba(Number(a.toFixed(4)))];
  });
}
// How much of the holes' light reaches the paper around them, from the sharpest to the widest blur.
const HALO_WEIGHTS = [0.3, 0.32, 0.3];
// A sounding note's halo, in the voice's colour.
const FLARE_HALO_ALPHA = 0.5;
// How loud a voice sings changes how strongly the lamp shines through its sounding notes (D58): the
// strength of the white-hot band and of the halo at pp, and how much is added to them at ff. Soft
// notes stay clearly lit; loud ones reach a little further.
/** The band's strength for a loudness: below 1 one pass, above it a second one over the first. */
const hotStrength = (loud: number, i: LoudInputs) => (loud < 0 ? 1 + loud * (1 - i.HOT_PP) : 1 + loud * i.HOT_FF);
type LoudInputs = { HOT_PP: number; HOT_FF: number };
// How much of that light is added back into the holes it comes from.
const lanternInputs = memoizeByTheme(theme => {
  const throughStops: [number, string][] = theme.roles['material-lantern-through-stops'].split(',').map(stop => {
    const [at, alpha] = stop.trim().split(/\s+/).map(Number);
    return [at, theme.color('material-lantern-occlusion').rgba(alpha)];
  });
  return { THROUGH_STOPS: throughStops, HOT_WHITE: theme.color('material-light-hot'),
    HOT_STOPS: theme.roles['material-lantern-hot-stops'].split(/\s+/).map(Number),
    HALO_STOPS: bell(theme.color('canvas-mask'), 1),
    PAPER_GLOW_STOPS: bell(theme.color('material-lantern-glow'), Number(theme.roles['material-lantern-paper-glow-alpha'])),
    HOLE_BOOST: Number(theme.roles['material-lantern-hole-boost']),
    HOT_PP: Number(theme.roles['material-lantern-hot-soft']), HOT_FF: Number(theme.roles['material-lantern-hot-loud']),
    HALO_PP: Number(theme.roles['material-lantern-halo-soft']), HALO_FF: Number(theme.roles['material-lantern-halo-loud']) };
});

function cone(width: number, height: number, x: number): Cone {
  const r = Math.max(width * 0.75, 300);
  const d = r * 0.55;
  // Stretched vertically where the roll is tall and narrow (a phone), so the top and bottom rows
  // on the reading line are still well inside the spot.
  const reachY = Math.sqrt(r * r - d * d);
  return { x, y: height / 2, d, r, sy: Math.max(1, height / reachY) };
}

/** Fills the whole area with a gradient along the strip around the reading line at x (ctx in CSS pixels). */
function fillStrip(ctx: CanvasRenderingContext2D, x: number, reach: readonly [number, number, number], stops: [number, string][], width: number, height: number) {
  const rx = Math.min(reach[2], Math.max(reach[1], width * reach[0]));
  const sy = (height * STRIP_HEIGHT) / rx;
  ctx.save();
  ctx.translate(x, height / 2);
  ctx.scale(1, sy);
  const g = ctx.createRadialGradient(0, 0, 0, 0, 0, rx);
  for (const [t, color] of stops) g.addColorStop(t, color);
  ctx.fillStyle = g;
  ctx.fillRect(-x - 1, (-height / 2 - 1) / sy, width + 2, (height + 2) / sy);
  ctx.restore();
}

/** Fills the whole area with a gradient that follows the lamp's spot (ctx in CSS pixels). */
function fillCone(ctx: CanvasRenderingContext2D, c: Cone, stops: [number, string][], width: number, height: number) {
  ctx.save();
  ctx.translate(c.x, c.y);
  ctx.scale(1, c.sy);
  const g = ctx.createRadialGradient(0, 0, 0, c.d, 0, c.r);
  for (const [t, color] of stops) g.addColorStop(t, color);
  ctx.fillStyle = g;
  ctx.fillRect(-c.x - 1, (-c.y - 1) / c.sy, width + 2, (height + 2) / c.sy);
  ctx.restore();
}

function layer(canvas: HTMLCanvasElement | null, width: number, height: number, scale: number): HTMLCanvasElement {
  const c = canvas ?? document.createElement('canvas');
  const w = Math.max(1, Math.ceil(width * scale));
  const h = Math.max(1, Math.ceil(height * scale));
  if (c.width !== w || c.height !== h) {
    c.width = w;
    c.height = h;
  }
  return c;
}

function context(canvas: HTMLCanvasElement): CanvasRenderingContext2D {
  const ctx = canvas.getContext('2d')!;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.globalAlpha = 1;
  ctx.globalCompositeOperation = 'source-over';
  ctx.imageSmoothingEnabled = true;
  return ctx;
}

/** Draws `src` (composed at `fromScale`) into `ctx` (at `toScale`) for a width x height area. */
function resample(ctx: CanvasRenderingContext2D, src: HTMLCanvasElement, fromScale: number, toScale: number, width: number, height: number) {
  ctx.drawImage(src, 0, 0, width * fromScale, height * fromScale, 0, 0, width * toScale, height * toScale);
}

function capsule(ctx: CanvasRenderingContext2D, f: Flare, pad: number) {
  ctx.beginPath();
  ctx.roundRect(f.x - pad, f.y - pad, f.w + pad * 2, f.h + pad * 2, (f.h + pad * 2) / 2);
  ctx.fill();
}

export class Lantern {
  private through: HTMLCanvasElement | null = null;
  private halo: HTMLCanvasElement | null = null;
  private wide: HTMLCanvasElement | null = null;
  private widest: HTMLCanvasElement | null = null;
  private glow: HTMLCanvasElement | null = null;
  private width = 0;
  private height = 0;
  private ready = false; // under() has composed this frame's glow for over()
  // The part of the roll's width the glow lies in (CSS px, on whole pixels of its layer): beyond
  // the strip along the reading line it is nothing, and laying nothing over the rest of the screen
  // -- half of it on a phone, two thirds on a laptop -- cost as much as the glow itself.
  private glowFrom = 0;
  private glowTo = 0;

  /**
   * Behind the paper. `drawFilters` paints the holes' colour filters into the given context, which
   * is scaled to CSS pixels of the content area; `flares` are the notes sounding right now. `lampX`
   * is where the lamp is (the reading line); `holes` those in reach of its white-hot band (HOT_REACH), with the
   * loudness of their notes (D58). Draw the paper over this, then call over().
   */
  under(ctx: CanvasRenderingContext2D, width: number, height: number, lampX: number, drawFilters: (ctx: CanvasRenderingContext2D) => void, flares: Flare[], holes: Hole[] = []) {
    const inputs = lanternInputs();
    const { THROUGH_STOPS, HOT_WHITE, HOT_STOPS, HALO_STOPS, PAPER_GLOW_STOPS, HOLE_BOOST, HALO_PP, HALO_FF } = inputs;
    this.width = width;
    this.height = height;
    const spot = cone(width, height, lampX);
    const through = (this.through = layer(this.through, width, height, LIGHT_SCALE));
    const t = context(through);
    t.clearRect(0, 0, through.width, through.height);
    t.scale(LIGHT_SCALE, LIGHT_SCALE);
    drawFilters(t);
    t.globalCompositeOperation = 'source-atop';
    fillCone(t, spot, THROUGH_STOPS, width, height);
    const hot = t.createLinearGradient(lampX - HOT_BEHIND_PX, 0, lampX + HOT_AHEAD_PX, 0);
    const at = HOT_BEHIND_PX / (HOT_BEHIND_PX + HOT_AHEAD_PX);
    hot.addColorStop(0, HOT_WHITE.rgba(0));
    hot.addColorStop(at * 0.6, HOT_WHITE.rgba(HOT_STOPS[0]));
    hot.addColorStop(at, HOT_WHITE.rgba(HOT_STOPS[1]));
    hot.addColorStop(at + (1 - at) * 0.35, HOT_WHITE.rgba(HOT_STOPS[2]));
    hot.addColorStop(1, HOT_WHITE.rgba(0));
    t.fillStyle = hot;
    // The lamp is always the same; how much of it comes through a hole is that note's own loudness
    // (D58) -- whatever the other voices do. With nothing printed: one band over all of them.
    const band = (x0: number, x1: number, y: number, h: number, strength: number) => {
      const from = Math.max(x0, lampX - HOT_BEHIND_PX);
      const width = Math.min(x1, lampX + HOT_AHEAD_PX) - from;
      if (width <= 0) return;
      t.globalAlpha = Math.min(1, strength);
      t.fillRect(from, y, width, h);
      if (strength > 1) {
        t.globalAlpha = Math.min(1, strength - 1);
        t.fillRect(from, y, width, h);
      }
    };
    if (holes.every((o) => o.loud === 0)) band(-Infinity, Infinity, 0, height, 1);
    else {
      // From left to right in each row, the louder first: where two voices share a pitch, once.
      const reached = new Map<number, number>();
      for (const o of [...holes].sort((p, q) => p.x - q.x || q.loud - p.loud)) {
        const row = Math.round(o.y);
        const from = Math.max(o.x - 2, reached.get(row) ?? -Infinity);
        band(from, o.x + o.w + 2, o.y - 2, o.h + 4, hotStrength(o.loud, inputs));
        reached.set(row, Math.max(from, o.x + o.w + 2));
      }
    }
    t.globalAlpha = 1;

    // The holes' light, blurred by halving it down three times (each halving averages 2x2 pixels).
    const halo = (this.halo = layer(this.halo, width, height, HALO_SCALE));
    const h = context(halo);
    h.globalCompositeOperation = 'copy';
    resample(h, through, LIGHT_SCALE, HALO_SCALE, width, height);
    h.globalCompositeOperation = 'lighter';
    h.scale(HALO_SCALE, HALO_SCALE);
    for (const f of flares) {
      const loud = f.loud ?? 0;
      h.globalAlpha = Math.min(1, FLARE_HALO_ALPHA * f.level * (loud < 0 ? 1 + loud * (1 - HALO_PP) : 1 + loud * HALO_FF));
      h.fillStyle = f.color;
      capsule(h, f, 2);
    }
    const wide = (this.wide = layer(this.wide, width, height, WIDE_SCALE));
    const w = context(wide);
    w.globalCompositeOperation = 'copy';
    resample(w, halo, HALO_SCALE, WIDE_SCALE, width, height);
    const widest = (this.widest = layer(this.widest, width, height, WIDEST_SCALE));
    const ws = context(widest);
    ws.globalCompositeOperation = 'copy';
    resample(ws, wide, WIDE_SCALE, WIDEST_SCALE, width, height);

    // Together, kept to the strip along the reading line, plus the lamp's glow through the paper...
    const glow = (this.glow = layer(this.glow, width, height, HALO_SCALE));
    const g = context(glow);
    g.clearRect(0, 0, glow.width, glow.height);
    g.globalCompositeOperation = 'lighter';
    g.globalAlpha = HALO_WEIGHTS[0];
    resample(g, halo, HALO_SCALE, HALO_SCALE, width, height);
    g.globalAlpha = HALO_WEIGHTS[1];
    resample(g, wide, WIDE_SCALE, HALO_SCALE, width, height);
    g.globalAlpha = HALO_WEIGHTS[2];
    resample(g, widest, WIDEST_SCALE, HALO_SCALE, width, height);
    g.globalAlpha = 1;
    g.scale(HALO_SCALE, HALO_SCALE);
    g.globalCompositeOperation = 'destination-in';
    fillStrip(g, lampX, HALO_REACH, HALO_STOPS, width, height);
    g.globalCompositeOperation = 'lighter';
    fillStrip(g, lampX, PAPER_GLOW_REACH, PAPER_GLOW_STOPS, width, height);
    // Where that is: the strip's reach (the wider of the two), and two pixels of the layer more on
    // either side, for the pixel its edge falls in and the one it is smoothed into when enlarged.
    const reach = Math.min(HALO_REACH[2], Math.max(HALO_REACH[1], width * HALO_REACH[0]));
    const cell = 1 / HALO_SCALE;
    this.glowFrom = Math.max(0, (Math.floor((lampX - reach) / cell) - 2) * cell);
    this.glowTo = Math.max(this.glowFrom, Math.min(width, (Math.ceil((lampX + reach) / cell) + 2) * cell));

    // ...which also brightens the holes themselves (added here, on the small layer: adding it to
    // the full screen costs a lot more on some devices -- see over()).
    if (HOLE_BOOST > 0) {
      t.setTransform(1, 0, 0, 1, 0, 0);
      t.globalCompositeOperation = 'lighter';
      t.globalAlpha = HOLE_BOOST;
      this.drawGlow(t, LIGHT_SCALE);
    }

    const smoothing = ctx.imageSmoothingEnabled;
    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(through, 0, 0, width * LIGHT_SCALE, height * LIGHT_SCALE, 0, 0, width, height);
    ctx.imageSmoothingEnabled = smoothing;
    this.ready = true;
  }

  /**
   * Draws the glow into `ctx` (at `toScale`), enlarged exactly as the whole layer would be, but only
   * the part of it that holds anything (glowFrom..glowTo).
   */
  private drawGlow(ctx: CanvasRenderingContext2D, toScale: number) {
    const w = this.glowTo - this.glowFrom;
    if (!this.glow || w <= 0) return;
    ctx.drawImage(this.glow, this.glowFrom * HALO_SCALE, 0, w * HALO_SCALE, this.height * HALO_SCALE, this.glowFrom * toScale, 0, w * toScale, this.height * toScale);
  }

  /** In front of the paper (after under() in the same frame): the lamp's glow and the holes' halos. */
  over(ctx: CanvasRenderingContext2D) {
    if (!this.ready || !this.glow) return;
    this.ready = false;
    // Laid over rather than added ('lighter'): on the dark paper the two look alike, and adding a
    // full-screen layer costs a lot more on some devices.
    const smoothing = ctx.imageSmoothingEnabled;
    ctx.imageSmoothingEnabled = true;
    this.drawGlow(ctx, 1);
    ctx.imageSmoothingEnabled = smoothing;
  }
}
