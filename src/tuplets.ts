import type { Figure, MeasureInfo, NoteEvent, Tuplet } from './score';

// Triplets and their kin in the sheet view: which written notes belong together under one number, and
// how each looks. A note of a tuplet sounds shorter than it looks (an eighth of a triplet: a third of a
// beat). Read off its length alone, it was engraved as a sixteenth tied to a thirty-second.

const EPS = 1e-3;
const near = (a: number, b: number) => Math.abs(a - b) < EPS;
const whole = (v: number) => near(v, Math.round(v));

/** A written note or rest of one voice in one bar, in order, for groupTuplets. */
export interface Written {
  start: number; // as it sounds, in beats
  beats: number;
  looks: number; // its plain value: an eighth 0.5
  unit: number; // that value without its dots
  actual: number; // "3 in the time of 2" (1 and 1: no tuplet)
  normal: number;
  opens?: boolean; // the file's own <tuplet> start / stop
  closes?: boolean;
  count?: number; // the number the file prints, when it says so
  silent?: boolean; // the file prints none
}

/**
 * The tuplets among one voice's notes and rests of a bar: from the file's own start to its stop, and
 * where it marks none, as many as fill the time of the plain notes they stand for -- counted in the
 * shortest value among them, so that a quarter and an eighth make one triplet.
 */
export function groupTuplets(items: Written[]): Written[][] {
  const groups: Written[][] = [];
  let open: Written[] = [];
  let marked = false;
  const close = () => {
    if (open.length) groups.push(open);
    open = [];
  };
  const stopFollows = (from: number) => {
    for (let i = from; i < items.length; i++) {
      if (i > from && (items[i].opens || items[i].actual === items[i].normal)) return false;
      if (items[i].closes) return true;
    }
    return false;
  };
  const full = () => {
    const unit = Math.min(...open.map((it) => it.unit));
    return whole((end(open[open.length - 1]) - open[0].start) / (unit * open[0].normal));
  };
  items.forEach((it, i) => {
    if (it.actual === it.normal) return close();
    if (it.opens || (open.length && !marked && (open[0].actual !== it.actual || open[0].normal !== it.normal))) close();
    if (!open.length) marked = !!it.opens && stopFollows(i);
    open.push(it);
    if (it.closes || (!marked && full())) close();
  });
  close();
  return groups;
}

const end = (it: { start: number; beats: number }) => it.start + it.beats;

/** The tuplet of a group, as the note of it starting at `start` carries it. */
export function tupletFor(group: Written[], start: number): Tuplet {
  const first = group[0];
  return {
    count: first.count ?? first.actual,
    stretch: first.actual / first.normal,
    from: first.start - start,
    beats: end(group[group.length - 1]) - first.start,
    ...(group.some((it) => it.silent) && { silent: true }),
  };
}

const PLAIN = [6, 4, 3, 2, 1.5, 1, 0.75, 0.5, 0.375, 0.25, 0.1875, 0.125];
/** Whether one notehead can stand for this many beats: a plain value, with a dot or without. */
export const isPlain = (beats: number) => PLAIN.some((v) => near(v, beats));

/**
 * The triplets of a staff whose source names none (a MIDI file): notes exactly two thirds as long as a
 * plain value, in the half beat, beat, two or four beats of their bar they fill together.
 */
export function guessTriplets(notes: NoteEvent[], measures: MeasureInfo[]): Map<NoteEvent, Figure> {
  const found = new Map<NoteEvent, Figure>();
  const cells = new Map<string, { from: number; to: number; notes: NoteEvent[] }[]>(); // per voice
  let bar = 0;
  for (const n of notes) {
    while (bar + 1 < measures.length && measures[bar + 1].startBeat <= n.startBeat + EPS) bar++;
    const looks = n.durationBeats * 1.5;
    if (n.figures || n.tieSegments || whole(n.durationBeats * 32) || !isPlain(looks)) continue;
    const origin = measures[bar]?.startBeat ?? 0;
    const at = n.startBeat - origin;
    if (!whole(at * 12)) continue; // (played freely, not in triplets)
    const size = [0.5, 1, 2, 4].find((c) => at + n.durationBeats <= (Math.floor(at / c + EPS) + 1) * c + EPS);
    if (!size) continue;
    found.set(n, { beats: looks });
    let from = origin + Math.floor(at / size + EPS) * size;
    let to = from + size;
    const voice = n.voice ?? '';
    const list = cells.get(voice) ?? [];
    cells.set(voice, list);
    const members = [n];
    // (Three quarters of a triplet: the first lies in one beat, the second across two.)
    while (list.length && list[list.length - 1].to > from + EPS) {
      const before = list.pop()!;
      from = Math.min(from, before.from);
      to = Math.max(to, before.to);
      members.unshift(...before.notes);
    }
    list.push({ from, to, notes: members });
  }
  for (const list of cells.values()) {
    for (const cell of list) for (const n of cell.notes) found.get(n)!.tuplet = { count: 3, stretch: 1.5, from: cell.from - n.startBeat, beats: cell.to - cell.from };
  }
  return found;
}

export interface RestGap {
  startBeat: number;
  durationBeats: number;
  stretch?: number; // within a tuplet: how much longer its rests look than they last
}

/** The rests of a staff, cut where a tuplet begins or ends: within one they look longer than they last. */
export function restsInTuplets(gaps: RestGap[], tuplets: { startBeat: number; beats: number; stretch: number }[]): RestGap[] {
  if (!tuplets.length) return gaps;
  const spans = [...tuplets].sort((a, b) => a.startBeat - b.startBeat);
  const out: RestGap[] = [];
  let first = 0;
  for (const gap of gaps) {
    let at = gap.startBeat;
    const to = at + gap.durationBeats;
    while (first < spans.length && spans[first].startBeat + spans[first].beats <= at + EPS) first++;
    for (let i = first; i < spans.length && spans[i].startBeat < to - EPS; i++) {
      const from = Math.max(at, spans[i].startBeat);
      const until = Math.min(to, spans[i].startBeat + spans[i].beats);
      if (until <= from + EPS) continue;
      if (from > at + EPS) out.push({ startBeat: at, durationBeats: from - at });
      out.push({ startBeat: from, durationBeats: until - from, stretch: spans[i].stretch });
      at = until;
    }
    if (to > at + EPS) out.push({ startBeat: at, durationBeats: to - at });
  }
  return out;
}
