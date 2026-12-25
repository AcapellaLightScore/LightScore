// The keyboard beside the roll as a real one (D56, D70): ivory with its grain, a nose that rounds away
// from the lamp, ebony standing above it and throwing its shadow onto the keys beside it. It stands
// still at the left edge while the music disappears beneath it, one key to each row of the roll, and
// a key goes down when it is played. A canvas of its own above the roll's: painted once per row
// height, drawn again only when the rows move or a key does.
import { getThemeRevision, readTheme } from './design-system/theme';

export const KEYS_WIDTH = 44;
/** Room beside the keys for the shadow they throw on the paper. */
const PAD = 16;
const BLACK_LENGTH = KEYS_WIDTH * 0.62;
/** A finger goes down faster than the key comes back. */
const DOWN_MS = 55;
const UP_MS = 150;
const BLACK = new Set([1, 3, 6, 8, 10]);
const pitchClass = (midi: number) => ((midi % 12) + 12) % 12;
export const isBlackKey = (midi: number) => BLACK.has(pitchClass(midi));

export interface KeysView {
  /** The rows there are (their keys go on beyond, where the view does). */
  lo: number;
  hi: number;
  rowHeight: number;
  /** Rows shown larger or smaller than painted, during a glide. */
  scale: number;
  /** Where the topmost row starts, in px from the top of the note area. */
  top: number;
  height: number;
  dpr: number;
}

export class RollKeys {
  private view: KeysView | null = null;
  private drawn = '';
  private picture: { key: string; canvas: HTMLCanvasElement; paint: Painter } | null = null;
  private byHand: number | null = null;
  private byMusic: ReadonlySet<number> = new Set();
  /** How far down each key is that is not at rest, 0..1. */
  private readonly depth = new Map<number, number>();
  private last = 0;

  constructor(private readonly canvas: HTMLCanvasElement) {
    canvas.style.width = `${KEYS_WIDTH + PAD}px`;
  }

  /** The key held down by hand (null: none). */
  press(midi: number | null) {
    this.byHand = midi;
  }

  /** The keys the music holds down. */
  play(keys: ReadonlySet<number>) {
    this.byMusic = keys;
  }

  /** The key at a place in the note area: the black ones lie above the white ones. */
  keyAt(x: number, y: number): number | null {
    const v = this.view;
    if (!v || x < 0 || x >= KEYS_WIDTH || y < 0 || y >= v.height) return null;
    const row = v.hi - (y - v.top) / (v.rowHeight * v.scale) + 1;
    const midi = Math.floor(row);
    if (!isBlackKey(midi) || x < BLACK_LENGTH) return midi;
    return row - midi >= 0.5 ? midi + 1 : midi - 1;
  }

  /** A key is on its way down or up: draw again. */
  get moving(): boolean {
    for (const [midi, depth] of this.depth) if (depth !== this.goal(midi)) return true;
    return (this.byHand !== null && !this.depth.has(this.byHand)) || [...this.byMusic].some((midi) => !this.depth.has(midi));
  }

  private goal(midi: number) {
    return midi === this.byHand || this.byMusic.has(midi) ? 1 : 0;
  }

  /** Moves the keys on. */
  private step() {
    const now = performance.now();
    const passed = Math.min(now - this.last, 32);
    this.last = now;
    if (this.byHand !== null && !this.depth.has(this.byHand)) this.depth.set(this.byHand, 0);
    for (const midi of this.byMusic) if (!this.depth.has(midi)) this.depth.set(midi, 0);
    for (const [midi, depth] of this.depth) {
      const next = this.goal(midi) ? Math.min(1, depth + passed / DOWN_MS) : Math.max(0, depth - passed / UP_MS);
      if (next || this.goal(midi)) this.depth.set(midi, next);
      else this.depth.delete(midi);
    }
  }

  draw(view: KeysView) {
    this.view = view;
    this.step();
    const { lo, hi, rowHeight, scale, top, height, dpr } = view;
    let state = `${getThemeRevision()}|${lo}|${hi}|${rowHeight}|${scale}|${top}|${height}|${dpr}`;
    for (const [midi, depth] of this.depth) state += `|${midi}:${depth.toFixed(2)}`;
    if (state === this.drawn) return;
    this.drawn = state;
    const w = Math.round((KEYS_WIDTH + PAD) * dpr);
    const h = Math.round(height * dpr);
    if (this.canvas.width !== w || this.canvas.height !== h) {
      this.canvas.width = w;
      this.canvas.height = h;
    }
    const ctx = this.canvas.getContext('2d')!;
    const row = rowHeight * scale;
    // Where the piece's rows end before the view does, the keyboard goes on.
    const above = Math.max(0, Math.ceil(top / row));
    const below = Math.max(0, Math.ceil((height - top - (hi - lo + 1) * row) / row));
    const picture = this.painted(lo - below, hi + above, rowHeight, dpr);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, w, h);
    ctx.setTransform(dpr, 0, 0, dpr * scale, 0, (top - above * row) * dpr);
    ctx.drawImage(picture.canvas, 0, 0, picture.canvas.width / dpr, picture.canvas.height / dpr);
    // The keys off their rest, over the picture; then the black ones beside them, which lie above the
    // white ones, each on white keys drawn afresh: the shadow it threw in the picture goes with it.
    const depthOf = (midi: number) => this.depth.get(midi) ?? 0;
    const black = new Set<number>();
    for (const midi of this.depth.keys()) {
      if (isBlackKey(midi)) black.add(midi);
      else {
        picture.paint.white(ctx, midi, depthOf(midi));
        for (const beside of [midi - 1, midi + 1]) if (isBlackKey(beside)) black.add(beside);
      }
    }
    for (const midi of black) {
      for (const beside of [midi + 1, midi - 1]) picture.paint.white(ctx, beside, depthOf(beside), midi);
      picture.paint.black(ctx, midi, depthOf(midi));
    }
  }

  private painted(lo: number, hi: number, rowHeight: number, dpr: number) {
    const key = [getThemeRevision(), lo, hi, rowHeight, dpr].join('|');
    if (this.picture?.key !== key) {
      const canvas = this.picture?.canvas ?? document.createElement('canvas');
      canvas.width = Math.ceil((KEYS_WIDTH + PAD) * dpr);
      canvas.height = Math.ceil((hi - lo + 1) * rowHeight * dpr);
      const ctx = canvas.getContext('2d')!;
      ctx.scale(dpr, dpr);
      const paint = painter(lo, hi, rowHeight, dpr);
      paint.bed(ctx);
      for (let midi = lo; midi <= hi; midi++) if (!isBlackKey(midi)) paint.white(ctx, midi, 0);
      for (let midi = lo; midi <= hi; midi++) if (isBlackKey(midi)) paint.black(ctx, midi, 0);
      this.picture = { key, canvas, paint };
    }
    return this.picture;
  }
}

interface Painter {
  bed(ctx: CanvasRenderingContext2D): void;
  /** `depth`: 0 at rest, 1 all the way down. `under`: only what lies under that black key and its shadow. */
  white(ctx: CanvasRenderingContext2D, midi: number, depth: number, under?: number): void;
  black(ctx: CanvasRenderingContext2D, midi: number, depth: number): void;
}

const NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
export const midiName = (midi: number) => `${NAMES[pitchClass(midi)]}${Math.floor(midi / 12) - 1}`;

/** Paints keys lo..hi, highest on top, one row each, from the top left corner. */
function painter(lo: number, hi: number, rowHeight: number, dpr: number): Painter {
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
  const width = KEYS_WIDTH;
  const height = (hi - lo + 1) * rowHeight;
  let seed = 5;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const across = (ctx: CanvasRenderingContext2D, x0: number, x1: number, stops: [number, string][]) => {
    const g = ctx.createLinearGradient(x0, 0, x1, 0);
    for (const [at, color] of stops) g.addColorStop(at, color);
    return g;
  };
  const cast = (ctx: CanvasRenderingContext2D, alpha: number, blur: number, dx: number, dy: number) => {
    ctx.shadowColor = shade.rgba(alpha);
    ctx.shadowBlur = blur * dpr; // (shadows are measured in device px, whatever the scale)
    ctx.shadowOffsetX = dx * dpr;
    ctx.shadowOffsetY = dy * dpr;
  };

  // Between two white keys with a black one in between, the join sits mid-way through its row.
  const upper = (m: number) => (isBlackKey(m + 1) ? top(m + 1) + rowHeight / 2 : top(m));
  const lower = (m: number) => (isBlackKey(m - 1) ? top(m - 1) + rowHeight / 2 : top(m) + rowHeight);

  return {
    // What shows in the gaps between the keys, and the keyboard's shadow on the paper.
    bed(ctx) {
      ctx.save();
      cast(ctx, 0.85, 11, 4, 4);
      ctx.fillStyle = shade.css;
      ctx.fillRect(-1, -PAD, width, height + 2 * PAD);
      ctx.restore();
    },
    white(ctx, midi, depth, under) {
      const y0 = upper(midi) + 0.6;
      const y1 = lower(midi) - 0.6;
      const h = y1 - y0;
      // Going down, its front end sinks away from the eye: the key looks shorter, and the bed shows.
      const front = width - 2.4 * depth;
      seed = 5 + (midi + 1) * 7919;
      ctx.save();
      ctx.beginPath();
      if (under === undefined) ctx.rect(0, y0, width, h);
      else {
        const from = Math.max(y0, top(under));
        ctx.rect(0, from, width, Math.min(y1, top(under) + 1.5 * rowHeight) - from);
      }
      ctx.clip();
      if (depth) {
        ctx.fillStyle = shade.css;
        ctx.fillRect(0, y0, width, h);
      }
      ctx.beginPath();
      ctx.roundRect(0, y0, front, h, [0, 3, 3, 0]);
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
      ctx.fillStyle = across(ctx, front - 7, front, [[0, nose.rgba(0)], [0.45, gloss.rgba(0.5 - 0.35 * depth)], [0.62, nose.rgba(0.28)], [1, nose.rgba(0.75)]]);
      ctx.fillRect(front - 7, y0, 7, h);
      ctx.fillStyle = gloss.rgba(0.85 * (1 - depth));
      ctx.fillRect(0, y0, width - 4, 0.8);
      const rim = Math.min(4, h * 0.25);
      const foot = ctx.createLinearGradient(0, y1 - rim, 0, y1);
      foot.addColorStop(0, nose.rgba(0));
      foot.addColorStop(1, nose.rgba(0.5));
      ctx.fillStyle = foot;
      ctx.fillRect(0, y1 - rim, width, rim);
      if (pitchClass(midi) === 0) {
        // Engraved: dark in the cut, its lower lip catching the lamp.
        ctx.font = `600 9px ${theme.fonts['canvas-mono']}`;
        ctx.textBaseline = 'middle';
        const y = top(midi) + rowHeight / 2;
        ctx.fillStyle = gloss.rgba(0.8);
        ctx.fillText(midiName(midi), front - 23, y + 0.8);
        ctx.fillStyle = nose.rgba(0.82);
        ctx.fillText(midiName(midi), front - 23, y);
      }
      if (depth) {
        // It lies lower than its neighbours now: the one above throws its shadow on it, and less
        // of the lamp reaches it the further it leans away toward the front.
        ctx.fillStyle = across(ctx, 0, width, [[0, nose.rgba(0.08 * depth)], [1, nose.rgba(0.34 * depth)]]);
        ctx.fillRect(0, y0, width, h);
        const reach = Math.min(8, h * 0.4);
        const wall = ctx.createLinearGradient(0, y0, 0, y0 + reach);
        wall.addColorStop(0, shade.rgba(0.8 * depth));
        wall.addColorStop(0.35, shade.rgba(0.35 * depth));
        wall.addColorStop(1, shade.rgba(0));
        ctx.fillStyle = wall;
        ctx.fillRect(0, y0, width, reach);
        ctx.fillStyle = shade.rgba(0.45 * depth);
        ctx.fillRect(0, y1 - 1, width, 1);
      }
      // The keys disappear under the fall board on the left.
      ctx.fillStyle = across(ctx, 0, 14, [[0, shade.rgba(0.7)], [1, shade.rgba(0)]]);
      ctx.fillRect(0, y0, 14, h);
      ctx.restore();
    },
    black(ctx, midi, depth) {
      const length = BLACK_LENGTH - 1.6 * depth;
      const y = top(midi) + rowHeight * 0.13;
      const h = rowHeight * 0.74;
      const up = 1 - 0.7 * depth;
      const key = new Path2D();
      key.roundRect(-3, y, length + 3, h, [0, 2.5, 2.5, 0]);
      ctx.save();
      ctx.beginPath();
      ctx.rect(0, 0, width, height);
      ctx.clip(); // its shadow falls on the keys, not on the paper beside them
      cast(ctx, 0.85, 5 * small * up, 3 * small * up, 4 * small * up);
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
      sheen.addColorStop(0, ebonyLit.rgba(1 - 0.45 * depth));
      sheen.addColorStop(1, ebonyLit.rgba(0.25 * up));
      ctx.fillStyle = sheen;
      ctx.fill(face);
      ctx.fillStyle = across(ctx, 0, length, [[0, lamp.rgba(0.12 * up)], [0.55, lamp.rgba(0.6 * up)], [0.9, lamp.rgba(0.25 * up)]]);
      ctx.fillRect(0, y + 1.5 * small, length - 5, 0.9);
      ctx.fillStyle = across(ctx, length - 6, length, [[0, lamp.rgba(0)], [0.3, lamp.rgba(0.2 * up)], [1, lamp.rgba(0.02)]]);
      ctx.fillRect(length - 6, y + 1, 6, h - 3);
      ctx.restore();
    },
  };
}
