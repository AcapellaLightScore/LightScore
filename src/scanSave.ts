import type { CellEdit, Edits } from './scan-edit';

/** What changed between two states; a cell without notes reads as it was read again. */
export interface EditsChange { cells: CellEdit[]; settled: number[]; unsettled: number[] }
const key = (c: CellEdit) => [c.measure, c.part, c.staff, c.voice].join('|');
const SIZE = 12000; // characters in one request, the server takes 16 KB

export function changesOf(before: Edits, now: Edits): EditsChange {
  const was = new Map(before.cells.map((c) => [key(c), JSON.stringify(c)])), is = new Set(now.cells.map(key));
  return {
    cells: [...now.cells.filter((c) => was.get(key(c)) !== JSON.stringify(c)), ...before.cells.filter((c) => !is.has(key(c))).map((c) => ({ ...c, notes: [] }))],
    settled: now.settled.filter((m) => !before.settled.includes(m)),
    unsettled: before.settled.filter((m) => !now.settled.includes(m)),
  };
}
export function portions(change: EditsChange): EditsChange[] {
  const out: EditsChange[] = [{ cells: [], settled: change.settled, unsettled: change.unsettled }];
  let size = JSON.stringify(out[0]).length;
  for (const c of change.cells) {
    const more = new TextEncoder().encode(JSON.stringify(c)).length;
    if (size + more > SIZE && out[out.length - 1].cells.length) { out.push({ cells: [], settled: [], unsettled: [] }); size = 0; }
    out[out.length - 1].cells.push(c);
    size += more;
  }
  return out;
}

/** Keeps corrections as they are made, one request after the other; what could not be sent is tried again. */
export class EditsSaver {
  private timer = 0;
  private running: Promise<void> | null = null;
  private now: Edits;
  constructor(private saved: Edits, private send: (change: EditsChange) => Promise<unknown>, private told: (failed: boolean) => void, private wait = 500) { this.now = saved; }

  get pending() { const c = changesOf(this.saved, this.now); return c.cells.length + c.settled.length + c.unsettled.length > 0; }
  push(edits: Edits) {
    this.now = edits;
    this.later(this.wait);
  }
  private later(ms: number) {
    clearTimeout(this.timer);
    this.timer = window.setTimeout(() => void this.flush().catch(() => {}), ms);
  }
  /** Sends everything there is. Fails if it can't be kept now. */
  async flush(): Promise<void> {
    clearTimeout(this.timer);
    if (this.running) await this.running.catch(() => {});
    if (!this.pending) return;
    const run = (this.running = this.write());
    try { await run; this.told(false); } catch (e) { this.told(true); this.later(8000); throw e; } finally { if (this.running === run) this.running = null; }
    if (this.pending) await this.flush();
  }
  private async write() {
    const to = this.now;
    for (const part of portions(changesOf(this.saved, to))) await this.send(part);
    this.saved = to;
  }
}
