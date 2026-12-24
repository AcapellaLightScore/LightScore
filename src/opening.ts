import { lightStrands, paintCover } from './booklet';
import { createLibraryPart } from './design-system/dom';
import type { Strands } from './strands';

// A booklet opens into the player, and closes again on the way back (D68). It is picked up from the
// cloth (in the index it rises out of its row), turns its cover and grows until its open pages are
// the screen: two of them on a wide one, one on an upright one. The lines on the cover run on across
// the pages, and the player appears on the paper. Everything that moves is a transform or an opacity
// on layers painted once in their last size: the browser moves them by itself, however busy the
// page is reading the piece and laying it out meanwhile.

const OPEN_MS = 680;
/** From here on the pages cover the screen but for a hair. */
const COVERED_MS = 560;
const CLOSE_MS = 520;
const APPEAR_MS = 260;
const COVER_MS = 130;
/** So much of the way out of a row is standing up. */
const STANDS = 0.12;
/** A piece that never comes: the booklet closes again. */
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
  /** The player is laid out: once the pages cover the screen, `uncover` puts it behind them and it appears. */
  reveal(uncover: () => void): void;
  /** It came to nothing: the booklet closes and lies back down. */
  cancel(): void;
}

const part = (name: Parameters<typeof createLibraryPart>[1], ...inside: Element[]) => {
  const el = createLibraryPart('div', name);
  el.append(...inside);
  return el;
};

/** The card as it lies there, with what is painted on its canvases. */
function likeness(card: HTMLElement): HTMLElement {
  const copy = card.cloneNode(true) as HTMLElement;
  const painted = card.querySelectorAll('canvas');
  copy.querySelectorAll('canvas').forEach((c, i) => {
    if (painted[i].width && painted[i].height) c.getContext('2d')!.drawImage(painted[i], 0, 0);
  });
  return copy;
}

/** The booklet as a book over the page, and how it moves from where it lies (0) to the open pages (1). */
function book({ place, strands, cover }: Booklet) {
  const root = part('opening');
  root.setAttribute('aria-hidden', 'true');
  document.body.append(root);
  const { clientWidth: W, clientHeight: H } = root;
  const spread = matchMedia('(orientation: landscape)').matches;
  const pageW = spread ? W / 2 : W;

  /** One page with its share of the lines, which run across everything that is open. */
  const page = (side: 'left' | 'right') => {
    const canvas = createLibraryPart('canvas', 'opening-lines');
    // (Seen for a moment, and in motion: not painted finer than the page is large.)
    canvas.width = Math.round(pageW);
    canvas.height = Math.round(H);
    const ctx = canvas.getContext('2d')!;
    if (spread && side === 'right') ctx.translate(-pageW, 0);
    lightStrands(ctx, strands, { x: W * 0.02, y: H * 0.3, w: W, h: H * 0.42 }, Math.min(9, 3 + W / 260));
    return part('opening-page', canvas, ...(spread ? [part(side === 'left' ? 'opening-fold-left' : 'opening-fold-right')] : []));
  };

  const front = cover ?? likeness(place);
  front.removeAttribute('data-id');
  front.querySelector('.song-more')?.remove();
  const dusk = part('opening-dusk');
  const shadow = part('opening-shade');
  const right = page('right');
  right.append(shadow);
  const frontShade = part('opening-shade');
  const backShade = part('opening-shade');
  const back = spread ? page('left') : part('opening-page');
  back.append(backShade);
  const inside = part('opening-back', back);
  inside.style.transform = 'rotateY(180deg)';
  const leaf = part('opening-leaf', part('opening-face', front, frontShade), inside);
  const half = part('opening-half', right);
  leaf.style.width = half.style.width = `${pageW}px`;
  // The cover turns above the page, not in one space with it: browsers draw sheets that touch through each other.
  const under = part('opening-book', half);
  const over = part('opening-book', leaf);
  root.append(dusk, under, over);

  // Where it lies: a card as it is lifted under the pointer, or edge-on in the middle of its row.
  const at = (cover ? place.querySelector('[data-strip]')! : place).getBoundingClientRect();
  const lift = new DOMMatrix(cover ? undefined : getComputedStyle(place).transform);
  if (!cover) front.style.width = `${place.offsetWidth}px`;
  const w = front.offsetWidth;
  const h = front.offsetHeight;
  const x = at.left + at.width / 2 - lift.e;
  const y = at.top + at.height / 2 - lift.f;
  /** The booklet with its middle at (x, y), `size` times as large as it lies there. */
  const held = (x: number, y: number, held: DOMMatrix, size = 1) =>
    new DOMMatrix()
      .translate(x, y)
      .multiply(held)
      .scale(size)
      .translate(-w / 2, -h / 2)
      .scale(w / pageW, h / H, w / pageW)
      .translate(pageW - W, 0)
      .toString();
  const open = new DOMMatrix().scale(1, 1, 1.0001).toString();
  let path: Keyframe[] = [{ transform: held(x, y, lift) }, { transform: open }];
  if (cover) {
    cover.classList.add('is-lit');
    paintCover(cover, strands);
    // Out of a row it stands up first, all of it on the screen, and then opens.
    const inside = (v: number, half: number, all: number) => Math.min(Math.max(v, half + 8), all - half - 8);
    const up = held(inside(x, w * 0.55, W), inside(y, h * 0.55, H), new DOMMatrix(), 1.1);
    path = [{ transform: held(x, y, new DOMMatrix().rotateAxisAngle(1, 0, 0, 84)) }, { transform: up, offset: STANDS }, { transform: open }];
  }
  front.style.transform = `scale(${pageW / w}, ${H / h})`;
  if (!cover) place.style.visibility = 'hidden';

  /** Every movement of it, from lying to open or back. */
  const move = (duration: number, direction: PlaybackDirection) => {
    const run = (el: Element, frames: Keyframe[], easing: string) => el.animate(frames, { duration, direction, easing, fill: 'both' });
    // (Closing, the curves run backwards.)
    const grow = direction === 'normal' ? 'cubic-bezier(0.5, 0, 0.16, 1)' : 'cubic-bezier(0.8, 0, 0.6, 1)';
    const turn = direction === 'normal' ? 'cubic-bezier(0.42, 0, 0.2, 1)' : 'cubic-bezier(0.75, 0, 0.55, 1)';
    return [
      ...[under, over].map((el) => run(el, path, grow)),
      run(leaf, [{ transform: 'rotateY(0deg)' }, { transform: 'rotateY(0deg)', offset: cover ? STANDS : 0 }, { transform: 'rotateY(-180deg)' }], turn),
      run(dusk, [{ opacity: 0 }, { opacity: 1, offset: 0.6 }, { opacity: 1 }], 'linear'),
      // The lamp: the cover turns away from it, its inside into it, and the page comes out of its shadow.
      run(frontShade, [{ opacity: 0 }, { opacity: 0.6, offset: 0.5 }, { opacity: 0.6 }], turn),
      run(backShade, [{ opacity: 0.65 }, { opacity: 0.65, offset: 0.45 }, { opacity: 0 }], turn),
      run(shadow, [{ opacity: 0.85 }, { opacity: 0.6, offset: 0.4 }, { opacity: 0 }], turn),
    ];
  };
  const away = () => {
    root.remove();
    place.style.visibility = '';
  };
  return { root, move, away };
}

export function openBooklet(booklet: Booklet): Opening {
  const { root, move, away } = book(booklet);
  const moves = move(OPEN_MS, 'normal');
  const covered = root.animate([], { duration: COVERED_MS }).finished;
  let over = false;
  const cancel = () => {
    if (over) return;
    over = true;
    clearTimeout(patience);
    for (const m of moves) m.reverse();
    void Promise.all(moves.map((m) => m.finished)).then(away, away);
  };
  const patience = setTimeout(cancel, PATIENCE_MS);
  return {
    moving: moves[0].ready,
    get over() {
      return over;
    },
    reveal(uncover) {
      if (over) return uncover();
      over = true;
      clearTimeout(patience);
      const laidOut = new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
      void Promise.all([covered, laidOut]).then(() => {
        uncover();
        return root.animate([{ opacity: 1 }, { opacity: 0 }], { duration: APPEAR_MS, easing: 'ease-out', fill: 'both' }).finished;
      }).then(away, away);
    },
    cancel,
  };
}

/** The way back: the pages come over the player, `uncover` puts the repertoire behind them, and the booklet closes. */
export function closeBooklet(booklet: Booklet, uncover: () => void) {
  const { root, move, away } = book(booklet);
  root.classList.add('is-closing');
  const moves = move(CLOSE_MS, 'reverse');
  for (const m of moves) m.pause();
  root.animate([{ opacity: 0 }, { opacity: 1 }], { duration: COVER_MS, easing: 'ease-out', fill: 'both' }).finished
    .then(() => {
      uncover();
      for (const m of moves) m.play();
      return Promise.all(moves.map((m) => m.finished));
    })
    .catch(uncover)
    .finally(away);
}
