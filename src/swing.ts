import type { Score, ScoreMark } from './score';

// Swing: eighth notes written straight, played long-short -- the first of each pair takes two
// thirds of the beat, the second the last third (the triplet feel of jazz and pop arrangements).
// Where the score prints it ("Swing", up to "Straight"), it is played as printed; a score that says
// nothing swings by choice, per song (the player's ⋯ menu). Playback, the piano roll and the overview
// play and show the swung rhythm, the sheet view keeps the notation as written and lights each note
// when it sounds (StaffView.setSwing).

const LONG = 2 / 3; // where the second eighth of a beat falls
const EPS = 1e-6;

/** A stretch that swings: its pairs are eighths (unit 1, a beat) or sixteenths (unit 0.5), the first taking `long` of the unit. */
export interface SwingZone { from: number; to: number; unit: 1 | 0.5; long: number }

// "Swing", "Medium swing", "Swung 16ths", "Shuffle" -- not "Swing low" (a song's words), nor "no swing".
const SWINGS = /\b(?:swing|swung|shuffle)\b(?!,? (?:low|your|me|it|him|her|the|down)\b)/i;
const STRAIGHT = /^\W*straight\W*$|\b(?:straight|even)\W+(?:8|16|eighths?|sixteenths?|quavers?|feel|achtel)|\b(?:no|not|without|ohne|kein|nicht)\b.*\bsw[iu]ng|\bgerade\W+(?:achtel|8)/i;

function readMark(m: ScoreMark): { unit: 1 | 0.5; long: number } | 'straight' | null {
  if (m.kind !== 'words' && m.kind !== 'tempo') return null;
  if (m.swing) return m.swing;
  const text = m.text ?? '';
  if (text.length > 60) return null;
  if (STRAIGHT.test(text)) return 'straight';
  return SWINGS.test(text) ? { unit: /\b16|sixteenth|sechzehntel/i.test(text) ? 0.5 : 1, long: LONG } : null;
}

/** Where the score itself prints swing (empty: nowhere). */
function printedZones(score: Score): SwingZone[] {
  const states: { beat: number; to: ReturnType<typeof readMark> }[] = [];
  for (const m of score.marks ?? []) {
    const to = readMark(m);
    if (to && !states.some((s) => Math.abs(s.beat - m.beat) < EPS)) states.push({ beat: m.beat, to });
  }
  if (!states.some((s) => s.to !== 'straight')) return [];
  // After a jump back (a repeat, D.C.) it is again as printed there.
  const order = score.playOrder ?? [];
  const written = (beat: number) => {
    const bar = order.findLast((b) => b.start <= beat + EPS);
    return bar ? beat - bar.start + bar.writtenStart : beat;
  };
  const printed = states.map((s) => ({ at: written(s.beat), to: s.to })).sort((a, b) => a.at - b.at);
  order.forEach((bar, i) => {
    const before = order[i - 1];
    if (!before || Math.abs(before.writtenStart + before.length - bar.writtenStart) < EPS) return;
    if (!states.some((s) => Math.abs(s.beat - bar.start) < EPS)) states.push({ beat: bar.start, to: printed.findLast((p) => p.at <= bar.writtenStart + EPS)?.to ?? 'straight' });
  });
  states.sort((a, b) => a.beat - b.beat);
  const zones: SwingZone[] = [];
  states.forEach((s, i) => {
    if (s.to && s.to !== 'straight') zones.push({ from: s.beat, to: states[i + 1]?.beat ?? Infinity, ...s.to });
  });
  return zones;
}

/** Whether the score prints its swing itself (then there is nothing to choose). */
export function printsSwing(score: Score): boolean {
  return printedZones(score).length > 0;
}

/** Where the score swings: as printed, else throughout if `chosen` for the song. */
export function swingZones(score: Score, chosen: boolean): SwingZone[] {
  const printed = printedZones(score);
  if (printed.length) return printed;
  return chosen && canSwing(score) ? [{ from: -Infinity, to: Infinity, unit: 1, long: LONG }] : [];
}

/** Where a straight-written position sounds with swing, counted in quarter beats from `origin`
 *  (the start of its bar -- a piece with an upbeat has its bars off the whole beats). */
function swingFrom(beat: number, origin: number, unit: number, long: number): number {
  const local = (beat - origin) / unit;
  const whole = Math.floor(local + EPS);
  const f = local - whole;
  if (f < EPS) return origin + whole * unit;
  // Triplets already have the swing's grid: they stay where they are.
  if (Math.abs(f - 1 / 3) < 1e-4 || Math.abs(f - 2 / 3) < 1e-4) return beat;
  return origin + unit * (whole + (f <= 0.5 ? f * 2 * long : long + (f - 0.5) * 2 * (1 - long)));
}

/** The swing mapping for a score: a written beat -> where it sounds. */
export function swingMap(score: Score, zones: SwingZone[] = swingZones(score, true)): (beat: number) => number {
  const starts = score.measures.map((m) => m.startBeat);
  // Each bar's beats counted from its start -- but a bar of a fraction of beats (an upbeat) from its
  // end, where its beats really lie: an upbeat eighth is the "and" of the bar before.
  const origins = starts.map((start, i) => {
    const end = starts[i + 1] ?? score.totalBeats;
    const len = end - start;
    return Math.abs(len - Math.round(len)) < EPS ? start : end - Math.ceil(len);
  });
  const quarters = score.measures.map((m) => m.beatType === 4 || m.beatType === 2);
  return (beat) => {
    const zone = zones.find((z) => beat >= z.from - EPS && beat < z.to - EPS);
    if (!zone) return beat;
    // The bar the position is in (the last one starting at or before it).
    let lo = 0;
    let hi = starts.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (starts[mid] <= beat + EPS) lo = mid;
      else hi = mid - 1;
    }
    if (quarters[lo] === false) return beat;
    return swingFrom(beat, starts.length ? origins[lo] : 0, zone.unit, zone.long);
  };
}

/** Swing only makes sense where the beat is a quarter (or half) note -- not in 6/8, 12/8 or 3/8. */
export function canSwing(score: Score): boolean {
  return score.measures.length > 0 && score.measures.every((m) => m.beatType === 4 || m.beatType === 2);
}

/** The score as it sounds with swing: every note's start and end moved onto the swung grid. */
export function swingScore(score: Score, zones: SwingZone[] = swingZones(score, true)): Score {
  const swingBeat = swingMap(score, zones);
  return {
    ...score,
    swung: true,
    notes: score.notes.map((n) => {
      const start = swingBeat(n.startBeat);
      const end = swingBeat(n.startBeat + n.durationBeats);
      return { ...n, startBeat: start, durationBeats: Math.max(end - start, 1e-3) };
    }),
    slurs: score.slurs.map((s) => ({ ...s, startBeat: swingBeat(s.startBeat), endBeat: swingBeat(s.endBeat) })),
  };
}
