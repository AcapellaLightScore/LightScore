import { createButton, updateButton } from './design-system/dom';
import { scanCompareRecipe } from './design-system/recipes/shell';
import { matchHandheld, subscribeTheme } from './design-system/theme';
import { tr } from './i18n';
import { icon } from './icons';
import { colorForPart } from './palette';
import { safeSvg } from './safe-svg';
import { ScanEdits, applyEdits, eventsByNote, notate, parsePitch, spotKey, ticksOf, type Bow, type CellEdit, type Edits, type Mend, type Reading, type Shown, type Spot, type Where } from './scan-edit';
import { EDGE, ScanBand, bowBelow, curve } from './scanBand';
import { ScanFix, lengthName, spokenPitch, type Picked } from './scanFix';
import { LYRICS, SPACE, engrave, noteName, type Notes } from './scanNotes';
import { ScanPlayer } from './scanPlayer';
import { bandsOf, gapsOf, placeOfBeat, straighten, type Band, type Pixels, type ScanSystem } from './scanStrip';
import type { Score } from './score';

export interface Comparison { systems: ScanSystem[]; printed: string; divided: string | null; lines: { part: number; extra: boolean }[]; /** Other readings of uncertain places. */ readings?: Reading[]; edits?: Edits & { revision: number }; /** Which state of the corrections is in the song. */ songRevision?: number | null }
/** A printed measure (from 0) worth a second look: whose (parts as printed, null: all) and why, in words and as codes. */
export interface Stop { measure: number; parts: number[] | null; why: string[]; codes: string[] }
export type Arrangement = 'beside' | 'below';
/** A bow that is being drawn: asks for the note it begins or ends on. instead: the one it takes the place of. */
export interface Draw { asks: 'from' | 'to'; from: Spot | null; to: Spot | null; instead?: Bow }
/** What one is looking at. */
export interface Look { band: boolean; /** Staff line of the notes as printed. */ line: number; measure: number; /** -1: none. */ stop: number; picked: Picked | null; bow: Bow | null; draw: Draw | null; /** Several notes picked at once, `picked` among them; [] for one. */ group: Spot[]; /** The next note one presses is the other end of a group. */ many: boolean }

// The keys MuseScore has for them.
const LENGTH_KEYS: Record<string, string> = { '1': '64', '2': '32', '3': '16', '4': '8', '5': '4', '6': '2', '7': '1' };
const SIGN_KEYS: Record<string, number> = { '+': 1, '#': 1, '-': -1, '=': 0 };

const LINE: Band = { up: 5.6, down: 9.2 }; // room of a line of ours that has no printed staff to follow
const SHEET = 1 / 1.414; // width by height, close enough before the page is there
const PAGES = 2; // pages kept in memory

interface Row { staff: number | null; lines: number[]; part: number; band: Band }
interface Strip { canvas: HTMLCanvasElement; system: number; staff: number; band: Band; from: number; to: number; done: boolean }
/** One thing people changed, as it is told to them. steps: how many steps there were with it. */
interface Said { steps: number; text: string; key: string; was?: string; /** A group: by how many lines and spaces in all. */ by?: number }
const add = (el: Element, recipe: string) => el.classList.add(...recipe.split(' ').filter(Boolean));
const sign = (name: Parameters<typeof icon>[0]) => document.createRange().createContextualFragment(icon(name));
const el = <K extends keyof HTMLElementTagNameMap>(tag: K, cls = '', text = '') => {
  const e = document.createElement(tag);
  if (cls) add(e, cls);
  if (text) e.textContent = text;
  return e;
};
const sum = (v: number[]) => v.reduce((a, b) => a + b, 0);
const median = (v: number[]) => [...v].sort((a, b) => a - b)[v.length >> 1] ?? 1;
const cellKey = (c: Where) => [c.measure, c.part, c.staff, c.voice].join('|');
const phone = () => matchHandheld().matches;

/** "S1" for "Soprano 1": what fits beside a line on a phone. */
export function shortName(name: string): string {
  const m = /^(.*?)\s*(\d*)$/.exec(name.trim())!, words = m[1].split(/[\s-]+/).filter(Boolean);
  return ((words.length > 1 ? words.map((w) => w[0]).join('') : (words[0] ?? '').slice(0, m[2] ? 1 : 2)) + m[2]).slice(0, 4) || '–';
}

/**
 * Checking a scan. The overview shows the whole piece, the photo beside what was read (owner, 24 Dec 2026); the band one
 * voice of it, large, where everything can be changed. Nothing here has to be done before a scan is used, and nothing
 * that was changed goes unsaid: the panel names it and asks for a yes.
 */
export class ScanCompare {
  readonly root = el('div', scanCompareRecipe().root);
  readonly stage = el('div', scanCompareRecipe().stage);
  readonly look: Look = { band: false, line: 0, measure: 0, stop: -1, picked: null, bow: null, draw: null, group: [], many: false };
  arrangement: Arrangement = phone() ? 'below' : 'beside';
  readonly systems: ScanSystem[];
  readonly measures: { system: number; at: number; number: string }[] = [];
  divided = false;
  /** What is shown; the notes as printed are `whole`. */
  shown!: Notes;
  private sets = new Map<boolean, Notes>();
  /** What was corrected and looked at. */
  readonly edits: ScanEdits;
  readonly strips: Strip[] = [];
  rows: Row[][] = [];
  /** In the overview: the one part that is heard alone, as printed. */
  solo: number | null = null;
  /** In the band: only the voice one is looking at. */
  alone = true;
  /** Someone just said that a change is right. */
  accepted = false;
  /** One came to this note with an underscore. */
  holding = false;
  readonly player: ScanPlayer;
  private bar = el('header', scanCompareRecipe().bar);
  private panel: ScanFix;
  private band: ScanBand;
  private said: Said[] = [];
  /** So many steps are accepted. */
  private base = 0;
  private clean: Document;
  private apart: Document | null;
  /** Which note of the printed score a drawn one is, and the other way round. */
  private events = new Map<string, Picked>();
  private names = new Map<string, string[]>();
  private drawnEdits = new Map<string, string>();
  private redrawing: Promise<void> | null = null;
  private stale = false;
  private playing: { measure: number; parts: number[] | null } | null = null;
  /** Where someone stopped in the band: from here it goes on. */
  private resting = '';
  private near = new Set<number>();
  private pages = new Map<number, Pixels>();
  private lost = new Set<number>();
  private away = false;
  private working = false;
  private closed = new AbortController();
  private watcher: IntersectionObserver | null = null;
  private resized: ResizeObserver;
  private touched = 0;
  private size = '';
  private scrolled = 0;
  private refreshing = 0;
  private endTheme: () => void;

  constructor(private comparison: Comparison, readonly stops: Stop[], readonly options: {
    /** A page of the original, from 1. */
    load: (page: number, signal: AbortSignal) => Promise<Blob>;
    /** The song as it sounds with these corrections. */
    song: (cells: CellEdit[]) => Score;
    /** Per measure of the song the printed one, per part of it the printed one. */
    sung: (number | null)[]; parts: (number | null)[];
    mayPlay: () => boolean;
    /** Something was corrected or settled. */
    onEdit: (edits: Edits) => void;
    /** Makes a song of the scan, or brings the song up to date; hidden when there is nothing to do. */
    take: HTMLButtonElement;
    /** What else there is to say about this scan. */
    told: HTMLElement;
  }) {
    // A system that was not found on the page has no widths: as wide as its notes need.
    this.systems = comparison.systems.map((s) => (s.page && s.staves.length ? s : { ...s, page: null, staves: [], widths: s.numbers.map(() => 26), of: [], notes: [] }));
    this.systems.forEach((s, system) => s.numbers.forEach((number, at) => this.measures.push({ system, at, number })));
    const parse = (xml: string) => new DOMParser().parseFromString(xml, 'application/xml');
    this.clean = notate(parse(comparison.printed));
    this.apart = comparison.divided ? notate(parse(comparison.divided)) : null;
    this.edits = new ScanEdits(this.clean, comparison.edits);
    this.player = new ScanPlayer(() => options.song(this.edits.edits.cells), {
      measures: options.sung.length,
      called: (sung) => this.titleOf(options.sung[sung] ?? null),
      mayPlay: options.mayPlay,
      hears: () => { const only = this.heard; return options.parts.map((p) => !only || p === null || only.includes(p)); },
      onBeat: (sung, beat, length, state) => this.sound(options.sung[sung] ?? null, beat, length, state),
      onToggle: () => this.start(),
      onAll: (all) => { if (this.look.band) this.alone = !all; else if (all) this.solo = null; this.voicesChanged(); },
    });
    this.panel = new ScanFix(this);
    this.band = new ScanBand(this, this.stage);
    this.stage.tabIndex = 0;
    this.root.append(this.bar, this.stage, this.panel.root, this.player.root);
    this.resized = new ResizeObserver(() => {
      const size = `${this.stage.clientWidth} ${phone() ? '' : this.stage.clientHeight}`;
      if (this.look.band && size !== this.size && !this.band.typing) { this.size = size; this.draw(); this.band.bring(this.look.measure, false); }
    });
    this.endTheme = subscribeTheme(() => { if (this.shown) this.draw(); });
    this.listen();
  }

  async open() {
    await this.use(false);
    this.resized.observe(this.stage);
  }
  get notes() { return this.sets.get(false)!; }
  get readings() { return this.comparison.readings ?? []; }
  get canDivide() { return !!this.apart; }

  async use(divided: boolean) {
    let notes = this.sets.get(divided);
    if (!notes) {
      notes = await engrave(this.sheet(divided), this.systems, this.lineOf(divided));
      if (this.closed.signal.aborted) return;
      this.sets.set(divided, notes);
    }
    this.divided = divided;
    this.shown = notes;
    this.arrange();
    this.draw();
    this.render();
  }

  /** The score with everything corrected so far; as printed also with what does not add up yet. */
  private sheet(divided: boolean): Document {
    const doc = (divided ? this.apart! : this.clean).cloneNode(true) as Document, cells = divided ? this.edits.edits.cells : this.edits.drawn;
    if (divided) applyEdits(doc, this.clean, cells, (i) => this.comparison.lines[i]?.part ?? null, (m) => m);
    else {
      applyEdits(doc, doc, cells, (i) => i, (m) => m);
      name(doc);
      this.events = eventsByNote(doc, (n) => n.id);
      this.names = new Map();
      for (const [id, at] of this.events) { const k = spotKey(at), known = this.names.get(k) ?? []; known[at.head] = id; this.names.set(k, known); }
      this.drawnEdits = new Map(cells.map((c) => [cellKey(c), JSON.stringify(c)]));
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
          const before = this.drawnEdits, now = new Map(this.edits.drawn.map((c) => [cellKey(c), JSON.stringify(c)]));
          const measures = [...new Set([...before.keys(), ...now.keys()])].filter((k) => before.get(k) !== now.get(k)).map((k) => Number(k.split('|')[0]));
          if (!measures.length) { this.mark(); continue; }
          // Ties and hyphens reach into the measures beside; a bow lies in every line between its ends.
          const systems = [...new Set(measures.flatMap((m) => [m - 1, m, m + 1]).flatMap((m) => this.measures[m]?.system ?? []))];
          this.sets.set(false, await engrave(this.sheet(false), this.systems, this.lineOf(false), { before: this.sets.get(false)!, systems }));
          if (this.divided) this.sets.set(true, await engrave(this.sheet(true), this.systems, this.lineOf(true), { before: this.sets.get(true)!, systems }));
          else this.sets.delete(true);
          if (this.closed.signal.aborted) return;
          this.shown = this.sets.get(this.divided)!;
          this.arrange();
          this.renew(systems);
        }
      } finally { this.redrawing = null; }
    })().catch((e) => { console.error('Correction could not be drawn', e); }));
  }
  private renew(systems: number[]) {
    this.stage.querySelector('svg > defs')?.replaceWith(this.glyphs().firstElementChild!);
    if (this.look.band) { this.band.renew(systems); this.mark(); return; }
    for (const section of this.stage.querySelectorAll<HTMLElement>('[data-system]')) {
      const i = Number(section.dataset.system);
      if (!systems.includes(i)) continue;
      const pairs = [...section.querySelectorAll<HTMLElement>('[data-part]')], rows = this.rows[i];
      if (pairs.length !== rows.length) { this.draw(); return; } // a line that was silent until now
      pairs.forEach((pair, k) => pair.lastElementChild!.replaceChildren(this.ours(i, rows[k])));
      this.spread(section);
    }
    this.mark();
  }
  private glyphs() { return safeSvg(`<svg xmlns="http://www.w3.org/2000/svg"><defs>${this.shown.glyphs}</defs></svg>`); }

  /** Which lines of ours stand beside which printed staff. */
  private arrange() {
    const { lines, written } = this.shown, whole = this.sets.get(false)!;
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
    const { lines } = this.shown, of = this.comparison.lines;
    const i = lines.findIndex((l) => of[l.part]?.part === of[lines[line].part]?.part && !of[l.part]?.extra);
    return i < 0 ? line : i;
  }

  private listen() {
    const byHand = () => { this.touched = performance.now(); };
    for (const event of ['wheel', 'touchmove', 'pointerdown'] as const) this.stage.addEventListener(event, byHand, { passive: true });
    this.stage.addEventListener('click', (event) => {
      const cell = (event.target as Element).closest<SVGElement>('[data-measure]');
      if (this.look.band || !cell) return;
      const measure = Number(cell.dataset.measure), pair = cell.closest<HTMLElement>('[data-part]')!, row = this.rows[this.measures[measure].system][Number(pair.dataset.row)];
      // Of several lines on one printed staff the one that was pressed.
      const drawn = [...cell.closest('svg')!.querySelectorAll<SVGElement>('.tx-line')], far = drawn.map((g) => { const q = g.querySelector('.tx-rule')!.getBoundingClientRect(); return Math.abs(q.top - event.clientY); });
      const pressed = drawn.length > 1 ? Number(/tx-line-(\d+)/.exec(drawn[far.indexOf(Math.min(...far))].getAttribute('class')!)?.[1]) : row.lines[0];
      this.enter(this.divided ? this.printedLine(pressed) : pressed, measure);
    });
    this.root.addEventListener('keydown', (event) => {
      // A slider keeps its own keys; Space and Esc mean the same everywhere.
      if ((event.target as Element).matches('input:not([type=range])') || event.altKey) return;
      if ((event.target as Element).matches('input') && ![' ', 'Escape'].includes(event.key)) return;
      if (event.ctrlKey || event.metaKey) {
        if (event.key.toLowerCase() !== 'z' || event.shiftKey || !this.edits.canUndo) return;
        this.undo();
      } else if (event.shiftKey && this.look.picked && (event.key === 'ArrowRight' || event.key === 'ArrowLeft')) this.stretch(event.key === 'ArrowRight' ? 1 : -1);
      else if (!this.key(event.key, !!(event.target as Element).closest('button'))) return;
      event.preventDefault();
      event.stopPropagation(); // Esc takes back one step at a time, it does not close the window
    });
  }
  /** True: the key meant something here. */
  private key(key: string, onButton: boolean): boolean {
    const { look } = this;
    if (key === ' ' && !onButton) this.start();
    else if (!look.band) { if (key !== 'Enter' || onButton) return false; this.enter(look.line, look.measure); }
    else if (key === 'Escape') { if (look.many) this.gather(false); else if (look.draw) this.stopDrawing(); else if (look.picked || look.bow) this.pick(null); else this.leave(); }
    else if (look.bow && (key === 'Delete' || key === 'Backspace')) this.removeBow();
    else if (key === 'ArrowRight' || key === 'ArrowLeft') { if (look.picked) this.walk(key === 'ArrowRight' ? 1 : -1); else this.pickFirst(); }
    else if (!look.picked) { if (key !== 'Enter' || onButton) return false; this.pickFirst(); }
    else if (key === 'ArrowUp' || key === 'ArrowDown') this.move(key === 'ArrowUp' ? 1 : -1);
    else if (key === 'Delete' || key === 'Backspace') this.removeNote();
    else if (key.toLowerCase() === 'b') { if (look.group.length) this.bowOver(); else this.startBow(look.picked); }
    else if (LENGTH_KEYS[key]) this.setLength(LENGTH_KEYS[key]);
    else if (key === '.') this.dot();
    else if (key in SIGN_KEYS) this.sign(SIGN_KEYS[key]);
    else if (key === 'Enter' && !onButton) this.accept();
    else return false;
    return true;
  }

  /* ---------------------------------------------------------------- where one is */

  nameOf(line: number) { const { name, part } = this.notes.lines[line]; return name || `${tr('voice')} ${part + 1}`; }
  number(measure: number) { return this.measures[measure]?.number ?? ''; }
  systemOf(measure: number) { return this.measures[measure].system; }
  firstOf(system: number) { return this.measures.findIndex((m) => m.system === system); }
  /** The barlines round a measure, in its system. */
  edges(measure: number): [number, number] {
    const { system, at } = this.measures[measure], { widths } = this.systems[system], a = sum(widths.slice(0, at)) * SPACE;
    return [a, a + widths[at] * SPACE];
  }
  /** From where to where a system is drawn, in staff spaces. */
  reach(system: number) { return { from: -EDGE, to: sum(this.systems[system].widths) + EDGE }; }
  box({ from, to }: { from: number; to: number }, up: number, height: number) { return `${(from * SPACE).toFixed(1)} ${(-up * SPACE).toFixed(1)} ${((to - from) * SPACE).toFixed(1)} ${(height * SPACE).toFixed(1)}`; }
  color(part: number) { return colorForPart(part, new Set(this.notes.lines.map((l) => l.part)).size); }
  /** Which staff of its part a line is. */
  staffOf(line: number) { return String(line - this.notes.lines.findIndex((l) => l.part === this.notes.lines[line].part) + 1); }
  lineOfSpot(w: Where) { return this.notes.lines.findIndex((l) => l.part === w.part) + Number(w.staff) - 1; }
  /** Two voices on one staff: the bows of the first lie above, those of the second below. null: the staff is one voice's own. */
  sideOf(w: Where): 'above' | 'below' | null {
    const all = this.edits.voicesIn(w.measure, w.part).filter((v) => v.staff === w.staff && this.edits.show(v).some((n) => !n.rest));
    return all.length < 2 ? null : all.findIndex((v) => v.voice === w.voice) > 0 ? 'below' : 'above';
  }
  /** The voices of a line in one measure. */
  voices(line: number, measure: number) { const staff = this.staffOf(line); return this.edits.voicesIn(measure, this.notes.lines[line].part).filter((w) => w.staff === staff); }
  /** Where the notes of a line stand, in the order they are sung. */
  places(line: number) {
    return this.measures.flatMap(({ system }, measure) => this.voices(line, measure).flatMap((w) => this.edits.show(w).flatMap((n, event) => {
      const spot: Spot = { ...w, event }, at = (this.names.get(spotKey(spot)) ?? []).flatMap((id) => { const p = this.notes.heads[system].get(id); return p ? [p] : []; });
      return at.length ? [{ spot, system, x: at[0][0], ys: at.map((p) => p[1]), stem: at[0][2], rest: n.rest }] : [];
    })).sort((a, b) => a.x - b.x));
  }
  /** The names a note goes by in the drawing. */
  drawn(spot: Spot) { return this.names.get(spotKey(spot)) ?? []; }
  /** The place in question: its measure and the bows that begin in it. */
  get span(): { from: { system: number; x: number }; to: { system: number; x: number; measure: number } } | null {
    const stop = this.stops[this.look.stop];
    if (!stop) return null;
    const { measure } = stop, [a, b] = this.edges(measure), system = this.systemOf(measure);
    let to = { system, x: b, measure };
    if (stop.codes.some((c) => /tie|slur/.test(c))) for (const bow of this.edits.bows(this.notes.lines[this.look.line].part)) if (bow.from.measure === measure && bow.to && bow.to.measure > to.measure && bow.to.measure <= measure + 3) to = { system: this.systemOf(bow.to.measure), x: this.edges(bow.to.measure)[1], measure: bow.to.measure };
    return { from: { system, x: a }, to };
  }
  private printedLine(line: number) { const part = this.comparison.lines[this.shown.lines[line].part]?.part, nth = line - this.shown.lines.findIndex((l) => l.part === this.shown.lines[line].part); return Math.max(0, this.notes.lines.findIndex((l) => l.part === part) + nth); }
  /** "2 eighths missing". */
  offBy(ticks: number): string {
    const size = Math.abs(ticks), length = ['4', '8', '16', '32'].find((l) => size % ticksOf(l) === 0), n = length ? size / ticksOf(length) : 1;
    return tr(ticks > 0 ? 'surplusLength' : n > 1 ? 'missingLengths' : 'missingLength', { x: length ? `${n} ${lengthName(length, n)}` : tr('somethingLong') });
  }

  /* ---------------------------------------------------------------- going about */

  isOpen(i: number) { return !this.edits.isSettled(this.stops[i].measure); }
  get openStops() { return this.stops.flatMap((_, i) => (this.isOpen(i) ? [i] : [])); }
  /** The line a place is about; parts: one of several it is about. */
  lineFor(i: number) {
    const { measure, parts } = this.stops[i], rows = this.rows[this.systemOf(measure)].flatMap((r) => r.lines), sings = (l: number) => this.voices(l, measure).some((w) => this.edits.show(w).some((n) => !n.rest));
    const own = this.notes.lines.flatMap((l, line) => (!parts || parts.includes(l.part) ? [line] : []));
    return own.find((l) => (this.divided || rows.includes(l)) && sings(l)) ?? own[0] ?? 0;
  }
  /** Large: a place worth a look, or any measure of a line. */
  go(i: number, line = this.lineFor(i)) { this.show({ band: true, stop: i, measure: this.stops[i].measure, line }); }
  enter(line: number, measure: number) {
    const part = this.notes.lines[line].part, here = this.stops.flatMap((s, n) => (s.measure === measure && (!s.parts || s.parts.includes(part)) ? [n] : []));
    this.show({ band: true, stop: here.find((n) => this.isOpen(n)) ?? here[0] ?? -1, measure, line });
  }
  private show(to: Partial<Look>) {
    if (!this.look.band) this.scrolled = this.stage.scrollTop;
    this.player.pause();
    this.resting = '';
    this.stage.querySelectorAll('.tx-now').forEach((n) => n.removeAttribute('data-on'));
    this.band.stop();
    const again = this.look.band && to.line === this.look.line;
    Object.assign(this.look, { picked: null, bow: null, draw: null, group: [], many: false }, to);
    this.base = this.edits.steps;
    this.accepted = false;
    this.player.mix();
    // The panel first: how much room it leaves decides how large the notes are.
    this.render();
    if (again && this.span === null) this.mark(); else this.draw();
    if (this.look.band) this.band.bring(this.look.measure, again);
    this.stage.focus({ preventScroll: true });
  }
  /** The place before or after where one is, looked at or not. */
  stopBeside(by: 1 | -1): number | undefined {
    const { stop, measure } = this.look;
    if (stop >= 0) return this.stops[stop + by] && stop + by;
    const i = by > 0 ? this.stops.findIndex((s) => s.measure > measure) : this.stops.findLastIndex((s) => s.measure < measure);
    return i < 0 ? undefined : i;
  }
  /** On to the next place still open; none left: back, where the song can be taken. */
  next(from = this.look.stop) {
    const open = this.openStops, to = open.find((i) => i > from) ?? open[0];
    if (to === undefined) this.leave();
    else this.go(to);
  }
  leave() {
    const { measure } = this.look;
    this.show({ band: false, stop: -1 });
    this.stage.scrollTo({ top: this.scrolled });
    const section = this.stage.querySelector<HTMLElement>(`[data-system="${this.systemOf(measure)}"]`);
    if (section && (section.offsetTop + section.offsetHeight < this.stage.scrollTop || section.offsetTop > this.stage.scrollTop + this.stage.clientHeight)) this.stage.scrollTo({ top: section.offsetTop - 16 });
  }
  /** To the voice above or below, at the same measure. */
  turn(by: number) {
    const lines = [...new Set(this.rows.flat().flatMap((r) => (this.divided ? r.lines.map((l) => this.printedLine(l)) : r.lines)))].sort((a, b) => a - b), to = lines[lines.indexOf(this.look.line) + by];
    if (to === undefined) return;
    const { left } = { left: this.stage.scrollLeft }, { measure } = this.look, stop = this.stops[this.look.stop], stays = stop && (!stop.parts || stop.parts.includes(this.notes.lines[to].part));
    this.show({ line: to, measure, stop: stays ? this.look.stop : -1 });
    if (!stays) this.stage.scrollLeft = left;
  }
  lay(arrangement: Arrangement) { this.arrangement = arrangement; this.draw(); this.render(); }

  /* ---------------------------------------------------------------- picking */

  /** aloud: one hears what one picked. */
  pick(picked: Picked | null, aloud = false) {
    const { look } = this;
    if (!picked && !look.picked && !look.bow) return;
    Object.assign(look, { picked, bow: null, draw: null, group: [], many: false });
    this.accepted = false;
    if (picked) { look.measure = picked.measure; if (aloud) this.tone(); }
    this.mark();
    this.render();
  }
  /** Several notes at once; the first is the one that sounds. */
  select(spots: Spot[], far = spots.at(-1) ?? null) {
    if (spots.length < 2) { this.pick(spots[0] ? { ...spots[0], head: 0 } : null, true); return; }
    this.far = far;
    this.accepted = false;
    const { picked } = this.look, keep = picked && spots.some((s) => spotKey(s) === spotKey(picked));
    Object.assign(this.look, { picked: keep ? picked : { ...spots[0], head: 0 }, bow: null, draw: null, group: spots, many: false });
    this.look.measure = this.look.picked!.measure;
    this.mark();
    this.render();
  }
  /** The end of the group that moves when it is made larger or smaller. */
  private far: Spot | null = null;
  /** Everything of this voice from the picked note to this one. */
  extendTo(spot: Spot) {
    const p = this.look.picked;
    if (!p) return;
    const own = this.places(this.look.line).map((x) => x.spot).filter((s) => s.voice === p.voice), at = (s: Spot) => own.findIndex((x) => spotKey(x) === spotKey(s)), [a, b] = [at(p), at(spot)];
    if (a < 0 || b < 0) return;
    this.select(own.slice(Math.min(a, b), Math.max(a, b) + 1), spot);
  }
  private stretch(by: number) {
    const { picked, group } = this.look, to = picked && this.beside(group.length && this.far ? this.far : picked, by);
    if (!to) return;
    this.extendTo(to);
    this.band.reach(to);
  }
  wholeMeasure() { const p = this.look.picked; if (p) this.select(this.edits.show(p).map((_, event) => ({ measure: p.measure, part: p.part, staff: p.staff, voice: p.voice, event }))); }
  /** Asks for the other end of a group. */
  gather(on: boolean) { this.look.many = on; this.mark(); this.render(); }
  /** What is picked, one note or several, as it reads now. */
  get chosen(): Shown[] { const { picked, group } = this.look; return (group.length ? group : picked ? [picked] : []).map((s) => this.edits.show(s)[s.event]).filter(Boolean); }
  private pickFirst() { const w = this.voices(this.look.line, this.look.measure)[0]; if (w) this.pick({ ...w, event: 0, head: 0 }, true); }
  /** What is picked, as it reads now. */
  get note() { const p = this.look.picked; return p ? this.edits.show(p)[p.event] : undefined; }
  private tone() { const n = this.note, p = this.look.picked; if (n && p && !n.rest && !n.drum) this.player.tone(n.pitches[p.head]); }
  /** The note beside, over the barline too; sung: neither a rest nor one that only holds the last. */
  beside(from: Spot, by: number, sung = false): Spot | null {
    let at: Spot | null = from;
    for (;;) {
      const event: number = at.event + by, here = this.edits.show(at);
      if (here[event]) at = { ...at, event };
      else {
        const measure: number = at.measure + by, there: Where[] = this.voices(this.lineOfSpot(at), measure), w = there.find((v) => v.voice === at!.voice) ?? there[0];
        if (!w) { if (this.measures[measure]) { at = { ...at, measure, event: by > 0 ? -1 : 0 }; if (!this.edits.show(at).length) continue; } return null; }
        at = { ...w, event: by > 0 ? 0 : this.edits.show(w).length - 1 };
      }
      if (!sung || (!this.edits.show(at)[at.event]?.rest && !this.edits.bowsOn(at).some((b) => b.tie && b.to && spotKey(b.to) === spotKey(at!)))) return at;
    }
  }
  walk(by: number) {
    const p = this.look.picked, to = p && this.beside(p, by);
    if (!p || !to) return;
    this.pick({ ...to, head: Math.min(p.head, Math.max(0, this.edits.show(to)[to.event].pitches.length - 1)) }, true);
    this.band.reach(to);
  }

  /* ---------------------------------------------------------------- changing */

  /** Something that can be changed is changed, said and drawn. key: the same thing once more counts as one step. */
  private act(text: string, run: () => unknown, key = '', was?: string, by?: number): boolean {
    const { edits } = this, steps = edits.steps;
    if (!run() || edits.steps === steps) return false;
    const last = this.said.at(-1);
    if (key && last?.key === key && last.steps === steps && steps > this.base) { edits.join(steps - 1); last.text = text; }
    else this.said.push({ steps: edits.steps, text, key, was, by });
    this.accepted = false;
    this.after();
    return true;
  }
  private after() {
    const { look, edits } = this, p = look.picked;
    if (p) {
      const notes = edits.show(p), event = Math.min(p.event, notes.length - 1);
      look.picked = event < 0 ? null : { ...p, event, head: Math.min(p.head, Math.max(0, notes[event].pitches.length - 1)) };
    }
    look.group = look.group.filter((s) => s.event < edits.show(s).length);
    if (!look.picked || look.group.length < 2) look.group = [];
    if (look.bow) look.bow = edits.bowAt(look.bow.from, look.bow.to) ?? null;
    this.options.onEdit(edits.edits);
    clearTimeout(this.refreshing);
    this.refreshing = window.setTimeout(() => this.player.refresh(), 150);
    void this.redraw();
    this.render();
  }
  undo() {
    if (!this.edits.canUndo) return;
    this.band.stop(false);
    this.edits.undo();
    while (this.said.length && this.said[this.said.length - 1].steps > this.edits.steps) this.said.pop();
    this.base = Math.min(this.base, this.edits.steps);
    Object.assign(this.look, { bow: null, draw: null });
    this.accepted = false;
    this.after();
    this.mark();
  }
  /** What was changed since one last said that it is right. */
  get fresh(): string[] { return this.said.filter((s) => s.steps > this.base).map((s) => s.text); }
  /** Measures that do not add up, those of the shown line first. */
  get wrong() { const here = (w: Where) => (this.lineOfSpot(w) === this.look.line ? 0 : 1); return [...this.edits.open].sort((a, b) => here(a) - here(b)); }
  /** Yes, this is right: a place in question is settled with it, and it goes on to the next. */
  accept() {
    if (this.wrong.length) return;
    const { look } = this, changed = this.fresh.length > 0;
    if (look.stop >= 0) {
      if (this.isOpen(look.stop)) { this.edits.settle(this.stops[look.stop].measure, true); this.options.onEdit(this.edits.edits); }
      this.next();
      return;
    }
    this.base = this.edits.steps;
    Object.assign(look, { picked: null, bow: null, draw: null, group: [], many: false });
    this.accepted = changed;
    this.mark();
    this.render();
  }

  move(by: number) { if (this.look.group.length) this.shift(by); else this.pitched((p) => this.edits.move(p, p.event, p.head, by)); }
  /** Whether a sign stands before the picked note. */
  get signed() { const p = this.look.picked; return !!p && this.edits.hasSign(p, p.event, p.head); }
  /** Puts a sign before the note; the one that is there already is taken away. */
  sign(alter: number) {
    const p = this.look.picked, pitch = p && this.note?.pitches[p.head];
    if (!pitch || this.look.group.length) return;
    this.pitched((x) => (this.signed && parsePitch(pitch).alter === alter ? this.edits.plain(x, x.event, x.head) : this.edits.sign(x, x.event, x.head, alter)));
  }
  /** Moves a group. However often it is moved, it is one change, and back where it was it is none. */
  private shift(by: number) {
    const { edits } = this, { group } = this.look, key = 'group' + group.map(spotKey).join(), last = this.said.at(-1), on = last?.key === key && last.steps === edits.steps && last.steps > this.base ? last : null, total = (on?.by ?? 0) + by;
    const move = (steps: number) => this.act(this.movedBy(steps), () => edits.moveAll(group, steps), key, undefined, steps);
    if (on) { edits.undo(); this.said.pop(); }
    if (!total) { this.after(); this.mark(); }
    else if (!move(total) && on) move(on.by!);
    this.tone();
  }
  private movedBy(steps: number) {
    const n = this.chosen.filter((x) => !x.rest).length, far = Math.abs(steps), whole = far % 7 === 0;
    return tr(steps > 0 ? 'groupUp' : 'groupDown', { n, x: whole ? tr(far === 7 ? 'octaveOne' : 'octaves', { n: far / 7 }) : tr(far === 1 ? 'stepOne' : 'steps', { n: far }) });
  }
  private pitched(run: (p: Picked) => boolean) {
    const p = this.look.picked, before = p && this.edits.show(p)[p.event];
    if (!p || !before || before.rest || before.drum) return;
    const key = 'pitch' + spotKey(p), last = this.said.at(-1), was = last?.key === key && last.steps > this.base && last.was ? last.was : before.pitches[p.head], steps = this.edits.steps;
    if (!run(p)) return;
    // In a chord the changed head can come to stand elsewhere.
    const now = this.edits.show(p)[p.event].pitches, at = now.findIndex((x) => !before.pitches.includes(x)), pitch = now[at] ?? before.pitches[p.head];
    if (at >= 0) this.look.picked = { ...p, head: at };
    this.edits.undo();
    if (pitch === was && last?.key === key && last.steps === steps) { this.undo(); this.look.picked = { ...p, head: Math.max(0, this.edits.show(p)[p.event].pitches.indexOf(was)) }; this.mark(); }
    else this.act(tr('pitchNow', { a: spokenPitch(was), b: spokenPitch(pitch) }), () => run(p), key, was);
    this.tone();
  }
  private called(at: Spot) { const n = this.edits.show(at)[at.event]; return n.rest ? tr('rest') : n.drum || !n.pitches.length ? tr('note') : spokenPitch(n.pitches[n.pitches.length - 1]); }
  setLength(length: string) {
    const p = this.look.picked, { group } = this.look;
    if (group.length) this.act(tr('lengthsNow', { n: group.length, b: lengthName(length) }), () => this.edits.setLengths(group, length), 'lengths' + group.map(spotKey).join());
    else if (p) this.act(tr('lengthNow', { a: this.called(p), b: lengthName(length) }), () => this.edits.setLength(p, p.event, length), 'length' + spotKey(p));
  }
  dot() {
    const all = new Set(this.chosen.map((n) => n.length ?? '')), [length = ''] = all;
    if (all.size === 1 && length && !length.endsWith('t') && !length.startsWith('64')) this.setLength(length.endsWith('.') ? length.slice(0, -1) : length + '.');
  }
  mend(w: Where, event: number, m: Mend) {
    const text = m.kind === 'note' ? tr('noteAdded') : tr('measureChanged', { n: this.number(w.measure) });
    if (!this.act(text, () => (this.edits.mend(w, event, m), true))) return;
    // The new note is the one to put right next.
    if (m.kind === 'note') Object.assign(this.look, { picked: { ...w, event: event + 1, head: 0 }, bow: null });
    this.mark();
    this.render();
    this.tone();
  }
  toggleRest() {
    const p = this.look.picked, was = p && this.called(p), { group } = this.look;
    if (!p) return;
    if (group.length) { this.act(tr('groupRests', { n: group.length }), () => this.edits.removeAll(group, true)); return; }
    this.act(tr(this.note!.rest ? 'isNoteNow' : 'isRestNow', { a: was! }), () => this.edits.toggleRest(p, p.event));
    this.tone();
  }
  addNote(before: boolean) {
    const p = this.look.picked;
    if (!p || !this.act(tr('noteAdded'), () => this.edits.add(p, p.event, before))) return;
    this.look.picked = { ...p, event: p.event + (before ? 0 : 1), head: 0 };
    this.mark();
    this.render();
    this.tone();
  }
  removeNote() {
    const p = this.look.picked, { group } = this.look;
    if (group.length) { this.look.group = []; if (!this.act(tr('groupGone', { n: group.length }), () => this.edits.removeAll(group, false))) this.look.group = group; else this.mark(); return; }
    if (p) this.act(tr('noteGone', { a: this.called(p) }), () => this.edits.remove(p, p.event, p.head));
  }
  word(at: Spot, verse: string, text: string) {
    const word = text.trim();
    this.act(word ? tr('wordNow', { w: word }) : tr('wordGone'), () => this.edits.setWord(at, at.event, verse, text));
  }
  take(part: number, reading: Reading | null) {
    const { measure } = this.stops[this.look.stop];
    this.look.picked = null;
    this.act(tr('readingTaken'), () => (this.edits.take(measure, part, reading), true), 'reading' + measure + '|' + part);
  }

  /**
   * The keys of a notation program in a field for a syllable: space goes on to the next note, a hyphen goes on within
   * the word, an underscore holds the syllable over the next note.
   */
  syllables(input: HTMLInputElement, at: { spot: () => Spot | null; verse: string; held?: boolean; go: (to: Spot | null, held: boolean) => void }) {
    let typed = false;
    const keep = (text: string) => { const spot = at.spot(); input.value = text; if (spot) this.word(spot, at.verse, text); };
    const on = (by: number, held = false) => { const spot = at.spot(); at.go(spot && this.beside(spot, by, true), held); };
    input.addEventListener('beforeinput', (event) => {
      if (event.isComposing || !event.data || !/^[ _-]$/.test(event.data)) { typed = true; return; }
      event.preventDefault();
      const base = input.value.replace(/[-_]+$/, ''), sign = event.data;
      if (sign === ' ') keep(input.value);
      else if (sign === '-') { if (base) keep(base + '-'); }
      // Pressed again on the note it went on to: that one is held as well and says nothing of its own.
      else if (at.held && !typed) keep('');
      else if (base) keep(base + '_');
      on(1, sign === '_');
    });
    input.addEventListener('keydown', (event) => {
      event.stopPropagation();
      if (event.key === 'Enter') { keep(input.value); at.go(null, false); }
      else if (event.key === 'Tab') { keep(input.value); on(event.shiftKey ? -1 : 1); }
      else if (event.key === 'Backspace' && !input.value) on(-1);
      else if (event.key === 'Escape') { const spot = at.spot(); input.value = (spot && this.edits.show(spot)[spot.event].words.get(at.verse)) ?? ''; at.go(null, false); }
      else return;
      event.preventDefault();
    });
  }
  typeAt(spot: Spot, verse: string) { this.band.type(spot, verse); }

  /* ---------------------------------------------------------------- bows */

  pickBow(bow: Bow | null) {
    Object.assign(this.look, { bow, picked: null, draw: null, group: [], many: false });
    this.accepted = false;
    if (bow) this.look.measure = bow.from.measure;
    this.mark();
    this.render();
  }
  /** from: the note it begins on, if one is picked already. */
  startBow(from: Spot | null = null, instead?: Bow, asks: Draw['asks'] = from ? 'to' : 'from') {
    if (from && this.edits.show(from)[from.event]?.rest) return;
    Object.assign(this.look, { picked: null, bow: null, group: [], many: false, draw: { asks, from: instead ? instead.from : from, to: instead?.to ?? null, instead } });
    this.accepted = false;
    this.mark();
    this.render();
  }
  stopDrawing() { const { draw } = this.look; this.look.draw = null; this.pickBow(draw?.instead ?? null); }
  /** Whether the bow that is being drawn can begin or end here. */
  canAim(spot: Spot): boolean {
    const d = this.look.draw;
    if (!d || this.edits.show(spot)[spot.event]?.rest) return false;
    return d.asks === 'to' ? this.edits.canBow(d.from!, spot) : !d.instead || (d.to ? this.edits.canBow(spot, d.to) : this.edits.canBow(spot, null));
  }
  aim(spot: Spot | null) {
    const d = this.look.draw;
    if (!d) return;
    if (d.asks === 'from' && !d.instead) { this.startBow(spot); this.sing([spot]); return; }
    if (d.asks === 'from') this.bow(spot!, d.to, d.instead); else this.bow(d.from!, spot, d.instead);
  }
  /** Whether the bow that is being drawn may run over the last edge. */
  get overEdge() { const d = this.look.draw; return !!d && d.asks === 'to' && !!d.from && this.edits.canBow(d.from, null); }
  bow(from: Spot, to: Spot | null, instead?: Bow) {
    const { edits, look } = this;
    look.draw = null;
    let made: Bow | null = null;
    if (!edits.canBow(from, to) || edits.bowAt(from, to)) { this.pickBow(edits.bowAt(from, to) ?? instead ?? null); return; }
    // Which of the two it is shows only once it is there.
    made = edits.bow(from, to, instead);
    edits.undo();
    this.act(tr(instead ? 'bowMoved' : made?.tie ? 'tieAdded' : 'slurAdded'), () => (made = edits.bow(from, to, instead)));
    this.pickBow(made);
    this.sing([from, to]);
  }
  /** Over the picked group, from its first to its last note. */
  bowOver() { const sung = this.look.group.filter((s) => !this.edits.show(s)[s.event].rest), to = sung.at(-1); if (sung.length > 1 && to) this.bow(sung[0], to); }
  removeBow() { const b = this.look.bow; if (b) this.act(tr(b.tie ? 'tieGone' : 'slurGone'), () => (this.edits.removeBow(b), true)); }
  private sing(spots: (Spot | null)[]) { spots.forEach((s, i) => { const n = s && this.edits.show(s)[s.event]; if (n && !n.rest && !n.drum) window.setTimeout(() => this.player.tone(n.pitches[n.pitches.length - 1]), i * 400); }); }

  /* ---------------------------------------------------------------- listening */

  /** Which printed parts are heard; null: all. */
  private get heard(): number[] | null {
    if (this.look.band) return this.alone ? [this.notes.lines[this.look.line].part] : null;
    return this.solo === null ? null : [this.solo];
  }
  /** One voice alone; the same one again: everyone. */
  soloVoice(part: number) {
    this.solo = this.solo === part ? null : part;
    this.voicesChanged();
  }
  private voicesChanged() { this.player.mix(); this.mark(); this.render(); }
  /** A repeated measure is printed once: the time it is sung that comes first from here on. */
  private timeOf(printed: number) { return Math.max(0, this.options.sung.indexOf(printed)); }
  start() {
    const { measure, line, stop } = this.look, here = [measure, line, stop].join();
    if (this.player.isPlaying()) { this.player.pause(true); this.resting = here; return; }
    if (!this.look.band) { this.player.play(); return; }
    const s = this.span, from = this.timeOf(s ? this.stops[stop].measure : measure), goesOn = this.resting === here;
    this.resting = '';
    this.player.play(goesOn ? undefined : from, s ? from + s.to.measure - this.stops[stop].measure + 1 : undefined);
  }

  /* ---------------------------------------------------------------- drawing */

  render() {
    this.panel.render();
    this.head();
    const { look } = this;
    const name = look.band ? this.nameOf(look.line) : this.solo === null ? null : this.partName(this.solo);
    this.player.show({ voice: name !== null && phone() ? shortName(name) : name, alone: look.band ? this.alone : true, band: look.band }, look.band ? tr('measure', { n: this.number(look.measure) }) : this.titleOf(this.here));
  }
  private head() {
    const r = scanCompareRecipe(), { look } = this, focused = document.activeElement, was = focused && this.bar.contains(focused) ? (focused as HTMLElement).dataset.do : undefined;
    const button = (name: string, b: HTMLButtonElement) => { b.dataset.do = name; return b; };
    const undo = button('undo', createButton({ text: '', variant: 'scan-quiet', disabled: !this.edits.canUndo, onClick: () => this.undo(), attrs: { 'aria-label': tr('undo'), title: tr('undo') } }));
    const brief = el('span', r.brief);
    brief.append(sign('undo'));
    undo.append(el('span', r.long, tr('undo')), brief);
    add(undo, r.undo);
    this.root.dataset.view = this.bar.dataset.view = look.band ? 'band' : 'over';
    if (look.band) {
      const back = button('back', createButton({ text: '', variant: 'scan-key', onClick: () => this.leave() })), arrow = (name: string, label: string, by: number) => {
        const lines = [...new Set(this.rows.flat().flatMap((row) => (this.divided ? row.lines.map((l) => this.printedLine(l)) : row.lines)))].sort((a, b) => a - b);
        const b = createButton({ text: '', variant: 'scan-key', disabled: lines[lines.indexOf(look.line) + by] === undefined, onClick: () => this.turn(by), attrs: { 'aria-label': label, title: label } });
        b.append(sign(by < 0 ? 'chevronUp' : 'chevronDown'));
        return button(name, b);
      };
      back.append(sign('back'), el('span', r.long, tr('backToOverview')), el('span', r.brief, tr('overview')));
      back.setAttribute('aria-label', tr('backToOverview'));
      const voice = el('span', r.voice);
      voice.append(el('span', r.long, this.nameOf(look.line)), el('span', r.brief, shortName(this.nameOf(look.line))));
      voice.style.setProperty('--tx-voice', this.color(this.notes.lines[look.line].part));
      this.bar.replaceChildren(back, arrow('above', tr('voiceAbove'), -1), arrow('below', tr('voiceBelow'), 1), voice, el('span', r.where, tr('measure', { n: this.number(look.measure) })), undo);
    } else {
      const heads = el('div', r.heads);
      heads.append(el('span', '', tr('voices')), ...(this.arrangement === 'beside' ? [el('span', '', tr('originalHead'))] : []));
      const last = el('span', r.last, this.arrangement === 'beside' ? tr('readHead') : '');
      last.append(undo);
      heads.append(last);
      this.bar.replaceChildren(heads);
    }
    if (was) this.bar.querySelector<HTMLElement>(`[data-do="${was}"]`)?.focus();
  }

  private draw() {
    this.watcher?.disconnect();
    this.near.clear();
    this.strips.forEach((s) => { s.canvas.width = 0; });
    this.strips.length = 0;
    this.stage.dataset.view = this.look.band ? 'band' : this.arrangement;
    const glyphs = this.glyphs();
    add(glyphs, scanCompareRecipe().glyphs);
    glyphs.setAttribute('aria-hidden', 'true');
    this.stage.replaceChildren(glyphs);
    if (this.look.band) {
      if (this.divided) glyphs.firstElementChild!.replaceWith(safeSvg(`<svg xmlns="http://www.w3.org/2000/svg"><defs>${this.notes.glyphs}</defs></svg>`).firstElementChild!);
      this.band.draw();
    } else {
      // One scale for all systems, so that signs are as large everywhere; only clearly shorter ones end earlier.
      const common = median(this.systems.map((s) => sum(s.widths)));
      this.systems.forEach((_, i) => this.stage.append(this.section(i, common)));
      this.spread(this.stage);
    }
    this.size = `${this.stage.clientWidth} ${phone() ? '' : this.stage.clientHeight}`;
    this.mark();
    this.watcher = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        const i = Number((entry.target as HTMLElement).dataset.system);
        if (entry.isIntersecting) this.near.add(i);
        else { this.near.delete(i); this.release(i); }
      }
      void this.develop();
    }, { root: this.stage, rootMargin: this.look.band ? '0px 60%' : '60% 0px' });
    this.stage.querySelectorAll('[data-system]').forEach((s) => this.watcher!.observe(s));
  }

  private section(i: number, common: number) {
    const r = scanCompareRecipe(), system = this.systems[i], rows = this.rows[i], total = sum(system.widths), n = system.numbers.length, { from, to } = this.reach(i);
    const section = el('section', r.system), head = el('h3', r.head, n > 1 ? tr('measures', { n: system.numbers[0], m: system.numbers[n - 1] }) : tr('measure', { n: system.numbers[0] }));
    section.dataset.system = String(i);
    // Which page a sheet comes from; with one page there is nothing to say.
    if (system.page && this.systems.some((s) => s.page && s.page !== system.page)) head.append(el('span', r.from, tr('page', { n: system.page })));
    section.append(head);
    if (!system.page) section.append(el('p', r.note, tr('notOnPage')));
    section.style.setProperty('--tx-share', String(Math.min(1, total > common * 0.8 ? 1 : total / common)));
    rows.forEach((row, nth) => {
      const pair = el('div', r.pair), photo = el('div', r.photo), ours = el('div', r.ours), voices = el('div', r.voices);
      pair.dataset.part = String(row.part);
      pair.dataset.row = String(nth);
      pair.style.setProperty('--tx-voice', this.color(row.part));
      for (const [part, name] of this.partsIn(row)) {
        const b = createButton({ text: '', variant: 'scan-voice', onClick: () => this.soloVoice(part) });
        b.dataset.voice = String(part);
        b.style.setProperty('--tx-voice', this.color(part));
        b.append(el('span', r.long, name), el('span', r.brief, shortName(name)));
        voices.append(b);
      }
      const { up, down } = row.band;
      if (row.staff !== null) {
        const canvas = el('canvas', r.canvas);
        canvas.setAttribute('role', 'img');
        canvas.setAttribute('aria-label', `${tr('originalHead')}, ${head.firstChild!.textContent}`);
        canvas.style.aspectRatio = String((to - from) / (up + down));
        photo.append(canvas, safeSvg(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="${this.box({ from, to }, up, up + down)}">${this.cells(i, row, 0, 0)}</svg>`));
        this.name(photo.lastElementChild!, i);
        this.strips.push({ canvas, system: i, staff: row.staff, band: row.band, from, to, done: false });
      }
      ours.append(this.ours(i, row));
      pair.append(voices, photo, ours);
      section.append(pair);
    });
    return section;
  }
  /** Which printed parts stand in a row, each once. */
  private partsIn(row: Row) {
    return new Map(row.lines.map((line) => { const l = this.shown.lines[line], part = this.divided ? this.comparison.lines[l.part]?.part ?? l.part : l.part; return [part, this.partName(part)] as const; }));
  }
  private partName(part: number) { return this.notes.lines.find((x) => x.part === part)?.name || `${tr('voice')} ${part + 1}`; }
  /** How far below its middle line the words of a line reach. */
  depth(system: number, line: number, notes = this.notes) { return Math.max(0, ...notes.systems[system][line].flatMap((m) => [...m.matchAll(/class="tx-syllable[^"]*"[^>]* y="([\d.]+)"/g)].map((v) => Number(v[1]) / SPACE + 0.2))); }
  /** One line of a system: staff lines, barlines and notes. */
  staffLine(system: number, line: number, notes = this.notes, dim: (measure: number) => boolean = () => false): string {
    const { widths, numbers } = this.systems[system], total = sum(widths), { ruled } = notes.lines[line], half = (ruled - 1) / 2;
    let x = 0;
    const bars = [0, ...widths.map((w) => (x += w))].map((b) => `<path class="tx-barline" d="M${(b * SPACE).toFixed(1)} ${-2 * SPACE}V${2 * SPACE}"/>`).join('');
    return Array.from({ length: ruled }, (_, q) => `<path class="tx-rule" d="M0 ${(q - half) * SPACE}H${total * SPACE}"/>`).join('') + bars + numbers.map((_, m) => `<g class="tx-ours${dim(m) ? ' tx-alike' : ''}">${notes.systems[system][line][m]}</g>`).join('');
  }
  /** Our side of one row. */
  private ours(i: number, row: Row): SVGSVGElement {
    const { up, down } = row.band, { from, to } = this.reach(i), start = this.firstOf(i);
    // Lines that share a printed staff stand below each other; one alone stays level with the photo.
    let y = 0;
    const lines = row.lines.map((line, k) => {
      const own = y, room = Math.max(row.lines.length > 1 ? LINE.down - 2 : down, this.depth(i, line, this.shown));
      y += room + (k < row.lines.length - 1 ? LINE.up : 0);
      return { line, y: own };
    });
    const drawn = lines.map(({ line, y: at }) => {
      const { part, name } = this.shown.lines[line], printed = this.divided ? this.comparison.lines[part]?.part ?? part : part;
      const alike = (m: number) => this.divided && !!this.comparison.lines[part]?.extra && this.shown.written[line][start + m] === this.shown.written[this.mainOf(line)][start + m];
      const label = lines.length > 1 ? `<text class="tx-line-name" x="0" y="${-3.4 * SPACE}">${name.replace(/&/g, '&amp;').replace(/</g, '&lt;')}</text>` : '';
      return `<g class="tx-line tx-line-${line} tx-part-${printed}" transform="translate(0 ${(at * SPACE).toFixed(1)})">${this.staffLine(i, line, this.shown, alike)}${this.divided ? '' : this.openBows(i, line)}${label}</g>`;
    }).join('');
    const svg = safeSvg(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="${this.box({ from, to }, up, up + y)}">${drawn}${this.cells(i, row, y - down, lines[lines.length - 1].y)}</svg>`);
    this.name(svg, i);
    return svg;
  }
  /** A bow that runs over the last edge: the engraver draws only those with two ends. */
  private openBows(system: number, line: number): string {
    if (system !== this.systems.length - 1) return '';
    const { part } = this.notes.lines[line], staff = this.staffOf(line), end = this.reach(system).to * SPACE;
    return this.edits.bows(part).filter((b) => !b.to && b.from.staff === staff).map((b) => {
      const at = this.places(line).find((p) => spotKey(p.spot) === spotKey(b.from));
      if (!at) return '';
      const below = bowBelow(this.sideOf(b.from), b.tie, [at]), y = below ? Math.max(...at.ys) : Math.min(...at.ys);
      return `<g class="tx-ours"><path class="tx-curve" d="${curve(at.x, y, end, y, [], below)}"/></g>`;
    }).join('');
  }

  /** What lies over both sides alike: a frame per measure and the light on what sounds. more: extra room below; last: how far down the last line stands. */
  private cells(i: number, row: Row, more: number, last: number) {
    const system = this.systems[i], first = this.firstOf(i), up = Math.min(4.2, row.band.up - 0.2), high = ((up + Math.min(4.2, row.band.down) + last) * SPACE).toFixed(1);
    let x = 0;
    return system.widths.map((w, m) => {
      const left = x;
      x += w;
      const stop = this.stops.find((s) => s.measure === first + m), doubt = stop && (!stop.parts || stop.parts.some((p) => this.partsIn(row).has(p))), at = (left * SPACE + 2).toFixed(1), wide = (w * SPACE - 4).toFixed(1), top = (-up * SPACE).toFixed(1);
      return (doubt ? `<rect class="tx-doubt" x="${at}" y="${top}" width="${wide}" height="${high}" rx="6"/><path class="tx-tick" d="M${(x * SPACE - 21).toFixed(1)} ${(-up * SPACE + 11).toFixed(1)}l4 4l8 -9"/>` : '')
        + `<rect class="tx-doubt tx-wrong tx-gone" x="${at}" y="${top}" width="${wide}" height="${high}" rx="6"/>`
        + `<rect class="tx-cell" x="${at}" y="${(-row.band.up * SPACE).toFixed(1)}" width="${wide}" height="${((row.band.up + row.band.down + more) * SPACE).toFixed(1)}" rx="6"/>`;
    }).join('') + `<path class="tx-now" d="M0 ${-4 * SPACE}V${((4 + last) * SPACE).toFixed(1)}"/>`;
  }
  /** Which printed measure a frame stands for; added here, since only drawing passes the filter for SVG. */
  private name(svg: Element, i: number) {
    let measure = this.firstOf(i);
    svg.setAttribute('aria-hidden', 'true');
    for (const e of svg.querySelectorAll<SVGElement>('.tx-doubt,.tx-tick,.tx-cell')) { e.dataset.measure = String(measure); if (e.matches('.tx-cell')) measure++; }
  }

  /** Syllables beside each other instead of over each other. */
  spread(within: Element) {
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

  /** What is picked, what sounds, what was looked at and what does not add up. */
  mark() {
    if (!this.shown) return;
    if (this.look.band) this.band.mark();
    else {
      const lit = this.playing?.measure, wrong = this.edits.open;
      for (const pair of this.stage.querySelectorAll<HTMLElement>('[data-part]')) {
        const row = this.rows[Number(pair.closest<HTMLElement>('[data-system]')!.dataset.system)][Number(pair.dataset.row)], parts = [...this.partsIn(row).keys()];
        for (const cell of pair.querySelectorAll<SVGElement>('.tx-cell')) cell.classList.toggle('tx-lit', lit !== undefined && cell.dataset.measure === String(lit) && (!this.playing?.parts || parts.some((p) => this.playing!.parts!.includes(p))));
        for (const e of pair.querySelectorAll<SVGElement>('.tx-doubt,.tx-tick')) {
          const m = Number(e.dataset.measure), off = wrong.some((w) => w.measure === m && row.lines.includes(this.lineOfSpot(w)));
          if (e.matches('.tx-wrong')) e.classList.toggle('tx-gone', !off);
          else e.toggleAttribute('data-settled', this.edits.isSettled(m));
        }
        pair.toggleAttribute('data-off', this.solo !== null && !parts.includes(this.solo));
        for (const b of pair.querySelectorAll<HTMLButtonElement>('[data-voice]')) {
          const part = Number(b.dataset.voice), on = this.solo === null || this.solo === part, label = tr('onlyVoice', { v: this.partName(part) });
          updateButton(b, { pressed: this.solo === part, attrs: { 'aria-label': label, title: this.solo === part ? tr('allVoices') : label } });
          b.toggleAttribute('data-mute', !on);
          b.querySelector('svg')?.remove();
          b.prepend(document.createRange().createContextualFragment(icon(on ? 'sound' : 'soundOff')));
          pair.querySelectorAll(`.tx-part-${part}`).forEach((g) => g.classList.toggle('tx-mute', !on));
        }
      }
    }
    this.stage.querySelectorAll('.tx-picked').forEach((n) => n.classList.remove('tx-picked'));
    const p = this.look.picked, { group } = this.look;
    if (this.look.band && p) for (const id of group.length ? group.flatMap((s) => this.drawn(s)) : [this.drawn(p)[p.head]]) if (id) this.stage.querySelector('.tx-' + id)?.classList.add('tx-picked');
  }
  /** The printed measure that was heard last. */
  private here = 0;
  private titleOf(printed: number | null) { return tr('measure', { n: this.number(printed ?? 0) }); }
  /** What sounds: a printed measure (from 0) and the beat in it (quarters); null: nothing. */
  private sound(measure: number | null, beat: number, length: number, state: 'runs' | 'rests' | 'over') {
    const before = this.playing?.measure, at = measure === null ? undefined : this.measures[measure];
    if (at) this.here = measure!;
    this.playing = state === 'runs' && at ? { measure: measure!, parts: this.heard } : null;
    if (before !== this.playing?.measure && !this.look.band) this.mark();
    if (state === 'over' || !at) { this.stage.querySelectorAll('.tx-now').forEach((n) => n.removeAttribute('data-on')); return; }
    const s = this.systems[at.system], x = (sum(s.widths.slice(0, at.at)) + placeOfBeat(s, at.at, beat, length) * s.widths[at.at]) * SPACE;
    for (const now of this.stage.querySelectorAll<SVGElement>('.tx-now')) {
      const here = Number(now.closest<HTMLElement>('[data-system]')!.dataset.system) === at.system;
      now.toggleAttribute('data-on', here);
      if (here) now.setAttribute('transform', `translate(${x.toFixed(1)} 0)`);
    }
    if (performance.now() - this.touched < 3000) return;
    if (this.look.band) this.band.follow(at.system, x);
    else if (before === undefined || this.measures[before].system !== at.system) {
      const section = this.stage.querySelector<HTMLElement>(`[data-system="${at.system}"]`), smooth = !matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (section) this.stage.scrollTo({ top: section.offsetTop - Math.max(16, (this.stage.clientHeight - section.offsetHeight) / 2), behavior: smooth ? 'smooth' : 'auto' });
    }
  }

  /** A measure of a line as another reading has it, small, to be compared with the photo. null: as ours was read. */
  async small(line: number, measure: number, reading: Reading | null): Promise<SVGSVGElement | null> {
    const { part } = this.notes.lines[line], { system, at } = this.measures[measure], [a, b] = this.edges(measure);
    const other = new ScanEdits(this.clean, { cells: this.edits.drawn.filter((c) => c.measure !== measure || c.part !== part), settled: [] });
    if (reading) other.take(measure, part, reading);
    const doc = this.clean.cloneNode(true) as Document;
    applyEdits(doc, doc, other.drawn, (i) => i, (m) => m);
    const drawn = await engrave(doc, this.systems, this.lineOf(false), { before: this.notes, systems: [system] });
    if (this.closed.signal.aborted) return null;
    const x = at ? a : a - EDGE * SPACE, rules = [-2, -1, 0, 1, 2].map((q) => `<path class="tx-rule" d="M${a} ${q * SPACE}H${b}"/>`).join('');
    const svg = safeSvg(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="${(x - 6).toFixed(1)} ${-4.6 * SPACE} ${(b - x + 12).toFixed(1)} ${(LYRICS + 5) * SPACE}">${rules}<path class="tx-barline" d="M${a} ${-2 * SPACE}V${2 * SPACE}M${b} ${-2 * SPACE}V${2 * SPACE}"/><g class="tx-ours">${drawn.systems[system][line][at]}</g></svg>`);
    svg.style.setProperty('--tx-voice', this.color(part));
    svg.setAttribute('aria-hidden', 'true');
    const missing = safeSvg(`<svg xmlns="http://www.w3.org/2000/svg"><defs>${drawn.glyphs.slice(this.notes.glyphs.length)}</defs></svg>`).firstElementChild!;
    if (missing.childElementCount) svg.prepend(missing);
    return svg;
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
    if (this.away) return null;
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
      if (this.away) return null;
      // This copy of the app has no safe place to open a page in: said once, for all pages.
      this.away = (error as { code?: string }).code === 'sandbox_unavailable';
      const note = el('p', scanCompareRecipe().note, this.away ? tr('pagesAway') : tr('pageMissing', { n: number }));
      note.setAttribute('role', 'alert');
      this.stage.prepend(note);
      console.error('Page of the original not available', error);
      return null;
    }
  }

  dispose() {
    this.closed.abort();
    clearTimeout(this.refreshing);
    this.player.dispose();
    this.watcher?.disconnect();
    this.resized.disconnect();
    this.endTheme();
    this.strips.forEach((s) => { s.canvas.width = 0; });
    this.pages.clear();
  }
}

/** Gives the notes the names they get when they are engraved. */
function name(doc: Document) {
  [...doc.querySelectorAll('score-partwise > part')].forEach((part, p) => [...part.children].filter((m) => m.localName === 'measure').forEach((measure, m) => {
    let nth = 0;
    for (const e of measure.children) if (e.localName === 'note') e.setAttribute('id', noteName(p, m, nth++));
  }));
}
/** Per staff line of a score the part it belongs to. */
function partsOf(doc: Document): number[] {
  return [...doc.querySelectorAll('score-partwise > part')].flatMap((part, i) => Array.from({ length: Math.max(1, ...[...part.querySelectorAll('attributes > staves')].map((s) => Number(s.textContent) || 1)) }, () => i));
}
