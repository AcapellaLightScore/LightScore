export interface PartInfo {
  /** Stable identity allocated from import order and stored with the piece. */
  voiceNumber?: number;
  id: string;
  name: string;
  // MIDI imports: the channel its notes were on (1-16; 10 is percussion in General MIDI).
  midiChannel?: number;
  // The clef actually notated in the source (MusicXML <clef>: <sign>/<line>/<clef-octave-change>),
  // when known -- absent for MIDI imports and any MusicXML file that omits it, in which case
  // staffView.ts falls back to a heuristic guess from the part's average pitch. octaveChange is
  // most commonly -1 for the real-engraving "treble clef, sounds an octave lower than written"
  // convention choir tenor parts use (a small "8" printed below a treble clef) -- without it, a
  // tenor part heuristically assigned (or even correctly assigned) a treble clef would still be
  // positioned on the staff as if it sounded where it's written, hanging on many ledger lines
  // below the staff instead of sitting where a real tenor clef actually places it.
  clef?: { sign: string; line?: number; octaveChange?: number };
  // A part printed on several staves (a piano's two hands, an organ's three) is one voice, its
  // notes each on their staff (NoteEvent.staff): here each staff's clef, top staff first. Absent for
  // a part on one staff.
  staves?: { clef?: PartInfo['clef'] }[];
  // One staff of such a part made a voice of its own (the song's hands separated, splitStaves in
  // musicxml.ts; id "<part>-staff<n>"): the part it came from -- the file's part id and name, for
  // stored settings and for exporting it as a whole (exportPdf.ts).
  sourceId?: string;
  sourceName?: string;
}

export interface NoteEvent {
  partId: string;
  midi: number;
  startBeat: number; // in quarter-note beats from the start of the piece
  durationBeats: number;
  lyric?: string;
  // From the lyric's <syllabic>/<extend>: the word continues on this voice's next syllable
  // (drawn as a hyphen between them), and the syllable is held across the following notes (a
  // melisma, drawn as an extender line) -- as printed in choral scores.
  lyricJoin?: boolean;
  lyricExtend?: boolean;
  measureNumber: number;
  // Original notated pitch spelling (e.g. F# vs Gb), when known -- MusicXML imports carry this
  // straight from the source file's <pitch>; `midi` alone can't distinguish enharmonic spellings.
  // Absent for MIDI imports, which have no spelling in the source to preserve (see staffView.ts's
  // fallback for that case). Only consumed by the sheet-music view -- playback and the piano roll
  // use `midi` alone, as before.
  step?: string;
  alter?: number;
  octave?: number;
  // The individual duration (in beats) of each originally tied-together <note> write, in order,
  // summing exactly to durationBeats -- MusicXML can't represent a note crossing a measure
  // boundary without a tie, so a source file's own tie-note boundaries are meaningful notated
  // information (which specific notes/rhythms the engraver actually chose), not recoverable from
  // durationBeats alone once merged (see Score's doc comment below). Absent for MIDI imports (no
  // tie concept in the source) and for any note that was never part of a tie chain. Only
  // consumed by the sheet-music view, as the preferred alternative to mathematically re-deriving
  // a split -- playback and the piano roll use durationBeats alone, as before.
  tieSegments?: number[];
  // The MusicXML voice the note was written in (beams join the notes of one voice).
  voice?: string;
  // Which of its part's staves the note is printed on (1 = the top one), for a part on several.
  staff?: number;
  // A percussion note (MusicXML <unpitched>: a clap, a stamp, a drum): `midi`/`step`/`octave` are
  // only where it's printed on the staff, not a pitch -- it isn't transposed, and sounds as a tap.
  unpitched?: boolean;
  // What is printed at it that says how it is played (MusicXML <articulations>), for the pianist (pianist.ts).
  articulations?: Articulation[];
  // Its notehead when not the usual oval: 'x' (a cross, as for claps and cymbals).
  notehead?: 'x';
  // Its beams as engraved (<beam>), per written note -- one entry per tie segment (one for an untied
  // note) -- and per beam level (index 0 = the eighths' beam): 'begin' | 'continue' | 'end' |
  // 'forward hook' | 'backward hook'. Absent where the file has none. Sheet view only.
  beams?: (string[] | undefined)[];
  // How each written note looks where its length alone doesn't say so: in a tuplet, or in a bar the
  // file overfills (its notes are fitted into the bar). One entry per tie segment, as `beams`. Sheet
  // view only: the lengths above are what sounds.
  figures?: (Figure | undefined)[];
}

export type Articulation = 'accent' | 'strong-accent' | 'staccato' | 'staccatissimo' | 'tenuto' | 'breath-mark';

/** A written note's look, see NoteEvent.figures. */
export interface Figure {
  beats: number; // its plain value: an eighth of a triplet sounds a third of a beat and looks like 0.5
  tuplet?: Tuplet;
}

/** The tuplet a written note belongs to, as each of its notes carries it (src/tuplets.ts). */
export interface Tuplet {
  count: number; // the number printed
  stretch: number; // how much longer its values look than they sound: 3/2 in a triplet
  from: number; // its start, in beats from the written note's own (0, or before it)
  beats: number; // its length
  silent?: boolean; // printed without its number (a long run of triplets, say)
}

export interface MeasureInfo {
  number: number;
  startBeat: number; // quarter-note beats
  beats: number; // time signature numerator
  beatType: number; // time signature denominator
  fifths: number; // key signature, circle-of-fifths count: positive = sharps, negative = flats
  mode?: 'major' | 'minor'; // from <key><mode>, when the file states it (only used to name the key in the library)
}

export interface SlurArc {
  partId: string;
  staff?: number; // as NoteEvent.staff
  startBeat: number;
  startMidi: number;
  endBeat: number;
  endMidi: number;
}

export interface RehearsalMark {
  label: string;
  beat: number;
}

/**
 * A performance marking printed in the source (MusicXML <direction>): a dynamic (p, mf, sfz...),
 * a hairpin (endBeat set), a tempo mark (words and/or a metronome mark), or other printed words
 * (cresc., rit., instructions). Recorded per part, since each voice carries its own dynamics.
 */
export interface ScoreMark {
  kind: 'dynamic' | 'wedge' | 'tempo' | 'words';
  partId: string;
  staff?: number; // as NoteEvent.staff
  beat: number;
  text: string; // the dynamic ('mf'), 'crescendo' / 'diminuendo' for a wedge, or the printed words
  endBeat?: number; // wedges: where the hairpin closes
  tempoBpm?: number; // MusicXML sound tempo, already in quarter units
  metronome?: { unit: string; dots: number; perMinute: string }; // tempo: e.g. quarter = 76
  below?: boolean; // printed below the staff in the source (words only)
  swing?: { unit: 1 | 0.5; long: number } | 'straight'; // what its "Swing" means, as MusicXML <sound><swing> says it (swing.ts)
}

export interface Score {
  title: string;
  // Who the piece is by, as its file says (pieceFacts.ts composerName); absent where it says nothing.
  composer?: string;
  parts: PartInfo[];
  notes: NoteEvent[];
  measures: MeasureInfo[];
  slurs: SlurArc[];
  // A tied MusicXML note (split across a measure boundary, since a note can't itself cross one in
  // the file format) is always merged into a single NoteEvent at parse time, so it plays back --
  // and the piano roll renders it -- as the one continuous note it really is. The original
  // tie-note boundaries aren't discarded, though: they're optionally preserved on the NoteEvent
  // itself (see its tieSegments field) for the sheet-music view to notate faithfully.
  totalBeats: number;
  // Rehearsal marks (<direction><direction-type><rehearsal>) actually printed in the source, e.g.
  // "A"/"B"/"C" letters or measure-range labels -- sorted by beat. Only ever populated from
  // MusicXML (recorded once, from whichever part is processed first, since these are a piece-level
  // structural concept rather than a per-part one); always empty for MIDI imports. When empty,
  // main.ts falls back to letting the user mark their own section boundaries instead (persisted
  // per-song via library.ts's savedConfig, not part of this parsed-from-source Score at all).
  rehearsalMarks: RehearsalMark[];
  // A piece with repeats is laid out as it's played (musicxml.ts unroll): each played bar's start,
  // and where that bar starts and how long it is in the piece as printed. Absent without repeats.
  playOrder?: { start: number; writtenStart: number; length: number }[];
  // The first tempo the file states, in quarter-note beats per minute (MusicXML <sound tempo> or a
  // metronome mark, MIDI set-tempo) -- the starting tempo when a song is opened without a saved
  // default. Absent when the file states none.
  tempo?: number;
  // Tempo changes that are not printed marks (quarter-note beats per minute): MIDI set-tempo events, a
  // MusicXML <sound tempo> of its own, and the tempo going back where a repeat or D.C. jumps back.
  tempoChanges?: { beat: number; bpm: number }[];
  // Dynamics, hairpins, tempo and other printed directions (MusicXML only), sorted by beat.
  marks?: ScoreMark[];
  // The notes are moved onto a swung grid already (swing.ts swingScore).
  swung?: boolean;
}

export interface BeatMarker {
  beat: number;
  isDownbeat: boolean;
  measureNumber: number;
}

/** One pulse per time-signature beat (a quarter note when beatType=4, an eighth when beatType=8, etc). */
export function getBeatMarkers(score: Score): BeatMarker[] {
  const markers: BeatMarker[] = [];
  for (const m of score.measures) {
    const pulseBeats = 4 / m.beatType;
    for (let i = 0; i < m.beats; i++) {
      markers.push({
        beat: m.startBeat + i * pulseBeats,
        isDownbeat: i === 0,
        measureNumber: m.number,
      });
    }
  }
  return markers;
}

export function measureAtBeat(score: Score, beat: number): MeasureInfo | undefined {
  let current: MeasureInfo | undefined;
  for (const m of score.measures) {
    if (m.startBeat <= beat) current = m;
    else break;
  }
  return current;
}

/**
 * Where a position in the piece as printed (each bar once) is played: in a piece with repeats, its
 * bar's first pass. Positions saved before repeats were played out are carried over with it.
 */
export function playedBeat(score: Score, writtenBeat: number): number {
  const order = score.playOrder;
  if (!order) return writtenBeat;
  const EPS = 1e-6;
  const pass = order.find((p) => writtenBeat >= p.writtenStart - EPS && writtenBeat < p.writtenStart + p.length - EPS);
  return pass ? pass.start + (writtenBeat - pass.writtenStart) : writtenBeat;
}

/**
 * The number of a metronome mark: "76", "ca. 76"; a range ("72-76") its middle. A scan may have misread
 * one of a range's numbers ("-12-76"): only what can be a tempo counts. NaN: no number.
 */
export function perMinuteOf(text: string): number {
  const all = (text.match(/\d+(?:[.,]\d+)?/g) ?? []).map((n) => Number(n.replace(',', '.')));
  if (all.length < 2) return all[0] ?? NaN;
  const likely = all.filter((n) => n >= 20 && n <= 400);
  if (all.length === 2 && likely.length === 2 && /\d\s*[-\u2010-\u2015]\s*\d/.test(text)) return (likely[0] + likely[1]) / 2;
  return likely[0] ?? NaN;
}

/** Convert a printed metronome mark into the quarter-note units used throughout playback. */
export function metronomeBpm(perMinute:number,unit:string,dots=0):number {
 const quarters:Record<string,number>={whole:4,half:2,quarter:1,eighth:.5,'16th':.25,'32nd':.125};
 return perMinute*(quarters[unit] ?? 1)*(2-2**(-dots));
}
