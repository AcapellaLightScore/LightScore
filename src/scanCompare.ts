import { createButton, createIconButton, updateButton } from './design-system/dom';
import { scanCompareRecipe } from './design-system/recipes/shell';
import { matchBreakpoint, subscribeTheme } from './design-system/theme';
import { tr } from './i18n';
import { colorForPart } from './palette';
import { safeSvg } from './safe-svg';
import { ScanEdits, applyEdits, eventsByNote, ticksOf, type Edits, type Reading } from './scan-edit';
import { ScanFix, type Picked } from './scanFix';
import { SPACE, engrave, type Notes } from './scanNotes';
import { bandsOf, gapsOf, placeOfBeat, straighten, type Band, type Pixels, type ScanSystem } from './scanStrip';

export interface Comparison { systems: ScanSystem[]; printed: string; divided: string | null; lines: { part: number; extra: boolean }[]; /** Other readings of uncertain places. */ readings?: Reading[]; edits?: Edits & { revision: number }; /** Which state of the corrections is in the song. */ songRevision?: number | null }
/** A printed measure (from 0) worth a second look: whose (parts as printed, null: all) and why. */
export interface Stop { measure: number; parts: number[] | null; why: string[] }
export type CompareView = 'beside' | 'below' | 'one';

const EDGE = 1; // staff spaces beyond the first and the last barline
const LINE: Band = { up: 5.6, down: 9.2 }; // room of a line of ours that has no printed staff to follow
const SHEET = 1 / 1.414; // width by height, close enough before the page is there
const PAGES = 2; // pages kept in memory
const LARGEST = 22, SMALLEST = 11; // px per staff space when one measure fills the view
const REACH = 3.2; // staff spaces round a head that still mean this note
const SCROLL = 1.6; // so many heights of the view all voices of it may take

interface Row { staff: number | null; lines: number[]; part: number; band: Band }
interface Strip { canvas: HTMLCanvasElement; system: number; staff: number; band: Band; from: number; to: number; done: boolean }
const add = (el: Element, recipe: string) => el.classList.add(...recipe.split(' ').filter(Boolean));
const el = <K extends keyof HTMLElementTagNameMap>(tag: K, cls = '', text = '') => {
  const e = document.createElement(tag);
  if (cls) add(e, cls);
  if (text) e.textContent = text;
  return e;
};
const sum = (v: number[]) => v.reduce((a, b) => a + b, 0);
const median = (v: number[]) => [...v].sort((a, b) => a - b)[v.length >> 1] ?? 1;

/**
 * The original and what was read from it, both laid out in the same way: the photo cut into its staves, the bends of the
 * paper taken out, and our notes set to the printed widths (owner, 24 Dec 2026). Beside each other, below each other, or
 * one measure large. Nothing here has to be done before a scan is used.
 */
export class ScanCompare {
  readonly stage = el('div', scanCompareRecipe().stage);
  /** Everything that is pressed stands beside the notes, never between them. */
  readonly controls = el('div', scanCompareRecipe().controls);
  /** Beside each other, unless there is hardly room for one of the two. */
  view: CompareView = matchBreakpoint('panel', 'below').matches ? 'below' : 'beside';
  private systems: ScanSystem[];
  private measures: { system: number; at: number; number: string }[] = [];
  private divided = false;
  private notes!: Notes;
  private sets = new Map<boolean, Notes>();
  /** What was corrected and looked at. */
  readonly edits: ScanEdits;
  private fix: ScanFix;
  private clean: Document;
  private apart: Document | null;
  /** Which note of the printed score a drawn one is. */
  private events = new Map<string, Picked>();
  private drawnEdits = new Map<string, string>();
  private redrawing: Promise<void> | null = null;
  private stale = false;
  private rows: Row[][] = [];
  private stop = -1;
  private chosen: number | null = null;
  private running = false;
  private playing: { measure: number; parts: number[] | null } | null = null;
  private strips: Strip[] = [];
  private near = new Set<number>();
  private pages = new Map<number, Pixels>();
  private lost = new Set<number>();
  private working = false;
  private closed = new AbortController();
  private watcher: IntersectionObserver;
  private resized: ResizeObserver;
  private touched = 0;
  private width = 0;
  private endTheme: () => void;
  private viewButtons = new Map<CompareView, HTMLButtonElement>();
  private setButtons = new Map<boolean, HTMLButtonElement>();
  private legend = el('ul', scanCompareRecipe().legend);
  private count = el('output', scanCompareRecipe().count);
  private why = el('div', scanCompareRecipe().why);
  private place = el('output', scanCompareRecipe().count);
  private stepper = el('section', scanCompareRecipe().group);

  constructor(private comparison: Comparison, private stops: Stop[], private options: {
    /** A page of the original, from 1. */
    load: (page: number, signal: AbortSignal) => Promise<Blob>;
    /** Someone pressed a printed measure (from 0). */
    onPick: (measure: number) => void;
    /** Something was corrected or settled. */
    onEdit: (edits: Edits) => void;
  }) {
    // A system that was not found on the page has no widths: as wide as its notes need.
    this.systems = comparison.systems.map((s) => (s.page && s.staves.length ? s : { ...s, page: null, staves: [], widths: s.numbers.map(() => 26), of: [], notes: [] }));
    this.systems.forEach((s, system) => s.numbers.forEach((number, at) => this.measures.push({ system, at, number })));
    const parse = (xml: string) => new DOMParser().parseFromString(xml, 'application/xml');
    this.clean = parse(comparison.printed);
    this.apart = comparison.divided ? parse(comparison.divided) : null;
    this.edits = new ScanEdits(this.clean, comparison.edits);
    const names = [...this.clean.querySelectorAll('part-list > score-part > part-name')].map((n) => n.textContent?.trim() ?? '');
    this.fix = new ScanFix(this.edits, {
      readings: comparison.readings ?? [],
      partName: (part) => names[part] ?? '',
      changed: () => { this.options.onEdit(this.edits.edits); void this.redraw(); this.mark(); },
      moved: () => this.follow(),
      next: () => this.next(),
    });
    this.stage.tabIndex = 0;
    this.watcher = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        const i = Number((entry.target as HTMLElement).dataset.system);
        if (entry.isIntersecting) this.near.add(i);
        else { this.near.delete(i); this.release(i); }
      }
      void this.develop();
    }, { root: this.stage, rootMargin: '60% 0px' });
    this.resized = new ResizeObserver(() => {
      if (this.view === 'one' && Math.abs(this.stage.clientWidth - this.width) > 2) this.draw();
    });
    this.endTheme = subscribeTheme(() => { if (this.notes) this.draw(); });
    this.build();
    this.listen();
  }

  async open() {
    await this.use(false);
    this.resized.observe(this.stage);
  }

  private async use(divided: boolean) {
    this.fix.pick(null);
    let notes = this.sets.get(divided);
    if (!notes) {
      notes = await engrave(this.sheet(divided), this.systems, this.lineOf(divided));
      if (this.closed.signal.aborted) return;
      this.sets.set(divided, notes);
    }
    this.divided = divided;
    this.fix.open = !divided;
    this.fix.render();
    this.notes = notes;
    this.arrange();
    for (const [value, button] of this.setButtons) updateButton(button, { pressed: value === divided });
    this.draw();
    this.reveal(false);
  }

  /** The score with everything corrected so far. */
  private sheet(divided: boolean): Document {
    const doc = (divided ? this.apart! : this.clean).cloneNode(true) as Document, { cells } = this.edits.edits;
    if (divided) applyEdits(doc, this.clean, cells, (i) => this.comparison.lines[i]?.part ?? null, (m) => m);
    else {
      applyEdits(doc, doc, cells, (i) => i, (m) => m);
      doc.querySelectorAll('note').forEach((n, i) => n.setAttribute('id', `n${i}`));
      this.events = eventsByNote(doc, (n) => n.id);
      this.drawnEdits = new Map(cells.map((c) => [[c.measure, c.part, c.staff, c.voice].join('|'), JSON.stringify(c)]));
    }
    return doc;
  }
  /** A divided line takes the places of the printed one it comes from; a piano's second staff those of the second. */
  private lineOf(divided: boolean): (line: number) => number | null {
    if (!divided) return (line) => line;
    let before = -1, inPart = 0;
    const from = partsOf(this.apart!).map((part) => {
      inPart = part === before ? inPart + 1 : 0;
      before = part;
      const line = this.sets.get(false)!.lines.findIndex((l) => l.part === this.comparison.lines[part]?.part);
      return line < 0 ? null : line + inPart;
    });
    return (line) => from[line] ?? null;
  }
  /** After a correction: only the lines it touches are set again, and the photo stays as it is. */
  private redraw(): Promise<void> {
    this.stale = true;
    return (this.redrawing ??= (async () => {
      try {
        while (this.stale && !this.closed.signal.aborted) {
          this.stale = false;
          const before = this.drawnEdits, now = new Map(this.edits.edits.cells.map((c) => [[c.measure, c.part, c.staff, c.voice].join('|'), JSON.stringify(c)]));
          const measures = [...new Set([...before.keys(), ...now.keys()])].filter((k) => before.get(k) !== now.get(k)).map((k) => Number(k.split('|')[0]));
          if (!measures.length) continue;
          // Ties and hyphens reach into the measures beside.
          const systems = [...new Set(measures.flatMap((m) => [m - 1, m, m + 1]).flatMap((m) => this.measures[m]?.system ?? []))];
          const whole = await engrave(this.sheet(false), this.systems, this.lineOf(false), { before: this.sets.get(false)!, systems });
          this.sets.set(false, whole);
          if (this.divided) this.sets.set(true, await engrave(this.sheet(true), this.systems, this.lineOf(true), { before: this.sets.get(true)!, systems }));
          else this.sets.delete(true);
          if (this.closed.signal.aborted) return;
          this.notes = this.sets.get(this.divided)!;
          this.arrange();
          this.renew(systems);
        }
      } finally { this.redrawing = null; }
    })().catch((e) => { console.error('Correction could not be drawn', e); }));
  }
  private renew(systems: number[]) {
    this.stage.querySelector('svg > defs')?.replaceWith(this.glyphs().firstElementChild!);
    for (const section of this.stage.querySelectorAll<HTMLElement>('[data-system]')) {
      const i = Number(section.dataset.system), only = this.view === 'one' ? this.measures[this.chosen!].at : undefined;
      if (!systems.includes(i)) continue;
      const pairs = [...section.querySelectorAll<HTMLElement>('[data-part]')], rows = this.rows[i];
      if (pairs.length !== rows.length) { this.draw(); return; } // a line that was silent until now
      pairs.forEach((pair, k) => pair.lastElementChild!.replaceChildren(this.ours(i, rows[k], only)));
      this.spread(section);
    }
    this.mark();
  }
  private glyphs() { return safeSvg(`<svg xmlns="http://www.w3.org/2000/svg"><defs>${this.notes.glyphs}</defs></svg>`); }

  /** Which lines of ours stand beside which printed staff. */
  private arrange() {
    const { lines, written } = this.notes, whole = this.sets.get(false)!;
    let measure = 0;
    this.rows = this.systems.map((system) => {
      const start = measure, end = (measure += system.numbers.length);
      const rests = (line: number, of: Notes) => of.written[line].slice(start, end).every((w) => w.split('|').every((n) => !n || n.startsWith('r')));
      const shown = whole.lines.map((l, line) => ({ line, part: l.part, staff: system.of[line] ?? null })).filter((l) => l.staff !== null || !rests(l.line, whole));
      const rows: Row[] = [];
      for (const l of shown) {
        const same = rows.find((r) => l.staff !== null && r.staff === l.staff);
        if (same) same.lines.push(l.line);
        else rows.push({ staff: l.staff, lines: [l.line], part: l.part, band: LINE });
      }
      if (this.divided) {
        const main = lines.map((l) => this.comparison.lines[l.part]);
        for (const row of rows) row.lines = row.lines.flatMap((printed) => {
          const { part } = whole.lines[printed], nth = printed - whole.lines.findIndex((l) => l.part === part), used = new Map<number, number>();
          return lines.flatMap((l, line) => {
            const n = used.get(l.part) ?? 0;
            used.set(l.part, n + 1);
            if (main[line]?.part !== part || n !== nth) return [];
            // An extra line that sings along with the main one all through the system says nothing new.
            return main[line].extra && written[line].slice(start, end).every((w, i) => w === written[this.mainOf(line)][start + i]) ? [] : [line];
          });
        });
      }
      if (system.page) {
        const bands = bandsOf(system, gapsOf(system, SHEET));
        for (const row of rows) if (row.staff !== null && bands[row.staff]) row.band = bands[row.staff];
      }
      return rows.sort((a, b) => (a.staff ?? a.part) - (b.staff ?? b.part));
    });
  }
  /** The main line of the voice an extra line belongs to: extra lines stand right before it. */
  private mainOf(line: number) {
    const { lines } = this.notes, of = this.comparison.lines;
    const i = lines.findIndex((l) => of[l.part]?.part === of[lines[line].part]?.part && !of[l.part]?.extra);
    return i < 0 ? line : i;
  }

  private build() {
    const r = scanCompareRecipe(), group = (label: string, ...content: Element[]) => {
      const section = el('section', r.group), head = el('h3', r.head, label);
      section.append(head, ...content);
      return section;
    };
    const choice = <T>(map: Map<T, HTMLButtonElement>, options: [T, string][], label: string, choose: (value: T) => void) => {
      const box = el('div', r.choice);
      box.setAttribute('role', 'group');
      box.setAttribute('aria-label', label);
      for (const [value, text] of options) {
        const button = createButton({ text, variant: 'transcription-language', pressed: false, onClick: () => choose(value) });
        map.set(value, button);
        box.append(button);
      }
      return box;
    };
    const arrow = (label: string, sign: string, run: () => void) => {
      const button = createIconButton({ label, icon: document.createTextNode(sign), variant: 'transcription', onClick: run });
      add(button, r.arrow);
      return button;
    };
    const steps = el('div', r.steps), measures = el('div', r.steps);
    this.count.setAttribute('aria-live', 'polite');
    if (this.stops.length) steps.append(arrow(tr('previousSpot'), '‹', () => this.step(-1)), this.count, arrow(tr('nextSpot'), '›', () => this.step(1)));
    this.why.setAttribute('aria-live', 'polite');
    measures.append(arrow(tr('previousMeasure'), '‹', () => this.turn(-1)), this.place, arrow(tr('nextMeasure'), '›', () => this.turn(1)));
    this.stepper.append(measures);
    this.controls.append(group(tr('spots'), steps, this.why, this.fix.settling), group(tr('change'), this.fix.changing));
    this.controls.append(group(tr('view'), choice<CompareView>(this.viewButtons, [['beside', tr('beside')], ['below', tr('below')], ['one', tr('oneMeasure')]], tr('view'), (v) => this.show(v)), this.stepper));
    if (this.comparison.divided) this.controls.append(group(tr('ourNotes'), choice(this.setButtons, [[false, tr('asPrinted')], [true, tr('voicesApart')]], tr('ourNotes'), (v) => void this.use(v))));
    this.controls.append(this.legend);
  }

  private listen() {
    const byHand = () => { this.touched = performance.now(); };
    for (const event of ['wheel', 'touchmove'] as const) this.stage.addEventListener(event, byHand, { passive: true });
    const cell = (event: Event) => {
      const i = (event.target as Element).closest<SVGElement>('[data-measure]')?.dataset.measure;
      return i === undefined ? null : Number(i);
    };
    this.stage.addEventListener('click', (event) => {
      const measure = cell(event);
      this.stage.focus({ preventScroll: true });
      if (measure === null) return;
      const note = this.noteAt(event);
      if (this.view === 'one') { this.fix.pick(note); return; }
      this.choose(measure);
      this.options.onPick(measure);
      if (note && !matchBreakpoint('panel', 'below').matches) this.fix.pick(note);
      if (matchBreakpoint('panel', 'below').matches) this.show('one');
      else this.mark();
    });
    this.stage.addEventListener('dblclick', (event) => {
      const measure = cell(event);
      if (measure === null || this.view === 'one') return;
      this.choose(measure);
      this.show('one');
    });
    this.stage.addEventListener('keydown', (event) => {
      if (event.altKey) return;
      const sideways = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0;
      if (event.ctrlKey || event.metaKey) {
        if (event.key.toLowerCase() !== 'z' || event.shiftKey) return;
        this.fix.undo();
      } else if (sideways) { if (!this.fix.walk(sideways)) this.turn(sideways); }
      else if (event.key === 'Enter' && !this.divided) this.fix.through(this.here, this.notes.lines.length);
      else if (!this.fix.key(event.key)) return;
      event.preventDefault();
      event.stopPropagation(); // Esc lets go of the note, it does not close the window
    });
  }

  /** The printed measure one is looking at. */
  get here() { return this.chosen ?? this.inView(); }

  private choose(measure: number) {
    this.chosen = measure;
    this.stop = this.stops.findIndex((s) => s.measure === measure);
    this.fix.look(measure, this.stop >= 0, this.stops[this.stop]?.parts ?? null);
  }
  /** The note one pressed, on our side or in the picture: both share one drawing space. */
  private noteAt(event: MouseEvent): Picked | null {
    const pair = (event.target as Element).closest('[data-part]'), drawn = (event.target as Element).closest('svg'), ours = pair?.querySelector('.tx-notes > svg');
    if (this.divided || !drawn || !ours) return null;
    const from = drawn.getBoundingClientRect(), to = ours.getBoundingClientRect(), unit = (to.width / (ours as SVGSVGElement).viewBox.baseVal.width) * SPACE;
    const x = event.clientX - from.left + to.left, y = event.clientY - from.top + to.top;
    let best: Picked | null = null, near = Math.max(REACH * unit, 12);
    for (const note of ours.querySelectorAll('[class*="tx-n"]')) {
      const id = /(?:^| )tx-(n\d+)/.exec(note.getAttribute('class') ?? '')?.[1], at = id && this.events.get(id);
      if (!at) continue;
      // Voices printed on one staff stand below each other on our side only.
      const lower = drawn === ours ? 0 : (Number(/translate\(0 ([\d.]+)/.exec(note.closest('svg > g')?.getAttribute('transform') ?? '')?.[1] ?? 0) / SPACE) * unit;
      const box = (note.querySelector('.notehead') ?? note).getBoundingClientRect(), far = Math.hypot(box.left + box.width / 2 - x, (box.top + box.height / 2 - lower - y) * 0.7);
      if (far < near) { near = far; best = at; }
    }
    return best;
  }
  /** The picked note may stand in another measure than the one shown. */
  private follow() {
    const m = this.fix.picked?.measure;
    if (m !== undefined && m !== this.chosen) {
      const picked = this.fix.picked;
      this.choose(m);
      this.fix.picked = picked;
      this.fix.render();
      this.options.onPick(m);
      if (this.view === 'one') { this.draw(); return; }
      this.reveal();
    }
    if (this.notes) this.mark();
    // Below the notes there is little room on a phone: what changes the note comes right under them.
    if (this.fix.picked && matchBreakpoint('panel', 'below').matches) this.fix.changing.parentElement!.scrollIntoView({ block: 'start', behavior: 'smooth' });
  }
  /** After a place was settled: the next one still open; none left: stay. */
  private next() {
    const open = this.stops.filter((s) => !this.edits.isSettled(s.measure)), to = open.find((s) => s.measure > (this.chosen ?? -1)) ?? open[0];
    if (!to) return;
    this.choose(to.measure);
    this.options.onPick(to.measure);
    this.show('one');
  }
  show(view: CompareView) {
    this.view = view;
    if (view === 'one' && this.chosen === null) this.choose(this.playing?.measure ?? this.inView());
    this.draw();
    this.reveal(false);
  }
  /** To the next place worth a look, large. */
  step(by: number) {
    if (!this.stops.length) return;
    const here = this.chosen ?? (by > 0 ? -1 : this.measures.length);
    const next = this.stop >= 0 ? this.stop + by : by > 0 ? this.stops.findIndex((s) => s.measure > here) : this.stops.findLastIndex((s) => s.measure < here);
    const i = next < 0 ? (by > 0 ? 0 : this.stops.length - 1) : next % this.stops.length;
    this.choose(this.stops[i].measure);
    this.options.onPick(this.stops[i].measure);
    this.show('one');
  }
  private turn(by: number) {
    const measure = Math.min(this.measures.length - 1, Math.max(0, (this.chosen ?? this.inView()) + by));
    if (measure === this.chosen) return;
    this.choose(measure);
    this.options.onPick(measure);
    if (this.view === 'one') this.draw();
    else { this.mark(); this.reveal(); }
  }
  /** The first measure of the system in the middle of the view. */
  private inView() {
    const top = this.stage.getBoundingClientRect().top + this.stage.clientHeight / 2;
    const section = [...this.stage.querySelectorAll<HTMLElement>('[data-system]')].find((s) => s.getBoundingClientRect().bottom > top);
    return Math.max(0, this.measures.findIndex((m) => m.system === Number(section?.dataset.system ?? 0)));
  }

  private reveal(smooth = true) {
    const behavior = smooth ? 'smooth' as const : 'auto' as const;
    if (this.chosen === null) return;
    if (this.view === 'one') {
      const parts = this.stops[this.stop]?.parts, row = parts && this.stage.querySelector<HTMLElement>(`[data-part="${parts[0]}"]`);
      if (row && row.offsetTop + row.offsetHeight > this.stage.clientHeight) this.stage.scrollTo({ top: row.offsetTop - this.stage.clientHeight / 3, behavior });
      else this.stage.scrollTop = 0;
      return;
    }
    const section = this.stage.querySelector<HTMLElement>(`[data-system="${this.measures[this.chosen].system}"]`);
    if (section) this.stage.scrollTo({ top: section.offsetTop - Math.max(16, (this.stage.clientHeight - section.offsetHeight) / 2), behavior });
  }

  private draw() {
    this.watcher.disconnect();
    this.near.clear();
    this.strips.forEach((s) => { s.canvas.width = 0; });
    this.strips = [];
    this.width = this.stage.clientWidth;
    this.stage.dataset.view = this.view;
    const glyphs = this.glyphs();
    add(glyphs, scanCompareRecipe().glyphs);
    glyphs.setAttribute('aria-hidden', 'true');
    this.stage.replaceChildren(glyphs);
    // One scale for all systems, so that signs are as large everywhere; only clearly shorter ones end earlier.
    const common = median(this.systems.map((s) => sum(s.widths)));
    if (this.view === 'one') {
      this.chosen ??= 0;
      const { system, at } = this.measures[this.chosen];
      this.stage.append(this.section(system, common, at));
    } else this.systems.forEach((_, i) => this.stage.append(this.section(i, common)));
    this.spread(this.stage);
    for (const [value, button] of this.viewButtons) updateButton(button, { pressed: value === this.view });
    this.stepper.hidden = this.view !== 'one';
    this.legend.replaceChildren(...this.legendItems());
    this.mark();
    this.stage.querySelectorAll('[data-system]').forEach((s) => this.watcher.observe(s));
  }

  /** A colour belongs to a printed staff: whoever stands on it, once or always, is named with it. */
  private legendItems() {
    const drawn = new Map<number, Set<number>>();
    for (const row of this.rows.flat()) drawn.set(row.part, new Set([...(drawn.get(row.part) ?? []), ...row.lines]));
    return [...drawn].sort((a, b) => a[0] - b[0]).map(([part, lines]) => {
      const names = [...lines].sort((a, b) => a - b).map((line) => this.notes.lines[line].name);
      const item = el('li', '', [...new Set(names)].join(', '));
      item.style.setProperty('--tx-voice', this.color(part));
      return item;
    });
  }
  private color(part: number) {
    const parts = new Set(this.sets.get(false)!.lines.map((l) => l.part));
    return colorForPart(part, parts.size);
  }

  /** only: one measure of the system, large. */
  private section(i: number, common: number, only?: number) {
    const r = scanCompareRecipe(), system = this.systems[i], rows = this.rows[i], total = sum(system.widths), n = system.numbers.length;
    const { from, to } = this.span(i, only);
    const section = el('section', r.system), head = el('h3', r.head, only !== undefined ? tr('measure', { n: system.numbers[only] }) : n > 1 ? tr('measures', { n: system.numbers[0], m: system.numbers[n - 1] }) : tr('measure', { n: system.numbers[0] }));
    section.dataset.system = String(i);
    section.append(head);
    if (!system.page) section.append(el('p', r.note, tr('notOnPage')));
    if (only === undefined) section.style.setProperty('--tx-share', String(Math.min(1, total > common * 0.8 ? 1 : total / common)));
    else {
      const stacked = matchBreakpoint('panel', 'below').matches, high = sum(rows.map((row) => row.band.up + row.band.down)) * (stacked ? 2 : 1);
      const room = (stacked ? this.stage.clientWidth : (this.stage.clientWidth - 56) / 2) / (to - from);
      const size = `${(Math.min(room, LARGEST, Math.max(SMALLEST, (SCROLL * this.stage.clientHeight) / high)) * (to - from)).toFixed(1)}px`;
      section.style.setProperty('--tx-columns', stacked ? size : `${size} ${size}`);
    }
    for (const row of rows) {
      const pair = el('div', r.pair), photo = el('div', r.photo), ours = el('div', r.ours);
      pair.dataset.part = String(row.part);
      pair.style.setProperty('--tx-voice', this.color(row.part));
      const { up, down } = row.band;
      if (row.staff !== null) {
        const canvas = el('canvas', r.canvas);
        canvas.setAttribute('role', 'img');
        canvas.setAttribute('aria-label', `${tr('original')}, ${head.textContent}`);
        canvas.style.aspectRatio = String((to - from) / (up + down));
        photo.append(canvas, safeSvg(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="${this.box({ from, to }, up, up + down)}">${this.cells(i, row, 0, 0, only)}</svg>`));
        this.name(photo.lastElementChild!, i, only);
        this.strips.push({ canvas, system: i, staff: row.staff, band: row.band, from, to, done: false });
      }
      ours.append(this.ours(i, row, only));
      pair.append(photo, ours);
      section.append(pair);
    }
    return section;
  }
  /** Our side of one row. */
  private ours(i: number, row: Row, only?: number): SVGSVGElement {
    const system = this.systems[i], total = sum(system.widths), { up, down } = row.band, { from, to } = this.span(i, only);
    // Lines that share a printed staff stand below each other; one alone stays level with the photo.
    const verses = (line: number) => Math.max(0, ...this.notes.systems[i][line].flatMap((m) => [...m.matchAll(/class="tx-syllable"[^>]* y="([\d.]+)"/g)].map((v) => Number(v[1]) / SPACE + 0.2))); // the last line's descenders reach into the room above the next staff
    let y = 0;
    const lines = row.lines.map((line, k) => {
      const own = y, room = Math.max(row.lines.length > 1 ? LINE.down - 2 : down, verses(line));
      y += room + (k < row.lines.length - 1 ? LINE.up : 0);
      return { line, y: own };
    });
    const measures = only === undefined ? system.numbers.map((_, m) => m) : [only], ends = only === undefined ? [0, total] : [from + EDGE, to - EDGE];
    const drawn = lines.map(({ line, y: at }) => {
      const { ruled } = this.notes.lines[line], half = (ruled - 1) / 2, start = this.firstOf(i);
      const rules = Array.from({ length: ruled }, (_, q) => `<path class="tx-rule" d="M${ends[0] * SPACE} ${(q - half) * SPACE}H${ends[1] * SPACE}"/>`).join('');
      let x = 0;
      const bars = [0, ...system.widths.map((w) => (x += w))].filter((b) => b >= ends[0] - 0.01 && b <= ends[1] + 0.01).map((b) => `<path class="tx-barline" d="M${(b * SPACE).toFixed(1)} ${-2 * SPACE}V${2 * SPACE}"/>`).join('');
      const alike = (m: number) => this.divided && this.comparison.lines[this.notes.lines[line].part]?.extra && this.notes.written[line][start + m] === this.notes.written[this.mainOf(line)][start + m];
      const name = lines.length > 1 ? `<text class="tx-line-name" x="${(ends[0] * SPACE).toFixed(1)}" y="${-3.4 * SPACE}">${this.notes.lines[line].name.replace(/&/g, '&amp;').replace(/</g, '&lt;')}</text>` : '';
      return `<g transform="translate(0 ${(at * SPACE).toFixed(1)})">${rules}${bars}${measures.map((m) => `<g class="tx-ours${alike(m) ? ' tx-alike' : ''}">${this.notes.systems[i][line][m]}</g>`).join('')}${name}</g>`;
    }).join('');
    const svg = safeSvg(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="${this.box({ from, to }, up, up + y)}">${drawn}${this.cells(i, row, y - down, lines[lines.length - 1].y, only)}</svg>`);
    this.name(svg, i, only);
    return svg;
  }
  /** From where to where a system, or one measure of it, is shown, in staff spaces. */
  private span(i: number, only?: number) {
    const { widths } = this.systems[i], from = only === undefined ? -EDGE : sum(widths.slice(0, only)) - EDGE;
    return { from, to: from + (only === undefined ? sum(widths) : widths[only]) + 2 * EDGE };
  }
  private box({ from, to }: { from: number; to: number }, up: number, height: number) { return `${(from * SPACE).toFixed(1)} ${(-up * SPACE).toFixed(1)} ${((to - from) * SPACE).toFixed(1)} ${(height * SPACE).toFixed(1)}`; }
  private firstOf(system: number) { return this.measures.findIndex((m) => m.system === system); }

  /** What lies over both sides alike: a frame per measure and the light on what sounds. more: extra room below; last: how far down the last line stands. */
  private cells(i: number, row: Row, more: number, last: number, only?: number) {
    const system = this.systems[i], first = this.firstOf(i);
    let x = 0;
    return system.widths.map((w, m) => {
      const left = x;
      x += w;
      if (only !== undefined && only !== m) return '';
      const up = Math.min(4.2, row.band.up - 0.2), stop = this.stops.find((s) => s.measure === first + m), doubt = stop && (!stop.parts || stop.parts.includes(row.part)), at = (left * SPACE + 2).toFixed(1), wide = (w * SPACE - 4).toFixed(1);
      return (doubt ? `<rect class="tx-doubt" x="${at}" y="${(-up * SPACE).toFixed(1)}" width="${wide}" height="${((up + Math.min(4.2, row.band.down) + last) * SPACE).toFixed(1)}" rx="6"/>` : '')
        + `<rect class="tx-cell" x="${at}" y="${(-row.band.up * SPACE).toFixed(1)}" width="${wide}" height="${((row.band.up + row.band.down + more) * SPACE).toFixed(1)}" rx="6"/>`;
    }).join('') + `<path class="tx-now" d="M0 ${-4 * SPACE}V${((4 + last) * SPACE).toFixed(1)}"/>`;
  }
  /** Which printed measure a frame stands for; added here, since only drawing passes the filter for SVG. */
  private name(svg: Element, i: number, only?: number) {
    const first = this.firstOf(i);
    svg.setAttribute('aria-hidden', 'true');
    svg.querySelectorAll<SVGElement>('.tx-cell').forEach((c, m) => { c.dataset.measure = String(first + (only ?? m)); const doubt = c.previousElementSibling as SVGElement | null; if (doubt?.matches('.tx-doubt')) doubt.dataset.measure = c.dataset.measure; });
  }

  /** Syllables beside each other instead of over each other. */
  private spread(within: Element) {
    for (const line of within.querySelectorAll('svg > g')) {
      const verses = new Map<string, { text: SVGTextElement; x: number; w: number }[]>();
      for (const text of line.querySelectorAll<SVGTextElement>('.tx-syllable')) {
        const y = text.getAttribute('y')!, w = text.getComputedTextLength?.() ?? 0;
        verses.set(y, [...(verses.get(y) ?? []), { text, x: Number(text.getAttribute('x')), w }]);
      }
      for (const row of verses.values()) {
        row.sort((a, b) => a.x - b.x);
        for (let round = 0, moved = true; moved && round < 60; round++) {
          moved = false;
          for (let i = 1; i < row.length; i++) {
            const over = (row[i - 1].w + row[i].w) / 2 + 3 - (row[i].x - row[i - 1].x);
            if (over > 0.3) { row[i - 1].x -= over / 2; row[i].x += over / 2; moved = true; }
          }
        }
        row.forEach(({ text, x }) => text.setAttribute('x', x.toFixed(1)));
      }
    }
  }

  /** The chosen or playing measure, the place among those worth a look, and why it is one. */
  private mark() {
    const lit = this.playing?.measure ?? this.chosen;
    for (const cell of this.stage.querySelectorAll<SVGElement>('.tx-cell')) {
      const part = Number(cell.closest<HTMLElement>('[data-part]')!.dataset.part), here = cell.dataset.measure === String(lit);
      cell.classList.toggle('tx-lit', here && this.view !== 'one' && (!this.playing?.parts || this.playing.parts.includes(part)));
    }
    for (const doubt of this.stage.querySelectorAll<SVGElement>('.tx-doubt')) doubt.toggleAttribute('data-settled', this.edits.isSettled(Number(doubt.dataset.measure)));
    const stop = this.stops[this.stop], open = this.stops.filter((s) => !this.edits.isSettled(s.measure)).length;
    this.count.textContent = stop ? tr('spotOf', { n: this.stop + 1, m: this.stops.length }) : tr('spotsOpen', { n: open });
    this.why.replaceChildren(...(stop ? [tr('measure', { n: this.measures[stop.measure].number }), ...stop.why] : [tr(!this.stops.length ? 'noSpots' : open ? 'spotsHint' : 'allSettled')]).map((t) => el('p', '', t)));
    this.showPicked();
    this.place.textContent = this.chosen === null ? '' : tr('measure', { n: this.measures[this.chosen].number });
  }

  /** The picked note in white, and where it stands in the picture. */
  private showPicked() {
    this.stage.querySelectorAll('.tx-picked').forEach((n) => n.classList.remove('tx-picked'));
    const p = this.fix.picked;
    if (this.running || (this.playing && !p)) return;
    this.stage.querySelectorAll('.tx-now[data-on]').forEach((n) => n.removeAttribute('data-on'));
    if (!p || this.divided) return;
    for (const [id, at] of this.events) if (at.measure === p.measure && at.part === p.part && at.staff === p.staff && at.voice === p.voice && at.event === p.event && at.head === p.head) this.stage.querySelector('.tx-' + id)?.classList.add('tx-picked');
    const notes = this.edits.show(p), beat = (list: typeof notes) => sum(list.map((n) => n.ticks)) / ticksOf('4');
    this.light(p.measure, beat(notes.slice(0, p.event)), beat(notes), p.part);
  }
  /** The bar over a beat, on both sides; part: only there. */
  private light(measure: number, beat: number, length: number, part?: number) {
    const { system, at } = this.measures[measure], s = this.systems[system], x = (sum(s.widths.slice(0, at)) + placeOfBeat(s, at, beat, length) * s.widths[at]) * SPACE;
    for (const now of this.stage.querySelectorAll<SVGElement>(`[data-system="${system}"] ${part === undefined ? '' : `[data-part="${part}"] `}.tx-now`)) {
      now.setAttribute('transform', `translate(${x.toFixed(1)} 0)`);
      now.dataset.on = '';
    }
  }

  /** What sounds: a printed measure (from 0), the beat in it (quarters) and whose; null: nothing. */
  sound(measure: number | null, beat = 0, length = 4, parts: number[] | null = null, running = false) {
    const before = this.playing?.measure;
    this.running = running && measure !== null;
    this.playing = measure === null || !this.measures[measure] ? null : { measure, parts };
    if (!this.playing) {
      this.stage.querySelectorAll('.tx-now').forEach((n) => n.removeAttribute('data-on'));
      this.mark();
      return;
    }
    const { system } = this.measures[this.playing.measure];
    if (before !== measure) {
      const follow = running && performance.now() - this.touched > 3000;
      if (this.view === 'one' && running) { this.choose(this.playing.measure); this.draw(); }
      else this.mark();
      if (follow && this.view !== 'one' && (before === undefined || this.measures[before].system !== system)) { this.chosen = this.playing.measure; this.reveal(); }
      this.stage.querySelectorAll('.tx-now[data-on]').forEach((n) => { if (Number(n.closest<HTMLElement>('[data-system]')!.dataset.system) !== system) n.removeAttribute('data-on'); });
    }
    this.light(this.playing.measure, beat, length);
    if (!running) this.showPicked();
  }

  private release(system: number) {
    for (const s of this.strips) if (s.system === system && s.done) { s.canvas.width = 0; s.done = false; }
  }
  /** Cuts the strips that are seen out of the pages, one after the other. */
  private async develop() {
    if (this.working) return;
    this.working = true;
    try {
      for (;;) {
        if (this.closed.signal.aborted) return;
        const strip = this.strips.find((s) => !s.done && this.near.has(s.system) && !this.lost.has(this.systems[s.system].page!));
        if (!strip) return;
        const system = this.systems[strip.system], number = system.page!, page = await this.page(number);
        if (!page || !this.strips.includes(strip) || !this.near.has(strip.system)) continue;
        // As fine as the photo is; nothing is gained by more.
        const fine = median(system.staves[strip.staff].map((p) => Math.hypot(p[2] * page.width, p[3] * page.height) / 4));
        const laid = straighten(page, system, strip.staff, strip.band, strip.from, strip.to, Math.min(20, Math.max(6, fine)));
        strip.canvas.width = laid.width;
        strip.canvas.height = laid.height;
        strip.canvas.getContext('2d')!.putImageData(new ImageData(laid.data as Uint8ClampedArray<ArrayBuffer>, laid.width, laid.height), 0, 0);
        strip.canvas.dataset.ready = '';
        strip.done = true;
        await new Promise((r) => setTimeout(r)); // presses and sound come first
      }
    } finally { this.working = false; }
  }
  private async page(number: number): Promise<Pixels | null> {
    const known = this.pages.get(number);
    if (known) { this.pages.delete(number); this.pages.set(number, known); return known; }
    try {
      const picture = await createImageBitmap(await this.options.load(number, this.closed.signal)), canvas = document.createElement('canvas');
      canvas.width = picture.width;
      canvas.height = picture.height;
      const ctx = canvas.getContext('2d', { willReadFrequently: true })!;
      ctx.drawImage(picture, 0, 0);
      picture.close();
      const { data, width, height } = ctx.getImageData(0, 0, canvas.width, canvas.height);
      canvas.width = 0;
      while (this.pages.size >= PAGES) this.pages.delete(this.pages.keys().next().value!);
      this.pages.set(number, { data, width, height });
      return this.pages.get(number)!;
    } catch (error) {
      if (this.closed.signal.aborted) return null;
      this.lost.add(number);
      const note = el('p', scanCompareRecipe().note, tr('pageMissing', { n: number }));
      note.setAttribute('role', 'alert');
      this.stage.prepend(note);
      console.error('Page of the original not available', error);
      return null;
    }
  }

  dispose() {
    this.closed.abort();
    this.watcher.disconnect();
    this.resized.disconnect();
    this.endTheme();
    this.strips.forEach((s) => { s.canvas.width = 0; });
    this.pages.clear();
  }
}

/** Per staff line of a score the part it belongs to. */
function partsOf(doc: Document): number[] {
  return [...doc.querySelectorAll('score-partwise > part')].flatMap((part, i) => Array.from({ length: Math.max(1, ...[...part.querySelectorAll('attributes > staves')].map((s) => Number(s.textContent) || 1)) }, () => i));
}
