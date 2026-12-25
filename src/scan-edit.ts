/**
 * Corrections of a scan. What was read is never overwritten: a correction says how one voice of one printed measure
 * should read instead, and is laid over the notes as printed, with divided voices, and as sung. The page and the server
 * use the same code, so what one sees and hears here is what becomes the song.
 *
 * Only the note one changes changes. A measure that no longer adds up says so and is kept (and heard) only once it does.
 */

/** A note, chord or rest after the correction. What is left out stays as it was read. */
export interface EditedNote {
  /** Which event of the voice as read it was; null: it was not there. */
  from: number | null;
  /** "4", "8.", "8t" (of a triplet). */
  length?: string;
  /** As they sound, lowest first ("F#4"); empty: a rest. */
  pitches?: string[];
  /** Syllables that changed; "-" at the end joins the next one, "_" holds it on over the notes after it, empty takes it away. */
  words?: { verse: string; text: string }[];
  /** Per head: held on to the same pitch in the next note. */
  ties?: boolean[];
  /** The ends of slurs on this note, all of them: "(a" begins slur a, ")a" ends it, "~a" begins one that runs over the edge. */
  bows?: string[];
}
export interface CellEdit { measure: number; part: number; staff: string; voice: string; notes: EditedNote[] }
/** settled: printed measures someone has looked at. */
export interface Edits { cells: CellEdit[]; settled: number[] }
export interface Reading { measure: number; part: number; notes: [string, string][] }
export interface Where { measure: number; part: number; staff: string; voice: string }
export interface Spot extends Where { event: number }
/** A slur or a tie as one line from note to note; to: null, it runs over the edge of the last page. */
export interface Bow { id: string; tie: boolean; from: Spot; to: Spot | null }
/** One way to make a measure add up again after the note `event` got longer or shorter. */
export type Mend = { kind: 'rest' } | { kind: 'note' } | { kind: 'even' } | { kind: 'halve' } | { kind: 'longer' | 'shorter' | 'gone'; event: number; pitch: string | null };

const QUARTER = 10080;
const TYPES: Record<string, string> = { '1': 'whole', '2': 'half', '4': 'quarter', '8': 'eighth', '16': '16th', '32': '32nd', '64': '64th' };
const ORDER = 'grace chord pitch unpitched rest cue duration tie instrument footnote level voice type dot accidental time-modification stem notehead notehead-text staff beam notations lyric play listen'.split(' ');
const STEPS = 'CDEFGAB', SHARPS = 'FCGDAEB';
const LENGTHS = ['1', '2.', '2', '4.', '4', '8.', '8', '16.', '16', '32', '64'], TRIPLETS = ['2t', '4t', '8t', '16t', '32t'];

export const ticksOf = (length: string) => {
  const m = /^(\d+)(\.?)(t?)$/.exec(length);
  if (!m || !TYPES[m[1]]) throw new Error('length');
  return ((QUARTER * 4) / Number(m[1])) * (m[2] ? 1.5 : 1) * (m[3] ? 2 / 3 : 1);
};
const BY_TICKS = new Map([...TRIPLETS, ...LENGTHS].map((l) => [ticksOf(l), l]));
/** The lengths that fill a gap, longest first. */
function fill(ticks: number): string[] {
  const out: string[] = [];
  while (ticks > 0) {
    const whole = ticks % 315 === 0, next = (whole ? LENGTHS : TRIPLETS).find((l) => ticksOf(l) <= ticks) ?? (whole ? undefined : LENGTHS.find((l) => ticksOf(l) <= ticks));
    if (!next) break;
    out.push(next);
    ticks -= ticksOf(next);
  }
  return out;
}

const children = (el: Element, tag: string) => [...el.children].filter((c) => c.localName === tag);
const child = (el: Element, tag: string) => children(el, tag)[0];
const text = (el: Element | undefined, tag: string) => (el && child(el, tag)?.textContent?.trim()) || '';

export interface Pitch { step: string; alter: number; octave: number }
export function parsePitch(name: string): Pitch {
  const m = /^([A-G])(##|#|bb|b)?(-?\d)$/.exec(name);
  if (!m) throw new Error('pitch');
  return { step: m[1], alter: { '##': 2, '#': 1, b: -1, bb: -2 }[m[2] ?? ''] ?? 0, octave: Number(m[3]) };
}
export const pitchName = (p: Pitch) => p.step + ({ 2: '##', 1: '#', [-1]: 'b', [-2]: 'bb' }[p.alter] ?? '') + p.octave;
const height = (p: Pitch) => STEPS.indexOf(p.step) + 7 * p.octave;
const keyAlter = (fifths: number, step: string) => (fifths > 0 && SHARPS.slice(0, fifths).includes(step) ? 1 : fifths < 0 && SHARPS.slice(fifths).includes(step) ? -1 : 0);

/** Something at one moment of a voice: a rest, a note or a chord. */
interface Event {
  heads: Element[]; graces: Element[]; onset: number; ticks: number;
  length: string | null; pitches: string[]; rest: boolean; drum: boolean;
  /** Per head: held on to the next note. */
  ties: boolean[];
  bows: string[];
}
interface Slur { id: string; start: Element; stop: Element | null; from: Event; to: Event | null; bar: number; last: number; staff: string }
interface Voice { staff: string; voice: string; events: Event[] }
interface Bar { el: Element; voices: Voice[]; fifths: number; beat: number; divisions: number; length: number }

const pitchOf = (note: Element): string => {
  const p = child(note, 'pitch');
  return p ? pitchName({ step: text(p, 'step'), alter: Math.round(Number(text(p, 'alter')) || 0), octave: Number(text(p, 'octave')) }) : '';
};
function lengthOf(note: Element): string | null {
  const type = Object.entries(TYPES).find(([, t]) => t === text(note, 'type'))?.[0], tm = child(note, 'time-modification'), dots = children(note, 'dot').length;
  if (!type || dots > 1 || (tm && (text(tm, 'actual-notes') !== '3' || text(tm, 'normal-notes') !== '2')) || (tm && dots)) return null;
  return type + (dots ? '.' : '') + (tm ? 't' : '');
}
/** The measures of a part with their voices. */
function readPart(part: Element): Bar[] {
  let divisions = 1, fifths = 0, beat = QUARTER;
  const bars = children(part, 'measure').map((el) => {
    const voices: Voice[] = [];
    let at = 0, end = 0, last: Event | null = null, graces: Element[] = [];
    for (const e of el.children) {
      if (e.localName === 'attributes') {
        divisions = Number(text(e, 'divisions')) || divisions;
        const key = child(e, 'key'), time = child(e, 'time');
        if (key) fifths = Number(text(key, 'fifths')) || 0;
        if (time) {
          const beats = Number(text(time, 'beats')) || 4, type = Number(text(time, 'beat-type')) || 4;
          beat = type >= 8 && beats % 3 === 0 && beats > 3 ? (12 * QUARTER) / type : Math.max(QUARTER, (4 * QUARTER) / type);
        }
      }
      const ticks = Math.round(((Number(text(e, 'duration')) || 0) * QUARTER) / divisions);
      if (e.localName === 'backup') at -= ticks;
      if (e.localName === 'forward') at += ticks;
      if (e.localName !== 'note') continue;
      if (child(e, 'grace')) { graces.push(e); continue; }
      const held = children(e, 'tie').some((t) => t.getAttribute('type') === 'start');
      if (child(e, 'chord') && last) {
        last.heads.push(e);
        last.pitches.push(pitchOf(e));
        last.ties.push(held);
        continue;
      }
      const staff = text(e, 'staff') || '1', name = text(e, 'voice') || '1', rest = !!child(e, 'rest');
      let voice = voices.find((v) => v.staff === staff && v.voice === name);
      if (!voice) voices.push((voice = { staff, voice: name, events: [] }));
      last = { heads: [e], graces, onset: at, ticks, length: lengthOf(e), pitches: rest ? [] : [pitchOf(e)], rest, drum: !!child(e, 'unpitched'), ties: [held], bows: [] };
      voice.events.push(last);
      graces = [];
      at += ticks;
      end = Math.max(end, at);
    }
    // Chords lowest first, whatever the file's order.
    for (const v of voices) for (const e of v.events) if (e.heads.length > 1 && !e.drum) {
      const order = e.pitches.map((_, i) => i).sort((a, b) => height(parsePitch(e.pitches[a])) - height(parsePitch(e.pitches[b])));
      e.heads = order.map((i) => e.heads[i]);
      e.pitches = order.map((i) => e.pitches[i]);
      e.ties = order.map((i) => e.ties[i]);
    }
    return { el, voices, fifths, beat, divisions, length: end };
  });
  slursOf(bars);
  return bars;
}
/** The slurs of a part, with both ends; names their ends on the notes. An end without its beginning is left out. */
function slursOf(bars: Bar[]): Slur[] {
  const open = new Map<string, Slur>(), all: Slur[] = [];
  bars.forEach((bar, m) => bar.voices.forEach((v) => v.events.forEach((e) => {
    e.bows = [];
    for (const h of [...e.graces, ...e.heads]) {
      const marks = [...h.getElementsByTagName('slur')], name = (s: Element) => v.voice + '|' + (s.getAttribute('number') ?? '1');
      for (const s of marks) {
        const slur = s.getAttribute('type') === 'stop' ? open.get(name(s)) : undefined;
        if (!slur) continue;
        Object.assign(slur, { stop: s, to: e, last: m });
        open.delete(name(s));
      }
      for (const s of marks) {
        if (s.getAttribute('type') !== 'start') continue;
        const slur: Slur = { id: 'r' + all.length, start: s, stop: null, from: e, to: null, bar: m, last: m, staff: v.staff };
        all.push(slur);
        open.set(name(s), slur);
      }
    }
  })));
  for (const s of all) {
    // From a grace note to its own note: nothing one could move. Without an end: only where it runs over the last edge.
    if (s.to === s.from || (!s.to && s.bar < bars.length - 1)) continue;
    s.from.bows.push((s.to ? '(' : '~') + s.id);
    s.to?.bows.push(')' + s.id);
  }
  return all;
}
const partsOf = (doc: Document) => children(doc.documentElement, 'part');
const same = (v: Voice, w: Where) => v.staff === w.staff && v.voice === w.voice;
const lyricsOf = (note: Element) => children(note, 'lyric').filter((l) => text(l, 'text'));
const verseOf = (l: Element) => l.getAttribute('name') || l.getAttribute('number') || '1';
const goesOn = (l: Element) => ['begin', 'middle'].includes(text(l, 'syllabic'));
const wordOf = (l: Element) => text(l, 'text') + (goesOn(l) ? '-' : '');
const wordsOf = (e: Event) => new Map(e.heads.flatMap((h) => lyricsOf(h)).map((l) => [verseOf(l), wordOf(l)]));

/* ------------------------------------------------------------------ editing */

/** An event as it stands after the corrections. */
export interface Shown { from: number | null; length: string | null; ticks: number; pitches: string[]; rest: boolean; drum: boolean; ties: boolean[]; bows: string[]; words: Map<string, string> }

interface State { cells: Map<string, CellEdit>; whole: Map<string, CellEdit | null>; settled: Set<number> }
/** What differs from what was read, in kinds a person would name. */
export interface Change extends Where { kinds: ('pitch' | 'length' | 'bow' | 'word')[] }

/** One thing that reads differently than it was read, note by note; was/now: null where there is no such note. */
export type Difference =
  | { kind: 'pitch'; was: string[]; now: string[] } // [] is a rest
  | { kind: 'length'; at: string[]; was: string; now: string }
  | { kind: 'added' | 'gone'; at: string[] }
  | { kind: 'word'; was: string; now: string }
  | { kind: 'tie' | 'slur'; now: 'added' | 'gone' | 'moved' };

/** The notes as printed and what people changed in them. */
export class ScanEdits {
  private parts: Bar[][];
  private cells = new Map<string, CellEdit>();
  /** Voices of measures that do not add up at the moment, and how they read when they last did. */
  private whole = new Map<string, CellEdit | null>();
  private settledSet: Set<number>;
  private past: State[] = [];
  private named = 0;

  constructor(private doc: Document, edits: Edits = { cells: [], settled: [] }) {
    this.parts = partsOf(doc).map(readPart);
    this.settledSet = new Set(edits.settled);
    for (const c of edits.cells) if (this.events(c)) this.cells.set(key(c), c);
  }

  /** What is kept and becomes the song: only measures that add up. */
  get edits(): Edits {
    const cells = new Map<string, CellEdit>(this.cells);
    for (const [k, c] of this.whole) if (c) cells.set(k, c); else cells.delete(k);
    return { cells: [...cells.values()], settled: [...this.settledSet].sort((a, b) => a - b) };
  }
  /** What is shown: also what does not add up yet. */
  get drawn(): CellEdit[] { return [...this.cells.values()]; }
  get canUndo() { return this.past.length > 0; }
  /** How many steps can be taken back. */
  get steps() { return this.past.length; }
  /** Makes everything since then one step. */
  join(steps: number) { if (this.past.length > steps + 1) this.past.length = steps + 1; }
  get changes(): Change[] {
    return [...this.cells.values()].map((c) => {
      const events = this.events(c)!, kinds = new Set<Change['kinds'][number]>();
      for (const n of c.notes) {
        if (n.from === null || n.length) kinds.add('length');
        if (n.from === null ? n.pitches?.length && c.notes.length === events.length : n.pitches) kinds.add('pitch');
        if (n.ties || (n.bows && n.from !== null)) kinds.add('bow');
        if (n.words) kinds.add('word');
      }
      if (c.notes.length < events.length) kinds.add('length');
      return { measure: c.measure, part: c.part, staff: c.staff, voice: c.voice, kinds: (['pitch', 'length', 'bow', 'word'] as const).filter((k) => kinds.has(k)) };
    }).sort((a, b) => a.measure - b.measure || a.part - b.part);
  }
  /** What was read in a voice of a measure and what stands there now. */
  differences(w: Where): Difference[] {
    const edit = this.cells.get(key(w)), events = this.events(w);
    if (!edit || !events) return [];
    const read = shownNotes(events, events.map((_, from) => ({ from }))), now = this.show(w), out: Difference[] = [], same = (a: string[], b: string[]) => a.join() === b.join();
    const bows = { was: new Set<string>(), now: new Set<string>() };
    now.forEach((n, i) => {
      if (i && n.from !== null) for (let gone = (now.slice(0, i).findLast((x) => x.from !== null)?.from ?? -1) + 1; gone < n.from; gone++) out.push({ kind: 'gone', at: read[gone].pitches });
      const was = n.from === null ? undefined : read[n.from];
      if (!was) { out.push({ kind: 'added', at: n.pitches }); n.bows.forEach((b) => bows.now.add(b.slice(1))); return; }
      if (!i) for (let gone = 0; gone < n.from!; gone++) out.push({ kind: 'gone', at: read[gone].pitches });
      if (!same(n.pitches, was.pitches) || n.rest !== was.rest) out.push({ kind: 'pitch', was: was.pitches, now: n.pitches });
      if (n.length && was.length && n.length !== was.length) out.push({ kind: 'length', at: n.pitches, was: was.length, now: n.length });
      if (!n.rest) for (const verse of new Set([...was.words.keys(), ...n.words.keys()])) if ((was.words.get(verse) ?? '') !== (n.words.get(verse) ?? '')) out.push({ kind: 'word', was: was.words.get(verse) ?? '', now: n.words.get(verse) ?? '' });
      const held = (x: Shown) => x.ties.some(Boolean);
      if (held(n) !== held(was)) out.push({ kind: 'tie', now: held(n) ? 'added' : 'gone' });
      n.bows.forEach((b) => bows.now.add(b.slice(1)));
    });
    for (let gone = (now.findLast((x) => x.from !== null)?.from ?? -1) + 1; gone < read.length; gone++) out.push({ kind: 'gone', at: read[gone].pitches });
    read.forEach((n) => n.bows.forEach((b) => bows.was.add(b.slice(1))));
    const more = [...bows.now].some((b) => !bows.was.has(b)), less = [...bows.was].some((b) => !bows.now.has(b));
    if (more || less) out.push({ kind: 'slur', now: more && less ? 'moved' : more ? 'added' : 'gone' });
    return out;
  }
  isSettled(measure: number) { return this.settledSet.has(measure); }
  isChanged(measure: number) { return [...this.cells.values()].some((c) => c.measure === measure); }
  voicesIn(measure: number, part: number): Where[] { return (this.parts[part]?.[measure]?.voices ?? []).map((v) => ({ measure, part, staff: v.staff, voice: v.voice })); }

  private events(w: Where) { return this.parts[w.part]?.[w.measure]?.voices.find((v) => same(v, w))?.events; }
  /** The voice as it reads now. */
  show(w: Where): Shown[] {
    const events = this.events(w) ?? [], edit = this.cells.get(key(w));
    return edit ? shownNotes(events, edit.notes) : events.map((_, from) => shownNotes(events, [{ from }])[0]);
  }
  /** The verses that have words around here; the first if there are none. */
  verses(w: Where): string[] {
    const found = new Set<string>();
    for (const bar of (this.parts[w.part] ?? []).slice(Math.max(0, w.measure - 1), w.measure + 2)) for (const v of bar.voices) if (v.staff === w.staff) for (const e of v.events) for (const verse of wordsOf(e).keys()) found.add(verse);
    return found.size ? [...found].sort((a, b) => Number(a) - Number(b) || a.localeCompare(b)) : ['1'];
  }

  private remember() { this.past.push({ cells: new Map(this.cells), whole: new Map(this.whole), settled: new Set(this.settledSet) }); if (this.past.length > 200) this.past.shift(); }
  undo() {
    const before = this.past.pop();
    if (!before) return;
    this.cells = before.cells;
    this.whole = before.whole;
    this.settledSet = before.settled;
    this.known.clear();
  }
  settle(measure: number, on: boolean) {
    this.remember();
    if (on) this.settledSet.add(measure);
    else this.settledSet.delete(measure);
  }
  /** Back to what was read. */
  reset(measure: number) {
    this.remember();
    for (const [k, c] of this.cells) if (c.measure === measure) { this.cells.delete(k); this.whole.delete(k); }
    this.known.clear();
  }

  private write(w: Where, notes: Shown[]) {
    const events = this.events(w)!, kept = events.map((_, from) => shownNotes(events, [{ from }])[0]);
    const edited = notes.map((n): EditedNote => {
      const was = n.from === null ? undefined : kept[n.from], out: EditedNote = { from: n.from };
      if (n.length && n.length !== was?.length) out.length = n.length;
      if (!was || n.pitches.join() !== was.pitches.join() || n.rest !== was.rest) out.pitches = n.rest ? [] : n.pitches;
      const words = [...new Set([...n.words.keys(), ...(was?.words.keys() ?? [])])].filter((v) => (n.words.get(v) ?? '') !== (was?.words.get(v) ?? ''));
      if (words.length && !n.rest) out.words = words.map((verse) => ({ verse, text: n.words.get(verse) ?? '' }));
      const [plain] = shownNotes(events, [out]);
      if (n.ties.join() !== plain.ties.join()) out.ties = n.ties;
      if (n.bows.join() !== plain.bows.join()) out.bows = n.bows;
      return out;
    });
    const plain = edited.length === events.length && edited.every((n, i) => n.from === i && Object.keys(n).length === 1);
    const k = key(w), before = this.cells.get(k) ?? null;
    this.known.delete(w.part);
    if (plain) this.cells.delete(k);
    else this.cells.set(k, { measure: w.measure, part: w.part, staff: w.staff, voice: w.voice, notes: edited });
    if (!this.off(w)) this.whole.delete(k);
    else if (!this.whole.has(k)) this.whole.set(k, before);
  }

  /** What a note on this line sounds like without a sign of its own. */
  private bare(w: Where, before: Shown[], step: string, octave: number) {
    const earlier = before.flatMap((n) => n.pitches.map(parsePitch)).findLast((p) => p.step === step && p.octave === octave);
    return earlier?.alter ?? keyAlter(this.parts[w.part][w.measure].fifths, step);
  }
  /** Gives one head another pitch, and with it all it is tied to. */
  private repitch(w: Where, i: number, head: number, pitch: string) {
    const change = (at: Where, notes: Shown[], n: number, old: string) => {
      const k = notes[n]?.pitches.indexOf(old) ?? -1;
      if (k < 0 || notes[n].rest) return false;
      const pitches = [...notes[n].pitches];
      pitches[k] = pitch;
      if (new Set(pitches).size < pitches.length) return false;
      const order = pitches.map((_, x) => x).sort((a, b) => height(parsePitch(pitches[a])) - height(parsePitch(pitches[b])));
      notes[n] = { ...notes[n], pitches: order.map((x) => pitches[x]), ties: order.map((x) => notes[n].ties[x]) };
      this.write(at, notes);
      return true;
    };
    const start = this.show(w), old = start[i].pitches[head], step = (at: Where, n: number, by: number): [Where, number] | null => {
      const here = this.show(at);
      if (here[n + by]) return [at, n + by];
      const next = { ...at, measure: at.measure + by }, there = this.events(next) ? this.show(next) : [];
      return there.length ? [next, by > 0 ? 0 : there.length - 1] : null;
    };
    const chain: [Where, number][] = [[w, i]];
    for (let at: [Where, number] | null = [w, i]; at; ) {
      const n: Shown = this.show(at[0])[at[1]], k = n.pitches.indexOf(old);
      at = k >= 0 && n.ties[k] ? step(at[0], at[1], 1) : null;
      if (at && this.show(at[0])[at[1]].pitches.includes(old)) chain.push(at);
      else at = null;
    }
    for (let at = step(w, i, -1); at; at = step(at[0], at[1], -1)) {
      const n = this.show(at[0])[at[1]], k = n.pitches.indexOf(old);
      if (k < 0 || !n.ties[k]) break;
      chain.push(at);
    }
    let done = false;
    for (const [at, n] of chain) done = change(at, this.show(at), n, old) || done;
    return done;
  }
  /** Up or down by lines and spaces; the sign follows from the key and what stands before in the measure. */
  move(w: Where, i: number, head: number, by: number): boolean {
    const notes = this.show(w), name = notes[i]?.pitches[head];
    if (!name) return false;
    const h = height(parsePitch(name)) + by, step = STEPS[((h % 7) + 7) % 7], octave = Math.floor(h / 7);
    if (octave < 0 || octave > 8) return false;
    this.remember();
    return this.repitch(w, i, head, pitchName({ step, octave, alter: this.bare(w, notes.slice(0, i), step, octave) })) || this.forget();
  }
  /** A sign holds until the barline: later notes on the same line that sounded alike follow. */
  sign(w: Where, i: number, head: number, alter: number): boolean {
    const notes = this.show(w), name = notes[i]?.pitches[head];
    if (!name) return false;
    const p = parsePitch(name), next = pitchName({ ...p, alter });
    if (next === name) return false;
    this.remember();
    const later: number[] = [];
    for (let n = i + 1; n < notes.length; n++) {
      const there = notes[n].pitches.map(parsePitch).find((q) => q.step === p.step && q.octave === p.octave);
      if (there && there.alter !== p.alter) break;
      if (there) later.push(n);
    }
    let done = false;
    for (const n of [i, ...later]) {
      const k = this.show(w)[n].pitches.indexOf(name);
      if (k >= 0) done = this.repitch(w, n, k, next) || done;
    }
    return done || this.forget();
  }
  /** Whether a sign stands before this head; what follows from the key or from a note before it shows none. */
  hasSign(w: Where, i: number, head: number): boolean {
    const notes = this.show(w), name = notes[i]?.pitches[head], p = name ? parsePitch(name) : null;
    return !!p && p.alter !== this.bare(w, notes.slice(0, i), p.step, p.octave);
  }
  /** Takes the sign before a head away: it sounds as the key and what stands before it say. */
  plain(w: Where, i: number, head: number): boolean {
    const notes = this.show(w), name = notes[i]?.pitches[head], p = name ? parsePitch(name) : null;
    return !!p && this.sign(w, i, head, this.bare(w, notes.slice(0, i), p.step, p.octave));
  }
  private forget() { this.past.pop(); return false; }

  /* Several notes of one voice at once; each of these is one step. */
  private before(at: Spot): Spot | null {
    if (at.event) return { ...at, event: at.event - 1 };
    const there = { ...at, measure: at.measure - 1 }, n = this.events(there) ? this.show(there).length : 0;
    return n ? { ...there, event: n - 1 } : null;
  }
  /** Changes notes voice by voice; none: nothing can be done. */
  private each(spots: Spot[], change: (n: Shown, at: Spot) => Shown | null | undefined): boolean {
    const by = new Map<string, Spot[]>();
    for (const s of [...spots].sort((a, b) => a.measure - b.measure || a.event - b.event)) by.set(key(s), [...(by.get(key(s)) ?? []), s]);
    this.remember();
    let done = false;
    for (const own of by.values()) {
      const notes = this.show(own[0]) as (Shown | null)[];
      for (const s of own) {
        const now = notes[s.event] && change(notes[s.event]!, s);
        if (now === undefined) continue;
        notes[s.event] = now;
        done = true;
      }
      this.write(own[0], notes.filter((n) => n !== null));
    }
    return done || this.forget();
  }
  /** Up or down by lines and spaces, with all they are tied to; by whole octaves every sign stays. */
  moveAll(spots: Spot[], by: number): boolean {
    const all = new Map(spots.map((s) => [spotKey(s), s])), name = (s: Spot) => this.show(s)[s.event]?.pitches ?? [], ties = (s: Spot) => this.show(s)[s.event]?.ties ?? [];
    for (const s of all.values()) { // grows while it runs
      const to = this.next(s), from = this.before(s);
      if (to && name(s).some((p, k) => ties(s)[k] && name(to).includes(p))) all.set(spotKey(to), all.get(spotKey(to)) ?? to);
      if (from && name(from).some((p, k) => ties(from)[k] && name(s).includes(p))) all.set(spotKey(from), all.get(spotKey(from)) ?? from);
    }
    const heights = [...all.values()].flatMap((s) => name(s).map((p) => height(parsePitch(p)) + by));
    if (!by || !heights.length || Math.min(...heights) < 0 || Math.max(...heights) > 62) return false;
    // What a tied note becomes is settled where the tie begins.
    const was = new Map([...all.values()].map((s) => [spotKey(s), { pitches: name(s), ties: ties(s), to: this.next(s) }])), held = new Map<string, string>();
    const now = new Map<string, Shown[]>();
    return this.each([...all.values()], (n, at) => {
      if (n.rest || n.drum || !n.pitches.length) return undefined;
      const cell = now.get(key(at)) ?? this.show(at), old = was.get(spotKey(at))!;
      const pitches = n.pitches.map((p) => {
        const known = held.get(spotKey(at) + p), { alter, ...line } = parsePitch(p), h = height({ alter, ...line }) + by, step = STEPS[h % 7], octave = Math.floor(h / 7);
        return known ?? pitchName({ step, octave, alter: by % 7 ? this.bare(at, cell.slice(0, at.event), step, octave) : alter });
      });
      old.pitches.forEach((p, k) => { if (old.ties[k] && old.to) held.set(spotKey(old.to) + p, pitches[k]); });
      cell[at.event] = { ...n, pitches };
      now.set(key(at), cell);
      return { ...n, pitches };
    });
  }
  setLengths(spots: Spot[], length: string): boolean { return this.each(spots, (n) => (n.length === length ? undefined : { ...n, length, ticks: ticksOf(length) })); }
  /** Takes notes away, or leaves rests in their places. */
  removeAll(spots: Spot[], rests: boolean): boolean {
    const whole = new Set(spots.map(key).filter((k) => { const own = spots.filter((s) => key(s) === k); return own.length >= this.show(own[0]).length; }));
    // A measure that is emptied keeps its rests, so that it still adds up.
    return this.each(spots, (n, at) => (rests || whole.has(key(at)) ? (n.rest ? undefined : { ...n, rest: true, pitches: [], ties: [], bows: [], words: new Map() }) : null));
  }

  /** How much a voice is too long (more than 0) or too short for its measure. */
  off(w: Where): number {
    const now = sum(this.show(w).map((n) => n.ticks)), read = sum((this.events(w) ?? []).map((e) => e.ticks));
    if (now === read) return 0;
    const all = this.parts.map((p) => p[w.measure]?.length ?? 0).filter(Boolean).sort((a, b) => a - b), usual = all[all.length >> 1];
    return now === usual ? 0 : now - (read === usual ? read : usual);
  }
  /** Measures that do not add up. */
  get open(): (Where & { off: number })[] { return [...this.whole.keys()].map((k) => this.cells.get(k)!).filter(Boolean).map((c) => ({ measure: c.measure, part: c.part, staff: c.staff, voice: c.voice, off: this.off(c) })); }
  setLength(w: Where, i: number, length: string): boolean {
    const notes = this.show(w), n = notes[i];
    if (!n || n.length === length) return false;
    this.remember();
    notes[i] = { ...n, length, ticks: ticksOf(length) };
    this.write(w, notes);
    return true;
  }
  /** What would make the measure add up again, the most likely first. */
  mends(w: Where, i: number): Mend[] {
    const off = this.off(w), notes = this.show(w), out: Mend[] = [], later = notes.map((_, n) => n).filter((n) => n > i), pitch = (n: number) => notes[n].pitches[notes[n].pitches.length - 1] ?? null;
    if (off < 0) {
      // More missing than one note can last: the longest that fits, and then one is asked again.
      if (notes.some((n) => n.pitches.length)) out.push({ kind: 'note' });
      out.push({ kind: 'rest' });
      if (notes[i + 1] && BY_TICKS.has(notes[i + 1].ticks - off)) out.push({ kind: 'longer', event: i + 1, pitch: pitch(i + 1) });
    } else if (off > 0) {
      // A note put in beside another as long: most likely both share the time of the one.
      const two = notes[i], twin = notes[i + 1];
      if (two && twin && two.ticks === off && twin.ticks === off && (two.from === null || twin.from === null) && BY_TICKS.has(off / 2)) out.push({ kind: 'halve' });
      const shorter = later.find((n) => BY_TICKS.has(notes[n].ticks - off)), gone = later.find((n) => notes[n].ticks === off);
      if (shorter !== undefined) out.push({ kind: 'shorter', event: shorter, pitch: pitch(shorter) });
      if (gone !== undefined) out.push({ kind: 'gone', event: gone, pitch: pitch(gone) });
    }
    if (!out.length && off > 0) {
      // Nothing after it gives way (it is the last note): what stands before it, and in the end the note itself.
      const back = notes.map((_, n) => n).filter((n) => n <= i).sort((a, b) => Number(a === i) - Number(b === i) || b - a), shorter = back.find((n) => BY_TICKS.has(notes[n].ticks - off)), gone = back.find((n) => n !== i && notes[n].ticks === off);
      if (shorter !== undefined) out.push({ kind: 'shorter', event: shorter, pitch: pitch(shorter) });
      if (gone !== undefined) out.push({ kind: 'gone', event: gone, pitch: pitch(gone) });
    }
    if (!out.length && off > 0 && sum(later.map((n) => notes[n].ticks)) >= off) out.push({ kind: 'even' });
    return out;
  }
  mend(w: Where, i: number, m: Mend) {
    const off = this.off(w);
    let notes = this.show(w);
    if (!off) return;
    this.remember();
    if (m.kind === 'rest') notes.splice(i + 1, 0, ...fill(-off).map(rest));
    else if (m.kind === 'note') notes.splice(i + 1, 0, this.like(notes, i, fill(-off)[0]));
    else if (m.kind === 'halve') for (const k of [i, i + 1]) notes[k] = { ...notes[k], length: BY_TICKS.get(off / 2)!, ticks: off / 2 };
    else if (m.kind === 'gone') notes.splice(m.event, 1);
    else if (m.kind === 'even') {
      // What follows gives, one after the other; a rest stands in where no single length would do.
      const after = notes.slice(i + 1);
      let more = off;
      while (after.length && more >= after[0].ticks) more -= after.shift()!.ticks;
      const next = more ? after.shift() : undefined, [first, ...others] = next ? fill(next.ticks - more) : [];
      notes = [...notes.slice(0, i + 1), ...(next && first ? [{ ...next, length: first, ticks: ticksOf(first) }, ...others.map(rest)] : []), ...after];
    } else {
      const ticks = notes[m.event].ticks - off;
      notes[m.event] = { ...notes[m.event], length: BY_TICKS.get(ticks)!, ticks };
    }
    this.write(w, notes);
  }
  /** A new note as high as the one at i (or the nearest), without a syllable of its own. */
  private like(notes: Shown[], i: number, length: string): Shown {
    const near = [...notes.slice(0, i + 1).reverse(), ...notes.slice(i + 1)].find((n) => n.pitches.length)!;
    return { ...near, from: null, length, ticks: ticksOf(length), ties: near.pitches.map(() => false), bows: [], words: new Map() };
  }
  /** A note that was not read: right behind (or before) this one. It takes the room that is missing, else it is as long. */
  add(w: Where, i: number, before = false): boolean {
    const notes = this.show(w), n = notes[i], off = this.off(w), length = (off < 0 ? fill(-off)[0] : undefined) ?? n?.length ?? BY_TICKS.get(n?.ticks ?? 0);
    if (!n || !length || n.drum || !notes.some((x) => x.pitches.length)) return false;
    this.remember();
    notes.splice(before ? i : i + 1, 0, this.like(notes, i, length));
    this.write(w, notes);
    return true;
  }
  /** Takes one head of a chord away, or the whole note. The only one of a measure becomes a rest. */
  remove(w: Where, i: number, head: number): boolean {
    const notes = this.show(w), n = notes[i];
    if (!n) return false;
    if (notes.length < 2 && n.pitches.length < 2) return !n.rest && this.toggleRest(w, i);
    this.remember();
    if (n.pitches.length > 1) notes[i] = { ...n, pitches: n.pitches.filter((_, k) => k !== head), ties: n.ties.filter((_, k) => k !== head) };
    else notes.splice(i, 1);
    this.write(w, notes);
    return true;
  }
  /** A rest becomes a note and the other way round. The note comes back as it was, or stands where the one before does. */
  toggleRest(w: Where, i: number): boolean {
    const notes = this.show(w), n = notes[i], was = n && n.from !== null ? shownNotes(this.events(w)!, [{ from: n.from }])[0] : undefined;
    if (!n) return false;
    if (!n.rest) {
      this.remember();
      notes[i] = { ...n, rest: true, pitches: [], ties: [], bows: [], words: new Map() };
      this.write(w, notes);
      return true;
    }
    const around = [...notes.slice(0, i).reverse(), ...notes.slice(i + 1), ...this.near(w)].find((x) => !x.rest && !x.drum);
    const pitches = was && !was.rest ? was.pitches : around ? [around.pitches[around.pitches.length - 1]] : null, length = n.length ?? BY_TICKS.get(n.ticks);
    if (!pitches || !length || (was?.drum && was.rest)) return false;
    this.remember();
    notes[i] = { ...n, length, rest: false, pitches, ties: was && !was.rest ? was.ties : pitches.map(() => false), bows: was?.bows ?? [], words: was?.words ?? new Map(), drum: was?.drum ?? false };
    this.write(w, notes);
    return true;
  }
  get length() { return Math.max(0, ...this.parts.map((p) => p.length)); }
  private near(w: Where): Shown[] {
    for (let d = 1; d < 40; d++) for (const measure of [w.measure - d, w.measure + d]) {
      const at = { ...w, measure }, notes = this.events(at) ? this.show(at) : [];
      if (notes.some((n) => !n.rest && !n.drum)) return notes;
    }
    return [];
  }
  setWord(w: Where, i: number, verse: string, word: string): boolean {
    const notes = this.show(w), n = notes[i], clean = word.trim().replace(/\s+/g, ' ').slice(0, 80);
    if (!n || n.rest || (n.words.get(verse) ?? '') === clean) return false;
    this.remember();
    const words = new Map(n.words);
    if (clean && !/^[-_]+$/.test(clean)) words.set(verse, clean);
    else words.delete(verse);
    notes[i] = { ...n, words };
    this.write(w, notes);
    return true;
  }

  /** The note after this one, over the barline too. */
  private next(at: Spot): Spot | null {
    if (this.show(at)[at.event + 1]) return { ...at, event: at.event + 1 };
    const measure = at.measure + 1, there = this.voicesIn(measure, at.part).filter((v) => v.staff === at.staff), w = there.find((v) => v.voice === at.voice) ?? there[0];
    return w && this.show(w).length ? { ...w, event: 0 } : null;
  }
  private known = new Map<number, Bow[]>();
  /** All slurs and ties of a part, as they stand now. */
  bows(part: number): Bow[] {
    const known = this.known.get(part);
    if (known) return known;
    const out: Bow[] = [], ends = new Map<string, Spot>(), order: [string, Spot][] = [];
    (this.parts[part] ?? []).forEach((_, measure) => this.voicesIn(measure, part).forEach((w) => this.show(w).forEach((n, event) => {
      const at: Spot = { ...w, event };
      if (n.rest) return;
      for (const b of n.bows) if (b[0] === ')') ends.set(b.slice(1), at); else order.push([b, at]);
      if (!n.ties.some(Boolean)) return;
      const to = this.next(at), there = to && this.show(to)[to.event], held = there && n.pitches.some((p, k) => n.ties[k] && there.pitches.includes(p));
      if (held || !to) out.push({ id: '=' + key(at) + '|' + event, tie: true, from: at, to: held ? to : null });
    })));
    for (const [b, from] of order) {
      const to = ends.get(b.slice(1)) ?? null;
      if (to || b[0] === '~') out.push({ id: b.slice(1), tie: false, from, to });
    }
    this.known.set(part, out);
    return out;
  }
  /** The slur or tie between two notes. */
  bowAt(from: Spot, to: Spot | null): Bow | undefined {
    const like = (a: Spot | null, b: Spot | null) => (!a || !b ? a === b : spotKey(a) === spotKey(b));
    return this.bows(from.part).find((b) => like(b.from, from) && like(b.to, to));
  }
  bowsOn(at: Spot): Bow[] { return this.bows(at.part).filter((b) => spotKey(b.from) === spotKey(at) || (b.to && spotKey(b.to) === spotKey(at))); }
  /** Whether a bow can lead from one note to another. */
  canBow(from: Spot, to: Spot | null): boolean {
    const a = this.show(from)[from.event], b = to && this.show(to)[to.event];
    if (!a || a.rest || (to && (!b || b.rest || to.part !== from.part || to.staff !== from.staff))) return false;
    if (!to) return from.measure === this.parts[from.part].length - 1;
    return to.measure > from.measure || (to.measure === from.measure && to.voice === from.voice && to.event > from.event);
  }
  private patch(at: Spot, change: (n: Shown) => Partial<Shown>) {
    const notes = this.show(at);
    notes[at.event] = { ...notes[at.event], ...change(notes[at.event]) };
    this.write(at, notes);
  }
  private unbow(b: Bow) {
    if (b.tie) {
      const there = b.to && this.show(b.to)[b.to.event].pitches;
      this.patch(b.from, (n) => ({ ties: n.ties.map((on, k) => on && !!there && !there.includes(n.pitches[k])) }));
    } else for (const at of [b.from, b.to]) if (at) this.patch(at, (n) => ({ bows: n.bows.filter((x) => x.slice(1) !== b.id) }));
  }
  /**
   * A bow from note to note, or over the edge. Between two notes that follow each other on one pitch it is a tie,
   * otherwise a slur: nobody has to know the difference. instead: the bow it takes the place of.
   */
  bow(from: Spot, to: Spot | null, instead?: Bow): Bow | null {
    if (!this.canBow(from, to) || this.bowAt(from, to)) return null;
    this.remember();
    if (instead) this.unbow(instead);
    const next = this.next(from), a = this.show(from)[from.event], b = to && this.show(to)[to.event];
    if (to && b && next && spotKey(next) === spotKey(to) && a.pitches.some((p) => b.pitches.includes(p))) this.patch(from, (n) => ({ ties: n.pitches.map((p, k) => n.ties[k] || b.pitches.includes(p)) }));
    else {
      const used = new Set([...this.cells.values()].flatMap((c) => c.notes.flatMap((n) => (n.bows ?? []).map((x) => x.slice(1)))));
      let id = '';
      do id = 'n' + (Date.now() % 1e9).toString(36) + (this.named++).toString(36); while (used.has(id));
      this.patch(from, (n) => ({ bows: [...n.bows, (to ? '(' : '~') + id] }));
      if (to) this.patch(to, (n) => ({ bows: [...n.bows, ')' + id] }));
    }
    return this.bowAt(from, to) ?? null;
  }
  removeBow(b: Bow) { this.remember(); this.unbow(b); }

  /** The voice another reading of a part belongs to; none where the part has several. */
  private voiceOf(r: Reading): Where | null {
    const voices = this.voicesIn(r.measure, r.part);
    return voices.length === 1 ? voices[0] : null;
  }
  /** The other readings of a measure that can take the place of ours. */
  readings(all: Reading[], measure: number): Reading[] {
    return all.filter((r) => {
      const w = r.measure === measure ? this.voiceOf(r) : null, events = w && this.events(w);
      try { return !!events && !events.some((e) => e.drum) && sum(r.notes.map(([l]) => ticksOf(l))) === sum(events.map((e) => e.ticks)); } catch { return false; }
    });
  }
  /** Whether a voice reads as another reading has it. */
  reads(r: Reading): boolean {
    const w = this.voiceOf(r);
    return !!w && this.show(w).map((n) => n.ticks + n.pitches.join(' ')).join('|') === r.notes.map(([l, p]) => ticksOf(l) + p).join('|');
  }
  /** Takes another reading; the syllables stay with the notes they belong to. null: back to ours. */
  take(measure: number, part: number, reading: Reading | null) {
    this.remember();
    for (const w of this.voicesIn(measure, part)) { this.cells.delete(key(w)); this.whole.delete(key(w)); }
    this.known.delete(part);
    const w = reading && this.voiceOf(reading), events = w && this.events(w);
    if (!w || !events) return;
    const theirs = reading.notes.map(([length, p]) => ({ length, ticks: ticksOf(length), pitches: p ? p.split(' ') : [] })), from: (number | null)[] = theirs.map(() => null);
    if (theirs.length === events.length) theirs.forEach((_, i) => { from[i] = i; });
    else {
      let at = 0;
      const onsets = theirs.map((t) => (at += t.ticks) - t.ticks), used = new Set<number>();
      onsets.forEach((o, i) => { const k = events.findIndex((e) => e.onset - events[0].onset === o); if (k >= 0 && events[k].rest === !theirs[i].pitches.length) { from[i] = k; used.add(k); } });
      // What lies between two that belong together is paired in order.
      theirs.forEach((t, i) => {
        if (from[i] !== null) return;
        const lo = from.slice(0, i).findLast((x) => x !== null) ?? -1, hi = from.slice(i + 1).find((x) => x !== null) ?? events.length;
        const k = events.findIndex((e, n) => n > lo && n < hi && !used.has(n) && e.rest === !t.pitches.length);
        if (k >= 0) { from[i] = k; used.add(k); }
      });
    }
    this.write(w, theirs.map((t, i) => {
      const was = from[i] === null ? undefined : shownNotes(events, [{ from: from[i] }])[0], alike = was && was.pitches.length === t.pitches.length;
      return { from: from[i], length: t.length, ticks: t.ticks, pitches: t.pitches, rest: !t.pitches.length, drum: false, ties: alike ? was.ties : t.pitches.map(() => false), bows: t.pitches.length ? was?.bows ?? [] : [], words: t.pitches.length ? was?.words ?? new Map() : new Map() };
    }));
  }
}
const key = (w: Where) => [w.measure, w.part, w.staff, w.voice].join('|');
export const spotKey = (s: Spot) => key(s) + '|' + s.event;
const sum = (v: number[]) => v.reduce((a, b) => a + b, 0);
const rest = (length: string): Shown => ({ from: null, length, ticks: ticksOf(length), pitches: [], rest: true, drum: false, ties: [], bows: [], words: new Map() });

function shownNotes(events: Event[], notes: EditedNote[]): Shown[] {
  return notes.map((n) => {
    const was = n.from === null ? undefined : events[n.from], pitches = n.pitches ?? was?.pitches ?? [], isRest = n.pitches ? !n.pitches.length : was?.rest ?? true;
    const words = new Map(was && !isRest ? wordsOf(was) : []);
    for (const w of n.words ?? []) if (w.text) words.set(w.verse, w.text); else words.delete(w.verse);
    return { from: n.from, length: n.length ?? was?.length ?? null, ticks: n.length ? ticksOf(n.length) : was?.ticks ?? 0, pitches: [...pitches], rest: isRest, drum: !!was?.drum && !n.pitches?.length && !isRest, ties: n.ties?.length === pitches.length ? [...n.ties] : pitches.map((_, k) => (was && was.pitches.length === pitches.length ? was.ties[k] : false)), bows: isRest ? [] : [...(n.bows ?? was?.bows ?? [])], words };
  });
}

/* ------------------------------------------------------------------ writing */

function put(note: Element, tag: string, content?: string, attributes: Record<string, string> = {}): Element {
  const el = note.ownerDocument!.createElement(tag), at = ORDER.indexOf(tag);
  if (content !== undefined) el.textContent = content;
  for (const [k, v] of Object.entries(attributes)) el.setAttribute(k, v);
  const before = [...note.children].find((c) => ORDER.indexOf(c.localName) > at);
  if (before) note.insertBefore(el, before);
  else note.append(el);
  return el;
}
/** The head of a chord the file writes first. */
const leadOf = (heads: Element[]) => heads.find((h) => !child(h, 'chord')) ?? heads[0];
const drop = (note: Element, ...tags: string[]) => { for (const c of [...note.children]) if (tags.includes(c.localName)) c.remove(); };

/** A slur needs both ends: takes away what belongs to the ends on this note. */
function dropSlurs(part: Element, note: Element) {
  const all = [...part.getElementsByTagName('slur')];
  for (const s of [...note.getElementsByTagName('slur')]) {
    const type = s.getAttribute('type'), number = s.getAttribute('number'), i = all.indexOf(s);
    const other = type === 'start' ? all.slice(i + 1).find((x) => x.getAttribute('number') === number && x.getAttribute('type') === 'stop')
      : type === 'stop' ? all.slice(0, Math.max(0, i)).findLast((x) => x.getAttribute('number') === number && x.getAttribute('type') === 'start') : undefined;
    other?.remove();
    s.remove();
  }
}
function setPitch(note: Element, name: string) {
  const p = parsePitch(name), doc = note.ownerDocument!;
  drop(note, 'pitch', 'rest', 'unpitched', 'accidental');
  const el = put(note, 'pitch');
  for (const [tag, value] of [['step', p.step], ['alter', p.alter ? String(p.alter) : ''], ['octave', String(p.octave)]]) if (value) { const c = doc.createElement(tag); c.textContent = value; el.append(c); }
}
function setLengthOf(note: Element, length: string, divisions: number) {
  drop(note, 'duration', 'type', 'dot', 'time-modification');
  put(note, 'duration', String(Math.round((ticksOf(length) * divisions) / QUARTER)));
  const m = /^(\d+)(\.?)(t?)$/.exec(length)!;
  put(note, 'type', TYPES[m[1]]);
  if (m[2]) put(note, 'dot');
  if (m[3]) {
    const tm = put(note, 'time-modification'), doc = note.ownerDocument!;
    for (const [tag, value] of [['actual-notes', '3'], ['normal-notes', '2']]) { const c = doc.createElement(tag); c.textContent = value; tm.append(c); }
  }
  child(note, 'rest')?.removeAttribute('measure');
}

/** What a voice of a file is to become: src, the event it comes from. */
interface Target { src: Event | null; length?: string; pitches?: string[] }

/** Writes a voice anew where it differs, in place, so that dynamics and signs around it stay where they are. */
function writeVoice(part: Element, bar: Bar, voice: Voice, targets: Target[]) {
  const used = new Set(targets.map((t) => t.src)), first = voice.events[0], doc = part.ownerDocument!;
  let last: Element | null = null, rhythm = false;
  const events: Event[] = [];
  const place = (el: Element) => { if (last) last.after(el); else (first.graces[0] ?? leadOf(first.heads)).before(el); };
  const gone = (el: Element) => { dropSlurs(part, el); el.remove(); };
  for (const t of targets) {
    const e = t.src, isRest = t.pitches ? !t.pitches.length : e?.rest ?? true;
    let heads = e ? [...e.heads] : [];
    if (!e) {
      const el = doc.createElement('note');
      place(el);
      for (const tag of ['voice', 'staff']) { const from = child(first.heads[0], tag); if (from) put(el, tag, from.textContent ?? ''); }
      put(el, 'rest');
      heads = [el];
    }
    if (t.pitches && !(isRest && child(heads[0], 'rest'))) {
      const lead = leadOf(heads);
      if (isRest) {
        e?.graces.forEach(gone);
        heads.filter((h) => h !== lead).forEach(gone);
        dropSlurs(part, lead);
        drop(lead, 'pitch', 'unpitched', 'accidental', 'tie', 'notations', 'lyric', 'beam', 'stem', 'notehead', 'instrument');
        put(lead, 'rest');
        heads = [lead];
        rhythm = true; // beams end at a rest
      } else {
        const pitches = t.pitches;
        if (heads.length > pitches.length) {
          // The one that carries the syllable stays.
          const spare = heads.filter((h) => h !== lead).slice(0, heads.length - pitches.length);
          spare.forEach(gone);
          heads = heads.filter((h) => !spare.includes(h));
        }
        while (heads.length < pitches.length) {
          const more = heads[heads.length - 1].cloneNode(true) as Element;
          drop(more, 'chord', 'tie', 'notations', 'lyric', 'beam');
          heads[heads.length - 1].after(more);
          put(more, 'chord');
          heads.push(more);
        }
        if (child(heads[0], 'rest')) rhythm = true;
        heads.forEach((h, k) => { if (pitchOf(h) !== pitches[k]) setPitch(h, pitches[k]); });
        if (voice.events.length && bar.voices.length === 1) heads.forEach((h) => drop(h, 'stem'));
      }
    }
    if (t.length) { heads.forEach((h) => setLengthOf(h, t.length!, bar.divisions)); rhythm = true; }
    const inOrder = [...heads].sort((a, b) => (a.compareDocumentPosition(b) & 4 ? -1 : 1));
    last = inOrder[inOrder.length - 1];
    events.push({ ...(e ?? first), heads, graces: e && !isRest ? e.graces : [], rest: isRest, ticks: t.length ? ticksOf(t.length) : e?.ticks ?? 0, length: t.length ?? e?.length ?? null });
  }
  for (const e of voice.events) if (!used.has(e)) [...e.graces, ...e.heads].forEach(gone);
  let at = first.onset;
  for (const e of events) { e.onset = at; at += e.ticks; }
  voice.events = events;
  if (rhythm) { beams(bar, voice); tuplets(voice); }
}

function beams(bar: Bar, voice: Voice) {
  const groups: Event[][] = [];
  for (const e of voice.events) {
    e.heads.forEach((h) => drop(h, 'beam', ...(bar.voices.length === 1 ? ['stem'] : [])));
    const last = groups[groups.length - 1], before = last?.[last.length - 1];
    if (e.rest || !flags(e)) groups.push([]);
    else if (before && Math.floor(before.onset / bar.beat) === Math.floor(e.onset / bar.beat)) last.push(e);
    else groups.push([e]);
  }
  groups.filter((g) => g.length > 1).forEach((g) => beamed(g));
}
const flags = (e: Event) => ({ '8': 1, '16': 2, '32': 3, '64': 4 }[/^\d+/.exec(e.length ?? '')?.[0] ?? ''] ?? 0);
/** The beams over one group: each runs on as long as the notes beside are as short. from: the first level that is written. */
function beamed(group: Event[], from = 1) {
  group.forEach((e, i) => {
    const lead = leadOf(e.heads);
    for (let level = from; level <= flags(e); level++) {
      const left = i > 0 && flags(group[i - 1]) >= level, right = i < group.length - 1 && flags(group[i + 1]) >= level;
      // One short note between longer ones leans to the one it shares the beat with.
      const alone = !i || (i < group.length - 1 && e.onset % (QUARTER / 2) === 0) ? 'forward hook' : 'backward hook';
      put(lead, 'beam', left && right ? 'continue' : left ? 'end' : right ? 'begin' : alone, { number: String(level) });
    }
  });
}
/**
 * Signs and beams as one reads them in print. What assembles the scan repeats a sign as a reminder after the barline and
 * breaks the second beam after every two notes; neither says anything about the page.
 */
export function notate(doc: Document): Document {
  for (const part of partsOf(doc)) for (const bar of readPart(part)) {
    signs(bar);
    for (const voice of bar.voices) {
      let group: Event[] = [];
      const first = (e: Event) => { const all = e.heads.flatMap((h) => children(h, 'beam')); return all.find((x) => (x.getAttribute('number') ?? '1') === '1')?.textContent?.trim(); };
      for (const e of voice.events) {
        const at = first(e);
        if (at === 'begin') group = [e]; else if (at && group.length) group.push(e); else group = [];
        if (at !== 'end' || group.length < 2) continue;
        group.forEach((x) => x.heads.forEach((h) => { for (const old of children(h, 'beam')) if (old.getAttribute('number') !== '1') old.remove(); }));
        beamed(group, 2);
        group = [];
      }
    }
  }
  return doc;
}
/** Brackets over triplets: as many notes as fill a plain length. */
function tuplets(voice: Voice) {
  if (voice.events.some((e) => !e.length)) return;
  let group: Event[] = [], long = 0;
  for (const e of voice.events) {
    e.heads.forEach((h) => { for (const t of [...h.getElementsByTagName('tuplet')]) t.remove(); });
    if (!e.length!.endsWith('t')) { group = []; long = 0; continue; }
    group.push(e);
    long += e.ticks;
    if (group.length < 2 || long % 315 || !BY_TICKS.has(long)) continue;
    for (const [end, type] of [[group[0], 'start'], [e, 'stop']] as const) {
      const lead = leadOf(end.heads), t = lead.ownerDocument!.createElement('tuplet');
      t.setAttribute('type', type);
      (child(lead, 'notations') ?? put(lead, 'notations')).append(t);
    }
    group = [];
    long = 0;
  }
}

/** The signs that stand before the notes of a measure: where one departs from the key and what came before in it. A barline ends them all. */
function signs(bar: Bar) {
  const names: Record<string, string> = { '2': 'double-sharp', '1': 'sharp', '0': 'natural', '-1': 'flat', '-2': 'flat-flat' };
  const notes = bar.voices.flatMap((v) => v.events.filter((e) => !e.rest).flatMap((e) => e.heads.map((h) => ({ h, at: e.onset, staff: v.staff })))).sort((a, b) => a.at - b.at), now = new Map<string, number>();
  for (const { h, at, staff } of notes) {
    if (!child(h, 'pitch')) continue;
    const p = parsePitch(pitchOf(h)), line = staff + p.step + p.octave, held = children(h, 'tie').some((t) => t.getAttribute('type') === 'stop');
    const before = now.get(line) ?? keyAlter(bar.fifths, p.step);
    drop(h, 'accidental');
    if (before !== p.alter && !(held && at === 0)) put(h, 'accidental', names[String(p.alter)]);
    if (!(held && at === 0)) now.set(line, p.alter);
  }
}

const tidy = (h: Element) => { for (const n of children(h, 'notations')) if (!n.children.length) n.remove(); };
const cut = (h: Element, type: string) => {
  for (const t of [...children(h, 'tie'), ...h.getElementsByTagName('tied')]) if (t.getAttribute('type') === type) t.remove();
  tidy(h);
};
/** A mark among the notations of a note, ends before beginnings. */
function mark(h: Element, tag: string, type: string, number = '') {
  const box = child(h, 'notations') ?? put(h, 'notations'), el = h.ownerDocument!.createElement(tag);
  el.setAttribute('type', type);
  if (number) el.setAttribute('number', number);
  const first = type === 'stop' ? children(box, tag)[0] : undefined;
  if (first) box.insertBefore(el, first); else box.append(el);
}
function tie(h: Element, type: string) {
  if (children(h, 'tie').some((t) => t.getAttribute('type') === type)) return;
  const el = put(h, 'tie', undefined, { type }), first = children(h, 'tie')[0];
  if (type === 'stop' && first !== el) h.insertBefore(el, first);
  mark(h, 'tied', type);
}
/** Takes away ties near a correction whose other end is no longer there. */
function ties(bars: Bar[], touched: Set<number>) {
  const starts: { h: Element; name: string; at: number; bar: number; mate: string }[] = [], stops: typeof starts = [];
  let from = 0;
  bars.forEach((bar, m) => {
    if ([-1, 0, 1].some((d) => touched.has(m + d))) for (const v of bar.voices) for (const e of v.events) for (const h of e.heads) for (const t of children(h, 'tie')) {
      const start = t.getAttribute('type') === 'start', name = pitchOf(h);
      (start ? starts : stops).push({ h, name, at: from + e.onset, bar: m, mate: name + '|' + (from + e.onset + (start ? e.ticks : 0)) });
    }
    from += bar.length;
  });
  const ends = new Set(stops.map((s) => s.mate)), begins = new Set(starts.map((s) => s.mate)), near = (m: number) => touched.has(m) || (touched.has(m + 1) && m + 1 < bars.length);
  // The last note of all may be held on over the edge of the page.
  for (const s of starts) if (near(s.bar) && !ends.has(s.mate) && !s.mate.endsWith('|' + from)) cut(s.h, 'start');
  for (const s of stops) if ((touched.has(s.bar) || touched.has(s.bar - 1)) && !begins.has(s.mate)) cut(s.h, 'stop');
}

/** line: the syllables of the line (or of the verse) in order. */
function setWordOn(note: Element, verse: string, word: string, number: string, line: () => Element[]) {
  let l = lyricsOf(note).find((x) => verseOf(x) === verse);
  const before = line(), at = l ? before.indexOf(l) : -1;
  if (!word) {
    if (!l) return;
    const next = before[at + 1], prev = before[at - 1];
    l.remove();
    if (next) syllabic(next, !!prev && goesOn(prev), goesOn(next));
    return;
  }
  if (!l) {
    l = put(note, 'lyric', undefined, { name: verse, number });
    const later = children(note, 'lyric').find((x) => x !== l && Number(x.getAttribute('number')) > Number(number));
    if (later) note.insertBefore(l, later);
    l.append(note.ownerDocument!.createElement('text'));
  }
  l.removeAttribute('color');
  const joins = word.endsWith('-') && word.length > 1, held = word.endsWith('_') && word.length > 1, [spoken, ...others] = children(l, 'text');
  spoken.textContent = joins || held ? word.slice(0, -1) : word;
  children(l, 'extend').forEach((e) => e.remove());
  if (held) { const e = l.ownerDocument!.createElement('extend'); e.setAttribute('type', 'start'); l.append(e); }
  spoken.removeAttribute('color');
  others.forEach((o) => o.remove());
  children(l, 'elision').forEach((e) => e.remove());
  const all = line(), i = all.indexOf(l), prev = all[i - 1], next = all[i + 1];
  syllabic(l, !!prev && goesOn(prev), joins);
  if (next) syllabic(next, joins, goesOn(next));
}
function syllabic(l: Element, joined: boolean, joins: boolean) {
  children(l, 'syllabic').forEach((s) => s.remove());
  const s = l.ownerDocument!.createElement('syllabic');
  s.textContent = joined ? (joins ? 'middle' : 'end') : joins ? 'begin' : 'single';
  l.insertBefore(s, child(l, 'text') ?? null);
}

/**
 * Lays corrections over a file. printed: the notes as printed, untouched. The file is that one, the one with divided
 * voices, or the one as sung; partOf and measureOf say which printed part and measure stands where in it.
 */
export function applyEdits(doc: Document, printed: Document, cells: CellEdit[], partOf: (part: number) => number | null, measureOf: (measure: number) => number | null): void {
  if (!cells.length) return;
  const original = partsOf(printed).map(readPart), plain = doc === printed;
  const files = partsOf(doc).map((el, i) => ({ el, bars: readPart(el), of: partOf(i), touched: new Set<number>(), words: [] as { h: Element; verse: string; text: string }[], holds: [] as { m: number; voice: Voice; event: Event; on: Map<string, boolean> }[] }));
  // Slurs lead from measure to measure: which are to go and which to come is settled before anything moves.
  const shown = new ScanEdits(printed, { cells, settled: [] }), lines = [...new Set(cells.filter((c) => c.notes.some((n) => n.bows)).map((c) => c.part))].map((part) => {
    const now = shown.bows(part).filter((b) => !b.tie), kept = new Set(now.map((b) => b.id));
    const spot = (s: Spot) => { const notes = shown.show(s); return { ...s, onset: sum(notes.slice(0, s.event).map((n) => n.ticks)) + (original[part][s.measure].voices.find((v) => same(v, s))?.events[0]?.onset ?? 0), pitches: notes[s.event].pitches }; };
    const events = (e: Event | null) => e && { onset: e.onset, pitches: e.pitches };
    return { part, gone: slursOf(original[part]).filter((s) => s.to !== s.from && !kept.has(s.id) && (s.to || s.bar === original[part].length - 1)).map((s) => ({ staff: s.staff, from: s.bar, to: s.last, start: events(s.from)!, end: events(s.to), voice: original[part][s.bar].voices.find((v) => v.events.includes(s.from))!.voice })),
      drawn: now.filter((b) => b.id[0] === 'n').map((b) => ({ from: spot(b.from), to: b.to && spot(b.to) })) };
  });
  const places = new Map<number, number[]>();
  files[0]?.bars.forEach((_, m) => { const p = measureOf(m); if (p !== null) places.set(p, [...(places.get(p) ?? []), m]); });
  const several = new Set(original.flatMap((p) => p.flatMap((b) => b.voices.flatMap((v) => v.events.flatMap((e) => [...wordsOf(e).keys()]))))).size > 1;
  /** The verses sung in a measure, or around it where nobody has words. */
  const sungHere = (m: number) => {
    for (let d = 0; d < 8; d++) {
      const found = new Set([m - d, m + d].flatMap((x) => files.flatMap((f) => (f.bars[x]?.voices ?? []).flatMap((v) => v.events.flatMap((e) => [...wordsOf(e).keys()])))));
      if (found.size) return found;
    }
    return new Set<string>();
  };
  /** The slurs of a printed part in a line of this file, wherever its measures are sung. before: how the line read. */
  const before = new Map(files.map((f) => [f.bars, slursOf(f.bars)]));
  const slur = (bars: Bar[], line: (typeof lines)[number]) => {
    /** Where a slur over these measures lies in this file; none where they are not sung one after the other. */
    const runs = (from: number, to: number) => (places.get(from) ?? []).flatMap((m) => (Array.from({ length: to - from + 1 }, (_, i) => measureOf(m + i) === from + i).every(Boolean) && bars[m + to - from] ? [m] : []));
    const find = (m: number, s: { staff: string; voice: string; onset: number; pitches: string[] }) => {
      const here = bars[m].voices.filter((v) => (plain ? v.voice === s.voice : true) && (v.staff === s.staff || !bars[m].voices.some((x) => x.staff === s.staff)));
      return here.flatMap((v) => v.events).find((e) => e.onset === s.onset && !e.rest && e.heads.some((h) => s.pitches.includes(pitchOf(h))));
    };
    const gone = before.get(bars)!.filter((s) => line.gone.some((g) => measureOf(s.bar) === g.from && s.from.onset === g.start.onset && s.from.pitches.some((p) => g.start.pitches.includes(p)) && (!plain || (s.staff === g.staff && bars[s.bar].voices.some((v) => v.voice === g.voice))) && (g.end ? !!s.to && measureOf(s.last) === g.to && s.to.onset === g.end.onset : !s.to)));
    for (const s of gone) for (const el of [s.start, s.stop]) { const h = el?.closest('note'); el?.remove(); if (h) tidy(h); }
    const left = slursOf(bars).map((s) => ({ from: s.bar, to: s.last, number: s.start.getAttribute('number') ?? '1' }));
    for (const d of line.drawn) for (const m of runs(d.from.measure, d.to?.measure ?? d.from.measure)) {
      const last = m + (d.to?.measure ?? d.from.measure) - d.from.measure, a = find(m, d.from), b = d.to && find(last, d.to);
      if (!a || (d.to ? !b : m < bars.length - 1)) continue;
      const taken = new Set(left.filter((s) => s.from <= last && s.to >= m).map((s) => s.number)), number = Array.from({ length: 16 }, (_, i) => String(i + 1)).find((n) => !taken.has(n));
      if (!number) continue;
      mark(leadOf(a.heads), 'slur', 'start', number);
      if (b) mark(leadOf(b.heads), 'slur', 'stop', number);
      left.push({ from: m, to: last, number });
    }
  };
  for (const cell of cells) {
    const at = original[cell.part]?.[cell.measure], before = at?.voices.find((v) => same(v, cell))?.events;
    if (!before?.length || cell.notes.some((n) => n.from !== null && !before[n.from])) continue;
    const changes = cell.notes.flatMap((n) => (n.words ?? []).map((w) => ({ ...w, event: n.from === null ? null : before[n.from], old: n.from === null ? '' : wordsOf(before[n.from]).get(w.verse) ?? '' })));
    for (const m of places.get(cell.measure) ?? []) {
      const verses = plain ? null : sungHere(m), here = (verse: string) => !verses || !several || verses.has(verse);
      const mine = new Set<Element>(), copies: (() => void)[] = [];
      files.forEach((file) => {
        const bar = file.bars[m];
        if (!bar) return;
        if (file.of !== cell.part) {
          // Words printed once for several voices: what was copied to the others follows.
          if (plain || file.of === null) return;
          const own = original[file.of]?.[cell.measure]?.voices.flatMap((v) => v.events) ?? [];
          for (const c of changes) if (c.event && here(c.verse)) for (const v of bar.voices) {
            const e = v.events.find((x) => x.onset === c.event!.onset && !x.rest);
            if (!e || own.some((x) => x.onset === e.onset && wordsOf(x).has(c.verse)) || (!c.old && own.some((x) => wordsOf(x).size))) continue;
            const has = wordsOf(e).get(c.verse) ?? '', h = e.heads[0];
            if (has === c.old && (has || !lyricsOf(h).length)) copies.push(() => file.words.push({ h, verse: c.verse, text: c.text }));
          }
          return;
        }
        const sisters = files.filter((f) => f.of === cell.part);
        for (const voice of bar.voices) {
          if (voice.staff !== cell.staff && at.voices.some((v) => v.staff !== cell.staff)) continue;
          if (plain && voice.voice !== cell.voice) continue;
          const owner = plain ? cell.voice : ownerOf(voice, at.voices.filter((v) => v.staff === cell.staff), () => sisters.flatMap((f) => f.bars[m]?.voices.filter((v) => v.staff === voice.staff) ?? []));
          if (owner !== cell.voice) {
            // Two voices that take turns are sung by one line: it follows both, as far as only pitches change.
            const other = at.voices.find((v) => v.staff === cell.staff && v.voice === owner)?.events ?? [], order = sisters.indexOf(file);
            const targets = voice.events.map((src): Target => {
              const was = src.rest ? undefined : before.find((x) => x.onset === src.onset && x.ticks === src.ticks && x.pitches.some((q) => src.pitches.includes(q))), n = was && cell.notes.find((x) => x.from === before.indexOf(was));
              return !n?.pitches?.length || n.length || other.some((x) => x.onset === src.onset && !x.rest) ? { src } : { src, pitches: heardOf(n.pitches, src, was!, order, sisters.length) };
            });
            if (owner !== null && targets.some((t) => t.pitches)) { writeVoice(file.el, bar, voice, targets); file.touched.add(m); }
            continue;
          }
          const targets = cell.notes.map((n): Target => {
            const was = n.from === null ? null : before[n.from];
            const src = plain ? (was ? voice.events[n.from!] : null) : was && voice.events.find((e) => e.onset === was.onset) || null;
            let pitches = n.pitches ?? (src ? undefined : was?.rest ? [] : was?.pitches);
            if (pitches?.length && !plain) pitches = heardOf(pitches, src, was, sisters.indexOf(file), sisters.length);
            return { src, length: n.length ?? (src?.ticks === was?.ticks ? undefined : was?.length ?? BY_TICKS.get(was?.ticks ?? 0)), pitches };
          });
          if (!plain && new Set(targets.map((t) => t.src).filter(Boolean)).size !== targets.filter((t) => t.src).length) continue;
          writeVoice(file.el, bar, voice, targets);
          file.touched.add(m);
          cell.notes.forEach((n, i) => {
            const h = voice.events[i].heads.find((x) => lyricsOf(x).length) ?? leadOf(voice.events[i].heads);
            mine.add(h);
            if (n.ties && !voice.events[i].rest) {
              const pitches = n.pitches ?? (n.from === null ? [] : before[n.from].pitches);
              file.holds.push({ m, voice, event: voice.events[i], on: new Map(pitches.map((p, k) => [p, n.ties![k] ?? false])) });
            }
            for (const w of n.words ?? []) {
              if (voice.events[i].rest) continue;
              const has = lyricsOf(h);
              if (plain || has.some((l) => verseOf(l) === w.verse) || (!has.length && here(w.verse))) file.words.push({ h, verse: w.verse, text: w.text });
            }
          });
        }
      });
      copies.forEach((c) => c());
    }
  }
  for (const file of files) {
    for (const { h, verse, text: word } of file.words) if (h.parentNode && !child(h, 'rest')) setWordOn(h, verse, word, plain ? (/^\d+$/.test(verse) ? verse : '1') : '1', () => [...file.el.getElementsByTagName('lyric')].filter((l) => text(l, 'text') && (!plain || verseOf(l) === verse)));
    for (const { m, voice, event, on } of file.holds) for (const h of event.heads) {
      const p = pitchOf(h), next = voice.events[voice.events.indexOf(event) + 1] ?? file.bars[m + 1]?.voices.filter((v) => v.staff === voice.staff).map((v) => v.events[0]).find((e) => e && !e.rest && e.heads.some((x) => pitchOf(x) === p));
      const there = next?.heads.find((x) => pitchOf(x) === p);
      if (!on.get(p)) cut(h, 'start');
      else if (there || (!next && m === file.bars.length - 1)) { tie(h, 'start'); if (there) tie(there, 'stop'); }
    }
    for (const line of lines) if (line.part === file.of) slur(file.bars, line);
    if (!file.touched.size) continue;
    ties(file.bars, file.touched);
    for (const m of file.touched) signs(file.bars[m]);
  }
}
/** Which of the corrected pitches a line of its own sings: the same place in the chord it had before. */
function heardOf(pitches: string[], src: Event | null, was: Event | null, line: number, lines: number): string[] {
  if (src && src.pitches.length === was?.pitches.length) return pitches;
  const k = src && !src.rest && was ? was.pitches.indexOf(src.pitches[0]) : -1;
  const rank = k >= 0 ? (was!.pitches.length === pitches.length ? k : k === 0 ? 0 : pitches.length - 1) : lines > 1 ? Math.max(0, pitches.length - 1 - line) : pitches.length - 1;
  return [pitches[Math.min(rank, pitches.length - 1)]];
}
/** Which printed voice a line of its own (divided or as sung) sings here; settled for all of them before anything changes. */
const owners = new WeakMap<Voice, string | null>();
function ownerOf(line: Voice, voices: Voice[], all: () => Voice[]): string | null {
  if (owners.has(line)) return owners.get(line)!;
  const lines = all(), fits = lines.map((l) => voices.map((v) => l.events.filter((e) => v.events.some((x) => x.onset === e.onset && x.ticks === e.ticks && (e.rest ? x.rest : x.pitches.some((p) => e.pitches.includes(p))))).length / Math.max(1, l.events.length, v.events.length)));
  const own = fits.map((f, nth) => {
    const best = Math.max(...f), tied = f.flatMap((x, i) => (x === best ? [i] : []));
    // In unison the upper line takes the first voice.
    return voices.length < 2 ? 0 : best < 0.5 ? -1 : tied[Math.min(tied.length - 1, Math.floor((nth * tied.length) / lines.length))];
  });
  // Nearly in unison all lines can lean to one voice: the other then has the line it stands closest to.
  voices.forEach((_, v) => {
    if (own.includes(v)) return;
    const free = own.flatMap((o, n) => (fits[n][v] >= 0.5 && own.filter((x) => x === o).length > 1 ? [n] : []));
    if (free.length) own[v ? free[free.length - 1] : free[0]] = v;
  });
  lines.forEach((l, n) => owners.set(l, voices[own[n]]?.voice ?? null));
  return owners.get(line) ?? null;
}

/** An event by the note element it was drawn from: what one points at in the engraving. */
export function eventsByNote(doc: Document, idOf: (note: Element) => string | null): Map<string, Where & { event: number; head: number }> {
  const out = new Map<string, Where & { event: number; head: number }>();
  partsOf(doc).forEach((part, p) => readPart(part).forEach((bar, measure) => bar.voices.forEach((v) => v.events.forEach((e, event) => e.heads.forEach((h, head) => {
    const id = idOf(h);
    if (id) out.set(id, { measure, part: p, staff: v.staff, voice: v.voice, event, head });
  })))));
  return out;
}
