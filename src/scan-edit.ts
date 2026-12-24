/**
 * Corrections of a scan. What was read is never overwritten: a correction says how one voice of one printed measure
 * should read instead, and is laid over the notes as printed, with divided voices, and as sung. The page and the server
 * use the same code, so what one sees and hears here is what becomes the song.
 *
 * A measure keeps its length: what one note gains, the next one gives.
 */

/** A note, chord or rest after the correction. What is left out stays as it was read. */
export interface EditedNote {
  /** Which event of the voice as read it was; null: it was not there. */
  from: number | null;
  /** "4", "8.", "8t" (of a triplet). */
  length?: string;
  /** As they sound, lowest first ("F#4"); empty: a rest. */
  pitches?: string[];
  /** Syllables that changed; "-" at the end joins the next one, empty takes it away. */
  words?: { verse: string; text: string }[];
}
export interface CellEdit { measure: number; part: number; staff: string; voice: string; notes: EditedNote[] }
/** settled: printed measures someone has looked at. */
export interface Edits { cells: CellEdit[]; settled: number[] }
export interface Reading { measure: number; part: number; notes: [string, string][] }
export interface Where { measure: number; part: number; staff: string; voice: string }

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
}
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
  return children(part, 'measure').map((el) => {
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
      last = { heads: [e], graces, onset: at, ticks, length: lengthOf(e), pitches: rest ? [] : [pitchOf(e)], rest, drum: !!child(e, 'unpitched'), ties: [held] };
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
export interface Shown { from: number | null; length: string | null; ticks: number; pitches: string[]; rest: boolean; drum: boolean; ties: boolean[]; words: Map<string, string> }

/** The notes as printed and what people changed in them. */
export class ScanEdits {
  private parts: Bar[][];
  private cells = new Map<string, CellEdit>();
  private settledSet: Set<number>;
  private past: Edits[] = [];

  constructor(private doc: Document, edits: Edits = { cells: [], settled: [] }) {
    this.parts = partsOf(doc).map(readPart);
    this.settledSet = new Set(edits.settled);
    for (const c of edits.cells) if (this.events(c)) this.cells.set(key(c), c);
  }

  get edits(): Edits { return { cells: [...this.cells.values()], settled: [...this.settledSet].sort((a, b) => a - b) }; }
  get canUndo() { return this.past.length > 0; }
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

  private remember() { this.past.push(this.edits); if (this.past.length > 200) this.past.shift(); }
  undo() {
    const before = this.past.pop();
    if (!before) return;
    this.cells = new Map(before.cells.map((c) => [key(c), c]));
    this.settledSet = new Set(before.settled);
  }
  settle(measure: number, on: boolean) {
    this.remember();
    if (on) this.settledSet.add(measure);
    else this.settledSet.delete(measure);
  }
  /** Back to what was read. */
  reset(measure: number) {
    this.remember();
    for (const [k, c] of this.cells) if (c.measure === measure) this.cells.delete(k);
  }

  private write(w: Where, notes: Shown[]) {
    const events = this.events(w)!, kept = events.map((_, from) => shownNotes(events, [{ from }])[0]);
    const edited = notes.map((n): EditedNote => {
      const was = n.from === null ? undefined : kept[n.from], out: EditedNote = { from: n.from };
      if (n.length && n.length !== was?.length) out.length = n.length;
      if (!was || n.pitches.join() !== was.pitches.join() || n.rest !== was.rest) out.pitches = n.rest ? [] : n.pitches;
      const words = [...new Set([...n.words.keys(), ...(was?.words.keys() ?? [])])].filter((v) => (n.words.get(v) ?? '') !== (was?.words.get(v) ?? ''));
      if (words.length && !n.rest) out.words = words.map((verse) => ({ verse, text: n.words.get(verse) ?? '' }));
      return out;
    });
    const plain = edited.length === events.length && edited.every((n, i) => n.from === i && Object.keys(n).length === 1);
    if (plain) this.cells.delete(key(w));
    else this.cells.set(key(w), { measure: w.measure, part: w.part, staff: w.staff, voice: w.voice, notes: edited });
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
  private forget() { this.past.pop(); return false; }

  /** Whether a length can be given here. */
  fits(w: Where, i: number, length: string) { return !!relengthen(this.show(w), i, length); }
  setLength(w: Where, i: number, length: string): boolean {
    const next = relengthen(this.show(w), i, length);
    if (!next) return false;
    this.remember();
    this.write(w, next);
    return true;
  }
  /** Two of half the length; the syllable stays with the first. */
  split(w: Where, i: number): boolean {
    const notes = this.show(w), n = notes[i], half = n && BY_TICKS.get(n.ticks / 2);
    if (!half) return false;
    this.remember();
    notes.splice(i, 1, { ...n, length: half, ticks: n.ticks / 2, ties: n.ties.map(() => false) }, { ...n, from: null, length: half, ticks: n.ticks / 2, words: new Map() });
    this.write(w, notes);
    return true;
  }
  /** Takes one head of a chord away, or the whole note: its time goes to the one before (else the one after). */
  remove(w: Where, i: number, head: number): boolean {
    const notes = this.show(w), n = notes[i];
    if (!n || (notes.length < 2 && n.pitches.length < 2)) return false;
    this.remember();
    if (n.pitches.length > 1) notes[i] = { ...n, pitches: n.pitches.filter((_, k) => k !== head), ties: n.ties.filter((_, k) => k !== head) };
    else {
      const to = notes[i - 1] ? i - 1 : i + 1, long = notes[to].ticks + n.ticks, length = BY_TICKS.get(long);
      if (length) notes[to] = { ...notes[to], length, ticks: long };
      notes.splice(i, 1, ...(length ? [] : fill(n.ticks).map(rest)));
    }
    this.write(w, notes);
    return true;
  }
  /** A rest becomes a note and the other way round. The note comes back as it was, or stands where the one before does. */
  toggleRest(w: Where, i: number): boolean {
    const notes = this.show(w), n = notes[i], was = n && n.from !== null ? shownNotes(this.events(w)!, [{ from: n.from }])[0] : undefined;
    if (!n) return false;
    if (!n.rest) {
      this.remember();
      notes[i] = { ...n, rest: true, pitches: [], ties: [], words: new Map() };
      this.write(w, notes);
      return true;
    }
    const around = [...notes.slice(0, i).reverse(), ...notes.slice(i + 1), ...this.near(w)].find((x) => !x.rest && !x.drum);
    const pitches = was && !was.rest ? was.pitches : around ? [around.pitches[around.pitches.length - 1]] : null, length = n.length ?? BY_TICKS.get(n.ticks);
    if (!pitches || !length || (was?.drum && was.rest)) return false;
    this.remember();
    notes[i] = { ...n, length, rest: false, pitches, ties: was && !was.rest ? was.ties : pitches.map(() => false), words: was?.words ?? new Map(), drum: was?.drum ?? false };
    this.write(w, notes);
    return true;
  }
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
    if (clean && clean !== '-') words.set(verse, clean);
    else words.delete(verse);
    notes[i] = { ...n, words };
    this.write(w, notes);
    return true;
  }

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
    for (const w of this.voicesIn(measure, part)) this.cells.delete(key(w));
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
      return { from: from[i], length: t.length, ticks: t.ticks, pitches: t.pitches, rest: !t.pitches.length, drum: false, ties: alike ? was.ties : t.pitches.map(() => false), words: t.pitches.length ? was?.words ?? new Map() : new Map() };
    }));
  }
}
const key = (w: Where) => [w.measure, w.part, w.staff, w.voice].join('|');
const sum = (v: number[]) => v.reduce((a, b) => a + b, 0);
const rest = (length: string): Shown => ({ from: null, length, ticks: ticksOf(length), pitches: [], rest: true, drum: false, ties: [], words: new Map() });

function shownNotes(events: Event[], notes: EditedNote[]): Shown[] {
  return notes.map((n) => {
    const was = n.from === null ? undefined : events[n.from], pitches = n.pitches ?? was?.pitches ?? [], isRest = n.pitches ? !n.pitches.length : was?.rest ?? true;
    const words = new Map(was && !isRest ? wordsOf(was) : []);
    for (const w of n.words ?? []) if (w.text) words.set(w.verse, w.text); else words.delete(w.verse);
    return { from: n.from, length: n.length ?? was?.length ?? null, ticks: n.length ? ticksOf(n.length) : was?.ticks ?? 0, pitches: [...pitches], rest: isRest, drum: !!was?.drum && !n.pitches?.length && !isRest, ties: pitches.map((_, k) => (was && was.pitches.length === pitches.length ? was.ties[k] : false)), words };
  });
}

/** One note longer or shorter; the next gives or takes, a rest stands in where no single length would do. null: no room. */
function relengthen(notes: Shown[], i: number, length: string): Shown[] | null {
  const n = notes[i];
  if (!n) return null;
  let more = ticksOf(length) - n.ticks;
  if (!more) return n.length === length ? null : [...notes.slice(0, i), { ...n, length }, ...notes.slice(i + 1)];
  if (more > sum(notes.slice(i + 1).map((x) => x.ticks))) return null;
  const out = [...notes.slice(0, i), { ...n, length, ticks: ticksOf(length) }], after = notes.slice(i + 1);
  while (after.length && more >= after[0].ticks) more -= after.shift()!.ticks;
  const next = after.shift();
  if (more && !next) out.push(...fill(-more).map(rest)); // the last one got shorter
  else if (next) {
    const long = next.ticks - more, whole = BY_TICKS.get(long);
    if (!more) out.push(next);
    else if (whole) out.push({ ...next, length: whole, ticks: long });
    else if (next.rest) out.push(...fill(long).map(rest));
    else if (more < 0) out.push(...fill(-more).map(rest), next);
    else { const [first, ...others] = fill(long); out.push({ ...next, length: first, ticks: ticksOf(first) }, ...others.map(rest)); }
  }
  return [...out, ...after];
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
  const flags = (e: Event) => ({ '8': 1, '16': 2, '32': 3, '64': 4 }[/^\d+/.exec(e.length ?? '')?.[0] ?? ''] ?? 0);
  const groups: Event[][] = [];
  for (const e of voice.events) {
    e.heads.forEach((h) => drop(h, 'beam', ...(bar.voices.length === 1 ? ['stem'] : [])));
    const last = groups[groups.length - 1], before = last?.[last.length - 1];
    if (e.rest || !flags(e)) groups.push([]);
    else if (before && Math.floor(before.onset / bar.beat) === Math.floor(e.onset / bar.beat)) last.push(e);
    else groups.push([e]);
  }
  for (const group of groups.filter((g) => g.length > 1)) group.forEach((e, i) => {
    const lead = leadOf(e.heads);
    for (let level = 1; level <= flags(e); level++) {
      const left = i > 0 && flags(group[i - 1]) >= level, right = i < group.length - 1 && flags(group[i + 1]) >= level;
      put(lead, 'beam', left && right ? 'continue' : left ? 'end' : right ? 'begin' : i ? 'backward hook' : 'forward hook', { number: String(level) });
    }
  });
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

/** The signs that stand before the notes of a measure, from the key and what came before in it. */
function signs(bar: Bar) {
  const names: Record<string, string> = { '2': 'double-sharp', '1': 'sharp', '0': 'natural', '-1': 'flat', '-2': 'flat-flat' };
  const notes = bar.voices.flatMap((v) => v.events.filter((e) => !e.rest).flatMap((e) => e.heads.map((h) => ({ h, at: e.onset, staff: v.staff })))).sort((a, b) => a.at - b.at), now = new Map<string, number>();
  for (const { h, at, staff } of notes) {
    if (!child(h, 'pitch')) continue;
    const p = parsePitch(pitchOf(h)), line = staff + p.step + p.octave, held = children(h, 'tie').some((t) => t.getAttribute('type') === 'stop');
    const before = now.get(line) ?? keyAlter(bar.fifths, p.step);
    // A sign that was read stays, needed or not: setPitch has taken it away where the note is another.
    if (before !== p.alter && !(held && at === 0) && !child(h, 'accidental')) put(h, 'accidental', names[String(p.alter)]);
    if (!(held && at === 0)) now.set(line, p.alter);
  }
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
  const cut = (h: Element, type: string) => {
    for (const t of [...children(h, 'tie'), ...h.getElementsByTagName('tied')]) if (t.getAttribute('type') === type) t.remove();
    for (const n of children(h, 'notations')) if (!n.children.length) n.remove();
  };
  const ends = new Set(stops.map((s) => s.mate)), begins = new Set(starts.map((s) => s.mate)), near = (m: number) => touched.has(m) || (touched.has(m + 1) && m + 1 < bars.length);
  for (const s of starts) if (near(s.bar) && !ends.has(s.mate)) cut(s.h, 'start');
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
  const joins = word.endsWith('-') && word.length > 1, [spoken, ...others] = children(l, 'text');
  spoken.textContent = joins ? word.slice(0, -1) : word;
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
  const files = partsOf(doc).map((el, i) => ({ el, bars: readPart(el), of: partOf(i), touched: new Set<number>(), words: [] as { h: Element; verse: string; text: string }[] }));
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
        const lines = files.filter((f) => f.of === cell.part);
        for (const voice of bar.voices) {
          if (voice.staff !== cell.staff && at.voices.some((v) => v.staff !== cell.staff)) continue;
          if (plain && voice.voice !== cell.voice) continue;
          const owner = plain ? cell.voice : ownerOf(voice, at.voices.filter((v) => v.staff === cell.staff), () => lines.flatMap((f) => f.bars[m]?.voices.filter((v) => v.staff === voice.staff) ?? []));
          if (owner !== cell.voice) {
            // Two voices that take turns are sung by one line: it follows both, as far as only pitches change.
            const other = at.voices.find((v) => v.staff === cell.staff && v.voice === owner)?.events ?? [], order = lines.indexOf(file);
            const targets = voice.events.map((src): Target => {
              const was = src.rest ? undefined : before.find((x) => x.onset === src.onset && x.ticks === src.ticks && x.pitches.some((q) => src.pitches.includes(q))), n = was && cell.notes.find((x) => x.from === before.indexOf(was));
              return !n?.pitches?.length || n.length || other.some((x) => x.onset === src.onset && !x.rest) ? { src } : { src, pitches: heardOf(n.pitches, src, was!, order, lines.length) };
            });
            if (owner !== null && targets.some((t) => t.pitches)) { writeVoice(file.el, bar, voice, targets); file.touched.add(m); }
            continue;
          }
          const targets = cell.notes.map((n): Target => {
            const was = n.from === null ? null : before[n.from];
            const src = plain ? (was ? voice.events[n.from!] : null) : was && voice.events.find((e) => e.onset === was.onset) || null;
            let pitches = n.pitches ?? (src ? undefined : was?.rest ? [] : was?.pitches);
            if (pitches?.length && !plain) pitches = heardOf(pitches, src, was, lines.indexOf(file), lines.length);
            return { src, length: n.length ?? (src?.ticks === was?.ticks ? undefined : was?.length ?? BY_TICKS.get(was?.ticks ?? 0)), pitches };
          });
          if (!plain && new Set(targets.map((t) => t.src).filter(Boolean)).size !== targets.filter((t) => t.src).length) continue;
          writeVoice(file.el, bar, voice, targets);
          file.touched.add(m);
          cell.notes.forEach((n, i) => {
            const h = voice.events[i].heads.find((x) => lyricsOf(x).length) ?? leadOf(voice.events[i].heads);
            mine.add(h);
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
