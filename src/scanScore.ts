import { scanScoreRecipe } from './design-system/recipes/shell';

interface Onset { q: number; x: number; row: number }
interface Sounding { el: SVGGElement; on: number; off: number; staff: number }
export interface ScoreRow { top: number; bottom: number; left: number; right: number; measures: number[] }
type TimemapEntry = { qstamp?: number; on?: string[]; off?: string[]; restsOn?: string[]; measureOn?: string };

/**
 * Where things stand in the engraved score of a scan, and the light on what is sounding: a soft bar that moves
 * through the line, and the notes under it in white.
 */
export class ScanScore {
  rows: ScoreRow[] = [];
  private measures: SVGGElement[];
  private starts: number[] = []; // per measure, in quarters
  private notes: Sounding[] = [];
  private onsets: Onset[] = [];
  private ids: { q: number; ids: string[] }[] = [];
  private bar = document.createElement('div');
  private lit = new Set<SVGGElement>();
  private now = -1;
  private staves: number[] | null = null;
  private q: number | null = null;

  constructor(private scroller: HTMLElement, private content: HTMLElement, timemap: TimemapEntry[]) {
    this.measures = [...content.querySelectorAll<SVGGElement>('g.measure')];
    const recipe = scanScoreRecipe();
    this.bar.className = recipe.bar;
    this.bar.hidden = true;
    this.bar.setAttribute('aria-hidden', 'true');
    content.append(this.bar);
    const open = new Map<string, Sounding>(), q = (e: TimemapEntry) => e.qstamp ?? 0;
    const byId = new Map([...content.querySelectorAll<SVGGElement>('g.note,g.rest,g.mRest')].map((el) => [el.id, el]));
    const staffOf = (el: Element) => {
      const staff = el.closest('g.staff'), measure = el.closest('g.measure');
      return staff && measure ? [...measure.querySelectorAll(':scope > g.staff')].indexOf(staff) : -1;
    };
    for (const entry of timemap) {
      if (entry.measureOn) this.starts.push(q(entry));
      for (const id of entry.off ?? []) { const note = open.get(id); if (note) note.off = q(entry); }
      for (const id of entry.on ?? []) {
        const el = byId.get(id);
        if (!el) continue;
        const note = { el, on: q(entry), off: Infinity, staff: staffOf(el) };
        open.set(id, note);
        this.notes.push(note);
      }
      const ids = [...(entry.on ?? []), ...(entry.restsOn ?? [])].filter((id) => byId.has(id));
      if (ids.length) this.ids.push({ q: q(entry), ids });
    }
    this.layout();
  }

  get measureCount() { return this.measures.length; }
  measure(n: number): SVGGElement | undefined { return this.measures[n - 1]; }

  /** Reads all positions once, after engraving and whenever the width has changed. */
  layout() {
    const base = this.content.getBoundingClientRect(), rows: ScoreRow[] = [], rowOf = new Map<Element, number>();
    this.measures.forEach((m, i) => {
      const system = m.closest('g.system') ?? m;
      let row = rowOf.get(system);
      if (row === undefined) {
        const box = system.getBoundingClientRect();
        row = rows.push({ top: box.top - base.top, bottom: box.bottom - base.top, left: box.left - base.left, right: box.right - base.left, measures: [] }) - 1;
        rowOf.set(system, row);
      }
      rows[row].measures.push(i + 1);
    });
    this.rows = rows;
    this.onsets = this.ids.flatMap(({ q, ids }) => {
      const spots = ids.flatMap((id) => {
        const el = this.content.querySelector<SVGGElement>(`[id="${CSS.escape(id)}"]`), head = el?.querySelector('.notehead') ?? el;
        const system = el?.closest('g.system'), row = system ? rowOf.get(system) : undefined;
        if (!head || row === undefined || el!.matches('.mRest')) return [];
        const box = head.getBoundingClientRect();
        return box.width ? [{ q, x: box.left + box.width / 2 - base.left, row }] : [];
      });
      return spots.length ? [spots.reduce((a, b) => (b.x < a.x ? b : a))] : [];
    });
    if (this.q !== null) this.show(this.q, this.staves); // the light stands still while paused
  }

  /** The measure (from 1) and the place in it at a beat of the player's score, whose measures start at `starts`. */
  at(beat: number, starts: number[]): { measure: number; q: number } {
    let i = starts.findLastIndex((s) => s <= beat + 1e-6);
    if (i < 0) i = 0;
    return { measure: i + 1, q: (this.starts[i] ?? starts[i]) + beat - starts[i] };
  }

  /** `staves`: whose notes light up; null: all. */
  show(q: number | null, staves: number[] | null) {
    this.q = q;
    if (q === null) {
      this.bar.hidden = true;
      this.lit.forEach((el) => el.classList.remove('is-sounding'));
      this.lit.clear();
      this.now = -1;
      return;
    }
    const i = this.onsets.findLastIndex((o) => o.q <= q + 1e-4), here = this.onsets[Math.max(0, i)], next = this.onsets[i + 1];
    if (here) {
      const row = this.rows[here.row], end = next && next.row === here.row ? next.x : row.right, until = next?.q ?? here.q + 4;
      const x = here.x + (end - here.x) * Math.min(1, Math.max(0, (q - here.q) / Math.max(0.01, until - here.q)));
      this.bar.hidden = false;
      this.bar.style.height = `${row.bottom - row.top}px`;
      this.bar.style.transform = `translate(${x}px, ${row.top}px)`;
    }
    if (i === this.now && staves === this.staves) return;
    this.now = i;
    this.staves = staves;
    const lit = new Set(this.notes.filter((n) => n.on <= q + 1e-4 && n.off > q + 1e-4 && (!staves || staves.includes(n.staff))).map((n) => n.el));
    for (const el of this.lit) if (!lit.has(el)) el.classList.remove('is-sounding');
    for (const el of lit) el.classList.add('is-sounding');
    this.lit = lit;
  }

  rowOf(measure: number): ScoreRow | undefined { return this.rows.find((r) => r.measures.includes(measure)); }

  /** Which measure lies under a point of the page. */
  pick(target: Element): number | null {
    const i = this.measures.findIndex((m) => m === target.closest('g.measure'));
    return i < 0 ? null : i + 1;
  }

  reveal(measure: number, smooth = true) {
    const row = this.rowOf(measure);
    if (!row) return;
    const view = this.scroller.clientHeight, offset = this.content.offsetTop, height = row.bottom - row.top;
    this.scroller.scrollTo({ top: offset + row.top - Math.max(16, (view - height) / 2.6), behavior: smooth ? 'smooth' : 'auto' });
  }
}

/** Maps a height in the score to one in the original, line by line; both ends meet. */
export function alongside(y: number, anchors: { from: number; to: number }[]): number | null {
  if (!anchors.length) return null;
  const i = anchors.findIndex((a) => a.from >= y);
  if (i === 0) return anchors[0].to;
  if (i < 0) return anchors[anchors.length - 1].to;
  const a = anchors[i - 1], b = anchors[i];
  return a.to + ((b.to - a.to) * (y - a.from)) / Math.max(1, b.from - a.from);
}
