import { BookletPress, type BookletPose } from './booklet3d';
import { createLibraryPart } from './design-system/dom';
import { getThemeRevision } from './design-system/theme';
import { NIGHT_PAPER, paintPaper, paperRepeatPx, STILL } from './paper';

// A booklet opens into the player, and closes again on the way back (D68, D71). It is a thing in
// space (booklet3d.ts): taken in hand, its cover and a few leaves turn over, bending, and one comes
// closer until its pages are the screen. What lies on them is the player itself, never a picture of
// something else: what one sees while it grows is what stays. So the booklet waits in the hand until
// the piece is read and laid out. On a wide screen the player is a double page (its left half comes in
// on the last leaf, as a likeness), on an upright one a single page. The page keeps the booklet's
// shape: around the player it has a margin, which leaves the screen at the end. The index is a list
// and not a book: from there a piece simply comes (main.ts).

/** Out of the pile and into the hand. */
const LIFT_MS = 260;
const OPEN_MS = 900;
const CLOSE_MS = 720;
/** One may marvel, but never has to wait (D78): so much faster it goes for a booklet already opened today, and once one taps or presses a key. */
const KNOWN = 1.7;
const HURRIED = 3.5;
/** A single frame that took longer than this moves on as if it had not: rather later than with a jump. */
const FRAME_MS = 40;
/** Frames this slow on the way into the hand are no movement: a device without a graphics card. The piece simply comes, then. */
const TOO_SLOW_MS = 120;
/** As many device px as the picture may have: beyond, it is drawn a little coarser (it moves). */
const PIXELS = 4e6;
/** A piece that never comes: the booklet is laid back. */
const PATIENCE_MS = 12000;
/** The cover, and the leaves that come along: when each turns (0..1 of the opening), and how far it bends. */
const SHEETS = [
  { from: 0.02, to: 0.7, soft: 0.6 },
  { from: 0.06, to: 0.74, soft: 0.85 },
  { from: 0.13, to: 0.86, soft: 1.25 },
  { from: 0.17, to: 0.9, soft: 1.1 },
];
const THICKNESS: Record<string, number> = { thin: 0.026, slim: 0.036, full: 0.048, thick: 0.062 }; // of its width
const PAPER_PX = 512;

export interface Opening {
  /** It lies in the hand: work that holds the page up does not disturb it now. */
  readonly inHand: Promise<unknown>;
  /** The player has come, or it came to nothing. */
  readonly over: boolean;
  /** The player is laid out: the booklet opens on it. `open`: nothing lies over it any more. */
  reveal(open: () => void): void;
  /** It came to nothing: the booklet lies back down. */
  cancel(): void;
}

let press: BookletPress | null | undefined;
/** Gets the drawing tools ready while nothing moves. Null where a booklet cannot be drawn, or not fast enough. */
export function prepareBooklets(): BookletPress | null {
  if (press === undefined || press?.lost) press = BookletPress.make(createLibraryPart('canvas', 'opening-picture'));
  return press;
}

let paper: { of: string; tile: HTMLCanvasElement } | null = null;
/** The pages' paper, as the player's: a tile that repeats. */
function paperTile() {
  const of = `${getThemeRevision()}|${NIGHT_PAPER}`;
  if (paper?.of !== of) {
    const tile = document.createElement('canvas');
    tile.width = tile.height = PAPER_PX;
    const ctx = tile.getContext('2d')!;
    const repeat = paperRepeatPx(1);
    ctx.scale(PAPER_PX / repeat, PAPER_PX / repeat);
    paintPaper(ctx, 0, 0, repeat, repeat, STILL, 'surface', NIGHT_PAPER);
    paper = { of, tile };
  }
  return paper.tile;
}

/** A part of the page as it stands there, with what is painted on its canvases. Only to be looked at. */
function likeness(of: HTMLElement): HTMLElement {
  const copy = of.cloneNode(true) as HTMLElement;
  const painted = of.querySelectorAll('canvas');
  copy.querySelectorAll('canvas').forEach((c, i) => {
    if (painted[i].width && painted[i].height) c.getContext('2d')!.drawImage(painted[i], 0, 0);
  });
  copy.inert = true;
  return copy;
}

const mix = (a: number, b: number, t: number) => a + (b - a) * t;
const within = (v: number, lo: number, hi: number) => Math.min(Math.max(v, lo), Math.max(lo, hi));
const part = (t: number, from: number, to: number) => within((t - from) / (to - from), 0, 1);
const smooth = (t: number) => t * t * (3 - 2 * t);
/** Slowly off, quickly through, and long in coming to rest. */
const settle = (t: number) => t ** 2.1 / (t ** 2.1 + (1 - t) ** 2.7 || 1);

/** `place`: the card, as it lies on the cloth; `cover`: its picture, so many device px to a CSS px. */
function booklet(press: BookletPress, place: HTMLElement, player: HTMLElement, cover: (scale: number) => HTMLCanvasElement) {
  const root = createLibraryPart('div', 'opening');
  root.setAttribute('aria-hidden', 'true');
  player.parentElement!.append(root);
  const { clientWidth: W, clientHeight: H } = root;
  const double = matchMedia('(orientation: landscape)').matches;
  const w = place.offsetWidth;
  const h = place.offsetHeight;
  // The page has the booklet's shape, and room for the player with a margin around it.
  const print = { x: 0, y: 0, w: double ? W / 2 : W, h: H };
  const pageW = Math.max(print.w * (double ? 1.045 : 1.09), (H * 1.07 * w) / h);
  const page = { w: pageW, h: (pageW * h) / w };
  if (!double) print.x = (page.w - print.w) / 2;
  print.y = (page.h - H) / 2;
  const sharp = Math.min(devicePixelRatio, 2, Math.sqrt(PIXELS / (W * H)));
  press.lay({ screen: { w: W, h: H }, page, print, double, sheets: SHEETS.length, thickness: page.w * (THICKNESS[place.dataset.leaves!] ?? THICKNESS.thin) }, cover(Math.min(sharp * 2.2, 1500 / w)), paperTile(), paperRepeatPx(1), sharp);

  // Where it lies, lifted as it is under the pointer; and the hand: nearer, a little towards the middle, all of it on the screen.
  const at = place.getBoundingClientRect();
  const lifted = new DOMMatrix(getComputedStyle(place).transform);
  const lies = { x: at.left + at.width / 2, y: at.top + at.height / 2, size: w / page.w, roll: Math.atan2(lifted.b, lifted.a) };
  const near = Math.min(1.6, (W * 0.8) / w, (H * 0.72) / h);
  const hand = {
    x: within(mix(lies.x, W / 2, 0.22), (w * near) / 2 + 16, W - (w * near) / 2 - 16),
    y: within(mix(lies.y, H / 2, 0.22), (h * near) / 2 + 16, H - (h * near) / 2 - 16),
    size: lies.size * near,
  };
  root.append(press.canvas);
  place.style.visibility = 'hidden';

  let left: HTMLElement | null = null;
  /** The player comes to lie in the booklet, and its left half on the last leaf. */
  const fill = () => {
    player.classList.add('is-turning');
    if (!double) return;
    left = createLibraryPart('div', 'opening-page');
    const copy = likeness(player);
    copy.style.width = `${W}px`;
    left.style.width = `${W / 2}px`;
    left.append(copy);
    root.prepend(left);
    player.style.clipPath = `inset(0 0 0 ${W / 2}px)`;
  };
  /** `up`: from the cloth into the hand; `open`: from there to the screen (0..1 each); `held`: how long it has been held (s). */
  const draw = (up: number, open: number, held: number) => {
    const raised = 1 - (1 - up) ** 3;
    const closer = settle(part(open, 0.02, 1));
    const flat = smooth(part(open, 0.72, 1));
    const tilt = raised * (1 - smooth(part(open, 0.05, 0.92)));
    const pose: BookletPose = {
      x: mix(mix(lies.x, hand.x, raised), W / 2, closer),
      y: mix(mix(lies.y, hand.y, raised), H / 2, closer),
      middle: mix(page.w / 2, double ? 0 : print.x + print.w / 2, smooth(part(open, 0.04, 0.8))),
      size: mix(lies.size, hand.size * (1 + 0.05 * (1 - Math.exp(-held))), raised) ** (1 - closer),
      turn: [tilt * (0.46 + 0.03 * Math.sin(held * 1.7)), tilt * (-0.3 + 0.05 * Math.sin(held * 1.1)), mix(lies.roll, -0.035, raised) * (1 - smooth(part(open, 0, 0.8)))],
      sheets: SHEETS.map(({ from, to, soft }) => {
        const t = part(open, from, to);
        const turned = mix(smooth(t), 1 - (1 - t) ** 2.4, 0.3);
        return { turned, bend: Math.sin(2 * Math.PI * turned) * soft };
      }),
      height: raised * 26 + open * 30,
      dusk: raised * 0.34 + smooth(part(open, 0, 0.5)) * 0.36,
      flat,
    };
    const pages = press.draw(pose);
    if (!player.classList.contains('is-turning')) return;
    player.style.transform = pages.right.toString();
    if (!left) return;
    left.style.visibility = pages.left ? '' : 'hidden';
    if (pages.left) left.style.transform = pages.left.toString();
  };
  const away = () => {
    root.remove();
    press.rest();
    place.style.visibility = '';
    player.classList.remove('is-turning');
    player.style.clipPath = player.style.transform = '';
  };
  return { root, fill, draw, away };
}

/** Calls `step` for every frame with the time since the last (ms), until it says that it is over. */
function frames(step: (ms: number) => boolean): Promise<void> {
  return new Promise((done, failed) => {
    let last = performance.now();
    let before = 0;
    const frame = () => {
      const now = performance.now();
      const took = now - last;
      const ms = Math.min(took, Math.max(FRAME_MS, before));
      last = now;
      before = took;
      try {
        if (step(ms)) return done();
      } catch (err) {
        return failed(err as Error);
      }
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  });
}

/** The booklets opened today, on this visit. */
const known = new Set<string>();

/** Null where it cannot be drawn: the piece simply comes, then. */
export function openBooklet(place: HTMLElement, player: HTMLElement, cover: (scale: number) => HTMLCanvasElement): Opening | null {
  const tools = prepareBooklets();
  if (!tools) return null;
  const { fill, draw, away } = booklet(tools, place, player, cover);
  let up = 0;
  let open = 0;
  let held = 0;
  let state: 'waits' | 'opens' | 'lies down' | 'too slow' = 'waits';
  /** How long the frames took on the way up (the first are still getting ready). */
  const pace: number[] = [];
  let over = false;
  let arrived = () => {};
  let taken = () => {};
  const inHand = new Promise<void>((done) => (taken = done));
  const cancel = () => {
    if (over) return;
    over = true;
    state = 'lies down';
    clearTimeout(patience);
  };
  const patience = setTimeout(cancel, PATIENCE_MS);
  const today = `${place.dataset.id}|${new Date().toDateString()}`;
  let haste = known.has(today) ? KNOWN : 1;
  known.add(today);
  const hurry = () => (haste = HURRIED);
  addEventListener('pointerdown', hurry, true);
  addEventListener('keydown', hurry, true);
  draw(0, 0, 0);
  void frames((ms) => {
    if (state === 'lies down') up = Math.max(0, up - ms / LIFT_MS);
    else {
      up = Math.min(1, up + ms / LIFT_MS);
      if (up < 1) pace.push(ms);
      else held += ms / 1000;
      if (up > 0.9) taken();
      if (state === 'opens' && up > 0.8) open = Math.min(1, open + (ms * haste) / OPEN_MS);
    }
    if (state === 'too slow') return true;
    draw(up, open, held);
    return open === 1 || (state === 'lies down' && up === 0);
  })
    .catch(() => {})
    .finally(() => {
      removeEventListener('pointerdown', hurry, true);
      removeEventListener('keydown', hurry, true);
      taken();
      arrived();
      away();
    });
  return {
    inHand,
    get over() {
      return over;
    },
    reveal(shown) {
      if (over) return shown();
      over = true;
      arrived = shown;
      clearTimeout(patience);
      // Two frames later the player is laid out and painted.
      requestAnimationFrame(() =>
        requestAnimationFrame(() => {
          const steady = pace.slice(2);
          if (steady.reduce((sum, ms) => sum + ms, 0) > TOO_SLOW_MS * steady.length) {
            press = null;
            state = 'too slow';
            return;
          }
          fill();
          draw(up, open, held); // in its place at once
          state = 'opens';
        }),
      );
    },
    cancel,
  };
}

/** The way back: the player is the open booklet, and closes over the repertoire. */
export function closeBooklet(place: HTMLElement, player: HTMLElement, cover: (scale: number) => HTMLCanvasElement) {
  const press = prepareBooklets();
  if (!press) return;
  const { root, fill, draw, away } = booklet(press, place, player, cover);
  root.classList.add('is-closing');
  fill();
  let open = 1;
  let up = 1;
  draw(up, open, 0);
  void frames((ms) => {
    open = Math.max(0, open - ms / CLOSE_MS);
    if (open < 0.12) up = Math.max(0, up - ms / LIFT_MS);
    draw(up, open, 0);
    return up === 0;
  })
    .catch(() => {})
    .finally(away);
}
