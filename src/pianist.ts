import { ownDynamics } from './dynamics';
import type { Articulation, MeasureInfo, NoteEvent, Score, ScoreMark } from './score';

// The pianist: how the grand piano plays a score. Written notes are all alike; a player leans on the heavy
// beats, lets the voice that leads come forward, shapes phrases, sings text on the piano (a "the" lighter
// than the word after it) and plucks "doo" and "ba" -- by rule, from what the score says, the same every
// time and on every device (the notes stay together in a shared rehearsal). The tempo is never bent: the
// light and the other devices run on it. Tuned by ear with the owner on choral and pop a cappella scores
// (docs/areas/singing.md); how a stroke becomes sound is pianoSamples.ts.

/** How one note is played. */
export interface Touch {
  shape: number; // how hard the key is struck, without the voice's place in the ensemble (about 1..127)
  balance: number; // ... and what that place adds: the leading voice forward, the accompanying ones back
  shift: number; // seconds after its place (negative: before)
  release: Release;
  /** How surely this voice has the melody here: 1 printed, or text over "doo"; less where all sing alike; 0 it accompanies. */
  leads: number;
  /** The lowest voice sounding (and not the leading one). */
  bass: boolean;
}
export type Release = 'staccato' | 'staccatissimo' | 'hold' | 'breath' | 'bass' | 'plucked' | 'dabbed' | 'phrase-end' | 'repeated' | 'slurred' | 'leap' | 'joined';

const LEADING = 6.5;
const LIKELY = 0.6;
const clamp = (x: number, low: number, high: number) => Math.max(low, Math.min(high, x));

/** How hard the note is struck (MIDI velocity). A voice someone practises (`chosen`) is played as the leading one. */
export function strengthOf(touch: Touch, chosen = false): number {
  return clamp(touch.shape + (chosen ? Math.max(LEADING, touch.balance) : touch.balance), 16, 118);
}

/** How long the key is held for a note written `written` seconds long. */
export function heldFor(touch: Touch, written: number): number {
  const change = (() => {
    switch (touch.release) {
      case 'staccato': return Math.max(0.09, written * 0.45) - written;
      case 'staccatissimo': return Math.max(0.09, written * 0.3) - written;
      case 'hold': return 0;
      case 'breath': return -Math.min(0.2, written * 0.2);
      case 'bass': return -Math.min(0.05, written * 0.12); // a plucked bass rings on
      case 'plucked': return -written * 0.5; // "bap", "doot"
      case 'dabbed': return -written * 0.28; // "doo", "ba"
      case 'phrase-end': return -Math.min(0.14, written * 0.12);
      case 'repeated': return -Math.min(0.05, written * 0.15);
      case 'slurred': return Math.min(0.07, written * 0.2);
      case 'leap': return Math.min(0.01, written * 0.15);
      case 'joined': return Math.min(0.045, written * 0.15);
    }
  })();
  return Math.max(Math.min(written, 0.06), written + Math.min(0.07, change));
}

/** Whether a gap follows in which the strings are heard ringing on; elsewhere the next note covers it. */
export function leavesGap(touch: Touch): boolean {
  return !['hold', 'bass', 'repeated', 'slurred', 'leap', 'joined'].includes(touch.release);
}

// ---- Words and sound syllables -------------------------------------------------------------------

const list = (text: string) => new Set(text.split(' '));
// Little words a singer passes over (English, German, Latin, French, Italian, Spanish).
const SMALL = list('a an and as at be but by for from her his i in is it me my no nor of on or our so that the thee they thy to us was we were with you your am are been had has have who which when then this these '
  + 'auf aus bei das dem den der des die dir du ein eine einer eines einem einen er es für ich im ins ist mein mich mir mit nicht sich sie sind so um und uns von vor war wir zu zum zur '
  + 'et in ad cum de ex per pro qui que est non te tu ut sed ab se le la les un une des je il elle en au aux lo gli di da del della e che con si mi ti el los las y por');
const PREFIX = /^(a|be|ge|ver|er|ent|zer|de|re|un)$/;
const SOUND = /^(?:(?:b|d|dw|bw|w|n|h|j|l|y|sh|ch|t|p|k|dl|r|f|z)?(?:oo+|u+|a+|o+|e+|i+)h?(?:p|t|m|n|w|ng)?|[dnmtb]?[mn]+|[td]s+|ks+|pf+|sh+|tss*)$/;
const ALSO_SOUND = /^(?:g|k|d|t|dj|dju|djun|dip|bip|bop|dap|doot|dat|dn|dnn|dun|yah|dah|hoo|woah|whoa|bow|dow|jun|ooh|aah|mhm|hmm+|sha|shu|chu|tch|pah|tah|kah)$/;
const OPEN_SOUND = /^(dum|doom|dun|bum|bom|wow|pum|tum)$/;
// Both a word and a sound ("du", "do", "la", "oh"): the neighbours decide.
const EITHER = list('du do so no oh la da ah o a na ya yeah hey hum di ma ba pa wo ja je ha he');
const WORD = list('i in on an at to me be we my by up it due die thy you say see way day low now how men mein ein un am him his but not that had has let get got set sit sat hot cut put run sun son sin win won man ten hit hat bad bat bit bed red dead nun tun tut hut mut zum zur nie wie sie zu um ob er es ei tot rot rat bin hin nur wen den dem wem nah weh she they');

const letters = (text?: string) => (text ?? '').toLowerCase().normalize('NFC').replace(/[^\p{L}]/gu, '');
type Kind = 'sound' | 'word' | 'either';
function kindOf(text?: string): Kind {
  const w = letters(text);
  if (EITHER.has(w)) return 'either';
  if (ALSO_SOUND.test(w)) return 'sound';
  if (!w || WORD.has(w) || !SOUND.test(w)) return 'word';
  return /[aeiou](n|m|ng|w)$/.test(w) && !OPEN_SOUND.test(w) ? 'either' : 'sound';
}

/** Of a voice's notes, those sung on a sound ("doo", "ba", "dm", "ooh") rather than on text. */
export function soundSyllables(notes: readonly NoteEvent[]): Set<NoteEvent> {
  const sung = notes.filter((n) => n.lyric);
  const kinds: Kind[] = [];
  // A word of several syllables is a sound only if none of them says otherwise.
  for (let i = 0; i < sung.length;) {
    let j = i;
    while (j < sung.length - 1 && sung[j].lyricJoin) j++;
    const word = sung.slice(i, j + 1).map((n) => kindOf(n.lyric));
    const kind: Kind = word.includes('word') ? 'word' : word.includes('sound') ? 'sound' : 'either';
    for (; i <= j; i++) kinds.push(kind);
  }
  const sounds = new Set<NoteEvent>();
  sung.forEach((n, i) => {
    if (kinds[i] === 'word') return;
    let votes = 0;
    for (let k = Math.max(0, i - 5); k <= Math.min(sung.length - 1, i + 5); k++) {
      if (k === i) continue;
      votes += kinds[k] === 'sound' ? 1 : kinds[k] === 'word' ? -1 : letters(sung[k].lyric) === letters(n.lyric) ? 0.8 : 0.15;
    }
    if (votes > (kinds[i] === 'sound' ? -7 : 0)) sounds.add(n);
  });
  return sounds;
}

// ---- The bar ---------------------------------------------------------------------------------------

/** A place in the bar: its weight (3 the first beat, 2 the bar's half, 1 a beat, 0 between beats), the beat's length, the bar's, and how far into it. */
interface Place { weight: number; pulse: number; length: number; at: number }

function metreOf(measures: readonly MeasureInfo[]): (beat: number) => Place {
  return (beat) => {
    let lo = 0;
    let hi = measures.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (measures[mid].startBeat <= beat + 1e-6) lo = mid;
      else hi = mid - 1;
    }
    const m = measures[lo];
    if (!m) return { weight: beat % 1 < 1e-6 ? 1 : 0, pulse: 1, length: 4, at: beat % 4 };
    const length = (m.beats * 4) / m.beatType;
    const compound = m.beatType >= 8 && m.beats % 3 === 0 && m.beats > 3;
    const pulse = compound ? 1.5 : m.beatType === 2 && length > 4.01 ? 2 : 1;
    let at = beat - m.startBeat;
    // An upbeat bar counts from its end.
    const real = (measures[lo + 1]?.startBeat ?? m.startBeat + length) - m.startBeat;
    if (lo === 0 && real < length - 1e-6) at += length - real;
    const beats = at / pulse;
    const count = Math.round(length / pulse);
    const weight = at < 0.02 ? 3 : Math.abs(beats - Math.round(beats)) >= 0.02 ? 0 : count % 2 === 0 && Math.round(beats) === count / 2 ? 2 : 1;
    return { weight, pulse, length, at };
  };
}

// ---- Dynamics --------------------------------------------------------------------------------------

const STEPS: Record<string, number> = { ppp: -3, pp: -2, p: -1, mp: -0.5, mf: 0, f: 1, ff: 2, fff: 3, sfp: -1, fp: -1 };
const STRUCK = list('sf sfz fz rfz sffz sfp fp');
const STRENGTHS = [24, 34, 46, 58, 70, 86, 102, 114]; // ppp ... ffff

const strengthAt = (step: number) => {
  const i = clamp(step + 4, 0, 7);
  const k = Math.min(6, Math.floor(i));
  return STRENGTHS[k] + (STRENGTHS[k + 1] - STRENGTHS[k]) * (i - k);
};

/** The printed level at a beat, from marks in order: the last dynamic, and the hairpins since. */
function levelCurve(marks: readonly ScoreMark[]): (beat: number) => number {
  const levels = marks.filter((m) => m.kind === 'dynamic' && m.text.toLowerCase() in STEPS).map((m) => ({ beat: m.beat, step: STEPS[m.text.toLowerCase()] }));
  const hairpins = marks.filter((m) => m.kind === 'wedge' && m.endBeat !== undefined);
  return (beat) => {
    const from = levels.findLast((l) => l.beat <= beat + 1e-6);
    let step = from?.step ?? 0;
    for (const w of hairpins) {
      if (w.beat > beat + 1e-6 || w.beat < (from?.beat ?? -Infinity) - 1e-6) continue;
      const end = w.endBeat!;
      const to = levels.find((l) => l.beat >= end - 1e-6 && l.beat <= end + 1)?.step ?? step + (w.text === 'crescendo' ? 0.8 : -0.8);
      step += (to - step) * Math.min(1, (beat - w.beat) / Math.max(1e-6, end - w.beat));
    }
    return step;
  };
}

// ---- Phrases, and who leads --------------------------------------------------------------------------

/** A voice's notes in phrases: up to a rest, a sentence mark, or a long note at a word's end after about two bars. */
function phrasesOf(notes: readonly NoteEvent[], place: (beat: number) => Place): NoteEvent[][] {
  const phrases: NoteEvent[][] = [];
  const typical = notes.map((n) => n.durationBeats).sort((a, b) => a - b)[notes.length >> 1] || 1;
  let phrase: NoteEvent[] = [];
  notes.forEach((n, i) => {
    phrase.push(n);
    const end = n.startBeat + n.durationBeats;
    const next = notes[i + 1];
    const span = end - phrase[0].startBeat;
    const bar = place(n.startBeat).length;
    const long = n.durationBeats >= Math.max(1.5, typical * 2);
    const wordEnds = !n.lyricJoin && !n.lyricExtend;
    if (!next || next.startBeat > end + 0.2 || /[,.:;!?]["”»']?$/.test(n.lyric ?? '')
      || (span >= bar * 2 - 1e-6 && long && wordEnds) || (span >= bar * 4 - 1e-6 && wordEnds && place(next.startBeat).weight >= 2)) {
      phrases.push(phrase);
      phrase = [];
    }
  });
  return phrases;
}

type Voice = { id: string; name: string; notes: NoteEvent[] };

/** Which voice leads at a beat: read from two bars at a time -- text before sounds, then movement, then height -- and smoothed. */
function leaderOf(voices: readonly Voice[], measures: readonly MeasureInfo[], total: number, sounds: Set<NoteEvent>): (beat: number) => { voice: number; sure: boolean } {
  const size = (measures[0] ? (measures[0].beats * 4) / measures[0].beatType : 4) * 2;
  const named = voices.findIndex((v) => /\b(mel|melod\w*|lead|solo\w*|cantus firmus)\b/i.test(v.name));
  const count = Math.max(1, Math.ceil(total / size - 1e-6));
  const windows = voices.map((v) => {
    const cells = Array.from({ length: count }, () => ({ n: 0, lyrics: 0, words: 0, pitches: new Set<number>(), sum: 0 }));
    for (const n of v.notes) {
      const c = cells[clamp(Math.floor(n.startBeat / size + 1e-6), 0, count - 1)];
      c.n++;
      c.sum += n.midi;
      c.pitches.add(n.midi);
      if (n.lyric) c.lyrics++;
      if (n.lyric && !sounds.has(n)) c.words++;
    }
    return cells;
  });
  const scores = Array.from({ length: count }, (_, w) => {
    const row = windows.map((cells) => cells[w]);
    const alive = row.filter((c) => c.n);
    if (!alive.length) return { sure: false, row: voices.map(() => 0) };
    const highest = Math.max(...alive.map((c) => c.sum / c.n));
    const most = Math.max(...alive.map((c) => c.pitches.size));
    const texted = (c: (typeof row)[number]) => c.lyrics > 0 && c.words / c.lyrics > 0.5;
    const mixed = alive.some(texted) && alive.some((c) => c.lyrics > 0 && !texted(c));
    return { sure: mixed || named >= 0, row: row.map((c, i) => (!c.n ? -99 : (i === named ? 3 : 0) + (mixed ? (texted(c) ? 4 : -2) : 0) + (1.2 * c.pitches.size) / most + 2 * clamp(1 - (highest - c.sum / c.n) / 12, -1, 1))) };
  });
  const leaders = scores.map((_, w) => {
    const means = voices.map((_, i) => {
      let sum = 0;
      let weight = 0;
      for (const d of [-1, 0, 1]) {
        const s = scores[w + d]?.row[i];
        if (s === undefined || s <= -90) continue;
        const share = d ? 0.5 : 1;
        sum += s * share;
        weight += share;
      }
      return weight ? sum / weight : -99;
    });
    return { voice: means.indexOf(Math.max(...means)), sure: scores[w].sure };
  });
  return (beat) => leaders[clamp(Math.floor(beat / size + 1e-6), 0, count - 1)];
}

/** "Mel.", "Solo", "Lead" printed over the voices: that voice leads until another gets one. Null where it isn't printed. */
function printedLeader(marks: readonly ScoreMark[], voices: readonly Voice[]): ((beat: number) => number | null) | null {
  const printed = marks
    .filter((m) => (m.kind === 'words' || m.kind === 'tempo') && /^\W*(mel(\.|od\w*)?|solo|lead)\W*$/i.test(m.text))
    .map((m) => ({ beat: m.beat, voice: voices.findIndex((v) => v.id === m.partId), solo: /solo/i.test(m.text) }))
    .filter((m) => m.voice >= 0);
  if (printed.length < 2) return null;
  return (beat) => {
    let now: (typeof printed)[number] | null = null;
    for (const m of printed) {
      if (m.beat > beat + 0.6) break;
      if (now && now.beat > m.beat - 1 && now.solo && !m.solo) continue; // a solo is over the melody printed with it
      now = m;
    }
    return now && beat - now.beat < 64 ? now.voice : null;
  };
}

// ---- The playing -----------------------------------------------------------------------------------

const GROOVES = /\b(rock|funk|funky|groove|disco|latin|bossa|samba|beat|shuffle|reggae)\b/i;
const DEFAULT_BPM = 100;
const at = (n: NoteEvent) => `${n.midi}@${n.startBeat.toFixed(2)}`;

/** How every note of the score is played. */
export function playingOf(score: Score): Map<NoteEvent, Touch> {
  const touches = new Map<NoteEvent, Touch>();
  let seed = 11;
  const chance = () => ((seed = (seed * 16807) % 2147483647) / 2147483647) * 2 - 1;
  const secPerBeat = 60 / (score.tempo && score.tempo > 0 ? score.tempo : DEFAULT_BPM);
  const measures = score.measures;
  const place = metreOf(measures);
  const playable = score.notes.filter((n) => Number.isFinite(n.startBeat) && Number.isFinite(n.durationBeats));
  const voices: Voice[] = score.parts
    .map((p) => ({ id: p.id, name: p.name ?? '', notes: playable.filter((n) => n.partId === p.id && !n.unpitched).sort((a, b) => a.startBeat - b.startBeat || b.midi - a.midi) }))
    .filter((v) => v.notes.length);

  // The drums: two and four a little forward, what lies between the beats back.
  for (const n of playable) {
    if (!n.unpitched) continue;
    const p = place(n.startBeat);
    touches.set(n, { shape: (p.length === 4 && Math.abs((p.at % 2) - 1) < 0.02 ? 72 : p.weight > 0 ? 64 : 52) + accentOf(n), balance: 0, shift: 0, release: 'hold', leads: 0, bass: false });
  }
  const all = voices.flatMap((v) => v.notes);
  if (!all.length) return touches;

  const marks = [...(score.marks ?? [])].sort((a, b) => a.beat - b.beat);
  const sounds = new Set(voices.flatMap((v) => [...soundSyllables(v.notes)]));
  const total = all.reduce((end, n) => Math.max(end, n.startBeat + n.durationBeats), 0);
  const guessed = leaderOf(voices, measures, total, sounds);
  const printed = printedLeader(marks, voices);
  const shared = levelCurve(marks);
  const unison = new Map<string, number>();
  for (const n of all) unison.set(at(n), (unison.get(at(n)) ?? 0) + 1);

  // At each beat something starts: the lowest note sounding, and whether other notes are held into it.
  const sounding = new Map<number, { low: number; held: NoteEvent[] }>();
  {
    const order = [...all].sort((a, b) => a.startBeat - b.startBeat);
    let active: NoteEvent[] = [];
    for (let i = 0; i < order.length;) {
      const beat = order[i].startBeat;
      active = active.filter((n) => n.startBeat + n.durationBeats > beat + 1e-6);
      const held = active;
      active = [...active];
      while (i < order.length && order[i].startBeat === beat) active.push(order[i++]);
      sounding.set(beat, { low: active.reduce((low, n) => Math.min(low, n.midi), 999), held });
    }
  }

  // The groove, 0..1 -- drums, swing, many syncopations: the beat stands firm, syncopations and bass carry, two and four count.
  const nextPulse = (n: NoteEvent, p: Place) => n.startBeat + p.pulse - (((p.at % p.pulse) + p.pulse) % p.pulse);
  const syncopated = (n: NoteEvent, p: Place) => p.weight === 0 && n.startBeat + n.durationBeats > nextPulse(n, p) + 0.1;
  const share = (test: (n: NoteEvent) => boolean) => all.reduce((k, n) => k + (test(n) ? 1 : 0), 0) / all.length;
  const groove = clamp(Math.max(
    Math.min(0.6, (share((n) => syncopated(n, place(n.startBeat))) - 0.04) / 0.2),
    Math.min(0.6, share((n) => Math.abs((n.startBeat % 0.5) - 0.25) < 0.02) * 3),
    marks.some((m) => (m.kind === 'words' || m.kind === 'tempo') && GROOVES.test(m.text)) || score.swung ? 0.8 : 0,
    playable.some((n) => n.unpitched) ? 0.9 : 0,
  ), 0, 1);
  const crowd = clamp((voices.length - 4) * -0.8, -6, 0);

  voices.forEach((voice, index) => {
    const own = ownDynamics(marks.filter((m) => m.partId === voice.id && (m.kind === 'dynamic' || m.kind === 'wedge')));
    const level = own ? levelCurve(own) : shared;
    const struck = marks.filter((m) => m.partId === voice.id && m.kind === 'dynamic' && STRUCK.has(m.text.toLowerCase())).map((m) => m.beat);
    const centre = voice.notes.reduce((sum, n) => sum + n.midi, 0) / voice.notes.length;
    let previousEnd = -9;
    for (const phrase of phrasesOf(voice.notes, place)) {
      const from = phrase[0].startBeat;
      const to = phrase.reduce((end, n) => Math.max(end, n.startBeat + n.durationBeats), 0);
      const span = to - from;
      const mean = phrase.reduce((sum, n) => sum + n.midi, 0) / phrase.length;
      const sung = phrase.filter((n) => n.lyric);
      const onSounds = sung.length > 0 && sung.filter((n) => sounds.has(n)).length > sung.length / 2;
      // It grows toward its highest (longest) note and falls after it.
      let top = phrase[0];
      for (const n of phrase) if (n.midi > top.midi || (n.midi === top.midi && n.durationBeats >= top.durationBeats)) top = n;
      const peak = clamp((top.startBeat - from) / span || 0.5, 0.35, 0.8);
      const height = phrase.length < 3 ? 0 : clamp(span * secPerBeat * 2.2, 3, 9) * (onSounds ? 0.4 : 1) * (1 - 0.3 * groove);
      const enters = from - previousEnd >= 1 - 1e-6 && !onSounds && !!sounding.get(from)?.held.some((n) => n.partId !== voice.id);
      previousEnd = to;
      let drift = chance() * 0.004;

      phrase.forEach((n, i) => {
        const p = place(n.startBeat);
        const end = n.startBeat + n.durationBeats;
        const through = (n.startBeat - from) / Math.max(1, span);
        const arc = phrase.length < 3 ? 0 : (through < peak ? through / peak : 1 - ((through - peak) / (1 - peak)) * 1.2) * height - height * 0.45;

        // A syncopation has the weight of the beat it anticipates.
        const sync = syncopated(n, p);
        const weight = sync ? Math.max(1.5, place(nextPulse(n, p)).weight) : p.weight;
        const backbeat = p.length === 4 && Math.abs((p.at % 2) - 1) < 0.02;
        const beatWeight = [-4.5 + 1.5 * groove, -2 + (backbeat ? 3 * groove : 0), 1 - 0.5 * groove, 3.5 - 1.5 * groove][Math.floor(weight)] + (sync ? 1.5 + 2 * groove : 0);

        const word = letters(n.lyric);
        const sound = sounds.has(n);
        const strong = p.weight >= 2 || n.durationBeats > 1.5 || sync;
        const begins = !!n.lyric && !phrase[i - 1]?.lyricJoin;
        let text = 0;
        if (n.lyric && !sound) {
          if (begins && !n.lyricJoin && SMALL.has(word)) text = p.weight === 3 || n.durationBeats > 1.5 || sync ? -1 : -5;
          else if (begins && n.lyricJoin && PREFIX.test(word) && !strong) text = -4;
          else if (!begins && !n.lyricJoin && !strong) text = -2;
          else text = 1;
        } else if (!n.lyric && sung.length) text = -3; // further notes on the same syllable run on
        const length = clamp(Math.log2(Math.max(0.5, (n.durationBeats * secPerBeat) / 0.45)) * 2, -2, 4);

        const told = printed?.(n.startBeat) ?? null;
        const guess = guessed(n.startBeat);
        const leads = (told ?? guess.voice) === index;
        const bass = !leads && n.midi < 60 && n.midi <= (sounding.get(n.startBeat)?.low ?? 0);
        const doubled = unison.get(at(n)) ?? 1;
        const accent = accentOf(n) + (struck.some((beat) => n.startBeat >= beat - 0.02 && n.startBeat < beat + 0.2) ? 14 : 0);

        const next = phrase.slice(i + 1).find((o) => o.startBeat > n.startBeat + 1e-6);
        const shape = strengthAt(level(n.startBeat + 0.01)) + accent + arc + beatWeight + text + length
          + clamp((n.midi - mean) * 0.45, -5, 5) + clamp((mean - centre) * 1.1, -6, 7) + chance() * 2.2;
        const balance = (leads ? LEADING : bass ? 1 + 2.5 * groove : (onSounds ? -8 : -7) + (enters && i < 4 ? 4 - i : 0)) + crowd
          - (doubled > 1 ? (6 * Math.log2(doubled)) / 1.6 : 0);
        drift = drift * 0.7 + chance() * 0.0035 * (1 - 0.5 * groove);
        touches.set(n, {
          shape,
          balance,
          // Hammers struck hard arrive earlier; the bass a touch before the others.
          shift: 0.012 - (clamp(shape + balance, 16, 118) / 120) * 0.018 + drift - (bass ? 0.003 : 0),
          leads: !leads ? 0 : told !== null || guess.sure ? 1 : LIKELY,
          bass,
          release: releaseOf(n, next, { word, sound, bass, groove, sung: sung.length > 0, seconds: (end - n.startBeat) * secPerBeat }),
        });
      });
    }
  });
  return touches;
}

const has = (n: NoteEvent, a: Articulation) => !!n.articulations?.includes(a);
const accentOf = (n: NoteEvent) => (has(n, 'strong-accent') ? 16 : has(n, 'accent') ? 11 : 0) + (has(n, 'tenuto') ? 3 : 0);

function releaseOf(n: NoteEvent, next: NoteEvent | undefined, is: { word: string; sound: boolean; bass: boolean; groove: number; sung: boolean; seconds: number }): Release {
  if (has(n, 'staccatissimo')) return 'staccatissimo';
  if (has(n, 'staccato') || (has(n, 'strong-accent') && is.seconds < 0.6)) return 'staccato';
  if (has(n, 'tenuto')) return next?.midi === n.midi ? 'repeated' : 'hold';
  if (has(n, 'breath-mark')) return 'breath';
  if (is.sound && is.bass && is.groove > 0.3) return 'bass';
  if (is.sound && is.seconds < 0.5 && /^[bdtpk]/.test(is.word)) return /[ptk]$/.test(is.word) ? 'plucked' : 'dabbed';
  if (!next) return 'phrase-end';
  if (next.midi === n.midi) return 'repeated';
  if (!next.lyric && is.sung) return 'slurred';
  return Math.abs(next.midi - n.midi) > 7 ? 'leap' : 'joined';
}
