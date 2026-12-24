import type { NoteEvent } from './score';

/**
 * Voices singing one pitch at one time share one hole in the roll (D61): the paper is cut once, and
 * behind it their colours run softly into each other, the higher voice on top. While one sings alone
 * it fills the hole; when another joins, it makes room. So every note's beginning and end can be
 * seen, whatever lies beside it -- holes cut into holes hid them.
 */
export type Pane = {
  note: NoteEvent;
  partId: string;
  /** Beats. */
  from: number;
  to: number;
  /** Where it lies in the hole's height: 0 its upper edge, 1 its lower one. */
  top: number;
  bottom: number;
};
export type SharedHole = { midi: number; from: number; to: number; notes: NoteEvent[]; panes: Pane[] };

// Notes that overlap by less than this (beats) follow one another; beginnings this close are one.
export const TOGETHER = 0.05;

/** The holes shared by several notes, from the parts shown, top voice first. Notes not in any have a hole to themselves. */
export function sharedHoles(parts: readonly { id: string; notes: readonly NoteEvent[] }[]): SharedHole[] {
  const rows = new Map<number, { note: NoteEvent; lane: number; end: number }[]>();
  parts.forEach((part, lane) => {
    for (const note of part.notes) {
      let row = rows.get(note.midi);
      if (!row) rows.set(note.midi, (row = []));
      row.push({ note, lane, end: note.startBeat + note.durationBeats });
    }
  });
  const out: SharedHole[] = [];
  for (const [midi, row] of rows) {
    row.sort((a, b) => a.note.startBeat - b.note.startBeat || a.lane - b.lane);
    for (let i = 0; i < row.length; ) {
      let end = row[i].end;
      let j = i + 1;
      while (j < row.length && row[j].note.startBeat < end - TOGETHER) end = Math.max(end, row[j++].end);
      if (j - i > 1) out.push(glaze(midi, row.slice(i, j), parts));
      i = j;
    }
  }
  return out;
}

function glaze(midi: number, group: { note: NoteEvent; lane: number; end: number }[], parts: readonly { id: string }[]): SharedHole {
  // Where anything begins or ends, those close together as one.
  const cuts: number[] = [];
  for (const t of group.flatMap((g) => [g.note.startBeat, g.end]).sort((a, b) => a - b)) if (!cuts.length || t > cuts[cuts.length - 1] + TOGETHER) cuts.push(t);
  const cut = (t: number) => cuts.reduce((best, c) => (Math.abs(c - t) < Math.abs(best - t) ? c : best));
  const spans = group.map((g) => ({ ...g, from: cut(g.note.startBeat), to: cut(g.end) }));
  const panes: Pane[] = [];
  for (let k = 0; k + 1 < cuts.length; k++) {
    const [from, to] = [cuts[k], cuts[k + 1]];
    // One pane per voice; where a voice has two notes here (divided), the later one's.
    const here = new Map<number, (typeof spans)[number]>();
    for (const s of spans) if (s.from <= from && s.to >= to) here.set(s.lane, s);
    const lanes = [...here.keys()].sort((a, b) => a - b);
    lanes.forEach((lane, i) => {
      const s = here.get(lane)!;
      const [top, bottom] = [i / lanes.length, (i + 1) / lanes.length];
      const before = panes.find((p) => p.note === s.note && p.to === from && p.top === top && p.bottom === bottom);
      if (before) before.to = to;
      else panes.push({ note: s.note, partId: parts[lane].id, from, to, top, bottom });
    });
  }
  return { midi, from: cuts[0], to: cuts[cuts.length - 1], notes: group.map((g) => g.note), panes };
}

type Rgb = readonly [number, number, number];
/** One voice in a shared hole: its notes in px from the hole's left edge, their colours (0..255) where they begin and end. */
export type Strand = { from: number; to: number; begin: Rgb; end: Rgb }[];

const LINEAR = Float32Array.from({ length: 256 }, (_, i) => (i / 255 <= 0.04045 ? i / 255 / 12.92 : ((i / 255 + 0.055) / 1.055) ** 2.4));
const encode = (v: number) => 255 * (v <= 0.0031308 ? v * 12.92 : 1.055 * v ** (1 / 2.4) - 0.055);
const ease = (t: number) => (t <= 0 ? 0 : t >= 1 ? 1 : t * t * (3 - 2 * t));

/**
 * The light behind a shared hole of w x h px, as pixels (RGBA) at `scale`, `spill` px larger on every
 * side. Each voice is a band, the first on top; the bands divide what the shadow of the hole's upper
 * wall (`shade` px) leaves to be seen, and run into each other. A voice widens from nothing where its
 * note begins and narrows where it ends -- unless that is the hole's own end, where all just stop.
 * The colours are added as light is (linear): mixed as paint they went muddy with three voices.
 */
export function blendStrands(strands: Strand[], w: number, h: number, shade: number, scale: number, spill: number): { data: Uint8ClampedArray<ArrayBuffer>; width: number; height: number } {
  const width = Math.max(1, Math.round((w + 2 * spill) * scale));
  const height = Math.max(1, Math.round((h + 2 * spill) * scale));
  const data = new Uint8ClampedArray(width * height * 4);
  const open = h * 0.6; // px over which a voice widens and narrows
  const n = strands.length;
  const share = new Float32Array(n);
  const colour = new Float32Array(n * 3);
  for (let i = 0; i < width; i++) {
    const x = Math.max(0, Math.min(w, (i + 0.5) / scale - spill));
    let total = 0;
    strands.forEach((notes, v) => {
      let best = 0;
      for (const { from, to, begin, end } of notes) {
        if (x < from || x > to) continue;
        const ramp = Math.min(open, (to - from) / 2);
        const there = Math.min(from <= 0 ? 1 : ease((x - from) / ramp), to >= w ? 1 : ease((to - x) / ramp));
        if (there < best) continue;
        best = there;
        const t = (x - from) / (to - from || 1);
        for (let c = 0; c < 3; c++) colour[v * 3 + c] = LINEAR[Math.round(begin[c] + (end[c] - begin[c]) * t)];
      }
      share[v] = best;
      total += best;
    });
    if (!total) {
      // Nobody quite here (notes that all but touch): as just before.
      if (i) for (let j = 0; j < height; j++) data.copyWithin((j * width + i) * 4, (j * width + i - 1) * 4, (j * width + i) * 4);
      continue;
    }
    // How far the bands reach into each other: more, the fewer there are, so that each keeps its own colour in its middle.
    const soft = 0.5 / Math.max(1, total);
    for (let j = 0; j < height; j++) {
      const y = Math.max(0, Math.min(1, ((j + 0.5) / scale - spill - shade) / (h - shade)));
      let [r, g, b, sum, top] = [0, 0, 0, 0, 0];
      for (let v = 0; v < n; v++) {
        if (!share[v]) continue;
        const bottom = top + share[v] / total;
        const weight = Math.min(y + soft, bottom) - Math.max(y - soft, top);
        top = bottom;
        if (weight <= 0) continue;
        r += colour[v * 3] * weight;
        g += colour[v * 3 + 1] * weight;
        b += colour[v * 3 + 2] * weight;
        sum += weight;
      }
      const at = (j * width + i) * 4;
      data[at] = encode(r / sum);
      data[at + 1] = encode(g / sum);
      data[at + 2] = encode(b / sum);
      data[at + 3] = 255;
    }
  }
  return { data, width, height };
}
