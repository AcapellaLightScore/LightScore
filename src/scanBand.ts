import { createInput } from './design-system/dom';
import { scanBandRecipe } from './design-system/recipes/shell';
import { matchHandheld } from './design-system/theme';
import { tr } from './i18n';
import { safeSvg } from './safe-svg';
import { spotKey, type Bow, type Spot } from './scan-edit';
import type { ScanCompare } from './scanCompare';
import type { Picked } from './scanFix';
import { LYRICS, SPACE, VERSE } from './scanNotes';
import type { Band } from './scanStrip';

export const EDGE = 1; // staff spaces beyond the first and the last barline
const HEAD = 2; // so many staff spaces above or below a head one still takes hold of it; beyond, one draws a frame
const GAP = 1; // between the end of one printed line and the beginning of the next
const REACH = 3.4; // staff spaces beside a head that still mean this note
const STEP = SPACE / 2; // from a line to the next space
const FINGER = 11; // px a finger moves for one step at least
const PHOTO: [Band, Band] = [{ up: 4.6, down: 5 }, { up: 6.4, down: 9.4 }], OURS: Band = { up: 6.6, down: 8.4 };

/** A note as it stands on the tape; ys: its heads, lowest pitch first; stem: how high its stem ends. */
interface Place { spot: Spot; system: number; x: number; ys: number[]; stem?: number; rest: boolean }
interface Block { root: HTMLElement; ours: HTMLElement; marks: SVGSVGElement; photo: SVGSVGElement | null }
interface Grab { /** A frame is being drawn round notes; a press without pulling picks this one. */ frame?: { pick: Picked | null; box: HTMLElement }; spot?: Spot; end?: 'from' | 'to'; bow?: Bow; x: number; y: number; steps: number; pulls: boolean; moved: boolean; step: number }

const NS = 'http://www.w3.org/2000/svg';
const shape = (tag: string, attributes: Record<string, string | number>, text = '') => {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attributes)) e.setAttribute(k, typeof v === 'number' ? v.toFixed(1) : v);
  if (text) e.textContent = text;
  return e;
};
const div = (cls: string) => { const e = document.createElement('div'); e.className = cls; return e; };

/** Whether a bow lies below its notes: away from the stems. A slur over notes whose stems point both ways lies above. */
export function bowBelow(side: 'above' | 'below' | null, tie: boolean, notes: { ys: number[]; stem?: number }[]): boolean {
  if (side) return side === 'below';
  const up = (n: { ys: number[]; stem?: number }) => (n.stem === undefined ? Math.max(...n.ys) > 0 : n.stem < Math.min(...n.ys));
  return tie ? up(notes[0]) : notes.every(up);
}

/** A curve above (or below) two notes and everything between them. */
export function curve(x0: number, y0: number, x1: number, y1: number, between: number[], below: boolean): string {
  const d = below ? 1 : -1, w = x1 - x0, a = y0 + d * 10, b = y1 + d * 10, outer = (v: number[]) => (below ? Math.max(...v) : Math.min(...v));
  const clear = between.length ? (d * (outer(between) + d * 14) - d * outer([a, b])) / 0.75 : 0, h = d * Math.max(Math.min(26, 8 + w * 0.07), clear), n = (v: number) => v.toFixed(1);
  return `M${n(x0)} ${n(a)}C${n(x0 + w * 0.25)} ${n(a + h)} ${n(x1 - w * 0.25)} ${n(b + h)} ${n(x1)} ${n(b)}C${n(x1 - w * 0.25)} ${n(b + h - d * 3.4)} ${n(x0 + w * 0.25)} ${n(a + h - d * 3.4)} ${n(x0)} ${n(a)}Z`;
}

/**
 * One voice as a tape: the printed lines one after the other, the original above and what was read right below it at the
 * same scale. Notes, bows and syllables are changed where they stand.
 */
export class ScanBand {
  readonly tape = div(scanBandRecipe().tape);
  private blocks: Block[] = [];
  private places: Place[] = [];
  private scale = 1;
  private grab: Grab | null = null;
  private preview: { from: Spot; to: Spot } | null = null;
  private field: { input: HTMLInputElement; spot: Spot; verse: string; held: boolean } | null = null;

  constructor(private c: ScanCompare, private stage: HTMLElement) {
    const t = this.tape;
    t.addEventListener('pointerdown', (e) => this.down(e));
    t.addEventListener('pointermove', (e) => this.pull(e));
    t.addEventListener('pointerup', (e) => this.up(e));
    t.addEventListener('pointercancel', () => { this.grab?.frame?.box.remove(); this.grab = null; this.show(null); });
    // A finger on the end of a bow pulls it; browsers take that for scrolling unless told here.
    t.addEventListener('touchstart', (e) => { if ((e.target as Element).closest('[data-end]')) e.preventDefault(); }, { passive: false });
    t.addEventListener('dblclick', (e) => this.twice(e));
  }

  get typing() { return !!this.field; }

  /** As large as the room allows, but never so large that the place in question does not fit. */
  private fit(units: number) {
    const phone = matchHandheld().matches, high = Math.max(1, this.stage.clientHeight - 28) / units, most = phone ? Math.min(1.12, high) : Math.min(1.75, Math.max(1, high)), s = this.c.span;
    const wide = s ? (this.stage.clientWidth - 24) / (this.left(s.to.system) + s.to.x - this.left(s.from.system) - s.from.x + 2 * EDGE * SPACE) : Infinity;
    return Math.max(phone ? 0.56 : 0.8, Math.min(most, wide));
  }
  /** Where a printed line begins on the tape, in drawing units. */
  private left(system: number) { return this.c.systems.slice(0, system).reduce((x, s) => x + (s.widths.reduce((a, b) => a + b, 0) + 2 * EDGE + GAP) * SPACE, 0); }

  draw() {
    this.stop();
    const { c } = this, r = scanBandRecipe(), { line } = c.look, rows = c.rows.map((row) => row.find((x) => x.lines.includes(line)));
    const wants = (side: keyof Band) => Math.min(PHOTO[1][side], Math.max(PHOTO[0][side], ...rows.map((x) => (x?.staff == null ? 0 : x.band[side]))));
    const photo: Band = { up: wants('up'), down: wants('down') }, seen = rows.some((x) => x?.staff != null), down = Math.max(OURS.down, ...c.systems.map((_, i) => c.depth(i, line)));
    this.scale = this.fit(((seen ? photo.up + photo.down : 0) + OURS.up + down) * SPACE);
    this.tape.style.setProperty('--tx-voice', c.color(c.notes.lines[line].part));
    this.tape.style.setProperty('--tx-tape-gap', `${(GAP * SPACE * this.scale).toFixed(1)}px`);
    this.blocks = c.systems.map((system, i) => {
      const root = div(r.block), picture = div(r.photo), ours = div(r.ours), { from, to } = c.reach(i), row = rows[i], marks = (band: Band) => safeSvg(`<svg xmlns="${NS}" class="tx-marks" viewBox="${c.box({ from, to }, band.up, band.up + band.down)}"></svg>`);
      root.dataset.system = String(i);
      root.style.width = `${((to - from) * SPACE * this.scale).toFixed(1)}px`;
      let over: SVGSVGElement | null = null;
      if (seen) picture.style.aspectRatio = String((to - from) / (photo.up + photo.down));
      if (row?.staff != null) {
        const canvas = document.createElement('canvas');
        canvas.className = r.canvas;
        canvas.setAttribute('role', 'img');
        canvas.setAttribute('aria-label', `${tr('originalHead')}, ${c.nameOf(line)}, ${tr('measures', { n: system.numbers[0], m: system.numbers[system.numbers.length - 1] })}`);
        over = marks(photo);
        picture.append(canvas, over);
        c.strips.push({ canvas, system: i, staff: row.staff, band: photo, from, to, done: false });
      } else if (seen) picture.append(Object.assign(document.createElement('p'), { className: r.missing, textContent: tr('notOnPage') }));
      const block: Block = { root, ours, photo: over, marks: marks({ up: OURS.up, down }) };
      ours.append(this.notes(i, down), block.marks);
      root.append(picture, ours);
      return block;
    });
    this.tape.replaceChildren(...this.blocks.map((b) => b.root));
    this.stage.append(this.tape);
    c.spread(this.tape);
    this.mark();
  }
  private notes(i: number, down: number) {
    const { c } = this, svg = safeSvg(`<svg xmlns="${NS}" viewBox="${c.box(c.reach(i), OURS.up, OURS.up + down)}">${c.staffLine(i, c.look.line)}</svg>`);
    svg.setAttribute('aria-hidden', 'true');
    return svg;
  }
  /** Only these printed lines read differently now. */
  renew(systems: number[]) {
    for (const i of systems) {
      const { ours } = this.blocks[i], box = ours.firstElementChild!.getAttribute('viewBox')!.split(' ').map(Number);
      ours.firstElementChild!.replaceWith(this.notes(i, box[3] / SPACE - OURS.up));
      this.c.spread(ours);
    }
    this.mark();
  }

  private at(spot: Spot | null) { return spot && this.places.find((p) => spotKey(p.spot) === spotKey(spot)); }
  /** Everything that lies over the notes: what is picked, the bows, the place in question, measures that do not add up. */
  mark() {
    const { c } = this, { look, edits } = c, line = c.notes.lines[look.line];
    this.places = c.places(look.line);
    const bows = edits.bows(line.part).filter((b) => this.at(b.from)), open = edits.open.filter((w) => w.part === line.part && w.staff === c.staffOf(look.line));
    this.blocks.forEach((block, i) => {
      const { photo, marks } = block, first = c.firstOf(i), frame = (m: number, cls: string, into: Element, top: number, high: number) => { const [a, b] = c.edges(m); into.append(shape('rect', { class: cls, x: a + 2, y: top, width: b - a - 4, height: high, rx: 6 })); };
      const now = (into: Element) => into.append(shape('path', { class: 'tx-now', d: `M0 ${-4 * SPACE}V${4 * SPACE}` }));
      marks.replaceChildren();
      photo?.replaceChildren();
      const stop = c.stops[look.stop];
      c.systems[i].numbers.forEach((number, at) => {
        const m = first + at, off = open.find((w) => w.measure === m);
        if (stop?.measure === m) for (const side of [photo, marks]) if (side) { const box = side.getAttribute('viewBox')!.split(' ').map(Number); frame(m, 'tx-focus' + (edits.isSettled(m) ? ' tx-seen' : ''), side, box[1], box[3]); }
        marks.append(shape('text', { class: 'tx-number', x: c.edges(m)[0] + 5, y: -OURS.up * SPACE + 13 }, number));
        if (!off) return;
        frame(m, 'tx-doubt tx-wrong', marks, -4.4 * SPACE, 8.8 * SPACE);
        marks.append(shape('text', { class: 'tx-off', x: c.edges(m)[1] - 6, y: -4.9 * SPACE, 'text-anchor': 'end' }, c.offBy(off.off)));
      });
      now(marks);
      if (photo) now(photo);
      for (const p of this.places) if (p.system === i) this.held(p, marks);
    });
    const { picked, bow, draw } = look, p = this.at(picked);
    const halo = (q: Place, y: number) => this.blocks[q.system].marks.prepend(shape('circle', { class: 'tx-halo', cx: q.x, cy: y, r: 1.5 * SPACE }));
    if (p && !look.group.length) halo(p, p.ys[picked!.head] ?? 0);
    // Several: one frame round them, one for each system.
    const all = look.group.map((s) => this.at(s)).filter((q) => !!q);
    for (const system of new Set(all.map((q) => q.system))) {
      const own = all.filter((q) => q.system === system), xs = own.map((q) => q.x), ys = own.flatMap((q) => q.ys), [l, t] = [Math.min(...xs) - 1.5 * SPACE, Math.min(...ys) - 1.5 * SPACE];
      this.blocks[system].marks.prepend(shape('rect', { class: 'tx-halo', x: l, y: t, width: Math.max(...xs) + 1.5 * SPACE - l, height: Math.max(...ys) + 1.5 * SPACE - t, rx: SPACE }));
    }
    // The one that is being pulled is shown as it will be.
    for (const b of bows) if (!this.preview || this.grab?.bow?.id !== b.id) this.arc(b, spotKey(b.from) + b.id === (bow ? spotKey(bow.from) + bow.id : ''), !draw);
    if (this.preview) this.arc({ id: '', tie: false, ...this.preview }, true, false);
    const from = this.at(draw?.asks === 'to' ? draw.from : null);
    if (from) this.blocks[from.system].marks.append(shape('circle', { class: 'tx-grip tx-new', cx: from.x, cy: this.tip(from, false) - 12, r: 6 / this.scale }));
    this.tape.toggleAttribute('data-draw', !!draw || look.many);
    this.tape.querySelectorAll('.tx-aim').forEach((e) => e.classList.remove('tx-aim'));
    if (draw) for (const q of this.places) if (c.canAim(q.spot)) c.drawn(q.spot).forEach((id) => this.tape.querySelector('.tx-' + id)?.classList.add('tx-aim'));
  }
  /** Where a note ends on one side; stems: with its stem. */
  private tip(p: Place, below: boolean, stems = false) { const all = stems && p.stem !== undefined ? [...p.ys, p.stem] : p.ys; return below ? Math.max(...all) : Math.min(...all); }
  /** A line behind a syllable that is held on ("la_"), as far as no other begins. */
  private held(p: Place, into: Element) {
    [...this.c.edits.show(p.spot)[p.spot.event].words].forEach(([verse, word], row) => {
      if (!word.endsWith('_')) return;
      let last: Place | null = null;
      for (let q = this.places[this.places.indexOf(p) + 1], i = this.places.indexOf(p) + 1; q && q.system === p.system && !q.rest && !this.c.edits.show(q.spot)[q.spot.event].words.has(verse); q = this.places[++i]) last = q;
      const y = (LYRICS + row * VERSE) * SPACE;
      if (last) into.append(shape('path', { class: 'tx-extender', d: `M${(p.x + 4 * word.length).toFixed(1)} ${y}H${(last.x + 8).toFixed(1)}` }));
    });
  }
  private arc(b: Bow, on: boolean, live: boolean) {
    const { c } = this, a = this.at(b.from)!, z = this.at(b.to), i = this.places.indexOf(a), j = z ? this.places.indexOf(z) : i, among = this.places.slice(i, j + 1).filter((p) => !p.rest), below = bowBelow(c.sideOf(b.from), b.tie, among), away = z ? this.left(z.system) - this.left(a.system) : 0, last = c.edges(c.firstOf(a.system) + c.systems[a.system].numbers.length - 1)[1];
    const x1 = z ? z.x + away : last + 1.4 * SPACE, tip = (p: Place) => this.tip(p, below, !b.tie), y0 = tip(a), y1 = z ? tip(z) : y0;
    // Two that begin on one note lie one above the other.
    const nested = !b.tie && c.edits.bows(b.from.part).some((o) => o.tie && spotKey(o.from) === spotKey(b.from)) ? (below ? 9 : -9) : 0;
    const d = curve(a.x, y0 + nested, x1, y1 + nested, among.slice(1, z ? -1 : undefined).map((p) => tip(p) + nested), below), into = this.blocks[a.system].marks;
    into.append(shape('path', { class: on ? 'tx-bow tx-picked-bow' : 'tx-bow', d }));
    if (!live) return;
    const hit = shape('path', { class: 'tx-bow-hit', d: d.slice(0, d.lastIndexOf('C')) });
    hit.dataset.bow = b.id;
    into.append(hit);
    if (!on) return;
    for (const [end, x, y] of [['from', a.x, y0], ['to', x1, y1]] as const) {
      const cy = y + nested + (below ? 10 : -10), grip = shape('circle', { class: 'tx-reach', cx: x, cy, r: 20 / this.scale });
      grip.dataset.end = end;
      into.append(shape('circle', { class: 'tx-grip', cx: x, cy, r: 8 / this.scale }), grip);
    }
  }

  /** Brings a measure into view, or the whole place in question. */
  bring(measure: number, smooth = true) {
    const { c } = this, s = c.span, i = c.systemOf(measure), px = (system: number, x: number) => (this.left(system) + x + EDGE * SPACE) * this.scale, [l, r] = c.edges(measure);
    const [a, b] = s && c.stops[c.look.stop]?.measure === measure ? [px(s.from.system, s.from.x), px(s.to.system, s.to.x)] : [px(i, l), px(i, r)], room = this.stage.clientWidth;
    this.scroll(b - a < room ? (a + b - room) / 2 : a - 10, smooth);
  }
  /** Brings a note into view if it is not. */
  reach(spot: Spot) {
    const p = this.at(spot);
    if (!p) return;
    const x = (this.left(p.system) + p.x + EDGE * SPACE) * this.scale, { scrollLeft, clientWidth } = this.stage;
    if (x < scrollLeft + 60 || x > scrollLeft + clientWidth - 60) this.scroll(x - clientWidth / 2, true);
  }
  /** Follows the music. */
  follow(system: number, x: number) {
    const at = (this.left(system) + x + EDGE * SPACE) * this.scale, { scrollLeft, clientWidth } = this.stage;
    if (at < scrollLeft || at > scrollLeft + clientWidth * 0.8) this.scroll(at - clientWidth * 0.25, true);
  }
  private scroll(left: number, smooth: boolean) { this.stage.scrollTo({ left, behavior: smooth && !matchMedia('(prefers-reduced-motion: reduce)').matches ? 'smooth' : 'auto' }); }

  /** The note one means, in the photo or below it. */
  private near(e: MouseEvent, far = REACH): (Place & { head: number; y: number; ours: boolean }) | null {
    const i = this.blocks.findIndex((b) => { const q = b.root.getBoundingClientRect(); return e.clientX >= q.left - 6 && e.clientX <= q.right + 6; }), block = this.blocks[i];
    if (!block) return null;
    const x = (e.clientX - block.root.getBoundingClientRect().left) / this.scale - EDGE * SPACE, below = block.ours.getBoundingClientRect(), ours = e.clientY >= below.top;
    const y = ours ? (e.clientY - below.top) / this.scale - OURS.up * SPACE : (e.clientY - (block.photo?.getBoundingClientRect().top ?? 0)) / this.scale - (Number(block.photo?.getAttribute('viewBox')?.split(' ')[1]) * -1 || 0);
    let best: (Place & { head: number; y: number; ours: boolean }) | null = null, least = Infinity;
    for (const p of this.places) {
      if (p.system !== i || Math.abs(p.x - x) > far * SPACE) continue;
      const head = p.ys.reduce((b, v, k) => (Math.abs(v - y) < Math.abs(p.ys[b] - y) ? k : b), 0), d = Math.abs(p.x - x) + Math.min(60, Math.abs(p.ys[head] - y)) * 0.12;
      if (d < least) { least = d; best = { ...p, head, y, ours }; }
    }
    return best;
  }
  private down(e: PointerEvent) {
    const t = e.target as Element, { c } = this;
    if (e.button || t.closest('input')) return;
    this.stop();
    const base = { x: e.clientX, y: e.clientY, steps: 0, moved: false, pulls: false, step: c.edits.steps }, end = (t.closest('[data-end]') as SVGElement | null)?.dataset.end as 'from' | 'to' | undefined;
    if (end && c.look.bow) {
      this.grab = { ...base, end, bow: c.look.bow };
      this.tape.setPointerCapture(e.pointerId);
      e.preventDefault();
      return;
    }
    const bow = (t.closest('[data-bow]') as SVGElement | null)?.dataset.bow, n = this.near(e, c.look.draw ? 5 : REACH);
    if (bow !== undefined && !c.look.draw) { c.pickBow(c.edits.bows(c.notes.lines[c.look.line].part).find((b) => b.id === bow) ?? null); return; }
    if (c.look.draw) {
      if (!n || !c.canAim(n.spot)) return;
      const begins = c.look.draw.asks === 'from' && !c.look.draw.instead;
      c.aim(n.spot);
      if (begins && e.pointerType === 'mouse') this.grab = { ...base, end: 'to', spot: n.spot };
      return;
    }
    if (n && c.look.picked && (e.shiftKey || c.look.many)) { c.extendTo(n.spot); return; }
    // With the mouse, pulling beside the notes draws a frame round several of them.
    if (e.pointerType === 'mouse' && (!n || (n.y < 5 * SPACE && Math.min(...n.ys.map((y) => Math.abs(y - n.y))) > HEAD * SPACE))) {
      this.grab = { ...base, frame: { pick: n && { ...n.spot, head: n.head }, box: div(scanBandRecipe().frame) } };
      return;
    }
    if (!n) { c.pick(null); return; }
    // With a finger only the note already picked is pulled: anything else may be meant for scrolling.
    const among = c.look.group.some((s) => spotKey(s) === spotKey(n.spot));
    this.grab = { ...base, spot: n.spot, pulls: n.ours && n.y < 5 * SPACE && (e.pointerType === 'mouse' || among || (!!c.look.picked && spotKey(c.look.picked) === spotKey(n.spot))) };
    if (among) return;
    if (this.grab.pulls && c.look.picked && spotKey(c.look.picked) === spotKey(n.spot)) this.grab.steps = 0;
    else c.pick({ ...n.spot, head: n.head });
  }
  private pull(e: PointerEvent) {
    const g = this.grab, { c } = this;
    if (!g) return;
    if (g.end) {
      const n = this.near(e, 5), ends = g.bow ? { from: g.bow.from, to: g.bow.to } : { from: g.spot!, to: null };
      const next = n && { ...ends, [g.end]: n.spot };
      this.show(next?.to && c.edits.canBow(next.from, next.to) ? { from: next.from, to: next.to } : null);
      return;
    }
    if (g.frame) {
      const { box } = g.frame, over = this.tape.getBoundingClientRect(), [l, r] = [g.x, e.clientX].sort((a, b) => a - b), [t, b] = [g.y, e.clientY].sort((x, y) => x - y);
      if (!g.moved && Math.hypot(r - l, b - t) < 7) return;
      if (!g.moved) { this.tape.append(box); this.tape.setPointerCapture(e.pointerId); }
      g.moved = true;
      Object.assign(box.style, { left: `${l - over.left}px`, top: `${t - over.top}px`, width: `${r - l}px`, height: `${b - t}px` });
      return;
    }
    if (!g.pulls || !c.look.picked) return;
    const way = g.y - e.clientY;
    if (!g.moved && Math.abs(way) < 7) return;
    g.moved = true;
    const by = Math.round(way / Math.max(e.pointerType === 'mouse' ? 0 : FINGER, STEP * this.scale));
    if (by !== g.steps) { c.move(by - g.steps); g.steps = by; }
  }
  private up(e: PointerEvent) {
    const g = this.grab, { c } = this, aimed = this.preview;
    this.grab = null;
    this.show(null);
    if (!g) return;
    if (g.frame) {
      const inside = g.moved ? this.within(g.frame.box.getBoundingClientRect()) : null;
      g.frame.box.remove();
      if (inside) c.select(inside); else c.pick(g.frame.pick, true);
      return;
    }
    if (g.end) { if (aimed && (g.bow || spotKey(aimed.to) !== spotKey(g.spot!))) c.bow(aimed.from, aimed.to, g.bow); return; }
    if (!g.moved && Math.hypot(e.clientX - g.x, e.clientY - g.y) < 8) { const n = this.near(e); if (n) c.pick({ ...n.spot, head: n.head }, true); }
  }
  /** The notes inside a frame, of the voice that begins first; round the photo only their places count. */
  private within(box: DOMRect): Spot[] {
    const inside = this.places.filter((p) => {
      const { ours, root } = this.blocks[p.system], x = root.getBoundingClientRect().left + (p.x + EDGE * SPACE) * this.scale, below = ours.getBoundingClientRect();
      return x >= box.left && x <= box.right && (box.bottom < below.top || p.rest || p.ys.some((y) => { const at = below.top + (y + OURS.up * SPACE) * this.scale; return at >= box.top - 8 && at <= box.bottom + 8; }));
    });
    return inside.filter((p) => p.spot.voice === inside[0].spot.voice).map((p) => p.spot);
  }
  private show(preview: ScanBand['preview']) {
    const name = (p: ScanBand['preview']) => p && spotKey(p.from) + spotKey(p.to);
    if (name(preview) === name(this.preview)) return;
    this.preview = preview;
    this.mark();
  }

  /* Syllables are written where they stand, with the keys of a notation program. */
  private twice(e: MouseEvent) {
    const n = this.near(e, 5);
    if (!n || !n.ours || n.rest || n.y < 5 * SPACE || this.c.look.draw) return;
    const verses = this.c.edits.verses(n.spot), row = Math.max(0, Math.round((n.y / SPACE - LYRICS + 0.4) / VERSE));
    e.preventDefault();
    this.type(n.spot, verses[Math.min(verses.length - 1, row)]);
  }
  /** Opens the field at a note. held: one came here to go on holding the syllable before. */
  type(spot: Spot, verse: string, held = false) {
    this.stop();
    const p = this.at(spot), { c } = this;
    if (!p || p.rest) return;
    const row = Math.max(0, c.edits.verses(spot).indexOf(verse)), word = c.edits.show(spot)[spot.event].words.get(verse) ?? '', input = createInput({ variant: 'scan-word', type: 'text', value: word, attrs: { 'aria-label': tr('syllable') } });
    input.autocomplete = 'off';
    input.spellcheck = false;
    input.maxLength = 80;
    input.setAttribute('autocapitalize', 'off');
    input.style.left = `${((p.x + EDGE * SPACE) * this.scale).toFixed(1)}px`;
    input.style.top = `${((LYRICS - 0.35 + row * VERSE + OURS.up) * SPACE * this.scale).toFixed(1)}px`;
    this.field = { input, spot, verse, held };
    this.blocks[p.system].ours.append(input);
    c.syllables(input, { spot: () => spot, verse, held, go: (to, on) => { if (to) this.type(to, verse, on); else this.stop(); } });
    input.addEventListener('blur', () => { if (this.field?.input === input) this.stop(); });
    c.pick({ ...spot, head: 0 });
    this.reach(spot);
    input.focus({ preventScroll: true });
    input.select();
  }
  /** Keeps what stands in the field and closes it. */
  stop(keep = true) {
    const f = this.field;
    if (!f) return;
    this.field = null;
    if (keep) this.c.word(f.spot, f.verse, f.input.value);
    f.input.remove();
  }
}
