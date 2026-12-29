import type { NoteEvent } from './score';

// A voice that divides: two (or more) sing from one staff, in chords or with stems up and down. A singer has one
// note at a time, so such a part is shared out among singers (singing.ts): the first sings the voice all the way
// through, the others only where it divides. They sing in the same channel: one voice to solo, mute and see.

/** One note of one singer, with the words it is sung on (a chord's stand at one of its notes only). */
export interface SungNote { note: NoteEvent; lyric?: string; join: boolean }

const EPS = 1e-3;
const end = (n: NoteEvent) => n.startBeat + n.durationBeats;
const length = (notes: readonly NoteEvent[]) => notes.reduce((sum, n) => sum + n.durationBeats, 0);
const height = (notes: readonly NoteEvent[]) => notes.reduce((sum, n) => sum + n.midi * n.durationBeats, 0) / (length(notes) || 1);
const together = (a: NoteEvent, b: NoteEvent) => a.startBeat < end(b) - EPS && b.startBeat < end(a) - EPS;
const byStart = (a: NoteEvent, b: NoteEvent) => a.startBeat - b.startBeat || b.midi - a.midi;
const hasText = (n: NoteEvent) => !!n.lyric?.trim();

/** Notes of one written voice as lines of one note at a time: a chord from the top down, a note held into another beside it. */
function linesOf(notes: readonly NoteEvent[]): NoteEvent[][] {
  const lines: NoteEvent[][] = [];
  for (const n of notes) {
    const free = lines.find((line) => {
      const last = line[line.length - 1];
      // Played over from one note to the next (MIDI): still one after the other.
      // Written: only a grace note reaches into the one before it (musicxml.ts sets it before its beat).
      const over = n.voice === undefined ? Math.min(0.25, last.durationBeats * 0.25) : Math.abs(end(n) - end(last)) < EPS ? n.durationBeats : 0;
      return n.startBeat >= end(last) - over - EPS && n.startBeat > last.startBeat + EPS;
    });
    if (free) free.push(n);
    else lines.push([n]);
  }
  return lines;
}

/** One stretch without a rest, shared out: the line that sings most first, of equal ones the higher. */
function share(stretch: readonly NoteEvent[]): NoteEvent[][] {
  const written = new Map<string, NoteEvent[]>();
  for (const n of stretch) {
    const key = `${n.staff ?? ''}/${n.voice ?? ''}`;
    written.set(key, [...(written.get(key) ?? []), n]);
  }
  const lines = [...written.values()].flatMap(linesOf).sort((a, b) => length(b) - length(a) || height(b) - height(a));
  const singers: NoteEvent[][] = [];
  for (const line of lines) {
    // Both on the same note: sung once.
    const own = line.filter((n) => !singers.some((s) => s.some((o) => o.midi === n.midi && Math.abs(o.startBeat - n.startBeat) < EPS && Math.abs(o.durationBeats - n.durationBeats) < EPS)));
    if (!own.length) continue;
    const free = singers.find((s) => !s.some((o) => own.some((n) => together(o, n))));
    if (free) free.push(...own);
    else singers.push(own);
  }
  return singers.map((s) => s.sort(byStart));
}

/**
 * Who sings what of a part's (pitched) notes, in time: one list per singer, the first always there. The others
 * come in with whole words: where the voice divides inside one, they sing it along from its beginning.
 */
export function singersOf(part: readonly NoteEvent[]): SungNote[][] {
  const notes = [...part].sort(byStart);
  const plain = (n: NoteEvent): SungNote => ({ note: n, lyric: n.lyric, join: !!n.lyricJoin });
  // Without words it is an instrument, or nothing one could tell singers by: as one line.
  if (!notes.some(hasText) || !notes.some((n, i) => notes[i + 1] && together(n, notes[i + 1]))) return [part.map(plain)];

  const singers: NoteEvent[][] = [[]];
  let stretch: NoteEvent[] = [];
  let until = -Infinity;
  const close = () => share(stretch).forEach((line, i) => (singers[i] ??= []).push(...line));
  for (const n of notes) {
    if (n.startBeat > until + EPS && stretch.length) {
      close();
      stretch = [];
    }
    stretch.push(n);
    until = Math.max(until, end(n));
  }
  close();

  const at = new Map<number, NoteEvent[]>();
  const key = (n: NoteEvent) => Math.round(n.startBeat * 1000);
  for (const n of notes) at.set(key(n), [...(at.get(key(n)) ?? []), n]);
  /** Its own words; a chord's, wherever they stand; those of who starts with it, where it would come in without any. */
  const worded = (n: NoteEvent, previous?: NoteEvent): SungNote => {
    if (hasText(n)) return plain(n);
    const beside = (at.get(key(n)) ?? []).filter((o) => o !== n && hasText(o));
    const chord = beside.find((o) => o.voice === n.voice && o.staff === n.staff && Math.abs(o.durationBeats - n.durationBeats) < EPS);
    const mate = chord ?? (!previous || end(previous) < n.startBeat - EPS ? beside[0] : undefined);
    return mate ? { note: n, lyric: mate.lyric, join: !!mate.lyricJoin } : plain(n);
  };
  const sung = singers.map((line) => line.map((n, i) => worded(n, line[i - 1])));
  // Coming in with no words anywhere at that moment: on the syllable the first singer is holding.
  for (const line of sung.slice(1)) line.forEach((s, i) => {
    if (s.lyric?.trim() || (i && end(line[i - 1].note) >= s.note.startBeat - EPS)) return;
    const holding = sung[0].findLastIndex((f) => f.note.startBeat <= s.note.startBeat + EPS);
    if (holding < 0 || end(sung[0][holding].note) <= s.note.startBeat + EPS) return;
    const on = sung[0].slice(0, holding + 1).findLast((f) => f.lyric?.trim());
    if (on) line[i] = { note: s.note, lyric: on.lyric, join: on.join };
  });

  const first = sung[0];
  const starts: number[] = []; // for each note of the first singer, the index its word begins at
  let joined = false;
  first.forEach((s, i) => {
    const goesOn = i > 0 && (s.lyric?.trim() ? joined : end(first[i - 1].note) >= s.note.startBeat - EPS);
    starts.push(goesOn ? starts[i - 1] : i);
    if (s.lyric?.trim()) joined = s.join;
  });
  return sung.map((line, k) => {
    if (!k) return line;
    const whole: SungNote[] = [];
    line.forEach((s, i) => {
      const before = line[i - 1];
      const after = line[i + 1];
      const comesIn = !before || end(before.note) < s.note.startBeat - EPS;
      const last = whole[whole.length - 1];
      const from = last ? end(last.note) : -Infinity;
      const here = first.findIndex((f) => Math.abs(f.note.startBeat - s.note.startBeat) < EPS);
      // Coming in inside a word: along with the first singer from its beginning (if free by then).
      if (comesIn && here > 0 && starts[here] < here && first[starts[here]].note.startBeat >= from - EPS)
        whole.push(...first.slice(starts[here], here));
      whole.push(s);
      // Leaving inside one: along to its end, or to where the voice divides again.
      if (!after || after.note.startBeat > end(s.note) + EPS) {
        if (here < 0) return;
        for (let j = here + 1; j < first.length && starts[j] === starts[here]; j++) {
          const f = first[j].note;
          if (f.startBeat < end(whole[whole.length - 1].note) - EPS) continue;
          if (after && end(f) > after.note.startBeat + EPS) break;
          whole.push(first[j]);
        }
      }
    });
    return whole;
  });
}
