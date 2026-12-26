import { prepareCanvas, smoothLine } from './artwork';
import { getThemeRevision, readTheme } from './design-system/theme';
import { colorForPart } from './palette';
import { broadNib, type Pt } from './pen';
import { paintPaper, STILL } from './paper';
import { gouache, InkLayer, paintsGouache, printsMusic } from './printMaterial';
import { coverBox, coverNib, SAMPLES, type Box, type Strands } from './strands';
import { withAlpha } from './theme';

// The pictures of the repertoire (D67): every piece is a booklet of night paper with its own voices
// on the cover, or a line in the printed index. A voice is a line through the whole piece, high
// where it sings high, and it stops where the voice rests. At rest the lines are paint; on the one
// booklet in the hand (or last opened) they shine.

/** Each voice's line as a pen stroke in `box`. */
function strokes(strands: Strands, box: Box, nib: number): Path2D[] {
  return strands.voices.map(({ pitch, sings }) => {
    const path = new Path2D();
    let run: Pt[] = [];
    const write = () => {
      if (run.length > 2) broadNib(path, smoothLine(run), { w: nib, angle: 35, floor: 0.3, taper: 0.035 });
      run = [];
    };
    pitch.forEach((m, k) => {
      if (sings[k]) run.push([box.x + (k / SAMPLES) * box.w, box.y + box.h - ((m - strands.lo) / (strands.hi - strands.lo)) * box.h]);
      else write();
    });
    write();
    return path;
  });
}

/** The voices as paint on the paper. */
export function paintStrands(ctx: CanvasRenderingContext2D, strands: Strands, box: Box, nib: number) {
  const theme = readTheme();
  const paths = strokes(strands, box, nib);
  const draw = (c: CanvasRenderingContext2D) =>
    paths.forEach((path, i) => {
      c.fillStyle = colorForPart(i, paths.length);
      c.fill(path, 'nonzero');
    });
  if (paintsGouache(theme)) gouache(ctx, draw, theme);
  else draw(ctx);
}

const HALOES = [ // CSS px
  [7, 'booklet-halo-wide-alpha'],
  [3, 'booklet-halo-near-alpha'],
] as const;

/** The voices as light: each line white-hot inside, its own colour around it. */
function lightStrands(ctx: CanvasRenderingContext2D, strands: Strands, box: Box, nib: number) {
  const theme = readTheme();
  const role = (name: string) => Number(theme.roles[name]);
  const { a: scale } = ctx.getTransform();
  const paths = strokes(strands, box, nib);
  const color = (i: number) => colorForPart(i, paths.length);
  // The halo alone, as the shadow of a line drawn beside the picture (Safari has no canvas filters).
  const aside = box.x + box.w + 100;
  ctx.save();
  ctx.globalCompositeOperation = 'screen';
  ctx.shadowOffsetX = aside * scale;
  for (const [reach, strength] of HALOES) {
    ctx.shadowBlur = 2 * reach * scale;
    paths.forEach((path, i) => {
      ctx.save();
      ctx.translate(-aside, 0);
      ctx.shadowColor = withAlpha(color(i), role(strength));
      ctx.fillStyle = color(i);
      ctx.fill(path, 'nonzero');
      ctx.restore();
    });
  }
  ctx.restore();
  paths.forEach((path, i) => {
    ctx.fillStyle = color(i);
    ctx.fill(path, 'nonzero');
  });
  ctx.fillStyle = theme.color('ribbon-highlight').rgba(role('ribbon-highlight-alpha'));
  for (const path of paths) ctx.fill(path, 'nonzero');
}

/** Where the lines lie on a card's canvas, and how broad they are. */
function linesOn(card: HTMLElement, canvas: HTMLCanvasElement): { box: Box; nib: number } {
  const { clientWidth: w, clientHeight: h } = canvas;
  if (canvas.dataset.strip !== undefined) return { box: { x: 0, y: 5, w, h: h - 10 }, nib: w < 120 ? 2 : 2.2 };
  // (In the booklet's own measures: it may be lifted, or just opening.)
  const title = card.querySelector<HTMLElement>('.song-title')!;
  return { box: coverBox(w, h, title.offsetTop + title.offsetHeight), nib: coverNib(w) };
}

/** Type as it stands on the page: every letter where the browser has set it. `at`: the page's corner. */
function setType(ctx: CanvasRenderingContext2D, el: Element, at: DOMRect) {
  const { color, fontWeight, fontSize, textTransform } = getComputedStyle(el);
  const theme = readTheme();
  ctx.font = `${fontWeight} ${parseFloat(fontSize)}px ${el.matches('.song-title') ? theme.fonts['song-title'] : theme.fonts.body}`;
  ctx.fillStyle = color;
  const { fontBoundingBoxAscent: up, fontBoundingBoxDescent: down } = ctx.measureText('x');
  const range = document.createRange();
  for (const node of el.childNodes) {
    if (!(node instanceof Text)) continue;
    let i = 0;
    for (const letter of node.data) {
      range.setStart(node, i);
      range.setEnd(node, (i += letter.length));
      const { left, top, width, height } = range.getBoundingClientRect();
      if (width) ctx.fillText(textTransform === 'uppercase' ? letter.toUpperCase() : letter, left - at.left, top - at.top + (height * up) / (up + down));
    }
  }
}

/** The bare paper of a booklet, w x h, with its fold on the left. `underLamp`: the desk lamp hangs over it (D78); `near`: how much of its light reaches it. */
function paintCoverPaper(ctx: CanvasRenderingContext2D, w: number, h: number, underLamp: boolean, near: number) {
  const theme = readTheme();
  const lamp = theme.color('booklet-lamp');
  ctx.save();
  let paper: CanvasGradient;
  if (underLamp) {
    // (An ellipse, as in --ds-booklet-lamp-surface.)
    ctx.translate(w * 0.5, h * 0.04);
    ctx.scale(w * 1.3, h * 0.85);
    paper = ctx.createRadialGradient(0, 0, 0, 0, 0, 1);
    paper.addColorStop(0, theme.color('booklet-lamp-paper-top').css);
    paper.addColorStop(0.52, theme.color('booklet-lamp-paper-middle').css);
    paper.addColorStop(1, theme.color('booklet-lamp-paper-foot').css);
    ctx.fillStyle = paper;
    ctx.fillRect(-1, -1, 2, 3);
  } else {
    paper = ctx.createLinearGradient(0, 0, 0, h);
    paper.addColorStop(0, theme.color('booklet-paper-lit').css);
    paper.addColorStop(1, theme.color('booklet-paper-shade').css);
    ctx.fillStyle = paper;
    ctx.fillRect(0, 0, w, h);
  }
  ctx.restore();
  const hollow = theme.color('booklet-hollow');
  const fold = ctx.createLinearGradient(0, 0, 13, 0); // CSS px, as in --ds-booklet-fold
  for (const [x, c] of [[0, lamp.rgba(0.09)], [3.6, lamp.rgba(0.02)], [6.5, hollow.rgba(0.26)], [8, hollow.rgba(0.05)], [10, lamp.rgba(0.055)], [13, lamp.rgba(0)]] as const) fold.addColorStop(x / 13, c);
  ctx.fillStyle = fold;
  ctx.fillRect(0, 0, 13, h);
  ctx.fillStyle = lamp.rgba(0.16);
  ctx.fillRect(0, 0, w, 0.8);
  // (Away from the lamp the fibre is only quieter: one paper, D79.)
  ctx.globalAlpha = Number(theme.roles[underLamp ? 'booklet-grain-opacity' : 'booklet-grain-rest']);
  paintPaper(ctx, 0, 0, w, h, STILL);
  ctx.globalAlpha = 1;
  if (!underLamp && near) {
    ctx.fillStyle = lamp.rgba(near * Number(theme.roles['booklet-near-strength']));
    ctx.fillRect(0, 0, w, h);
  }
}

interface Picture {
  canvas: HTMLCanvasElement;
  strands: Strands;
  painted: string;
}

/**
 * Paints the pieces' pictures: each when it comes near the screen and again when its size changes.
 * One card at a time is lit (`light`).
 */
export class RepertoirePictures {
  private readonly pictures = new Map<HTMLElement, Picture>();
  private readonly near = new Set<Element>();
  private lit: HTMLElement | null = null;
  private readonly sight = new IntersectionObserver(
    (entries) => {
      for (const { target, isIntersecting } of entries) {
        if (isIntersecting) this.near.add(target);
        else this.near.delete(target);
        if (isIntersecting) this.paint(target as HTMLElement);
      }
    },
    { rootMargin: '400px' },
  );
  private readonly size = new ResizeObserver((entries) => {
    for (const { target } of entries) if (this.near.has(target)) this.paint(target as HTMLElement);
  });

  /** `card` shows `strands` on its canvas from now on. */
  show(card: HTMLElement, canvas: HTMLCanvasElement, strands: Strands) {
    this.pictures.set(card, { canvas, strands, painted: '' });
    this.sight.observe(card);
    this.size.observe(card);
  }

  /** Lets go of the cards that are gone. */
  keep(stays: (card: HTMLElement) => boolean) {
    for (const card of this.pictures.keys()) {
      if (stays(card)) continue;
      this.pictures.delete(card);
      this.near.delete(card);
      this.sight.unobserve(card);
      this.size.unobserve(card);
      if (this.lit === card) this.lit = null;
    }
  }

  clear() {
    this.sight.disconnect();
    this.size.disconnect();
    this.pictures.clear();
    this.near.clear();
    this.lit = null;
  }

  /** Paints again what is on screen (another theme, the fonts are in). */
  repaint() {
    for (const card of this.near) this.paint(card as HTMLElement);
  }

  /** This card's lines shine, no others. */
  light(card: HTMLElement | null) {
    if (card === this.lit) return;
    this.lit?.classList.remove('is-lit');
    this.lit = card;
    if (!card) return;
    this.paintLight(card);
    card.classList.add('is-lit');
  }

  /** The whole cover as one picture, `scale` device px to a CSS px. */
  cover(card: HTMLElement, scale: number): HTMLCanvasElement {
    const { offsetWidth: w, offsetHeight: h } = card;
    const sheet = document.createElement('canvas');
    sheet.width = Math.round(w * scale);
    sheet.height = Math.round(h * scale);
    const ctx = sheet.getContext('2d')!;
    ctx.scale(scale, scale);
    paintCoverPaper(ctx, w, h, card.classList.contains('is-under-lamp'), Number(card.dataset.near ?? 0));
    const picture = this.pictures.get(card);
    if (picture) {
      const { box, nib } = linesOn(card, picture.canvas);
      (card === this.lit ? lightStrands : paintStrands)(ctx, picture.strands, box, nib);
    }
    // (Measured as it lies flat: under the pointer it is lifted and turned a little.)
    const { transform, transition } = card.style;
    card.style.transition = 'none';
    card.style.transform = 'none';
    const at = card.getBoundingClientRect();
    // (Printed, as on the page: worn by the paper's grain.)
    const ink = new InkLayer();
    const type = printsMusic() ? ink.begin(ctx, { x: 0, y: 0, w, h }) : ctx;
    for (const el of card.querySelectorAll('.song-by, .song-title, .song-foot')) setType(type, el, at);
    if (type !== ctx) ink.press(ctx, { x: 0, y: 0 });
    card.style.transform = transform;
    card.style.transition = transition;
    return sheet;
  }

  private paint(card: HTMLElement) {
    const picture = this.pictures.get(card);
    if (!picture) return;
    const { canvas, strands } = picture;
    const key = `${canvas.clientWidth}|${canvas.clientHeight}|${devicePixelRatio}|${getThemeRevision()}|${document.fonts.status}`;
    if (key === picture.painted) return;
    const ready = prepareCanvas(canvas);
    if (!ready) return;
    picture.painted = key;
    ready.ctx.clearRect(0, 0, ready.w, ready.h);
    const { box, nib } = linesOn(card, canvas);
    paintStrands(ready.ctx, strands, box, nib);
    if (card === this.lit) this.paintLight(card);
  }

  private paintLight(card: HTMLElement) {
    const picture = this.pictures.get(card);
    if (!picture) return;
    let light = picture.canvas.nextElementSibling as HTMLCanvasElement | null;
    if (light?.dataset.light === undefined) {
      light = picture.canvas.cloneNode() as HTMLCanvasElement;
      light.dataset.light = '';
      picture.canvas.after(light);
    }
    const ready = prepareCanvas(light);
    if (!ready) return;
    ready.ctx.clearRect(0, 0, ready.w, ready.h);
    const { box, nib } = linesOn(card, picture.canvas);
    lightStrands(ready.ctx, picture.strands, box, nib);
  }
}
