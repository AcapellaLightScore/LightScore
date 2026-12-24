import type { NoteEvent } from './score';
import { TOGETHER } from './sharedHoles';

/**
 * Where each syllable of the roll is printed (D61). Its place is under its note. Voices on one pitch
 * want the same place: singing the same syllable together they share one word; with different ones
 * the higher voice's word goes above the hole and the lower one's stays below, as in a hymnal. What
 * is worked out here is what the roll prints and what lights up when sung, so no word turns up only
 * once its moment has come.
 */
export type WordPlace = {
  /** px from beat 0. */
  x: number;
  w: number;
  above: boolean;
  /** Sung by several voices at once: belongs to none of them. */
  together: boolean;
  /** Where the next word in this line of text begins (px from beat 0): hyphens and extenders end before it. */
  until: number;
  /** Its own voice's words leave no room here: not printed, shown while it is sung. */
  crowded?: boolean;
};

const GAP = 3; // px between two words
type Item = { note: NoteEvent; lane: number; x: number; w: number; end: number };

export function placeWords(parts: readonly { notes: readonly NoteEvent[] }[], pixelsPerBeat: number, topMidi: number, width: (text: string) => number): Map<NoteEvent, WordPlace> {
  const places = new Map<NoteEvent, WordPlace>();
  const words = new Map<number, Item[]>(); // by pitch
  const notes = new Map<number, [number, number][]>(); // by pitch: where notes lie (px)
  parts.forEach((part, lane) => {
    for (const note of part.notes) {
      const x = note.startBeat * pixelsPerBeat;
      const end = x + note.durationBeats * pixelsPerBeat;
      push(notes, note.midi, [x, end]);
      if (note.lyric) push(words, note.midi, { note, lane, x: x + 2, w: width(note.lyric), end });
    }
  });

  // A line of text under each pitch's row; above a hole is the line under the next higher pitch.
  const lines = new Map<number, Item[]>();
  const inTheWay = (line: number, x: number, w: number, but?: Item) => (lines.get(line) ?? []).filter((o) => o !== but && x < o.x + o.w + GAP && o.x < x + w + GAP);
  const put = (item: Item, line: number, x = item.x) => {
    push(lines, line, Object.assign(item, { x }));
    places.set(item.note, { x, w: item.w, above: line !== item.note.midi, together: false, until: Infinity });
  };
  const lift = (item: Item) => {
    const line = lines.get(item.note.midi)!;
    line.splice(line.indexOf(item), 1);
    const { together } = places.get(item.note)!;
    put(item, item.note.midi + 1);
    places.get(item.note)!.together = together;
  };
  const freeAbove = (item: Item) => {
    const line = item.note.midi + 1;
    return line <= topMidi && !inTheWay(line, item.x, item.w).length && !(notes.get(line) ?? []).some(([a, b]) => a < item.x + item.w && b > item.x);
  };

  const contested: Item[] = [];
  for (const [midi, row] of words) {
    row.sort((a, b) => a.note.startBeat - b.note.startBeat || a.lane - b.lane);
    for (const item of row) {
      const others = inTheWay(midi, item.x, item.w);
      const same = others.find((o) => o.lane !== item.lane && o.note.lyric === item.note.lyric && Math.abs(o.note.startBeat - item.note.startBeat) < TOGETHER);
      if (same) places.get(same.note)!.together = true;
      else if (!others.length) put(item, midi);
      else if (others.some((o) => o.lane !== item.lane)) contested.push(item);
      else places.set(item.note, { x: item.x, w: item.w, above: false, together: false, until: Infinity, crowded: true });
    }
  }
  for (const item of contested) {
    const { midi } = item.note;
    const others = inTheWay(midi, item.x, item.w);
    if (!others.length) {
      put(item, midi);
      continue;
    }
    const [other] = others;
    if (others.length === 1 && other.lane < item.lane && freeAbove(other)) {
      lift(other);
      put(item, midi);
    } else if (freeAbove(item)) put(item, midi + 1);
    else {
      // No room above: behind the other's word, as long as its own note lasts.
      let x = item.x;
      for (let o = others; o.length; o = inTheWay(midi, x, item.w)) x = Math.max(...o.map((p) => p.x + p.w)) + GAP + 1;
      if (x + item.w <= item.end) put(item, midi, x);
    }
  }
  for (const line of lines.values()) {
    line.sort((a, b) => a.x - b.x);
    for (let i = 0; i + 1 < line.length; i++) places.get(line[i].note)!.until = line[i + 1].x - GAP;
  }
  return places;
}

function push<K, V>(map: Map<K, V[]>, key: K, value: V) {
  const list = map.get(key);
  if (list) list.push(value);
  else map.set(key, [value]);
}
