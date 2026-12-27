// From the piano roll to the sheet music and back (D80). It is the notes themselves that go: each bar
// draws together into its notehead and moves to its voice's staff, each head opens into its bar again.
// The light at the reading line stands still, and everything starts there and spreads outward, so
// one's place in the music is never lost.
//
// Both views are drawn live all the while, where the music is now, at whatever zoom each of them has:
// a note's place is asked anew for every picture, in both. So nothing here knows about zoom, rows,
// scrolling, tempo or the size of the screen. What only one of the two shows (the roll far out, the
// staves close up) does not fly in from afar: it fades with its sheet.
//
// From the bottom up: the view one goes to, first bare (paper, staves), its music opening last from the
// light; the view one leaves, going from the light outward; and the notes on their way (#view-change).

import type { NoteEvent } from './score';
import { readTheme } from './design-system/theme';
import { normalizeColor } from './design-system/theme/color';
import { KEYS_WIDTH } from './pianoKeys';
import type { PianoRoll } from './pianoRoll';
import { STAFF_RULER_HEIGHT_PX, type Head, type StaffView } from './staffView';

/** Where a note lies in a view, in CSS px of its canvas. */
export type NotePlace = { x: number; y: number; w: number; h: number; hollow: boolean; faint: boolean };
/** How a view is drawn: `onto` another canvas than its own; `bare`: without its music, its staves this strong (0..1). */
export type Showing = { onto?: CanvasRenderingContext2D; bare?: number };
export type View = 'roll' | 'staff';

// When what happens (ms). While music plays it all goes a little faster.
const BENEATH = [0, 60] as const; // the new sheet comes to lie under the old one (whose edges let it through a little)
const LEAVE = [60, 400] as const; // the old sheet goes, from the light outward
const STAVES = [150, 420] as const; // the staves and clefs come
const SET_OUT = 55; // the notes set out, the nearest to the light first...
const SPREAD = 230; // ...the farthest so much later...
const TRAVEL = 470; // ...and take so long
const ARRIVE = [470, 870] as const; // the new sheet's music comes, from the light outward
const LIGHT = [60, 640] as const; // the reading line moves, where the two views cannot have it in one place
const PLAYING_PACE = 1.3;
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
const glide = (x: number) => (x < 0.5 ? 4 * x * x * x : 1 - (2 - 2 * x) ** 3 / 2);

/** How far out of sight something is (px), 0 in sight. */
export function outOfSight(p: Pick<NotePlace, 'x' | 'y' | 'w' | 'h'>, width: number, height: number, top = 0): number {
  return Math.max(0, -(p.x + p.w), p.x - width, top - (p.y + p.h), p.y - height);
}

/** How far a note is from the light (px), 0 while it is on it. */
const fromLight = (p: NotePlace, light: number) => Math.max(0, p.x - light, light - (p.x + p.w));

/** How strongly a note takes part (0..1), by how far out of sight it is in the one view and the other. */
export const share = (outA: number, outB: number) => 1 - soft(clamp01(Math.max(outA, outB) / STRAY));

/** A note on its way, `head` of the way from its bar (0) to its notehead (1). */
export function between(bar: NotePlace, headAt: NotePlace, head: number): { x: number; y: number; w: number; h: number; tilt: number } {
  const way = glide(head);
  const w = mix(bar.w, headAt.w, glide(clamp01(head * 1.25)));
  const h = mix(bar.h, headAt.h, way);
  return { x: mix(bar.x, headAt.x, way), y: mix(bar.y + bar.h / 2, headAt.y + headAt.h / 2, way) - h / 2, w, h, tilt: -0.36 * soft(clamp01((head - 0.6) / 0.4)) };
}

/** Which bar is which notehead: the views hold the notes in lists of their own (with swing even at other beats), but a voice's notes of one pitch in the same order. */
export function pairUp(bars: Map<string, NoteEvent[]>, staves: { partId: string; heads: Head[] }[]): { bar: NoteEvent; head: Head }[] {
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
  const out: { bar: NoteEvent; head: Head }[] = [];
  for (const [partId, notes] of bars) {
    for (const bar of notes) {
      const key = `${partId}|${bar.midi}`;
      const i = next.get(key) ?? 0;
      next.set(key, i + 1);
      const head = waiting.get(key)?.[i];
      if (head) out.push({ bar, head });
    }
  }
  return out.sort((a, b) => a.bar.startBeat - b.bar.startBeat);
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

type Pair = { bar: NoteEvent; head: Head };
type Run = { to: View; roll: PianoRoll; staff: StaffView; pairs: Pair[] | null; longest: number; from: number; until: number; t0: number | null; pictures: number };

export class ViewChange {
  private run: Run | null = null;
  private readonly sheet: HTMLCanvasElement; // the notes on their way
  private full: HTMLCanvasElement | null = null; // the new view with its music, before it is let in
  private slow = false;
  private glows = new Map<string, HTMLCanvasElement>();

  constructor(
    private readonly stage: HTMLElement,
    private readonly rollCanvas: HTMLCanvasElement,
    private readonly staffCanvas: HTMLCanvasElement,
  ) {
    this.sheet = stage.querySelector<HTMLCanvasElement>('#view-change')!;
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
    this.run = { to, roll, staff, pairs: null, longest: 0, from: 0, until: 0, t0: null, pictures: 0 };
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
    const now = performance.now();
    // The first picture is still the old one, and what has to be laid out is laid out for it: the
    // movement begins with the next, however long that took.
    if (run.pictures < 2) run.t0 = now;
    else if (run.pictures === 6 && (now - run.t0!) / 5 > TOO_SLOW_MS) {
      this.slow = true;
      return this.over();
    }
    run.pictures++;
    const t = (now - run.t0!) * (playing ? PLAYING_PACE : 1);
    if (t >= ARRIVE[1]) return this.over();

    if (!run.pairs) {
      run.from = (toStaff ? roll : staff).readingX();
      run.until = (toStaff ? staff : roll).readingX();
    }
    const light = mix(run.from, run.until, glide(part(t, LIGHT)));
    // (Both rest on whole pixels, so they are drawn on them as long as the music stands still: no twitch at either end.)
    const moving = scrolling || (light !== run.from && light !== run.until);
    roll.leanTo(light);
    staff.leanTo(light);
    const reach = Math.max(light, width - light) + SOFT;
    const going = part(t, LEAVE);
    const coming = part(t, ARRIVE);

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
      if (t < SET_OUT + SPREAD + TRAVEL) roll.render(displayBeat, playheadBeat, moving, playing);
      if (!coming) staff.warm(displayBeat);
    } else {
      pctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      roll.render(displayBeat, playheadBeat, moving, playing, { onto: pctx });
      if (going < 1) staff.render(displayBeat, playheadBeat, moving, playing);
    }
    (toStaff ? staff : roll).render(displayBeat, playheadBeat, moving, playing, { bare: soft(part(t, STAVES)) });

    if (!run.pairs) {
      run.pairs = pairUp(roll.noteLists(), staff.headLists());
      run.longest = run.pairs.reduce((most, { bar }) => Math.max(most, bar.durationBeats), 0);
    }
    const sctx = this.clean(width, height, target);
    const ruler = mix(STAFF_RULER_HEIGHT_PX, staff.rulerHeight(), toStaff ? part(t, STAVES) : 1 - part(t, STAVES));
    // (They come from beneath the keyboard, and go there.)
    const keys = KEYS_WIDTH * (toStaff ? 1 - part(t, STAVES) : part(t, LEAVE));
    this.drawNotes(sctx, run, displayBeat, t, light, bars, bars.width / width, width, height, keys, ruler, colorOf);

    // Where the old sheet still lies, its own notes do: the ones on their way are there as it goes.
    const gone = mix(-SOFT, reach, going);
    if (going < 1) this.open(sctx, this.sheet, light, gone, width, 'destination-in');
    this.open(source.getContext('2d')!, source, light, gone, width, 'destination-out');
    if (coming > 0) {
      const front = mix(-SOFT, reach, coming);
      this.open(sctx, this.sheet, light, front, width, 'destination-out');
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

  /** The notes that go from the one view to the other, each where it is now. */
  private drawNotes(ctx: CanvasRenderingContext2D, run: Run, displayBeat: number, t: number, light: number, bars: HTMLCanvasElement, scale: number, width: number, height: number, left: number, top: number, colorOf: (partId: string) => string) {
    ctx.save();
    ctx.beginPath();
    ctx.rect(left, top, width - left, height - top);
    ctx.clip();
    const reach = Math.max(light, width - light);
    // Only what both show, or nearly: so many beats to both sides of the light at the most.
    const beats = (reach + STRAY) / Math.max(run.roll.getPixelsPerBeat(), run.staff.getPixelsPerBeat());
    const pairs = run.pairs!;
    const picture = t < SET_OUT + SPREAD + TRAVEL ? ctx.createPattern(bars, 'no-repeat') : null; // (as it is now, taken once)
    for (let i = firstFrom(pairs, displayBeat - beats - run.longest); i < pairs.length && pairs[i].bar.startBeat <= displayBeat + beats; i++) {
      const note = pairs[i];
      const bar = run.roll.placeOf(note.bar, displayBeat);
      if (!bar) continue;
      const headAt = run.staff.placeOf(note.head, displayBeat);
      const takesPart = share(outOfSight(bar, width, height, top), outOfSight(headAt, width, height, top));
      if (takesPart <= 0) continue;
      // What sounds now sets out first; and what will lie near the light is there when the new sheet
      // opens, however far it has to come at another zoom.
      const far = Math.min(fromLight(bar, light), fromLight(headAt, light));
      const p = clamp01((t - SET_OUT - clamp01(far / reach) * SPREAD) / TRAVEL);
      const color = colorOf(note.bar.partId);
      const head = run.to === 'staff' ? p : 1 - p;
      const { x, y, w, h, tilt } = between(bar, headAt, head);
      if (x > width + 20 || x + w < -20 || y > height + 20 || y + h < -20) continue;
      const alpha = takesPart * (bar.faint ? 0.3 : 1);
      // A little light around it while it is on its way.
      const glow = Math.sin(Math.PI * head) * 0.5 * alpha;
      if (glow > 0.02) {
        ctx.globalAlpha = glow;
        ctx.drawImage(this.glowOf(color), x - 9, y - 9, w + 18, h + 18);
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
      const own = (1 - soft(clamp01((head - 0.2) / 0.55))) * (1 - clamp01((STAFF_RULER_HEIGHT_PX - bar.y) / bar.h));
      if (own > 0 && picture) {
        const kx = w / bar.w;
        const ky = h / bar.h;
        picture.setTransform(new DOMMatrix([kx / scale, 0, 0, ky / scale, x - bar.x * kx, y - bar.y * ky]));
        ctx.globalAlpha = own * alpha;
        ctx.fillStyle = picture;
        shape(w, h);
      }
      if (headAt.hollow && head > 0.7) {
        const hole = soft((head - 0.7) / 0.3);
        ctx.globalAlpha = 1;
        ctx.globalCompositeOperation = 'destination-out';
        shape(w * 0.66 * hole, h * 0.42 * hole);
        ctx.globalCompositeOperation = 'source-over';
      }
    }
    ctx.restore();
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
