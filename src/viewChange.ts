// From the piano roll to the sheet music and back (D80, D81). It is the notes themselves that go, and one
// sees how the one picture of the music becomes the other, one thing after the other:
//
//   All that is not a tone goes: words, rows, keys. For a moment there is neither roll nor staves.
//   Time:  each bar draws together into the point where its tone begins. What was its length stays as a
//          fine thread, on which the tones of a voice hang (the line it has on its booklet).
//   Pitch: the voices, woven into one another in the roll, come apart, each to a staff of its own.
//   The staves are drawn out from the light; stems, beams and words come last.
//
// And back the same way: the voices weave together, then each tone opens into its length. The light at
// the reading line stands still, and everything starts there and spreads outward, so one's place in the
// music is never lost.
//
// Both views are drawn live all the while, where the music is now, at whatever zoom each of them has:
// a note's place is asked anew for every picture, in both. So nothing here knows about zoom, rows,
// scrolling, tempo or the size of the screen. What only one of the two shows (the roll far out, the
// staves close up) does not fly in from afar: it fades with its sheet.
//
// From the bottom up: the view one goes to, first bare (paper, then its staves or rows), its music opening
// last from the light; the view one leaves, going from the light outward; and the notes on their way
// (#view-change).

import type { NoteEvent } from './score';
import { readTheme } from './design-system/theme';
import { normalizeColor } from './design-system/theme/color';
import { KEYS_WIDTH } from './pianoKeys';
import type { PianoRoll } from './pianoRoll';
import { STAFF_RULER_HEIGHT_PX, type Head, type StaffView } from './staffView';

/** Where a note lies in a view, in CSS px of its canvas. */
export type NotePlace = { x: number; y: number; w: number; h: number; hollow: boolean; faint: boolean };
/** How a view is drawn: `onto` another canvas than its own; `bare`: without its music, its staves drawn out (its rows there) so far (0..1). */
export type Showing = { onto?: CanvasRenderingContext2D; bare?: number };
export type View = 'roll' | 'staff';

type Span = readonly [number, number];
// When what happens (ms), standing still: a moment to marvel at. While music plays one is at work: faster.
type Plan = {
  leave: Span; // the old sheet goes, from the light outward
  time: Span; // bars draw together, or open: the ones at the light...
  pitch: Span; // the voices come apart, or together: likewise...
  spread: number; // ...and the farthest so much later
  sheet: Span; // the new sheet's staves are drawn, or its rows and keys come
  threads: Span; // the threads go (to the staves), or come (to the roll); at their other end they are the bars
  light: Span; // the reading line moves, where the two views cannot have it in one place
  arrive: Span; // the new sheet's music comes, from the light outward
};
const BENEATH: Span = [0, 60]; // the new sheet comes to lie under the old one (whose edges let it through a little)
const PLANS: Record<View, Plan> = {
  staff: { leave: [60, 560], time: [240, 1000], pitch: [1080, 2000], spread: 240, sheet: [1340, 2120], threads: [1920, 2380], light: [500, 1800], arrive: [2020, 2700] },
  roll: { leave: [60, 560], time: [1460, 2200], pitch: [420, 1340], spread: 240, sheet: [1040, 1640], threads: [200, 600], light: [500, 1800], arrive: [2100, 2700] },
};
const PLAYING_PACE = 1.75;
/** How strong the threads are, and how wide (px). */
const THREAD = 0.6;
const THREAD_PX = 1.4;
/** A rest at least this long (beats) breaks the thread: there the voice breathes. */
const BREATH = 0.5;
/** How soft the edge is where one sheet goes and the other comes (px to either side). */
const SOFT = 150;
/** Notes this far out of sight in one of the views (px) stay with their sheet; nearer, they go along the fainter the farther. */
const STRAY = 260;
/** Pictures that come this slowly are no movement: then, and from then on, the new view simply appears. */
const TOO_SLOW_MS = 90;

const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
const mix = (a: number, b: number, p: number) => a + (b - a) * p;
const part = (t: number, [from, to]: readonly [number, number]) => clamp01((t - from) / (to - from));
const soft = (x: number) => x * x * (3 - 2 * x);
const glide = (x: number) => x * x * x * (x * (6 * x - 15) + 10); // sets out and lands without a jolt

/** How far out of sight something is (px), 0 in sight. */
export function outOfSight(p: Pick<NotePlace, 'x' | 'y' | 'w' | 'h'>, width: number, height: number, top = 0): number {
  return Math.max(0, -(p.x + p.w), p.x - width, top - (p.y + p.h), p.y - height);
}

/** How far a note is from the light (px), 0 while it is on it. */
const fromLight = (p: NotePlace, light: number) => Math.max(0, p.x - light, light - (p.x + p.w));

/** How strongly a note takes part (0..1), by how far out of sight it is in the one view and the other. */
export const share = (outA: number, outB: number) => 1 - soft(clamp01(Math.max(outA, outB) / STRAY));

/**
 * A note on its way between its bar (0, 0) and its notehead (1, 1): `time` of the way from its length to a
 * point where it begins, `pitch` of the way from its row to its place on the staff.
 */
export function between(bar: NotePlace, headAt: NotePlace, time: number, pitch: number): { x: number; y: number; w: number; h: number; tilt: number } {
  const h = mix(bar.h, headAt.h, time);
  return {
    x: mix(bar.x, headAt.x, time),
    y: mix(bar.y + bar.h / 2, headAt.y + headAt.h / 2, pitch) - h / 2,
    w: mix(bar.w, headAt.w, time),
    h,
    tilt: -0.36 * soft(clamp01((pitch - 0.7) / 0.3)),
  };
}

/** Which bar is which notehead: the views hold the notes in lists of their own (with swing even at other beats), but a voice's notes of one pitch in the same order. */
export function pairUp(bars: Map<string, NoteEvent[]>, staves: { partId: string; heads: Head[] }[]): Pair[] {
  const waiting = new Map<string, Head[]>();
  for (const { partId, heads } of staves) {
    for (const head of heads) {
      const key = `${partId}|${head.laid.note.midi}`;
      const list = waiting.get(key);
      if (list) list.push(head);
      else waiting.set(key, [head]);
    }
  }
  for (const list of waiting.values()) list.sort((a, b) => a.laid.startBeat - b.laid.startBeat);
  const next = new Map<string, number>();
  const out: Pair[] = [];
  for (const [partId, notes] of bars) {
    for (const bar of notes) {
      const key = `${partId}|${bar.midi}`;
      const i = next.get(key) ?? 0;
      next.set(key, i + 1);
      const head = waiting.get(key)?.[i];
      if (head) out.push({ bar, head, next: null, way: null });
    }
  }
  out.sort((a, b) => a.bar.startBeat - b.bar.startBeat || b.bar.midi - a.bar.midi);
  // The thread of each voice: from tone to tone (of a chord the highest), as far as it sings on.
  const last = new Map<string, Pair>();
  for (const pair of out) {
    const before = last.get(pair.bar.partId);
    if (before?.bar.startBeat === pair.bar.startBeat) continue;
    if (before && pair.bar.startBeat - before.bar.startBeat - before.bar.durationBeats < BREATH) before.next = pair;
    last.set(pair.bar.partId, pair);
  }
  return out;
}

/** The first pair from a beat on. */
function firstFrom(pairs: Pair[], beat: number): number {
  let lo = 0;
  let hi = pairs.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (pairs[mid].bar.startBeat < beat) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

type Way = ReturnType<typeof between> & { time: number; pitch: number; alpha: number; color: string; bar: NotePlace; hollow: boolean };
/** A bar and its notehead; the tone its thread goes on to; where it is in this picture (null: not on its way). */
type Pair = { bar: NoteEvent; head: Head; next: Pair | null; way: Way | null };
type Run = { to: View; roll: PianoRoll; staff: StaffView; pairs: Pair[] | null; longest: number; from: number; until: number; t: number; at: number; begun: number; pictures: number };

export class ViewChange {
  private run: Run | null = null;
  private readonly sheet: HTMLCanvasElement; // the notes on their way
  private full: HTMLCanvasElement | null = null; // the new view with its music, before it is let in
  private slow = false;
  private readonly keys: HTMLElement; // (a layer of its own above the roll)
  private glows = new Map<string, HTMLCanvasElement>();

  constructor(
    private readonly stage: HTMLElement,
    private readonly rollCanvas: HTMLCanvasElement,
    private readonly staffCanvas: HTMLCanvasElement,
  ) {
    this.sheet = stage.querySelector<HTMLCanvasElement>('#view-change')!;
    this.keys = stage.querySelector<HTMLElement>('#roll-keys')!;
  }

  get active() {
    return this.run !== null;
  }

  /** The view has just been changed to `to` (its canvas is shown, the other hidden): from now on frame() draws. */
  start(to: View, roll: PianoRoll, staff: StaffView) {
    this.stop();
    if (this.slow) {
      this.stage.dataset.change = 'appear';
      return;
    }
    this.run = { to, roll, staff, pairs: null, longest: 0, from: 0, until: 0, t: 0, at: 0, begun: 0, pictures: 0 };
    this.stage.dataset.change = to;
    (to === 'staff' ? this.rollCanvas : this.staffCanvas).hidden = false;
    this.sheet.hidden = false;
    if (to === 'roll') roll.arrive();
  }

  /** At its end, or at once: the new view alone. */
  stop() {
    delete this.stage.dataset.change;
    const run = this.run;
    if (!run) return;
    this.run = null;
    run.roll.leanTo(null);
    run.staff.leanTo(null);
    (run.to === 'staff' ? this.rollCanvas : this.staffCanvas).hidden = true;
    (run.to === 'staff' ? this.staffCanvas : this.rollCanvas).style.opacity = '';
    this.keys.style.opacity = '';
    this.sheet.hidden = true;
    // (A screenful each: not kept.)
    this.sheet.width = this.sheet.height = 0;
    this.full = null;
    this.glows.clear();
  }

  /** Draws the picture due now. False: it is over, the new view draws itself again. */
  frame(displayBeat: number, playheadBeat: number, scrolling: boolean, playing: boolean, colorOf: (partId: string) => string): boolean {
    const run = this.run;
    if (!run) return false;
    const { roll, staff } = run;
    const toStaff = run.to === 'staff';
    const target = toStaff ? this.staffCanvas : this.rollCanvas;
    const source = toStaff ? this.rollCanvas : this.staffCanvas;
    const width = target.clientWidth;
    const height = target.clientHeight;
    if (!width || !height || !source.clientWidth) return this.over();
    const plan = PLANS[run.to];
    const now = performance.now();
    // The first picture is still the old one, and what has to be laid out is laid out for it: the
    // movement begins with the next, however long that took.
    if (run.pictures < 2) run.begun = now;
    else {
      run.t += (now - run.at) * (playing ? PLAYING_PACE : 1);
      if (run.pictures === 6 && (now - run.begun) / 5 > TOO_SLOW_MS) {
        this.slow = true;
        return this.over();
      }
    }
    run.at = now;
    const t = run.t;
    const first = run.pictures++ < 2;
    if (t >= plan.arrive[1]) return this.over();

    if (!run.pairs) {
      run.from = (toStaff ? roll : staff).readingX();
      run.until = (toStaff ? staff : roll).readingX();
    }
    const light = mix(run.from, run.until, glide(part(t, plan.light)));
    // (Both rest on whole pixels, so they are drawn on them as long as the music stands still: no twitch at either end.)
    const moving = scrolling || (light !== run.from && light !== run.until);
    roll.leanTo(light);
    staff.leanTo(light);
    const reach = Math.max(light, width - light) + SOFT;
    const going = part(t, plan.leave);
    const coming = part(t, plan.arrive);
    const sheet = part(t, plan.sheet);

    // The new view, bare; then the one that goes, as long as anything of it is left.
    const dpr = target.width / width;
    const picture = (this.full ??= document.createElement('canvas'));
    if (picture.width !== target.width || picture.height !== target.height) {
      picture.width = target.width;
      picture.height = target.height;
    }
    const pctx = picture.getContext('2d')!;
    target.style.opacity = String(part(t, BENEATH));
    const onto = target.getContext('2d')!;
    const bars = toStaff ? this.rollCanvas : picture; // (the sheet with the bars on it, whole)
    if (toStaff) {
      if (going < 1 || t < plan.time[1] + plan.spread) roll.render(displayBeat, playheadBeat, moving, playing);
      if (!coming) staff.warm(displayBeat);
    } else {
      pctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      if (first || t > plan.time[0]) roll.render(displayBeat, playheadBeat, moving, playing, { onto: pctx });
      if (going < 1) staff.render(displayBeat, playheadBeat, moving, playing);
    }
    (toStaff ? staff : roll).render(displayBeat, playheadBeat, moving, playing, { bare: soft(sheet) });

    if (!run.pairs) {
      run.pairs = pairUp(roll.noteLists(), staff.headLists());
      run.longest = run.pairs.reduce((most, { bar }) => Math.max(most, bar.durationBeats), 0);
    }
    const sctx = this.clean(width, height, target);
    const ruler = mix(STAFF_RULER_HEIGHT_PX, staff.rulerHeight(), toStaff ? sheet : 1 - sheet);
    // The keyboard goes with its sheet and comes with its rows; they come from beneath it, and go there.
    const keys = toStaff ? 1 - soft(going) : soft(sheet);
    this.keys.style.opacity = String(keys);
    this.drawNotes(sctx, run, displayBeat, light, bars, bars.width / width, width, height, KEYS_WIDTH * keys, ruler, colorOf);

    // Where the old sheet still lies, its own notes do: the ones on their way are there just before it goes.
    // (And they go just after the new ones have come: nothing grows dim where one takes over from the other.)
    const gone = mix(-SOFT, reach, going);
    if (going < 1) this.open(sctx, this.sheet, light, gone + SOFT * Math.min(1, going * 6), width, 'destination-in');
    this.open(source.getContext('2d')!, source, light, gone, width, 'destination-out');
    if (coming > 0) {
      const front = mix(-SOFT, reach, coming);
      this.open(sctx, this.sheet, light, mix(-3 * SOFT, reach, coming), width, 'destination-out');
      if (toStaff) {
        pctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        staff.render(displayBeat, playheadBeat, moving, playing, { onto: pctx });
      }
      this.open(pctx, picture, light, front, width, 'destination-in');
      onto.save();
      onto.setTransform(1, 0, 0, 1, 0, 0);
      onto.drawImage(picture, 0, 0);
      onto.restore();
    }
    return true;
  }

  private over(): false {
    this.stop();
    return false;
  }

  private clean(width: number, height: number, like: HTMLCanvasElement): CanvasRenderingContext2D {
    if (this.sheet.width !== like.width || this.sheet.height !== like.height) {
      this.sheet.width = like.width;
      this.sheet.height = like.height;
    }
    const ctx = this.sheet.getContext('2d')!;
    ctx.setTransform(like.width / width, 0, 0, like.height / height, 0, 0);
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = 'source-over';
    ctx.clearRect(0, 0, width, height);
    return ctx;
  }

  /** The notes that go from the one view to the other, each where it is now, and the threads they hang on. */
  private drawNotes(ctx: CanvasRenderingContext2D, run: Run, displayBeat: number, light: number, bars: HTMLCanvasElement, scale: number, width: number, height: number, left: number, top: number, colorOf: (partId: string) => string) {
    const { t, to } = run;
    const plan = PLANS[to];
    const reach = Math.max(light, width - light);
    // Only what both show, or nearly: so many beats to both sides of the light at the most.
    const beats = (reach + STRAY) / Math.max(run.roll.getPixelsPerBeat(), run.staff.getPixelsPerBeat());
    const pairs = run.pairs!;
    const begin = firstFrom(pairs, displayBeat - beats - run.longest);
    let end = begin;
    for (; end < pairs.length && pairs[end].bar.startBeat <= displayBeat + beats; end++) {
      const pair = pairs[end];
      pair.way = null;
      const bar = run.roll.placeOf(pair.bar, displayBeat);
      if (!bar) continue;
      const headAt = run.staff.placeOf(pair.head, displayBeat);
      const takesPart = share(outOfSight(bar, width, height, top), outOfSight(headAt, width, height, top));
      if (takesPart <= 0) continue;
      // What sounds now sets out first; and what will lie near the light is there when the new sheet
      // opens, however far it has to come at another zoom.
      const later = clamp01(Math.min(fromLight(bar, light), fromLight(headAt, light)) / reach) * plan.spread;
      const time = to === 'staff' ? glide(part(t - later, plan.time)) : 1 - glide(part(t - later, plan.time));
      const pitch = to === 'staff' ? glide(part(t - later, plan.pitch)) : 1 - glide(part(t - later, plan.pitch));
      const way = between(bar, headAt, time, pitch);
      pair.way = { ...way, time, pitch, alpha: takesPart * (bar.faint ? 0.3 : 1), color: colorOf(pair.bar.partId), bar, hollow: headAt.hollow };
    }
    ctx.save();
    ctx.beginPath();
    ctx.rect(left, top, width - left, height - top);
    ctx.clip();
    this.drawThreads(ctx, pairs, begin, end, to === 'staff' ? 1 - soft(part(t, plan.threads)) : soft(part(t, plan.threads)));
    const picture = (to === 'staff' ? t < plan.time[1] + plan.spread : t > plan.time[0]) ? ctx.createPattern(bars, 'no-repeat') : null; // (as it is now, taken once)
    for (let i = begin; i < end; i++) {
      const way = pairs[i].way;
      if (!way) continue;
      const { x, y, w, h, tilt, time, pitch, alpha, color, bar } = way;
      if (x > width + 20 || x + w < -20 || y > height + 20 || y + h < -20) continue;
      // A tone by itself, neither bar nor head, is a small light.
      const glow = soft(time) * clamp01(1.5 - w / 60) * (1 - soft(clamp01((pitch - 0.65) / 0.35))) * 0.8 * alpha;
      if (glow > 0.02) {
        ctx.globalAlpha = glow;
        ctx.drawImage(this.glowOf(color), x - 12, y - 12, w + 24, h + 24);
      }
      ctx.globalAlpha = alpha;
      ctx.fillStyle = color;
      const shape = (sw: number, sh: number) => {
        ctx.beginPath();
        if (tilt) {
          ctx.save();
          ctx.translate(x + w / 2, y + h / 2);
          ctx.rotate(tilt);
          ctx.roundRect(-sw / 2, -sh / 2, sw, sh, Math.min(sw, sh) / 2);
          ctx.restore();
        } else ctx.roundRect(x + (w - sw) / 2, y + (h - sh) / 2, sw, sh, Math.min(sw, sh) / 2);
        ctx.fill();
      };
      shape(w, h);
      // Near its bar it still is (or already is) that very bar, with its light and, where voices share it, their colours.
      // (Not what of it lies under the ruler.)
      const own = (1 - soft(clamp01((time - 0.15) / 0.65))) * (1 - clamp01((STAFF_RULER_HEIGHT_PX - bar.y) / bar.h));
      if (own > 0 && picture) {
        const kx = w / bar.w;
        const ky = h / bar.h;
        picture.setTransform(new DOMMatrix([kx / scale, 0, 0, ky / scale, x - bar.x * kx, y - bar.y * ky]));
        ctx.globalAlpha = own * alpha;
        ctx.fillStyle = picture;
        shape(w, h);
      }
      if (way.hollow && pitch > 0.75) {
        const hole = soft((pitch - 0.75) / 0.25);
        ctx.globalAlpha = 1;
        ctx.globalCompositeOperation = 'destination-out';
        shape(w * 0.66 * hole, h * 0.42 * hole);
        ctx.globalCompositeOperation = 'source-over';
      }
    }
    ctx.restore();
  }

  /** From the end of each tone to the next one of its voice: what is left of a bar's length as it draws together. */
  private drawThreads(ctx: CanvasRenderingContext2D, pairs: Pair[], begin: number, end: number, strength: number) {
    if (strength <= 0) return;
    ctx.lineWidth = THREAD_PX;
    for (let i = begin; i < end; i++) {
      const a = pairs[i].way;
      const b = pairs[i].next?.way;
      if (!a || !b) continue;
      const alpha = THREAD * strength * soft(Math.min(a.time, b.time)) * Math.min(a.alpha, b.alpha);
      if (alpha < 0.02) continue;
      const x0 = a.x + a.w - Math.min(a.w, a.h) / 2;
      const x1 = b.x + Math.min(b.w, b.h) / 2;
      const y0 = a.y + a.h / 2;
      const y1 = b.y + b.h / 2;
      const bend = (x1 - x0) * 0.45;
      ctx.globalAlpha = alpha;
      ctx.strokeStyle = a.color;
      ctx.beginPath();
      ctx.moveTo(x0, y0);
      ctx.bezierCurveTo(x0 + bend, y0, x1 - bend, y1, x1, y1);
      ctx.stroke();
    }
  }

  /** Lets a whole canvas go ('destination-out') or come ('destination-in') as far as `front` px to both sides of the light, softly. */
  private open(ctx: CanvasRenderingContext2D, canvas: HTMLCanvasElement, light: number, front: number, width: number, how: 'destination-out' | 'destination-in') {
    const mask = readTheme().color('canvas-mask');
    const k = canvas.width / width;
    const end = Math.max(1, front + SOFT);
    const g = ctx.createLinearGradient((light - end) * k, 0, (light + end) * k, 0);
    const steps = 8;
    for (let i = 0; i <= steps; i++) {
      // From the light out to where nothing has happened yet.
      const from = Math.max(0, front - SOFT);
      const d = mix(from, end, i / steps);
      const color = mask.rgba(1 - soft(clamp01((d - front + SOFT) / (2 * SOFT))));
      g.addColorStop(0.5 - d / end / 2, color);
      g.addColorStop(0.5 + d / end / 2, color);
    }
    ctx.save();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = how;
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.restore();
  }

  /** A soft light in a voice's colour, to be stretched around a note. */
  private glowOf(color: string): HTMLCanvasElement {
    const kept = this.glows.get(color);
    if (kept) return kept;
    const c = document.createElement('canvas');
    c.width = c.height = 48;
    const ctx = c.getContext('2d')!;
    const own = normalizeColor(color);
    const g = ctx.createRadialGradient(24, 24, 0, 24, 24, 24);
    for (let i = 0; i <= 6; i++) g.addColorStop(i / 6, own.rgba((1 - soft(i / 6)) * 0.8));
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, 48, 48);
    this.glows.set(color, c);
    return c;
  }
}
