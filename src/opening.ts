import { paintCover } from './booklet';
import { createLibraryPart } from './design-system/dom';
import type { Strands } from './strands';

// A booklet opens into the player, and closes again on the way back (D68). The cover carries the
// lines, and behind it lies the player itself, never a picture of something else: what one sees on
// the pages while they grow is what stays. So the booklet is only taken in hand at first, and opens
// once the piece is read and laid out. On a wide screen the player is a double page (its left half
// comes in on the inside of the cover, as a likeness), on an upright one a single page.
// Everything that moves is a transform or an opacity on layers painted once in their last size:
// the browser moves them by itself, however busy the page is meanwhile.

/** Out of the pile and into the hand: no sooner does it open. */
const LIFT_MS = 240;
/** Held there it is never quite still. */
const HOLD_MS = 2400;
const OPEN_MS = 640;
const CLOSE_MS = 560;
/** Closing: so much of the way is lying down in the row again. */
const STANDS = 0.2;
/** A piece that never comes: the booklet is laid back. */
const PATIENCE_MS = 12000;

export interface Booklet {
  /** Where it lies: its card, or its row in the index. */
  place: HTMLElement;
  strands: Strands;
  /** What rises out of a row: a cover as it lies among the booklets. */
  cover?: HTMLElement;
}

export interface Opening {
  /** The booklet moves: from now on nothing the page does can hold it up. */
  readonly moving: Promise<unknown>;
  /** The player has come, or it came to nothing. */
  readonly over: boolean;
  /** The player is laid out: the booklet opens on it. `open`: nothing lies over it any more. */
  reveal(open: () => void): void;
  /** It came to nothing: the booklet lies back down. */
  cancel(): void;
}

const part = (name: Parameters<typeof createLibraryPart>[1], ...inside: Element[]) => {
  const el = createLibraryPart('div', name);
  el.append(...inside);
  return el;
};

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

/** The booklet over the page, closed, and the ways it can move. */
function book({ place, strands, cover }: Booklet, player: HTMLElement) {
  const app = player.parentElement!;
  const root = part('opening');
  const dusk = part('opening-dusk');
  root.setAttribute('aria-hidden', 'true');
  app.append(dusk, root);
  const { clientWidth: W, clientHeight: H } = root;
  const spread = matchMedia('(orientation: landscape)').matches;
  const pageW = spread ? W / 2 : W;

  const front = cover ?? likeness(place);
  front.removeAttribute('data-id');
  if (cover) cover.querySelector('.song-more')?.remove();
  const frontShade = part('opening-shade');
  const backShade = part('opening-shade');
  const folds = spread ? [part('opening-fold-left'), part('opening-fold-right')] : [];
  // The inside of the cover: the left page, or bare paper that turns out of sight.
  const left = part('opening-page', ...folds.slice(0, 1), backShade);
  const inside = part('opening-back', left);
  inside.style.transform = 'rotateY(180deg)';
  const leaf = part('opening-leaf', part('opening-face', front, frontShade), inside);
  // The right page is the player itself, beneath: here is only what falls on it.
  const shadow = part('opening-shade');
  const half = part('opening-half', ...folds.slice(1), shadow);
  leaf.style.width = half.style.width = `${pageW}px`;
  // The cover turns above the page, not in one space with it: browsers draw sheets that touch through each other.
  const under = part('opening-book', half);
  const over = part('opening-book', leaf);
  root.append(under, over);
  under.style.visibility = 'hidden';

  // Where it lies: a card as it is lifted under the pointer, or edge-on in the middle of its row.
  const at = (cover ? place.querySelector('[data-strip]')! : place).getBoundingClientRect();
  const tilt = new DOMMatrix(cover ? undefined : getComputedStyle(place).transform);
  if (!cover) front.style.width = `${place.offsetWidth}px`;
  const w = front.offsetWidth;
  const h = front.offsetHeight;
  const x = at.left + at.width / 2 - tilt.e;
  const y = at.top + at.height / 2 - tilt.f;
  /** The booklet with its middle at (x, y), `size` times as large as it lies there. */
  const pose = (x: number, y: number, size = 1, turned = new DOMMatrix()) =>
    new DOMMatrix()
      .translate(x, y)
      .multiply(turned)
      .scale(size)
      .translate(-w / 2, -h / 2)
      .scale(w / pageW, h / H, w / pageW)
      .translate(pageW - W, 0)
      .toString();
  const lying = cover ? pose(x, y, 1, new DOMMatrix().rotateAxisAngle(1, 0, 0, 84)) : pose(x, y, 1, tilt);
  /** In the hand: nearer, a little towards the middle, all of it on the screen. */
  const held = (size: number, inwards: number) => {
    const within = (v: number, half: number, all: number) => Math.min(Math.max(v + (all / 2 - v) * inwards, half + 12), Math.max(all - half - 12, half + 12));
    return pose(within(x, (w * size) / 2, W), within(y, (h * size) / 2, H), size);
  };
  const open = new DOMMatrix().scale(1, 1, 1.0001).toString();
  if (cover) {
    cover.classList.add('is-lit');
    paintCover(cover, strands);
  }
  front.style.transform = `scale(${pageW / w}, ${H / h})`;
  place.style.visibility = cover ? '' : 'hidden';

  /** The player comes to lie behind the cover, and its left half on the inside of it. */
  const fill = () => {
    player.classList.add('is-turning');
    if (spread) {
      const copy = likeness(player);
      copy.style.width = `${W}px`;
      left.prepend(copy);
      player.style.clipPath = `inset(0 0 0 ${pageW}px)`;
    }
    under.style.visibility = '';
  };
  const lift = () => {
    const frames = [
      { transform: lying, easing: 'cubic-bezier(0.2, 0.7, 0.3, 1)' },
      { transform: held(1.22, 0.1), offset: LIFT_MS / HOLD_MS, easing: 'cubic-bezier(0.2, 0.6, 0.4, 1)' },
      { transform: held(1.3, 0.14) },
    ];
    return [
      over.animate(frames, { duration: HOLD_MS, fill: 'both' }),
      dusk.animate([{ opacity: 0 }, { opacity: 0.55 }], { duration: LIFT_MS, fill: 'both' }),
    ];
  };
  let ofPlayer: Animation | undefined;
  /** Every movement between closed (`from`) and open. */
  const turn = (from: Keyframe[], duration: number, direction: PlaybackDirection) => {
    const run = (el: Element, frames: Keyframe[], easing: string) => el.animate(frames, { duration, direction, easing, fill: 'both' });
    // (Closing, the curves run backwards.)
    const grow = direction === 'normal' ? 'cubic-bezier(0.5, 0, 0.16, 1)' : 'cubic-bezier(0.8, 0, 0.6, 1)';
    const swing = direction === 'normal' ? 'cubic-bezier(0.42, 0, 0.2, 1)' : 'cubic-bezier(0.75, 0, 0.55, 1)';
    const closed = from.at(-1)!;
    const start = closed.offset ?? 0;
    // (While it lies down in its row again the player is out of sight behind it.)
    const page = [
      ...(start ? [{ transform: closed.transform, opacity: 0 }, { transform: closed.transform, opacity: 0, offset: start }] : []),
      { transform: closed.transform, opacity: 1, offset: start },
      { transform: open, opacity: 1 },
    ];
    return [
      run(over, [...from, { transform: open }], grow),
      run(under, page, grow),
      (ofPlayer = run(player, page, grow)),
      run(leaf, [{ transform: 'rotateY(0deg)' }, { transform: 'rotateY(0deg)', offset: start }, { transform: 'rotateY(-180deg)' }], swing),
      run(dusk, [{ opacity: direction === 'normal' ? 0.55 : 0 }, { opacity: 1, offset: 0.6 }, { opacity: 1 }], 'linear'),
      // The lamp: the cover turns away from it, its inside into it, and the page comes out of its shadow.
      run(frontShade, [{ opacity: 0 }, { opacity: 0.6, offset: 0.5 }, { opacity: 0.6 }], swing),
      run(backShade, [{ opacity: 0.65 }, { opacity: 0.65, offset: 0.45 }, { opacity: 0 }], swing),
      run(shadow, [{ opacity: 0.9 }, { opacity: 0.6, offset: 0.4 }, { opacity: 0 }], swing),
      // The fold flattens out as the pages become the screen.
      ...folds.map((fold) => run(fold, [{ opacity: 1 }, { opacity: 1, offset: 0.5 }, { opacity: 0 }], swing)),
    ];
  };
  const away = () => {
    root.remove();
    dusk.remove();
    place.style.visibility = '';
    player.classList.remove('is-turning');
    player.style.clipPath = '';
    ofPlayer?.cancel();
  };
  return { root, over, lying, held, lift, fill, turn, away };
}

export function openBooklet(booklet: Booklet, player: HTMLElement): Opening {
  const { over: body, lift, fill, turn, away } = book(booklet, player);
  const lifted = lift();
  const inHand = new Promise((done) => setTimeout(done, LIFT_MS));
  let over = false;
  const cancel = () => {
    if (over) return;
    over = true;
    clearTimeout(patience);
    for (const m of lifted) {
      m.currentTime = Math.min(Number(m.currentTime), LIFT_MS);
      m.reverse();
    }
    void Promise.all(lifted.map((m) => m.finished)).then(away, away);
  };
  const patience = setTimeout(cancel, PATIENCE_MS);
  return {
    moving: lifted[0].ready,
    get over() {
      return over;
    },
    reveal(open) {
      if (over) return open();
      over = true;
      clearTimeout(patience);
      const laidOut = new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
      void Promise.all([inHand, laidOut])
        .then(() => {
          fill();
          const moves = turn([{ transform: getComputedStyle(body).transform }], OPEN_MS, 'normal');
          return Promise.all(moves.map((m) => m.finished));
        })
        .catch(() => {})
        .finally(() => {
          open();
          away();
        });
    },
    cancel,
  };
}

/** The way back: the player is the open booklet, and closes over the repertoire. */
export function closeBooklet(booklet: Booklet, player: HTMLElement) {
  const { root, lying, held, fill, turn, away } = book(booklet, player);
  root.classList.add('is-closing');
  fill();
  const from = booklet.cover ? [{ transform: lying }, { transform: held(1.1, 0), offset: STANDS }] : [{ transform: lying }];
  void Promise.all(turn(from, CLOSE_MS, 'reverse').map((m) => m.finished)).then(away, away);
}
