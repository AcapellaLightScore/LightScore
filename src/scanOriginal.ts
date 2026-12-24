import { scanOriginalRecipe } from './design-system/recipes/shell';
import { readTheme } from './design-system/theme';
import type { JobPage, Place, Shape } from './transcription-model';
import { inkOf } from './scan-ink';

const SVG = 'http://www.w3.org/2000/svg';
const INK_WIDTH = 1400; // px; more is not seen in half a window, and a page costs memory
const LIFT_ROOM = 0.012; // of the page's width, around a lifted measure
const add = (el: Element, recipe: string) => el.classList.add(...recipe.split(' ').filter(Boolean));

interface Sheet {
  page: number;
  figure: HTMLElement;
  paper: HTMLElement;
  image: HTMLImageElement;
  ink: HTMLCanvasElement;
  marks: SVGSVGElement;
  url?: string;
  printed?: HTMLCanvasElement; // the page's ink alone; `ink` shows it without what is lifted
  near: boolean;
  failed?: boolean;
}
export interface OriginalMark { measures: number[]; lines: number[] | null; id: number }

/**
 * The pages a scan was read from, one below the other, moving along with the engraved score (owner, 24 Dec 2026).
 * They lie there as light ink on dark, so that a measure's own printed signs can light up and come forward: no frame
 * is drawn, what lifts is what is printed. Handwriting stays. The page as it was photographed is one press away.
 */
export class ScanOriginal {
  readonly root = document.createElement('div');
  private sheets: Sheet[] = [];
  private lifted: { sheet: Sheet; canvas: HTMLCanvasElement; key: string } | null = null;
  private asked: { place: Place; lines: number[] | null } | null = null;
  private watcher: IntersectionObserver;
  private loading = false;
  private closed = new AbortController();
  private photo = false;

  constructor(private options: {
    pages: JobPage[];
    /** Rejects when the page cannot be had. */
    load: (page: JobPage, signal: AbortSignal) => Promise<Blob>;
    label: (page: number) => string;
    failed: (error: unknown) => string;
    /** Called when a page's height becomes known: places below it have moved. */
    onLayout: () => void;
    onPick: (page: number, x: number, y: number) => void;
  }) {
    const recipe = scanOriginalRecipe();
    add(this.root, recipe.root);
    this.root.tabIndex = 0;
    this.watcher = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        const sheet = this.sheets.find((s) => s.figure === entry.target)!;
        sheet.near = entry.isIntersecting;
        if (sheet.near) this.ink(sheet);
        else this.release(sheet);
      }
      void this.loadNext();
    }, { root: this.root, rootMargin: '120% 0px' });
    options.pages.forEach((page, i) => {
      const figure = document.createElement('figure'), caption = document.createElement('figcaption'), paper = document.createElement('div');
      const image = document.createElement('img'), ink = document.createElement('canvas'), marks = document.createElementNS(SVG, 'svg');
      add(figure, recipe.sheet);
      add(paper, recipe.paper);
      add(image, recipe.image);
      add(ink, recipe.ink);
      add(marks, recipe.marks);
      caption.textContent = options.label(i + 1);
      image.alt = options.label(i + 1);
      image.hidden = true;
      ink.setAttribute('aria-hidden', 'true');
      marks.setAttribute('aria-hidden', 'true');
      marks.setAttribute('viewBox', '0 0 1 1');
      marks.setAttribute('preserveAspectRatio', 'none');
      paper.append(image, marks, ink);
      figure.append(caption, paper);
      paper.addEventListener('click', (event) => {
        const box = paper.getBoundingClientRect();
        options.onPick(i + 1, (event.clientX - box.left) / box.width, (event.clientY - box.top) / box.height);
      });
      this.root.append(figure);
      this.sheets.push({ page: i + 1, figure, paper, image, ink, marks, near: false });
      this.watcher.observe(figure);
    });
    new ResizeObserver(() => options.onLayout()).observe(this.root);
  }

  /** One page at a time, the visible ones first: the server renders each on request. */
  private async loadNext(): Promise<void> {
    if (this.loading || this.closed.signal.aborted) return;
    const top = this.root.scrollTop, waiting = this.sheets.filter((s) => s.near && !s.url && !s.failed);
    const sheet = waiting.sort((a, b) => Math.abs(a.figure.offsetTop - top) - Math.abs(b.figure.offsetTop - top))[0];
    if (!sheet) return;
    this.loading = true;
    try {
      const blob = await this.options.load(this.options.pages[sheet.page - 1], this.closed.signal);
      if (this.closed.signal.aborted) return;
      sheet.url = URL.createObjectURL(blob);
      sheet.image.src = sheet.url;
      sheet.image.hidden = false;
      await sheet.image.decode();
      sheet.paper.style.aspectRatio = `${sheet.image.naturalWidth} / ${sheet.image.naturalHeight}`;
      this.ink(sheet);
      this.options.onLayout();
    } catch (error) {
      if (this.closed.signal.aborted) return;
      sheet.failed = true;
      const note = document.createElement('p');
      add(note, scanOriginalRecipe().error);
      note.textContent = this.options.failed(error);
      sheet.paper.replaceChildren(note);
    } finally {
      this.loading = false;
      void this.loadNext();
    }
  }

  private ink(sheet: Sheet) {
    if (!sheet.near || !sheet.url || sheet.printed || !sheet.image.naturalWidth) return;
    const w = Math.min(INK_WIDTH, sheet.image.naturalWidth), h = Math.round(w * sheet.image.naturalHeight / sheet.image.naturalWidth);
    const printed = document.createElement('canvas');
    printed.width = w;
    printed.height = h;
    const ctx = printed.getContext('2d', { willReadFrequently: true })!;
    ctx.drawImage(sheet.image, 0, 0, w, h);
    const data = ctx.getImageData(0, 0, w, h), ink = inkOf(data.data, w, h);
    for (let i = 0; i < ink.length; i++) {
      data.data[i * 4] = data.data[i * 4 + 1] = data.data[i * 4 + 2] = 255;
      data.data[i * 4 + 3] = ink[i];
    }
    ctx.putImageData(data, 0, 0);
    ctx.globalCompositeOperation = 'source-in';
    ctx.fillStyle = readTheme().color('ink').css;
    ctx.fillRect(0, 0, w, h);
    sheet.printed = printed;
    sheet.ink.width = w;
    sheet.ink.height = h;
    sheet.ink.getContext('2d')!.drawImage(printed, 0, 0);
    sheet.paper.dataset.ink = 'ready';
    if (this.asked) this.light(this.asked.place, this.asked.lines);
  }

  private release(sheet: Sheet) {
    if (this.lifted?.sheet === sheet) this.settle();
    if (!sheet.printed) return;
    sheet.printed.width = sheet.ink.width = 0;
    sheet.printed = undefined;
    delete sheet.paper.dataset.ink;
  }

  /** Back into the page, exactly as it lay there. */
  private settle() {
    const was = this.lifted;
    this.lifted = null;
    if (!was) return;
    was.canvas.dataset.lifted = 'false';
    setTimeout(() => was.canvas.remove(), 260);
    const { ink, printed } = was.sheet;
    if (!printed) return;
    const ctx = ink.getContext('2d')!;
    ctx.clearRect(0, 0, ink.width, ink.height);
    ctx.drawImage(printed, 0, 0);
  }

  /** Lifts a measure's printed signs out of the page; `lines`: only these staves (null: all of it). */
  light(place: Place | null, lines: number[] | null = null) {
    this.asked = place && { place, lines };
    const shapes = place ? shapesOf(place, lines) : [], sheet = place?.page ? this.sheets[place.page - 1] : undefined;
    if (!shapes.length || !sheet?.printed) return this.settle();
    const key = `${sheet.page}|${JSON.stringify(shapes)}`;
    if (this.lifted?.key === key) return;
    this.settle();
    const { width: w, height: h } = sheet.printed, points = shapes.flat(), room = LIFT_ROOM * w;
    const x0 = Math.max(0, Math.floor(Math.min(...points.map((p) => p[0])) * w - room)), x1 = Math.min(w, Math.ceil(Math.max(...points.map((p) => p[0])) * w + room));
    const y0 = Math.max(0, Math.floor(Math.min(...points.map((p) => p[1])) * h - room)), y1 = Math.min(h, Math.ceil(Math.max(...points.map((p) => p[1])) * h + room));
    if (x1 <= x0 || y1 <= y0) return;
    const outline = (ctx: CanvasRenderingContext2D, dx = 0, dy = 0) => {
      ctx.beginPath();
      for (const shape of shapes) {
        shape.forEach(([x, y], i) => (i ? ctx.lineTo(x * w - dx, y * h - dy) : ctx.moveTo(x * w - dx, y * h - dy)));
        ctx.closePath();
      }
    };
    const canvas = document.createElement('canvas'), ctx = canvas.getContext('2d')!;
    canvas.width = x1 - x0;
    canvas.height = y1 - y0;
    const theme = readTheme();
    ctx.save();
    outline(ctx, x0, y0);
    ctx.clip();
    ctx.drawImage(sheet.printed, -x0, -y0);
    // Whiter than the ink around it, and once more over itself: thin staff lines and stems gain body.
    ctx.globalCompositeOperation = 'source-in';
    ctx.fillStyle = theme.color('canvas-mask').css;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.globalCompositeOperation = 'source-over';
    ctx.globalAlpha = 0.6;
    ctx.drawImage(canvas, 0, 0);
    ctx.restore();
    if (this.photo) { // on the bright photo the light signs need the dark sheet under them
      ctx.save();
      ctx.globalCompositeOperation = 'destination-over';
      outline(ctx, x0, y0);
      ctx.fillStyle = theme.color('surface-raised').css;
      ctx.fill();
      ctx.restore();
    }
    add(canvas, scanOriginalRecipe().lift);
    canvas.setAttribute('aria-hidden', 'true');
    Object.assign(canvas.style, { left: `${100 * x0 / w}%`, top: `${100 * y0 / h}%`, width: `${100 * (x1 - x0) / w}%`, height: `${100 * (y1 - y0) / h}%` });
    const page = sheet.ink.getContext('2d')!; // what is lifted no longer lies below
    page.save();
    outline(page);
    page.clip();
    page.clearRect(0, 0, w, h);
    page.restore();
    sheet.paper.append(canvas);
    this.lifted = { sheet, canvas, key };
    requestAnimationFrame(() => { if (this.lifted?.canvas === canvas) canvas.dataset.lifted = 'true'; });
  }

  showPhoto(on: boolean) {
    this.photo = on;
    this.root.dataset.photo = String(on);
    const asked = this.asked;
    this.settle();
    if (asked) this.light(asked.place, asked.lines);
  }

  /** The calm mark of places to check, the same tint as in the score. */
  mark(marks: OriginalMark[], placeOf: (measure: number) => Place | undefined) {
    this.sheets.forEach((s) => s.marks.replaceChildren());
    const drawn = new Set<string>(); // a repeated measure is printed once
    for (const { measures, lines, id } of marks) for (const measure of measures) {
      const place = placeOf(measure), sheet = place?.page ? this.sheets[place.page - 1] : undefined;
      if (!place || !sheet) continue;
      for (const shape of shapesOf(place, lines)) {
        const points = shape.map((p) => p.join(',')).join(' ');
        if (drawn.has(sheet.page + points)) continue;
        drawn.add(sheet.page + points);
        const polygon = document.createElementNS(SVG, 'polygon');
        polygon.setAttribute('points', points);
        polygon.dataset.item = String(id);
        add(polygon, scanOriginalRecipe().mark);
        sheet.marks.append(polygon);
      }
    }
  }

  select(id: number | null) {
    this.root.querySelectorAll<SVGElement>('[data-item]').forEach((el) => { el.dataset.selected = String(el.dataset.item === String(id)); });
  }

  /** Where a place stands in the column of pages (px from its top), as far as the heights are known. */
  spot(place: Place): { top: number; bottom: number } | null {
    const sheet = place.page ? this.sheets[place.page - 1] : undefined;
    if (!sheet) return null;
    const box = sheet.paper.getBoundingClientRect(), top = box.top - this.root.getBoundingClientRect().top + this.root.scrollTop;
    const ys = place.shape?.map((p) => p[1]) ?? [0, 1];
    return { top: top + Math.min(...ys) * box.height, bottom: top + Math.max(...ys) * box.height };
  }

  dispose() {
    this.closed.abort();
    this.watcher.disconnect();
    this.sheets.forEach((s) => { this.release(s); if (s.url) URL.revokeObjectURL(s.url); });
  }
}

/** The staves asked for, or the whole measure where they are not known one by one. */
export function shapesOf(place: Place, lines: number[] | null): Shape[] {
  if (!place.shape) return [];
  if (!lines) return [place.shape];
  const staves = lines.map((i) => place.staves[i]);
  return staves.length && staves.every((s): s is Shape => !!s) ? [...new Set(staves)] : [place.shape];
}

export function inside(shape: Shape, x: number, y: number): boolean {
  let odd = false;
  for (let i = 0, j = shape.length - 1; i < shape.length; j = i++) {
    const [ax, ay] = shape[i], [bx, by] = shape[j];
    if (ay > y !== by > y && x < ((bx - ax) * (y - ay)) / (by - ay) + ax) odd = !odd;
  }
  return odd;
}
