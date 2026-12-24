import { Afterglow } from './afterglow';
import { normalizeColor } from './design-system/theme/color';
import { memoizeByTheme, readTheme, subscribeTheme, type ThemeSnapshot } from './design-system/theme';
import { backingSize } from './pixels';
import type { NoteEvent, Score, SlurArc } from './score';
import { getBeatMarkers } from './score';
import { MARK_WEIGHT, INK0, INK1, PAPER, brighter, paper, towardInk, towardPaper, withAlpha, stageFill, gelPill, playheadBeam, drawQueryMark } from './theme';
import { backlight, BACKLIGHT_REACH, NIGHT_PAPER, paintPaper, type PaperFrame } from './paper';
import { HOT_REACH, Lantern, type Flare, type Hole } from './lantern';
import { loudnessLight, type LoudnessLight } from './loudnessLight';
import { deviceChoice } from './design';
import { drawRulerSignature, signatureChanges, transposeFifths, type SignatureChange } from './signatures';
import { reliefPicture } from './relief';
import { placeWords, type WordPlace } from './rollWords';
import { blendStrands, sharedHoles, type Pane, type SharedHole, type Strand } from './sharedHoles';
import { KEYS_PAD, pianoKeys } from './pianoKeys';
import { drawPlayheadMarker, printInPlace, printsMusic, RULER_WEAR } from './printMaterial';
import type { VoiceLight } from './voice/voiceLight';
import { drawHitNote, drawVoiceLight } from './voice/voiceLightRender';

export const BASE_PIXELS_PER_BEAT = 70;
// The only place a click/drag sets the playback start point or defines a loop region -- clicks in
// the scrollable note area below are just for previewing a note's pitch, and can't accidentally
// jump playback (a real problem before: any click during scrolling or note-preview would seek).
export const RULER_HEIGHT_PX = 28;
const PLAYHEAD_X_RATIO = 0.2;
const ROW_PADDING_SEMITONES = 2;
// Row height in css px is the larger of MIN_ROW_HEIGHT_PX and "stretch to fill the viewport": a
// piece whose full pitch range fits within the canvas at a comfortable size gets rows that stretch
// to use all the available vertical space (no dead space below the lowest note, no scrolling
// needed -- the pre-scrolling behavior). A piece with too wide a range to fit falls back to the
// minimum and scrolls for the rest. Either way, MIN_ROW_HEIGHT_PX is tall enough for a note bar
// plus its lyric syllable drawn below it, both fully inside the row: a bar-only row was tried but
// even a small overlap between the lyric and the bar of an adjacent voice on the next semitone
// (common in close choral harmony) reads as broken/misaligned, and it's less readable than text
// sitting clearly below its note.
const MIN_ROW_HEIGHT_PX = 32;
const BAR_PAD_PX = 3; // gap from the top of the row to the note pill
// Lyrics always sit in a lane under their note (never inside it), sized with the row: 10.5 px
// text on the smallest rows up to 15 px when follow-the-music zooms in on a phone.
const LYRIC_MIN_PX = 10.5;
const LYRIC_MAX_PX = 15;
// 'score': the syllable in a light tint of its voice colour, hyphens between the syllables of a
// word and an extender line under a held syllable, as printed in choral scores. 'plain': neutral
// syllables only.
const LYRIC_STYLE: 'score' | 'plain' = 'score';
// 'lantern': the roll as paper with round holes, a lamp behind it shining through them (see
// lantern.ts) -- the piano roll's origin, the perforated player-piano roll. 'gel': glossy beads on
// the stage. The paper design (design.ts) comes with the lantern; a device can also pick either with
// ?roll=lantern or ?roll=gel.
const noteStyle = (theme: ThemeSnapshot) => deviceChoice('roll', 'ai-capella-roll', ['lantern', 'gel'] as const, theme.material.surface === 'paper' ? 'lantern' : 'gel');
let LANTERN: boolean, LANTERN_PAPER: string, LANTERN_VOID: string, PAST_SHADE: string;
subscribeTheme(theme => {
  LANTERN = noteStyle(theme) === 'lantern'; LANTERN_PAPER = theme.color('material-paper-ground').css;
  LANTERN_VOID = theme.color('score-lantern-cavity').css;
  PAST_SHADE = theme.color('score-past').rgba(Number(theme.roles['score-past-alpha']));
}, { immediate: true });
// How strongly the lamp shows the paper's inside around the reading line (paper.ts backlight).
const PAPER_BACKLIGHT = 0.3;
// The voices' colour filters behind the holes are soft anyway -- painted at reduced resolution.
const GLASS_SCALE = 0.75;
const GLASS_SPILL_PX = 1.5; // a shared hole's light reaches this far past it, under the paper
// The lamp sits at the playhead. After a jump the view itself travels there (main.ts), which
// carries the lamp along -- it has no glide of its own.

function lyricFontPx(rowHeight: number): number {
  return clamp(rowHeight * 0.27, LYRIC_MIN_PX, LYRIC_MAX_PX);
}

function lyricLanePx(rowHeight: number): number {
  return Math.round(lyricFontPx(rowHeight) + 1.5);
}
const DIMMED_ALPHA = 0.3;

const SAME = 1e-6;
const voiceOf = (n: NoteEvent) => n.voice ?? '1';

/**
 * The syllables as the roll shows them: a note without one takes the syllable of a note of its part
 * struck at the same moment for just as long. Where two voices share a staff (tenor 1 and 2, bass
 * and baritone) and move together, a score prints the words once, for both -- in the file they hang
 * on one voice's notes only, and in the roll the other voice's notes stood bare. Not a note held on
 * in its own voice's melisma (its syllable carried on with an extender line): that voice is still
 * singing its own word. The notes are a part's, sorted by start; those that gain a syllable are copies.
 */
export function shareLyrics(notes: NoteEvent[]): NoteEvent[] {
  // Per voice: whether its last syllable is still being held, and where its last note ended.
  const held = new Map<string, boolean>();
  const lastEnd = new Map<string, number>();
  const out: NoteEvent[] = [];
  for (let i = 0; i < notes.length; i++) {
    const note = notes[i];
    const v = voiceOf(note);
    const contiguous = Math.abs((lastEnd.get(v) ?? -1) - note.startBeat) < SAME;
    if (note.lyric) held.set(v, !!note.lyricExtend);
    else if (!contiguous) held.set(v, false);
    lastEnd.set(v, Math.max(lastEnd.get(v) ?? -1, note.startBeat + note.durationBeats));
    if (note.lyric || held.get(v)) {
      out.push(note);
      continue;
    }
    let source: NoteEvent | undefined;
    for (let j = i - 1; j >= 0 && notes[j].startBeat > note.startBeat - SAME; j--) if (notes[j].lyric && Math.abs(notes[j].durationBeats - note.durationBeats) < SAME) source ??= notes[j];
    for (let j = i + 1; !source && j < notes.length && notes[j].startBeat < note.startBeat + SAME; j++) if (notes[j].lyric && Math.abs(notes[j].durationBeats - note.durationBeats) < SAME) source = notes[j];
    out.push(source ? { ...note, lyric: source.lyric, lyricJoin: source.lyricJoin, lyricExtend: source.lyricExtend } : note);
  }
  return out;
}

// (x, y, w, h: its light -- in a shared hole its pane; `row`: the upper edge of its row's pills.)
type Sounding = Flare & { note: NoteEvent; row: number };
// A word under the notes as painted: a syllable's bitmap, or a hyphen or extender line (no bitmap).
type Word = { bmp?: { canvas: HTMLCanvasElement }; x: number; y: number; w: number; h: number; color: string };
type LaidPart = { partId: string; dimmed: boolean; color: string; pills: [number, number, number][]; beads: [number, number, number, number][]; words: Word[] } | null;
type Box = { x0: number; y0: number; x1: number; y1: number };
// Slurs fade out toward the words they pass (clearOfWords): fully clear right at a word, at their
// full strength beyond the last of these distances from it (px) -- in rounded steps fine enough
// to read as one soft fade.
const WORD_CLEARANCE_PX = [1, 2.2, 3.4, 4.6, 5.8, 7];
// Laid over everything left of the playhead: played notes step back.
const PAST_FADE_PX = 72; // lantern: the shade fades in over this width left of the playhead
const MAX_DPR = 2; // native Retina density; only caps 3x phones, doesn't soften a normal laptop screen
const BUFFER_SPAN_MULTIPLIER = 3; // scrolling-content buffer covers this many viewport-widths of beats
const MAX_BUFFER_DEVICE_PX = 8192; // defensive cap on the content buffer's width in device px (see ensureContentBuffer)
const BUFFER_REBUILD_MARGIN = 0.25; // rebuild once the playhead gets within this fraction of a viewport-width of the buffer's edge
const NEXT_BUFFER_LEAD = 1; // start painting the next buffer this many viewport-widths before it's needed
const SLICE_LYRIC_REACH_PX = 300; // a slice's syllables: those within this of its edges (see paintContent)
const SLICE_PILL_REACH_PX = 4; // a slice's notes: those within this of its edges
const BUFFER_BEHIND = 0.25; // a buffer reaches this many viewport-widths behind the view (the rest is ahead)
const NEXT_SLICE_DEVICE_PX = 256; // a buffer is painted in slices about this wide (device px)...
const NEXT_SLICE_BUDGET_MS = 2.5; // ...one per frame, more while a frame has spent less than this on them
const NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
// A simplified "keyboard-style gutter" (alternating light/dark bands per semitone row, matching
// real piano key coloring -- not literal interlocking key polygons, out of scope for the visual
// gain) drawn once immediately before beat 0, as part of the scrollable content itself rather
// than a persistent left-edge sidebar (the old, already-removed design) -- it scrolls out of view
// naturally once the user scrolls past the piece's start, same as any other content.
const KEYBOARD_WIDTH_PX = 44;
const KEYBOARD_GAP_PX = 8; // space between the keyboard and the first beat
const BLACK_KEY_PITCH_CLASSES = new Set([1, 3, 6, 8, 10]); // C#, D#, F#, G#, A#
// "Follow the music" (setAutoFit): the rows zoom to the pitch range being sung around the playhead,
// gliding to each new range. Never fewer rows than FIT_MIN_ROWS (so one sustained note doesn't
// blow up to fill the screen) and never taller than FIT_MAX_ROW_PX; a new range is only chosen when
// the music leaves the current one or it has become much wider than needed.
const FIT_MIN_ROWS = 11;
const FIT_MAX_ROW_PX = 56;
const FIT_PAD_SEMITONES = 1;
const FIT_LOOKAHEAD_BEATS = 2;
const FIT_GLIDE_MS = 420;
// Hand-set row height (Alt + wheel / pinch on a laptop), when follow-the-music is off.
const MANUAL_MAX_ROW_PX = 64;
// Notes never get taller than this -- beyond it, a larger row height becomes space between the
// lines instead (short notes would otherwise swell into round blobs).
const PILL_MAX_PX = 22;

function clamp(v: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, v));
}

export type PartMixState = 'normal' | 'muted' | 'solo';
export interface LoopRegion {
  start: number;
  end: number;
}

function midiName(midi: number): string {
  const name = NOTE_NAMES[((midi % 12) + 12) % 12];
  const octave = Math.floor(midi / 12) - 1;
  return `${name}${octave}`;
}

export class PianoRoll {
  private theme = readTheme();
  private canvas: HTMLCanvasElement;
  private score: Score;
  private partColor: (partId: string) => string;
  private ctx2d: CanvasRenderingContext2D;
  private minMidi: number;
  private maxMidi: number;
  // Untransposed pitch extremes -- minMidi/maxMidi (below) are recomputed from these plus the
  // current transpose every time it changes, rather than fixed forever at construction time.
  private basePitchMin: number;
  private basePitchMax: number;
  private transpose = 0;
  private light = new Afterglow();
  private pixelsPerBeat = BASE_PIXELS_PER_BEAT;
  private hiddenParts = new Set<string>();
  private dimmedParts = new Set<string>();
  private loopRegion: LoopRegion | null = null;
  private beatMarkers: ReturnType<typeof getBeatMarkers>;
  private signatureAt: Map<number, SignatureChange>; // by bar start beat
  private notesByPart: Map<string, NoteEvent[]>;
  // Of the voices shown (D61): the holes they share, and where their syllables are printed.
  private shared: { holes: SharedHole[]; of: Map<NoteEvent, SharedHole>; light: Map<SharedHole, { key: string; canvas: HTMLCanvasElement }> } | null = null;
  private words: { key: string; places: Map<NoteEvent, WordPlace> } | null = null;
  private slursByPart: Map<string, SlurArc[]>;
  private dpr = 1;
  private previewNote: { startBeat: number; midi: number } | null = null;
  /** The singer's own light (D54), drawn while the microphone listens; set from main.ts. */
  private voiceLight: VoiceLight | null = null;
  private themeRevision = -1;
  private lyricBitmaps = new Map<string, { canvas: HTMLCanvasElement; cssWidth: number; cssHeight: number }>();
  private lyricMeasureCtx: CanvasRenderingContext2D | null = null;
  private cssWidth = 0;
  private cssHeight = 0;
  private rowHeightPx = MIN_ROW_HEIGHT_PX;
  private scrollY = 0; // content-space px scrolled down from the top of the pitch range
  private scrollYInitialized = false;
  // Follow-the-music state (see FIT_* above). The content buffer is painted at the fitted row
  // height; while gliding between two ranges it is blitted scaled by viewScale (1 at rest), so a
  // zoom change costs one buffer repaint, not one per frame.
  private autoFit = false;
  private autoFitSuspended = false;
  private viewScale = 1;
  private fitView: { top: number; row: number } | null = null; // current display: pitch at the top edge, row height
  private fitGlide: { from: { top: number; row: number }; to: { top: number; row: number }; t0: number } | null = null;
  private maxNoteBeats = 0;
  private manualRow: number | null = null;

  // Scrolling-content buffer: gridlines/notes/slurs pre-rendered into a wide offscreen strip.
  // During playback only the scroll offset changes each frame -- nothing about notes' positions
  // relative to each other -- so re-rasterizing hundreds of shapes/text every frame was wasted
  // work. Rebuilt only when structural state changes or the playhead nears the buffered edge.
  private contentBuffer: HTMLCanvasElement | null = null;
  private contentBufferOriginBeat = 0;
  private contentBufferBeatsSpan = 0;
  private contentBufferDirty = true;
  // The buffer in slices, and which of them are painted: after a change only those in view are
  // painted at once, the others in the frames that follow (see ensureContentBuffer).
  private bufferSlices = 1;
  private bufferPainted = new Uint8Array(1);
  private bufferUnpainted = 0;
  private rebuilds = 0; // content buffer repaints (for the development frame log)
  private swaps = 0;
  private drops = 0;
  // The next stretch of the roll, being painted ahead (see prepareNextBuffer), and the canvases
  // the last swap freed for it.
  private next: { content: HTMLCanvasElement; glass: HTMLCanvasElement | null; ruler: HTMLCanvasElement; origin: number; span: number; rowHeight: number; done: number; slices: number } | null = null;
  private spare: { content: HTMLCanvasElement | null; glass: HTMLCanvasElement | null; ruler: HTMLCanvasElement | null } = { content: null, glass: null, ruler: null };
  // Lantern style: the voices' colour filters, one per hole, on transparent (same span as the
  // content buffer, at GLASS_SCALE), and the lamp behind the paper.
  private glassBuffer: HTMLCanvasElement | null = null;
  private lantern: Lantern | null = null;
  // How brightly the voices and the whole surface shine, by the printed dynamics (null: none printed).
  private readonly loudness: LoudnessLight | null;
  private breath: HTMLElement | null = null; // the surface's own veil, beside the canvas
  private breathing = NaN; // (not yet set: another piece may have left the veil as it was)

  // Ruler measure-number labels, pre-rendered alongside the content buffer (same origin/span, same
  // rebuild trigger) instead of being fillText'd fresh every frame -- text shaping/rasterizing on
  // every animation frame was real per-frame cost, and doing it at a different fractional x each
  // frame (as playback beat progresses continuously) is exactly what makes text look like it's
  // shimmering/blurring: see snapToDevicePx below for the other half of that fix.
  private rulerBuffer: HTMLCanvasElement | null = null;
  private sections: { label: string; beat: number }[] = [];
  private markedBars = new Set<number>();

  constructor(canvas: HTMLCanvasElement, score: Score, partColor: (partId: string) => string) {
    this.canvas = canvas;
    this.score = score;
    this.partColor = partColor;

    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('Canvas 2D context unavailable');
    this.ctx2d = ctx;
    this.beatMarkers = getBeatMarkers(score);
    this.loudness = loudnessLight(score);
    this.breath = canvas.parentElement?.querySelector<HTMLElement>('#roll-breath') ?? null;
    this.breathe(0);
    this.signatureAt = new Map(signatureChanges(score.measures).map((c) => [c.beat, c]));

    this.notesByPart = new Map();
    for (const note of score.notes) {
      const list = this.notesByPart.get(note.partId);
      if (list) list.push(note);
      else this.notesByPart.set(note.partId, [note]);
    }
    for (const [partId, list] of this.notesByPart) this.notesByPart.set(partId, shareLyrics(list.sort((a, b) => a.startBeat - b.startBeat)));
    this.maxNoteBeats = score.notes.reduce((max, n) => Math.max(max, n.durationBeats), 0);
    this.slursByPart = new Map();
    for (const slur of score.slurs) {
      const list = this.slursByPart.get(slur.partId);
      if (list) list.push(slur);
      else this.slursByPart.set(slur.partId, [slur]);
    }
    // The fixed pitch-row range (and therefore the scrollable content height) has to cover every
    // pitch a note could ever be drawn at, not just its untransposed one: notes are drawn at
    // `note.midi + this.transpose` (see render()), but this range itself is computed once here
    // and never revisited when transpose changes. Padding only by ROW_PADDING_SEMITONES left a
    // transposed-far-enough note's row outside [minMidi, maxMidi] entirely -- rowY() would place
    // it beyond the content area's bottom/top, and maxScrollY() (itself derived from this same
    // untransposed range) couldn't scroll far enough to reach it. A concretely reported bug: bass
    // notes becoming permanently invisible/unreachable-by-scroll after transposing down.
    const pitches = score.notes.map((n) => n.midi);
    this.basePitchMin = pitches.length ? Math.min(...pitches) : 60;
    this.basePitchMax = pitches.length ? Math.max(...pitches) : 72;
    this.minMidi = 0;
    this.maxMidi = 0;
    this.updatePitchRange();
  }

  /**
   * Recomputes the fixed pitch-row range from basePitchMin/Max plus the current transpose --
   * called at construction and every setTranspose(). Notes are drawn at `note.midi +
   * this.transpose` (see render()), but minMidi/maxMidi used to be computed once from the
   * untransposed pitches and never revisited: transposing far enough could put a note's row
   * outside [minMidi, maxMidi] entirely, where rowY() places it beyond the content area's
   * bottom/top and maxScrollY() (itself derived from this same range) can't scroll far enough to
   * reach it. A concretely reported bug: bass notes becoming permanently invisible/unreachable-
   * by-scroll after transposing down. Both bounds shift by the same `transpose` amount, so `range`
   * (and therefore contentHeightPx()/maxScrollY(), which only depend on the range's *size*, not
   * its offset) stays constant across any transpose value -- this only remaps which pitches the
   * existing scroll position shows, not how much there is to scroll through, so it doesn't need
   * to touch/preserve scrollY itself.
   */
  private updatePitchRange() {
    this.minMidi = this.basePitchMin + this.transpose - ROW_PADDING_SEMITONES;
    this.maxMidi = this.basePitchMax + this.transpose + ROW_PADDING_SEMITONES;
  }

  /** Mute hides a part entirely; when any part is soloed, every non-soloed (and non-muted) part is dimmed. */
  setPartMix(mix: Map<string, PartMixState>) {
    const hidden = new Set<string>();
    const dimmed = new Set<string>();
    const anySolo = Array.from(mix.values()).some((s) => s === 'solo');
    for (const [partId, state] of mix) {
      if (state === 'muted') hidden.add(partId);
      else if (anySolo && state !== 'solo') dimmed.add(partId);
    }
    // (As with the setters below: the same again repaints nothing.)
    const same = (a: Set<string>, b: Set<string>) => a.size === b.size && [...a].every((id) => b.has(id));
    if (same(hidden, this.hiddenParts) && same(dimmed, this.dimmedParts)) return;
    this.hiddenParts = hidden;
    this.dimmedParts = dimmed;
    this.shared = this.words = null;
    this.loudness?.follow(this.score.parts.map((p) => p.id).filter((id) => !hidden.has(id) && !dimmed.has(id)));
    this.invalidateBuffers();
  }

  /**
   * The same key again changes nothing -- and must repaint nothing: every Play, Pause and seek
   * applies the whole playback state, this included, and repainting the buffers for it stalled the
   * first frame of every Play (measured on a phone-class CPU: 0.25 s for six voices, 1 s for a
   * dense eight-voice piece), and threw away the stretch painted ahead.
   */
  setTranspose(semitones: number) {
    if (semitones === this.transpose) return;
    this.transpose = semitones;
    this.updatePitchRange();
    this.invalidateBuffers();
  }

  setZoom(factor: number) {
    if (this.pixelsPerBeat === BASE_PIXELS_PER_BEAT * factor) return;
    this.pixelsPerBeat = BASE_PIXELS_PER_BEAT * factor;
    this.invalidateBuffers();
  }

  getPixelsPerBeat() {
    return this.pixelsPerBeat;
  }

  private contentHeightPx(): number {
    return (this.maxMidi - this.minMidi) * this.rowHeightPx;
  }

  /** The scrollable note area's own height: total canvas height minus the fixed ruler strip. */
  private contentAreaHeight(): number {
    return Math.max(1, this.cssHeight - RULER_HEIGHT_PX);
  }

  private maxScrollY(): number {
    return Math.max(0, this.contentHeightPx() - this.contentAreaHeight());
  }

  /** Pans the pitch axis by a delta in css px; positive scrolls down toward lower pitches. */
  scrollByPixels(dy: number) {
    // Scrolling by hand takes over from follow-the-music until resumeAutoFit() (the next Play).
    if (this.autoFit && !this.autoFitSuspended) this.settleAutoFit();
    this.scrollY = clamp(this.scrollY + dy, 0, this.maxScrollY());
  }

  /**
   * Follow the music: rows zoom to the range being sung around the playhead instead of always
   * showing the whole piece's range. Used on phones and in the sing-along view.
   */
  setAutoFit(on: boolean) {
    if (on === this.autoFit) return;
    this.autoFit = on;
    this.autoFitSuspended = false;
    this.fitView = null;
    this.fitGlide = null;
    this.viewScale = 1;
    if (!on) {
      this.manualRow = null; // back to the whole range
      this.applyStaticLayout();
    }
  }

  /** Switches follow-the-music off but keeps its current framing, as the start of a hand-set zoom. */
  freezeAutoFit() {
    if (!this.autoFit) return;
    const view = this.fitView;
    this.setAutoFit(false);
    if (!view) return;
    this.manualRow = view.row;
    this.setBufferRow(view.row);
    this.scrollY = clamp((this.maxMidi - view.top) * view.row, 0, this.maxScrollY());
  }

  /**
   * Zooms the rows' height by `factor` around a canvas-local y (the pitch under the pointer stays
   * put). Only while follow-the-music is off -- the caller switches it off first.
   */
  zoomRows(factor: number, anchorY: number) {
    if (this.autoFit) return;
    const areaY = clamp(anchorY - RULER_HEIGHT_PX, 0, this.contentAreaHeight());
    const pitchAtAnchor = this.maxMidi - (this.scrollY + areaY) / this.rowHeightPx;
    const row = clamp(this.rowHeightPx * factor, MIN_ROW_HEIGHT_PX, MANUAL_MAX_ROW_PX);
    this.manualRow = row;
    this.setBufferRow(row);
    this.scrollY = clamp((this.maxMidi - pitchAtAnchor) * row - areaY, 0, this.maxScrollY());
  }

  /** Picks follow-the-music back up after the user scrolled by hand. */
  resumeAutoFit() {
    if (!this.autoFitSuspended) return;
    this.autoFitSuspended = false;
    this.fitView = null;
  }

  /**
   * True while a zoom glide is in progress, or part of the buffer is still to be painted (the caller
   * keeps rendering until it ends -- so a paused roll finishes its buffer then and there, not in
   * the first frames of the next Play).
   */
  isAnimating(): boolean {
    return this.fitGlide !== null || (this.bufferUnpainted > 0 && !this.contentBufferDirty && this.cssWidth > 0);
  }

  /** Ends a glide where it is and freezes the fitted zoom, so hand scrolling works from there. */
  private settleAutoFit() {
    this.autoFitSuspended = true;
    this.fitGlide = null;
    if (this.fitView) this.setBufferRow(this.fitView.row);
    this.viewScale = 1;
    this.scrollY = clamp(this.scrollY, 0, this.maxScrollY());
  }

  private setBufferRow(row: number) {
    if (Math.abs(row - this.rowHeightPx) < 0.01) return;
    this.rowHeightPx = row;
    this.invalidateBuffers();
    this.lyricBitmaps.clear(); // the lyric size follows the row height
  }

  /** The whole piece's range: rows stretch to fill the height, else MIN_ROW_HEIGHT_PX and scroll. */
  private applyStaticLayout() {
    const totalRows = Math.max(1, this.maxMidi - this.minMidi);
    this.setBufferRow(this.manualRow ?? Math.max(MIN_ROW_HEIGHT_PX, this.contentAreaHeight() / totalRows));
    this.scrollY = clamp(this.scrollY, 0, this.maxScrollY());
  }

  /**
   * Lowest and highest pitch (transposed) sung between two beats by the voices in focus: every
   * visible voice, or -- while some are soloed -- just the soloed ones (the others play on quietly,
   * dimmed, and stay in view only as far as they fit).
   */
  private rangeBetween(from: number, to: number): { lo: number; hi: number } | null {
    let lo = Infinity;
    let hi = -Infinity;
    for (const part of this.score.parts) {
      if (this.hiddenParts.has(part.id) || this.dimmedParts.has(part.id)) continue;
      const notes = this.notesByPart.get(part.id);
      if (!notes) continue;
      let a = 0;
      let b = notes.length;
      const earliest = from - this.maxNoteBeats;
      while (a < b) {
        const mid = (a + b) >> 1;
        if (notes[mid].startBeat < earliest) a = mid + 1;
        else b = mid;
      }
      for (let i = a; i < notes.length && notes[i].startBeat < to; i++) {
        const n = notes[i];
        if (n.startBeat + n.durationBeats <= from) continue;
        lo = Math.min(lo, n.midi);
        hi = Math.max(hi, n.midi);
      }
    }
    return lo <= hi ? { lo: lo + this.transpose, hi: hi + this.transpose } : null;
  }

  /** The view (top pitch, row height) that frames a pitch range, centred, within the content. */
  private frameFor(lo: number, hi: number): { top: number; row: number } {
    const area = this.contentAreaHeight();
    const rows = Math.max(FIT_MIN_ROWS, hi - lo + 1 + 2 * FIT_PAD_SEMITONES);
    const row = clamp(area / rows, MIN_ROW_HEIGHT_PX, FIT_MAX_ROW_PX);
    const visibleRows = area / row;
    // Pitch coordinate p: row m spans p in [m, m + 1]; the content's top edge is p = maxMidi.
    let top = (lo + hi + 1) / 2 + visibleRows / 2;
    top = clamp(top, Math.min(this.maxMidi, this.minMidi + visibleRows), this.maxMidi);
    return { top, row };
  }

  /** Advances follow-the-music for this frame: chooses a new range when needed, glides to it. */
  private updateAutoFit(displayBeat: number) {
    if (!this.autoFit || this.autoFitSuspended || this.cssHeight <= 0) return;
    const area = this.contentAreaHeight();
    const anchorX = this.playheadX(this.cssWidth);
    const from = displayBeat - anchorX / this.pixelsPerBeat;
    const to = displayBeat + (this.cssWidth - anchorX) / this.pixelsPerBeat + FIT_LOOKAHEAD_BEATS;
    const range = this.rangeBetween(from, to);
    const now = performance.now();
    if (range) {
      const target = this.frameFor(range.lo, range.hi);
      const current = this.fitGlide?.to ?? this.fitView;
      const shown = current ? { hi: current.top, lo: current.top - area / current.row } : null;
      const fits = shown && range.lo >= shown.lo + 0.3 && range.hi + 1 <= shown.hi - 0.3;
      const tooWide = current && target.row > current.row * 1.35;
      // A range wider than the screen holds even at the smallest rows never "fits": framed as well
      // as it can be, it stays put while the range drifts a little -- rather than starting a new
      // glide every frame, which never arrived (each restart eased in from where the last began),
      // left the roll stretched and its text soft.
      const overfull = range.hi - range.lo + 1 > area / target.row - 0.6;
      const near = current && Math.abs(target.row - current.row) < 0.5 && Math.abs(target.top - current.top) < 2;
      if (!current || ((!fits || tooWide) && !(overfull && near))) {
        if (!this.fitView) {
          this.fitView = target;
        } else {
          this.fitGlide = { from: { ...this.fitView }, to: target, t0: now };
        }
        // Paint the buffer at the destination's row height once; the glide scales toward it.
        this.setBufferRow(target.row);
      }
    } else if (!this.fitView) {
      this.fitView = this.frameFor(60, 72);
      this.setBufferRow(this.fitView.row);
    }
    if (this.fitGlide) {
      const k = Math.min(1, (now - this.fitGlide.t0) / FIT_GLIDE_MS);
      const e = k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
      const { from: a, to: b } = this.fitGlide;
      this.fitView = { top: a.top + (b.top - a.top) * e, row: a.row + (b.row - a.row) * e };
      if (k >= 1) {
        this.fitView = { ...b };
        this.fitGlide = null;
      }
    }
    const view = this.fitView!;
    this.viewScale = view.row / this.rowHeightPx;
    this.scrollY = (this.maxMidi - view.top) * this.rowHeightPx;
  }

  /** Something the buffers show changed: repaint the current one, drop the one being painted ahead. */
  private invalidateBuffers() {
    if (this.next) this.drops++;
    this.contentBufferDirty = true;
    this.next = null;
  }

  /** For the development frame log: the blit's vertical scale and how often the buffer was repainted. */
  debugInfo(): { scale: number; row: number; fitRow?: number; rebuilds: number; swaps: number; drops: number; next: string; bufW: number; bufH: number } {
    return { scale: this.viewScale, row: this.rowHeightPx, fitRow: this.fitView?.row, rebuilds: this.rebuilds, swaps: this.swaps, drops: this.drops, next: this.next ? `${this.next.done}/${this.next.slices}` : '-', bufW: this.contentBuffer?.width ?? 0, bufH: this.contentBuffer?.height ?? 0 };
  }

  setLoopRegion(region: LoopRegion | null) {
    this.loopRegion = region;
  }

  /** Section letters (rehearsal marks) printed as boxed letters in the ruler. */
  setSections(sections: { label: string; beat: number }[]) {
    if (sections.length === this.sections.length && sections.every((s, i) => s.label === this.sections[i].label && s.beat === this.sections[i].beat)) return;
    // A copy: the caller goes on adding to, removing from and relabelling its own list, which would
    // then always equal itself here.
    this.sections = sections.map((s) => ({ ...s }));
    this.invalidateBuffers();
  }

  /** Paints everything again (another paper was chosen). */
  repaint() {
    this.invalidateBuffers();
  }

  /** Where the paper lies: beat 0 at screen x `x`, the top row at `y`, stretched as the music is. */
  private paperFrame(x: number, y: number, rowHeight: number): PaperFrame {
    return { x, y, sx: this.pixelsPerBeat / BASE_PIXELS_PER_BEAT, sy: rowHeight / MIN_ROW_HEIGHT_PX };
  }

  /** Bar numbers the scan wasn't sure of, marked with a "?" in the ruler. */
  setMarkedBars(bars: Set<number>) {
    if (bars.size === this.markedBars.size && [...bars].every((b) => this.markedBars.has(b))) return;
    this.markedBars = bars;
    this.invalidateBuffers();
  }

  /** Shows the pitch name label at a clicked note's position (or clears it, if null). */
  setVoiceLight(light: VoiceLight | null) {
    this.voiceLight = light;
  }

  /** A voice's notes, as the roll holds them (the voice light judges against these same objects). */
  partNotes(partId: string): readonly NoteEvent[] {
    return this.notesByPart.get(partId) ?? [];
  }

  setPreviewNote(note: { startBeat: number; midi: number } | null) {
    this.previewNote = note;
  }

  resize() {
    const rect = this.canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, MAX_DPR);
    const size = backingSize(this.canvas, rect.width, rect.height, dpr);
    // Nothing changed (a resize is also asked for when only something around the roll did): the
    // canvas, its buffers and the syllables' bitmaps all stand.
    if (rect.width === this.cssWidth && rect.height === this.cssHeight && dpr === this.dpr && this.canvas.width === size.w && this.canvas.height === size.h && this.cssWidth > 0) return;
    this.cssWidth = rect.width;
    this.cssHeight = rect.height;
    this.dpr = dpr;
    this.canvas.width = size.w;
    this.canvas.height = size.h;
    this.ctx2d.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    // Resizing the backing store resets context state, including this -- see snapToDevicePx for
    // why it matters (an unsnapped position wouldn't need smoothing disabled, but a snapped one
    // still gets blitted at a fractional *device* pixel unless smoothing is off, since some
    // browsers interpolate a 1:1 drawImage anyway when antialiasing hints are on).
    this.ctx2d.imageSmoothingEnabled = false;
    this.invalidateBuffers();
    this.lyricBitmaps.clear(); // cached bitmaps are baked at the old dpr

    if (this.autoFit) {
      // Re-frame for the new size on the next render, without a glide.
      this.fitView = null;
      this.fitGlide = null;
      this.autoFitSuspended = false;
      return;
    }
    const totalRows = Math.max(1, this.maxMidi - this.minMidi);
    this.rowHeightPx = this.manualRow ?? Math.max(MIN_ROW_HEIGHT_PX, this.contentAreaHeight() / totalRows);

    if (!this.scrollYInitialized) {
      // Center the view on first layout rather than starting pinned to the top of the range.
      this.scrollY = this.maxScrollY() / 2;
      this.scrollYInitialized = true;
    } else {
      this.scrollY = clamp(this.scrollY, 0, this.maxScrollY());
    }
  }

  /** Content-space (unscrolled) y of a pitch row's bottom edge, within the fixed full pitch range. */
  private rowY(midi: number): number {
    const range = this.maxMidi - this.minMidi;
    const t = (midi - this.minMidi) / range;
    const height = this.contentHeightPx();
    return height - t * height;
  }

  private playheadX(width: number): number {
    return width * PLAYHEAD_X_RATIO;
  }

  /**
   * Rounds a css-px x to the nearest whole *device* pixel. The scrolling content buffer is blitted
   * at a continuously-changing x (following the playback beat), and a fractional device-pixel
   * offset forces the browser to resample/interpolate an otherwise 1:1 image copy -- softening
   * already-crisp pre-rendered text a little differently every frame, which reads as blur/shimmer.
   * Snapping the destination keeps every frame's blit pixel-aligned; the sub-device-pixel error
   * this introduces is far below what's visible.
   */
  private snapToDevicePx(x: number): number {
    return Math.round(x * this.dpr) / this.dpr;
  }

  /**
   * Where the scrolling music goes: on whole device pixels at rest, exactly in place while moving.
   * Rounded, its steps alternate (2, 2, 1, 2... px where 1.6 is due), which at the few pixels per
   * frame of real tempos is a change of speed of 20-90 % every few frames: a constant small judder.
   * The blending of neighbouring pixels this takes instead isn't seen on moving music.
   */
  private musicX(x: number, moving: boolean): number {
    return moving ? x : this.snapToDevicePx(x);
  }

  /** Inverse of the render-time beat->x mapping: canvas-local x (from the cached canvas rect) -> beat. */
  xToBeat(x: number, displayBeat: number): number {
    return displayBeat + (x - this.playheadX(this.cssWidth)) / this.pixelsPerBeat;
  }

  /** Inverse of rowY(): canvas-local y (accounting for the ruler strip and current vertical scroll) -> midi. */
  private yToMidi(y: number): number {
    const contentY = (y - RULER_HEIGHT_PX) / this.viewScale + this.scrollY;
    const height = this.contentHeightPx();
    return this.minMidi + Math.floor((height - contentY) / this.rowHeightPx);
  }

  /**
   * Finds the note (if any, among currently-visible parts) at a canvas-local point, accounting
   * for the current transpose -- so the returned midi is the pitch that would actually sound.
   */
  hitTestNote(x: number, y: number, displayBeat: number): { partId: string; startBeat: number; midi: number } | null {
    const beat = this.xToBeat(x, displayBeat);
    const midi = this.yToMidi(y);
    for (const part of this.score.parts) {
      if (this.hiddenParts.has(part.id)) continue;
      const notes = this.notesByPart.get(part.id);
      if (!notes) continue;
      for (const note of notes) {
        if (note.midi + this.transpose !== midi) continue;
        if (beat >= note.startBeat && beat < note.startBeat + note.durationBeats) {
          return { partId: part.id, startBeat: note.startBeat, midi };
        }
      }
    }
    return null;
  }

  /**
   * Whether a canvas-local point hits the piano-keyboard strip near beat 0 (see
   * KEYBOARD_WIDTH_PX), and if so, which pitch's key -- for click-to-preview. yToMidi is an
   * unclamped linear extrapolation, so a click within the keyboard's x-range but above/below the
   * actual drawn rows (e.g. when the content is shorter than the viewport) is rejected rather
   * than returning a midi with no visible key.
   */
  hitTestKeyboard(x: number, y: number, displayBeat: number): number | null {
    const keyboardWidthBeats = KEYBOARD_WIDTH_PX / this.pixelsPerBeat;
    const gapBeats = KEYBOARD_GAP_PX / this.pixelsPerBeat;
    const beat = this.xToBeat(x, displayBeat);
    if (beat < -keyboardWidthBeats - gapBeats || beat >= -gapBeats) return null;
    const midi = this.yToMidi(y);
    if (midi < this.minMidi || midi > this.maxMidi) return null;
    return midi;
  }

  /**
   * `moving`: the music is scrolling by itself (playing, gliding), so it is shown exactly where it is,
   * between device pixels too (see musicX).
   */
  render(displayBeat: number, playheadBeat: number, moving = false, playing = false) {
    this.theme = readTheme();
    if (this.themeRevision !== this.theme.revision) {
      this.themeRevision = this.theme.revision;
      this.lyricBitmaps.clear();
      this.invalidateBuffers();
    }
    if (LANTERN) this.lantern ??= new Lantern();
    else this.lantern = null;
    // Cached in resize() rather than read from getBoundingClientRect() here: this runs every
    // animation frame (and on every wheel/pointer event), and a layout read interleaved with the
    // position-display text write each frame forces the browser into synchronous layout thrashing.
    const width = this.cssWidth;
    const height = this.cssHeight;
    const contentAreaHeight = this.contentAreaHeight();
    const ctx = this.ctx2d;
    const anchorX = this.playheadX(width);
    this.updateAutoFit(displayBeat);
    ctx.imageSmoothingEnabled = moving;
    const rowHeight = this.rowHeightPx;
    const scale = this.viewScale;
    const contentH = this.contentHeightPx();

    // beatToX is anchored to displayBeat (the view's own reference point, at the fixed anchorX
    // fraction of the width) -- everything scrolls relative to that. playheadBeat is a separate,
    // independent beat: where the piece actually is / will resume from. The two coincide (so the
    // red line sits right at anchorX) exactly when the view hasn't been panned away from it.
    const beatToX = (beat: number) => anchorX + (beat - displayBeat) * this.pixelsPerBeat;

    if (LANTERN) {
      ctx.fillStyle = LANTERN_VOID;
      ctx.fillRect(0, 0, width, height);
    } else {
      ctx.fillStyle = stageFill(ctx, height);
      ctx.fillRect(0, 0, width, height);
    }

    // Ruler: the only clickable strip for setting the playback start point or a loop region (see
    // RULER_HEIGHT_PX). Fixed at the top, never scrolls vertically, but shares the same horizontal
    // beat->x mapping as the note content below so bar numbers/section letters line up with bars.
    ctx.fillStyle = INK1;
    ctx.fillRect(0, 0, width, RULER_HEIGHT_PX);
    ctx.fillStyle = paper(Number(readTheme().roles['score-ruler-edge-alpha']));
    ctx.fillRect(0, RULER_HEIGHT_PX - 1, width, 1);
    if (this.loopRegion) {
      const x1 = beatToX(this.loopRegion.start);
      const x2 = beatToX(this.loopRegion.end);
      ctx.fillStyle = paper(Number(readTheme().roles['score-ruler-loop-alpha']));
      roundedRect(ctx, x1, 5, x2 - x1, RULER_HEIGHT_PX - 10, 4);
      ctx.fill();
      ctx.fillStyle = PAPER;
      roundedRect(ctx, x1 - 2, 4, 4, RULER_HEIGHT_PX - 8, 2);
      ctx.fill();
      roundedRect(ctx, x2 - 2, 4, 4, RULER_HEIGHT_PX - 8, 2);
      ctx.fill();
    }
    // Bar numbers and section letters are pre-rendered into rulerBuffer (see ensureContentBuffer)
    // and just blitted here, same as the note content below -- see snapToDevicePx's doc comment.
    this.ensureContentBuffer(displayBeat, width, rowHeight, anchorX);
    if (this.rulerBuffer) {
      const destX = this.musicX(anchorX - (displayBeat - this.contentBufferOriginBeat) * this.pixelsPerBeat, moving);
      const bufferCssWidth = this.contentBufferBeatsSpan * this.pixelsPerBeat;
      const srcStartCss = Math.max(0, -destX);
      const srcEndCss = Math.min(bufferCssWidth, width - destX);
      const srcWidthCss = srcEndCss - srcStartCss;
      if (srcWidthCss > 0) {
        ctx.drawImage(this.rulerBuffer, srcStartCss * this.dpr, 0, srcWidthCss * this.dpr, RULER_HEIGHT_PX * this.dpr, destX + srcStartCss, 0, srcWidthCss, RULER_HEIGHT_PX);
      }
    }

    ctx.save();
    ctx.beginPath();
    ctx.rect(0, RULER_HEIGHT_PX, width, contentAreaHeight);
    ctx.clip();
    ctx.translate(0, RULER_HEIGHT_PX);

    // Thin vertical markers below are drawn as fillRect, not stroke(): a 1-2px straight line is
    // exactly representable as a filled rectangle, and stroked paths go through a much heavier
    // rasterization path in most renderers.
    const drawLoopRegion = () => {
      if (!this.loopRegion) return;
      const x1 = beatToX(this.loopRegion.start);
      const x2 = beatToX(this.loopRegion.end);
      ctx.fillStyle = paper(Number(readTheme().roles['score-loop-fill-alpha']));
      ctx.fillRect(x1, 0, x2 - x1, contentAreaHeight);
      ctx.fillStyle = paper(Number(readTheme().roles['score-loop-edge-alpha']));
      ctx.fillRect(Math.round(x1), 0, 1, contentAreaHeight);
      ctx.fillRect(Math.round(x2), 0, 1, contentAreaHeight);
    };
    // Under the notes -- except with the lantern's opaque paper, where it goes on top (below).
    if (!LANTERN) drawLoopRegion();

    // Scrolling content (rows, gridlines, notes, lyrics, slurs): pre-rendered, blitted each frame.
    // Self-correcting: a dropped frame or a tab returning from the background can let the beat
    // jump further than the incremental rebuild check expects -- verify the blit will really cover
    // [0, width] and force one immediate rebuild if it won't.
    if (this.contentBuffer) {
      const destXCheck = anchorX - (displayBeat - this.contentBufferOriginBeat) * this.pixelsPerBeat;
      const bufferCssWidthCheck = this.contentBufferBeatsSpan * this.pixelsPerBeat;
      if (destXCheck > 0.5 || destXCheck + bufferCssWidthCheck < width - 0.5) {
        this.invalidateBuffers();
        this.ensureContentBuffer(displayBeat, width, rowHeight, anchorX);
      }
    }
    // Lit notes go on exactly the pixel grid the buffer is blitted to (at rest its x is snapped to whole
    // device pixels), so the lit copy covers the buffer's one without a sub-pixel double edge.
    const blitX = this.musicX(anchorX - (displayBeat - this.contentBufferOriginBeat) * this.pixelsPerBeat, moving);
    const bufferBeatToX = (beat: number) => blitX + (beat - this.contentBufferOriginBeat) * this.pixelsPerBeat;
    this.light.frame(playheadBeat, playing, Number(this.theme.roles['score-note-release']));
    this.breathe(this.loudness?.surface(playheadBeat) ?? 0);
    const sounding = this.soundingNotes(playheadBeat, bufferBeatToX, rowHeight, contentAreaHeight, scale);
    let lit = false;
    let lampPaper: { frame: PaperFrame; destX: number; destTop: number; srcStartCss: number; srcTop: number; srcHeightCss: number; scale: number } | null = null;
    if (this.contentBuffer) {
      const destX = blitX;
      // During a follow-the-music glide the buffer is scaled vertically (scale != 1); at rest it
      // is a pixel-aligned 1:1 copy, as before.
      const scrollYSnapped = scale === 1 ? this.snapToDevicePx(this.scrollY) : this.scrollY;
      const bufferCssWidth = this.contentBufferBeatsSpan * this.pixelsPerBeat;
      const srcStartCss = Math.max(0, -destX);
      const srcEndCss = Math.min(bufferCssWidth, width - destX);
      const srcWidthCss = srcEndCss - srcStartCss;
      const srcTop = Math.max(0, scrollYSnapped);
      const destTop = (srcTop - scrollYSnapped) * scale;
      const srcHeightCss = Math.min(contentAreaHeight / scale, contentH - srcTop);
      if (srcWidthCss > 0 && srcHeightCss > 0) {
        if (this.lantern && this.glassBuffer) {
          // Behind the paper: each hole's colour filter, lit by the lamp...
          const glass = this.glassBuffer;
          const lampX = beatToX(playheadBeat);
          this.lantern.under(ctx, width, contentAreaHeight, lampX, (lctx) =>
            lctx.drawImage(glass, srcStartCss * GLASS_SCALE, srcTop * GLASS_SCALE, srcWidthCss * GLASS_SCALE, srcHeightCss * GLASS_SCALE, destX + srcStartCss, destTop, srcWidthCss, srcHeightCss * scale),
          sounding, this.loudness ? this.holesAt(playheadBeat, bufferBeatToX, rowHeight, scale) : []);
          lit = true;
        }
        // ...and the paper with its holes on top.
        ctx.drawImage(this.contentBuffer, srcStartCss * this.dpr, srcTop * this.dpr, srcWidthCss * this.dpr, srcHeightCss * this.dpr, destX + srcStartCss, destTop, srcWidthCss, srcHeightCss * scale);
        if (LANTERN) {
          // Paper also where the roll's content doesn't reach (above/below its pitch range).
          const covered = destTop + srcHeightCss * scale;
          const frame = this.paperFrame(destX - this.contentBufferOriginBeat * this.pixelsPerBeat, -scrollYSnapped * scale, rowHeight * scale);
          if (destTop > 0) paintPaper(ctx, 0, 0, width, destTop, frame, 'surface', LANTERN_PAPER);
          if (covered < contentAreaHeight) paintPaper(ctx, 0, covered, width, contentAreaHeight - covered, frame, 'surface', LANTERN_PAPER);
          lampPaper = { frame, destX, destTop, srcStartCss: 0, srcTop, srcHeightCss, scale };
        }
      }
    }
    if (LANTERN) drawLoopRegion();

    const playheadXPos = this.snapToDevicePx(beatToX(playheadBeat));
    // Played music steps back (one rect over it -- with the lantern a soft edge instead, which
    // leaves the lamp's glow whole); the notes sounding right now light up.
    // (On paper the stage's box does it instead: the music fades continuously into its shadow toward
    // the left -- stage.css.)
    if (playheadXPos > 0 && this.theme.material.surface !== 'paper') {
      const end = Math.min(width, playheadXPos);
      // The shade is even up to the fade, which only spans the last PAST_FADE_PX: a flat fill there
      // and the gradient over just that strip -- a gradient across the whole played area costs
      // many times more to fill, every frame.
      const fadeFrom = LANTERN ? Math.max(0, playheadXPos - PAST_FADE_PX) : end;
      ctx.fillStyle = PAST_SHADE;
      if (fadeFrom > 0) ctx.fillRect(0, 0, Math.min(fadeFrom, end), contentAreaHeight);
      if (LANTERN && end > fadeFrom) {
        const fade = ctx.createLinearGradient(playheadXPos - PAST_FADE_PX, 0, playheadXPos, 0);
        fade.addColorStop(0, PAST_SHADE);
        fade.addColorStop(1, this.theme.color('score-past').rgba(0));
        ctx.fillStyle = fade;
        ctx.fillRect(fadeFrom, 0, end - fadeFrom, contentAreaHeight);
      }
    }
    // The lamp shows the paper's inside around the reading line -- on the paper only, not in its holes.
    if (lit && lampPaper && this.contentBuffer) {
      const lp = lampPaper;
      const buffer = this.contentBuffer;
      const dpr = this.dpr;
      const bufferCssWidth = this.contentBufferBeatsSpan * this.pixelsPerBeat;
      backlight(ctx, playheadXPos, 0, contentAreaHeight, lp.frame, PAPER_BACKLIGHT, (s, left) => {
        const from = Math.max(0, left - lp.destX);
        const to = Math.min(bufferCssWidth, left + BACKLIGHT_REACH.behind + BACKLIGHT_REACH.ahead - lp.destX);
        if (to <= from) return;
        s.globalCompositeOperation = 'destination-in';
        s.drawImage(buffer, from * dpr, lp.srcTop * dpr, (to - from) * dpr, lp.srcHeightCss * dpr, lp.destX + from - left, lp.destTop, to - from, lp.srcHeightCss * lp.scale);
      });
    }
    // In front of the paper: the lamp's glow and the light spilling from its holes.
    if (lit) this.lantern!.over(ctx);
    this.drawSoundingNotes(ctx, sounding, rowHeight, scale);
    if (this.voiceLight?.active) this.drawVoice(ctx, beatToX, bufferBeatToX, playheadXPos, playheadBeat, rowHeight, scale, width, contentAreaHeight);

    // Preview note label: set by a click on a note (see hitTestNote); shows its pitch name at the
    // start of that note. Drawn fresh each frame since it's transient UI state, not score content.
    if (this.previewNote) {
      const x = this.snapToDevicePx(beatToX(this.previewNote.startBeat));
      const y = (this.rowY(this.previewNote.midi) - rowHeight - this.scrollY) * scale;
      if (x >= -60 && x <= width + 10 && y >= -20 && y <= contentAreaHeight) {
        const label = midiName(this.previewNote.midi);
        ctx.font = `600 12px ${this.theme.fonts['canvas-mono']}`;
        const textWidth = ctx.measureText(label).width;
        ctx.fillStyle = PAPER;
        roundedRect(ctx, x, y - 22, textWidth + 14, 20, 6);
        ctx.fill();
        ctx.fillStyle = INK0;
        ctx.textBaseline = 'middle';
        ctx.fillText(label, x + 7, y - 11.5);
      }
    }

    ctx.restore();

    // Playhead: always the actual current-or-paused position (playheadBeat), not necessarily
    // displayBeat -- panning the view away from it (e.g. browsing while paused) is allowed, and
    // this keeps tracking where the piece is/will resume from. Drawn last, full height.
    if (playheadXPos >= -36 && playheadXPos <= width + 36) {
      // The lantern's reading line is lit by the lamp behind it -- the line itself only a fine mark.
      if (!LANTERN) playheadBeam(ctx, playheadXPos, 0, height);
      // On paper the line starts on the note ground (the ruler lies above it, D53); its marker is a
      // fold of paper, and the lamp catches the edges facing it (the ruler's, the level's below).
      const onPaper = this.theme.material.surface === 'paper';
      const top = onPaper ? RULER_HEIGHT_PX : 0;
      ctx.fillStyle = LANTERN ? paper(Number(readTheme().roles['score-lantern-playhead-alpha'])) : PAPER;
      if (LANTERN) ctx.fillRect(playheadXPos - 0.5, top, 1, height - top);
      else ctx.fillRect(playheadXPos - 1, top, 2, height - top);
      if (onPaper) drawPlayheadMarker(ctx, playheadXPos, RULER_HEIGHT_PX, height, this.theme);
      else {
        ctx.fillStyle = PAPER;
        ctx.beginPath();
        ctx.moveTo(playheadXPos - 6, 0);
        ctx.lineTo(playheadXPos + 6, 0);
        ctx.lineTo(playheadXPos, 8);
        ctx.closePath();
        ctx.fill();
      }
    }
  }

  /** The voice light (D54): notes sung in tune lit from the front, then the trace and the light. */
  private drawVoice(ctx: CanvasRenderingContext2D, beatToX: (b: number) => number, bufferBeatToX: (b: number) => number, readingX: number, readingBeat: number, rowHeight: number, scale: number, width: number, areaHeight: number) {
    const light = this.voiceLight!;
    const pillH = this.pillHeight(rowHeight) * scale;
    const rowTop = (midi: number) => (this.rowY(midi) - rowHeight - this.scrollY + BAR_PAD_PX) * scale;
    if (light.color) {
      for (const [note, result] of light.trace.results) {
        if (!result.hit) continue;
        const x = bufferBeatToX(note.startBeat);
        const w = note.durationBeats * this.pixelsPerBeat;
        if (x > width || x + w < 0) continue;
        const y = rowTop(note.midi + this.transpose);
        if (y + pillH < 0 || y > areaHeight) continue;
        drawHitNote(ctx, this.theme, light.color, x + 1, y, Math.max(w - 3, 7), pillH);
      }
    }
    drawVoiceLight(ctx, {
      trace: light.trace, color: light.color, theme: this.theme, beatToX, pitchY: (midi) => rowTop(midi) + pillH / 2,
      readingX, readingBeat, playing: light.playing, secPerBeat: light.secPerBeat, width, height: areaHeight, rowHeight: rowHeight * scale,
    });
  }

  /**
   * The surface as a whole, a little darker while the music is soft and a little lighter while it is
   * loud (D58). A veil of its own over the canvas, painted once: only its opacity changes, which the
   * browser's compositor does by itself -- filling the whole canvas once more would cost every frame.
   */
  private breathe(surface: number) {
    // Steps too small to see are left out (each one is a style change).
    if (!this.breath || (Math.abs(surface - this.breathing) < 0.012 && surface !== 0) || surface === this.breathing) return;
    this.breathing = surface;
    this.breath.dataset.mood = surface < 0 ? 'soft' : 'loud';
    this.breath.style.opacity = Math.abs(surface).toFixed(3);
  }

  /** The voices with holes of their own in the paper: those neither hidden nor turned down. */
  private openParts(): { id: string; notes: NoteEvent[] }[] {
    return this.score.parts.filter((p) => !this.hiddenParts.has(p.id) && !this.dimmedParts.has(p.id)).map((p) => ({ id: p.id, notes: this.notesByPart.get(p.id) ?? [] }));
  }

  private sharing() {
    if (!this.shared) {
      const holes = sharedHoles(this.openParts());
      this.shared = { holes, of: new Map(holes.flatMap((hole) => hole.notes.map((note) => [note, hole] as const))), light: new Map() };
    }
    return this.shared;
  }

  /** Where the syllables are printed, at this zoom and row height. */
  private wordPlaces(fontPx: number): Map<NoteEvent, WordPlace> {
    const key = `${this.theme.revision}|${this.pixelsPerBeat}|${fontPx.toFixed(1)}|${this.basePitchMax}`;
    if (this.words?.key !== key) {
      const widths = new Map<string, number>();
      const width = (text: string) => {
        let w = widths.get(text);
        if (w === undefined) widths.set(text, (w = this.lyricWidth(text, fontPx, 550)));
        return w;
      };
      this.words = { key, places: placeWords(this.openParts(), this.pixelsPerBeat, this.basePitchMax + ROW_PADDING_SEMITONES, width) };
    }
    return this.words.places;
  }

  /** The notes sounding at the playhead, and those whose light still fades: their pills (in content-area coordinates), colour and note. */
  private soundingNotes(beat: number, beatToX: (b: number) => number, rowHeight: number, areaHeight: number, scale: number): Sounding[] {
    const pillH = this.pillHeight(rowHeight) * scale;
    const out: Sounding[] = [];
    for (const part of this.score.parts) {
      if (this.hiddenParts.has(part.id) || this.dimmedParts.has(part.id)) continue;
      const notes = this.notesByPart.get(part.id);
      if (!notes) continue;
      let lo = 0;
      let hi = notes.length;
      while (lo < hi) {
        const mid = (lo + hi) >> 1;
        if (notes[mid].startBeat <= beat) lo = mid + 1;
        else hi = mid;
      }
      const color = this.partColor(part.id);
      const first = out.length;
      for (let i = lo - 1; i >= Math.max(0, lo - 10); i--) {
        const note = notes[i];
        const level = this.light.level(note.startBeat, note.startBeat + note.durationBeats);
        if (level <= 0) continue;
        const x = beatToX(note.startBeat);
        const w = note.durationBeats * this.pixelsPerBeat;
        const y = (this.rowY(note.midi + this.transpose) - rowHeight - this.scrollY + BAR_PAD_PX) * scale;
        if (y + pillH < 0 || y > areaHeight) continue;
        const loud = this.loudness?.voice(part.id, Math.min(beat, note.startBeat + note.durationBeats)) ?? 0;
        const pane = this.paneAt(note, beat);
        const top = pane ? paneY(pane.top, pillH) : 0;
        const h = pane ? paneY(pane.bottom, pillH) - top : pillH;
        out.push({ x: x + 1, y: y + top, w: Math.max(w - 3, 7), h, color, level, loud, note, row: y });
      }
      // In the part's own order, as the buffer drew them (drawSoundingNotes relies on it).
      out.splice(first, out.length - first, ...out.slice(first).reverse());
    }
    return out;
  }

  /** The pane a note shines through at a beat, if it shares its hole. */
  private paneAt(note: NoteEvent, beat: number): Pane | undefined {
    const panes = this.sharing().of.get(note)?.panes.filter((p) => p.note === note);
    // A bead (gel) is one piece: as slim all along as where most voices lie beside it.
    if (!LANTERN) return panes?.reduce((slim, p) => (p.bottom - p.top < slim.bottom - slim.top ? p : slim));
    return panes?.find((p) => beat < p.to) ?? panes?.[panes.length - 1];
  }

  /** Every hole in reach of the lamp's white-hot band, about to sound, sounding or just sung, with its own loudness. */
  private holesAt(beat: number, beatToX: (b: number) => number, rowHeight: number, scale: number): Hole[] {
    const h = this.pillHeight(rowHeight) * scale;
    const from = beat - (HOT_REACH.behind + 4) / this.pixelsPerBeat;
    const to = beat + (HOT_REACH.ahead + 4) / this.pixelsPerBeat;
    const out: Hole[] = [];
    for (const part of this.score.parts) {
      if (this.hiddenParts.has(part.id) || this.dimmedParts.has(part.id)) continue;
      const notes = this.notesByPart.get(part.id);
      if (!notes) continue;
      let lo = 0;
      let hi = notes.length;
      while (lo < hi) {
        const mid = (lo + hi) >> 1;
        if (notes[mid].startBeat <= to) lo = mid + 1;
        else hi = mid;
      }
      for (let i = lo - 1; i >= 0 && notes[i].startBeat + this.maxNoteBeats >= from; i--) {
        const note = notes[i];
        const end = note.startBeat + note.durationBeats;
        if (end < from) continue;
        const y = (this.rowY(note.midi + this.transpose) - rowHeight - this.scrollY + BAR_PAD_PX) * scale;
        const hole = this.sharing().of.get(note);
        if (hole) {
          // Through its panes; the band reaches 2 px past a hole (lantern.ts), but not into the next pane.
          for (const p of hole.panes) {
            if (p.note !== note) continue;
            const x0 = beatToX(p.from) + (p.from > hole.from ? 2 : 1);
            const x1 = beatToX(p.to) - 2;
            const y0 = y + paneY(p.top, h) + (p.top > 0 ? 2 : 0);
            const y1 = y + paneY(p.bottom, h) - (p.bottom < 1 ? 2 : 0);
            out.push({ x: x0, y: y0, w: x1 - x0, h: y1 - y0, loud: this.loudness?.voice(part.id, Math.max(p.from, Math.min(beat, p.to))) ?? 0 });
          }
          continue;
        }
        out.push({
          x: beatToX(note.startBeat) + 1,
          y,
          w: Math.max(note.durationBeats * this.pixelsPerBeat - 3, 7),
          h,
          loud: this.loudness?.voice(part.id, Math.max(note.startBeat, Math.min(beat, end))) ?? 0,
        });
      }
    }
    return out;
  }

  /** Lights up the notes sounding at the playhead (the lantern lights their holes itself) and the syllables being sung. */
  private drawSoundingNotes(ctx: CanvasRenderingContext2D, sounding: Sounding[], rowHeight: number, scale: number) {
    // Exactly where the buffer printed them. (Only where a voice's own words leave each other no room
    // is a syllable shown while it is sung without having been printed: the first, if they overlap.)
    const places = this.wordPlaces(lyricFontPx(rowHeight));
    const lane = new Map<number, [number, number][]>();
    for (const s of sounding) {
      if (!LANTERN) {
        // Lit gel, glowing in the voice's colour.
        ctx.save();
        ctx.globalAlpha = s.level * (1 + Math.min(0, s.loud ?? 0) * (1 - Number(this.theme.roles['material-lantern-halo-soft'])));
        ctx.shadowColor = s.color;
        ctx.shadowBlur = Number(this.theme.roles['score-roll-glow-blur']);
        gelPill(ctx, s.x, s.y, s.w, s.h, s.color, true);
        ctx.restore();
      }
      // The syllable being sung lights up in its lane (drawn over the buffer's quieter copy).
      const place = s.note.lyric && places.get(s.note);
      if (place) {
        // Same size and weight as the buffer's copy underneath, so it covers it exactly.
        const bmp = this.getLyricBitmap(s.note.lyric!, PAPER, lyricFontPx(rowHeight), 550);
        const x1 = s.x - 1 + place.x - s.note.startBeat * this.pixelsPerBeat;
        const x2 = x1 + bmp.cssWidth;
        const row = Math.round(s.row) - (place.above ? 1 : 0);
        const used = lane.get(row) ?? [];
        if (place.crowded && used.some(([a, b]) => x1 < b + 3 && a < x2 + 3)) continue;
        used.push([x1, x2]);
        lane.set(row, used);
        const y = s.row + (this.pillHeight(rowHeight) + 1 - (place.above ? rowHeight : 0)) * scale;
        // Scaled as the buffer under it is: only in height (during a follow-the-music glide).
        ctx.globalAlpha = s.level;
        ctx.drawImage(bmp.canvas, x1, y, bmp.cssWidth, bmp.cssHeight * scale);
        ctx.globalAlpha = 1;
      }
    }
  }

  private pillHeight(rowHeight: number): number {
    return Math.max(6, Math.min(PILL_MAX_PX, rowHeight - BAR_PAD_PX * 2 - lyricLanePx(rowHeight)));
  }

  private ensureContentBuffer(currentBeat: number, contentWidth: number, rowHeight: number, anchorX: number) {
    const visibleBeatsSpan = Math.max(1, contentWidth / this.pixelsPerBeat);
    const margin = visibleBeatsSpan * BUFFER_REBUILD_MARGIN;
    // What is on screen: from the left edge (the reading line sits anchorX in) to the right one.
    const viewFrom = currentBeat - anchorX / this.pixelsPerBeat;
    const viewTo = viewFrom + contentWidth / this.pixelsPerBeat;
    const covers = (origin: number, span: number) => viewFrom - margin >= origin && viewTo + margin <= origin + span;
    const needsRebuild = this.contentBufferDirty || !this.contentBuffer || !covers(this.contentBufferOriginBeat, this.contentBufferBeatsSpan);
    if (needsRebuild) {
      // The next stretch, painted ahead a slice at a time (prepareNextBuffer): just swap it in.
      const next = this.next;
      if (!this.contentBufferDirty && this.contentBuffer && next && next.done >= next.slices && covers(next.origin, next.span)) {
        this.swapInNext(next);
        return;
      }
      this.rebuilds++;
      this.next = null;
      const { originBeat, beatsSpan } = this.bufferSpan(viewFrom, visibleBeatsSpan, margin);
      this.contentBufferOriginBeat = originBeat;
      this.contentBufferBeatsSpan = beatsSpan;
      const set = this.sizeBufferSet({ content: this.contentBuffer, glass: this.glassBuffer, ruler: this.rulerBuffer }, beatsSpan);
      this.contentBuffer = set.content;
      this.glassBuffer = set.glass;
      this.rulerBuffer = set.ruler;
      // Nothing of it is painted yet: what is in view follows right below, the rest over the next
      // frames. Painting all of it here -- several screens' width, most of it out of view -- held
      // one frame up for as long as that took (on a phone-class CPU a quarter of a second to a
      // second, with gel notes more), at every change: a voice switched, follow-the-music choosing
      // another row height, a jump.
      this.bufferSlices = Math.max(2, Math.ceil(set.content.width / NEXT_SLICE_DEVICE_PX));
      this.bufferPainted = new Uint8Array(this.bufferSlices);
      this.bufferUnpainted = this.bufferSlices;
      this.paintRuler(set.ruler, originBeat, beatsSpan * this.pixelsPerBeat);
      this.contentBufferDirty = false;
      // The second set, for painting ahead, sized and touched now (a canvas takes its memory at its
      // first drawing) -- so that moment falls here, not into the first frames of playback.
      if (!this.spare.content) {
        this.spare = this.sizeBufferSet(this.spare, beatsSpan);
        for (const c of [this.spare.content, this.spare.glass, this.spare.ruler]) c?.getContext('2d')?.clearRect(0, 0, c.width, c.height);
      }
    }
    if (!this.bufferUnpainted) {
      if (!needsRebuild) this.prepareNextBuffer(viewFrom, viewTo, visibleBeatsSpan, margin, rowHeight);
      return;
    }
    // What is in view, now (a pixel or two more: the blit is snapped to whole device pixels).
    const n = this.bufferSlices;
    const sliceAt = (beat: number) => ((beat - this.contentBufferOriginBeat) / this.contentBufferBeatsSpan) * n;
    const pad = 2 / this.pixelsPerBeat;
    const first = clamp(Math.floor(sliceAt(viewFrom - pad)), 0, n - 1);
    const last = clamp(Math.ceil(sliceAt(viewTo + pad)) - 1, 0, n - 1);
    let painted = 0;
    for (let i = first; i <= last; i++) painted += this.paintBufferSlice(i, rowHeight);
    if (painted) return; // this frame has had its share of work
    // The rest a slice per frame -- more while there's time left in this one --, first what the
    // music is moving toward.
    const t0 = performance.now();
    do {
      let i = last + 1;
      while (i < n && this.bufferPainted[i]) i++;
      if (i >= n) for (i = first - 1; i >= 0 && this.bufferPainted[i]; ) i--;
      if (i < 0) {
        this.bufferUnpainted = 0;
        break;
      }
      this.paintBufferSlice(i, rowHeight);
    } while (this.bufferUnpainted && performance.now() - t0 < NEXT_SLICE_BUDGET_MS);
  }

  /** Paints slice `i` of the buffer in use, if it isn't yet; returns how many slices that painted. */
  private paintBufferSlice(i: number, rowHeight: number): number {
    if (this.bufferPainted[i] || !this.contentBuffer) return 0;
    const n = this.bufferSlices;
    this.paintSlice({ content: this.contentBuffer, glass: this.glassBuffer }, this.contentBufferOriginBeat, this.contentBufferBeatsSpan, rowHeight, i / n, (i + 1) / n);
    this.bufferPainted[i] = 1;
    this.bufferUnpainted--;
    return 1;
  }

  /**
   * Where a buffer for a view starting at `viewFrom` starts and how many beats it spans: from a
   * little behind the view to well ahead of it -- the music comes from the right.
   */
  private bufferSpan(viewFrom: number, visibleBeatsSpan: number, margin: number): { originBeat: number; beatsSpan: number } {
    // Cap the buffer's device-pixel width defensively: some browser/GPU combinations silently
    // clamp or fail to paint canvases beyond roughly 16k device px on a side, which on a very
    // wide and/or high-DPI desktop display could turn "3 viewport-widths of buffer" into a canvas
    // larger than that. Staying comfortably under it costs a smaller (but still ample) buffer only
    // in that extreme combination -- everywhere else this has no effect.
    const idealHalfSpan = (visibleBeatsSpan * BUFFER_SPAN_MULTIPLIER) / 2;
    const maxBeatsSpan = MAX_BUFFER_DEVICE_PX / this.dpr / this.pixelsPerBeat;
    const halfSpan = Math.min(idealHalfSpan, Math.max(visibleBeatsSpan, maxBeatsSpan / 2));
    return { originBeat: viewFrom - margin - visibleBeatsSpan * BUFFER_BEHIND, beatsSpan: halfSpan * 2 };
  }

  /**
   * Sizes (or creates) a buffer set's canvases for a span of beats. Only a real change of size is
   * set: setting a canvas's size, even to the same, clears it and has the browser allocate it anew.
   * (Whatever is left on them is painted over: every slice clears its own part first.)
   */
  private sizeBufferSet(set: { content: HTMLCanvasElement | null; glass: HTMLCanvasElement | null; ruler: HTMLCanvasElement | null }, beatsSpan: number) {
    const contentH = this.contentHeightPx();
    const bufCssWidth = Math.max(1, beatsSpan * this.pixelsPerBeat);
    const size = (c: HTMLCanvasElement, w: number, h: number) => {
      if (c.width !== w) c.width = w;
      if (c.height !== h) c.height = h;
    };
    const content = set.content ?? document.createElement('canvas');
    size(content, Math.max(1, Math.round(bufCssWidth * this.dpr)), Math.max(1, Math.round(contentH * this.dpr)));
    let glass: HTMLCanvasElement | null = null;
    if (LANTERN) {
      glass = set.glass ?? document.createElement('canvas');
      size(glass, Math.max(1, Math.round(bufCssWidth * GLASS_SCALE)), Math.max(1, Math.round(contentH * GLASS_SCALE)));
    }
    const ruler = set.ruler ?? document.createElement('canvas');
    size(ruler, content.width, Math.max(1, Math.round(RULER_HEIGHT_PX * this.dpr)));
    return { content, glass, ruler };
  }

  /**
   * Paints the part [from, to) (fractions of its width) of a buffer set's content and glass: clipped
   * to that part, on edges that fall on whole pixels of each canvas so neighbouring parts meet
   * without a seam.
   */
  private paintSlice(set: { content: HTMLCanvasElement; glass: HTMLCanvasElement | null }, originBeat: number, beatsSpan: number, rowHeight: number, from: number, to: number) {
    const contentH = this.contentHeightPx();
    const bufCssWidth = Math.max(1, beatsSpan * this.pixelsPerBeat);
    const bctx = set.content.getContext('2d');
    if (bctx) {
      const x0 = Math.round(from * set.content.width) / this.dpr;
      const x1 = Math.round(to * set.content.width) / this.dpr;
      bctx.save();
      bctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      bctx.beginPath();
      bctx.rect(x0, 0, x1 - x0, contentH);
      bctx.clip();
      this.paintContent(bctx, originBeat, bufCssWidth, contentH, rowHeight, from > 0 || to < 1 ? { x0, x1 } : undefined);
      bctx.restore();
    }
    const gctx = set.glass?.getContext('2d');
    if (set.glass && gctx) {
      const x0 = Math.round(from * set.glass.width) / GLASS_SCALE;
      const x1 = Math.round(to * set.glass.width) / GLASS_SCALE;
      gctx.save();
      gctx.setTransform(GLASS_SCALE, 0, 0, GLASS_SCALE, 0, 0);
      gctx.beginPath();
      gctx.rect(x0, 0, x1 - x0, contentH);
      gctx.clip();
      this.paintGlass(gctx, originBeat, bufCssWidth, rowHeight, x0, x1);
      gctx.restore();
    }
  }

  /**
   * While playing on, the next stretch of the roll is painted ahead into a second set of buffers,
   * a slice per frame (each a few milliseconds), and swapped in when the view reaches the end of
   * the current one -- instead of repainting several screen-widths of roll in one frame, which
   * stalled the motion for several frames (a visible hitch every couple of seconds).
   */
  private prepareNextBuffer(viewFrom: number, viewTo: number, visibleBeatsSpan: number, margin: number, rowHeight: number) {
    const end = this.contentBufferOriginBeat + this.contentBufferBeatsSpan;
    // Start when the view is `lead` short of needing the next buffer, and lay that one out for the
    // view as it will be then. The lead fits in what a fresh buffer has ahead of its view (with
    // room to spare), or the view would already have moved past the next one's start.
    const ahead = this.contentBufferBeatsSpan - (viewTo - viewFrom) - 2 * margin - visibleBeatsSpan * BUFFER_BEHIND;
    const lead = Math.max(0, Math.min(visibleBeatsSpan * NEXT_BUFFER_LEAD, ahead * 0.8));
    if (!this.next) {
      if (viewTo + margin + lead <= end) return;
      // Laid out for the view as it will be when the buffer in use runs out -- which is `lead`
      // from here when this starts on time, and less when it starts late (the buffer in use was
      // itself still being painted): counted from here then, the next stretch began beyond where
      // the view was when it was needed, and was thrown away for a repaint.
      const { originBeat, beatsSpan } = this.bufferSpan(Math.min(viewFrom + lead, end - margin - (viewTo - viewFrom)), visibleBeatsSpan, margin);
      const set = this.sizeBufferSet(this.spare, beatsSpan);
      this.next = { ...set, origin: originBeat, span: beatsSpan, rowHeight, done: 0, slices: Math.max(2, Math.ceil(set.content.width / NEXT_SLICE_DEVICE_PX)) };
      return; // painting starts next frame: this one has had its share of work
    }
    const next = this.next;
    if (next.done >= next.slices || next.rowHeight !== rowHeight) return;
    // A slice per frame -- more while there's time left in this one, and as many as it takes to
    // keep pace with the music: all of them by the time the view is one slice short of the end of
    // the buffer in use. Where frames come slowly (a slow device, a moment of other work) a slice
    // per frame was not enough; the view then reached that end with the next stretch unfinished,
    // which was thrown away and everything in view painted at once instead -- a hitch, and on a
    // device slow enough, one after another.
    const used = lead > 0 ? (viewTo + margin + lead - end) / lead : 1;
    const due = Math.min(next.slices, Math.ceil(used * (next.slices + 1)));
    const t0 = performance.now();
    do {
      this.paintSlice(next, next.origin, next.span, rowHeight, next.done / next.slices, (next.done + 1) / next.slices);
      next.done++;
    } while (next.done < next.slices && (next.done < due || performance.now() - t0 < NEXT_SLICE_BUDGET_MS));
    if (next.done >= next.slices) this.paintRuler(next.ruler, next.origin, next.span * this.pixelsPerBeat);
  }

  private swapInNext(next: NonNullable<PianoRoll['next']>) {
    this.spare = { content: this.contentBuffer, glass: this.glassBuffer, ruler: this.rulerBuffer };
    this.contentBuffer = next.content;
    this.glassBuffer = next.glass;
    this.rulerBuffer = next.ruler;
    this.contentBufferOriginBeat = next.origin;
    this.contentBufferBeatsSpan = next.span;
    this.bufferSlices = next.slices;
    this.bufferUnpainted = 0; // painted ahead, all of it
    this.next = null;
    this.swaps++;
  }

  /** The ruler's bar numbers, section letters and signature changes for a buffer's span. */
  private paintRuler(rulerBuf: HTMLCanvasElement, originBeat: number, bufCssWidth: number) {
    const rctx = rulerBuf.getContext('2d');
    if (rctx) {
      rctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      rctx.imageSmoothingEnabled = false;
      rctx.clearRect(0, 0, bufCssWidth, RULER_HEIGHT_PX);
      rctx.textBaseline = 'alphabetic';
      for (const marker of this.beatMarkers) {
        const x = Math.round((marker.beat - originBeat) * this.pixelsPerBeat);
        if (x < -30 || x > bufCssWidth + 30) continue;
        rctx.fillStyle = paper(marker.isDownbeat ? Number(readTheme().roles['score-ruler-downbeat-alpha']) : Number(readTheme().roles['score-ruler-beat-alpha']));
        rctx.fillRect(x, RULER_HEIGHT_PX - (marker.isDownbeat ? 10 : 5), 1, marker.isDownbeat ? 9 : 4);
        if (!marker.isDownbeat) continue;
        let textX = x + 6;
        const section = this.sections.find((sec) => Math.abs(sec.beat - marker.beat) < 1e-6);
        if (section) {
          // A rehearsal letter as printed in the score: bold serif capital in a square box.
          rctx.strokeStyle = PAPER;
          rctx.lineWidth = 1.3;
          rctx.font = `${MARK_WEIGHT} 12px ${this.theme.fonts.mark}`;
          const boxW = Math.max(17, rctx.measureText(section.label).width + 8);
          rctx.strokeRect(x + 5.5, 5.5, boxW, 17);
          rctx.fillStyle = PAPER;
          rctx.textAlign = 'center';
          rctx.fillText(section.label, x + 5.5 + boxW / 2, 18.5);
          rctx.textAlign = 'start';
          textX = x + boxW + 11;
        }
        rctx.font = `600 11px ${this.theme.fonts['canvas-mono']}`;
        rctx.fillStyle = paper(Number(readTheme().roles['score-ruler-label-alpha']));
        rctx.fillText(String(marker.measureNumber), textX, 18);
        let after = textX + rctx.measureText(String(marker.measureNumber)).width;
        if (marker.measureNumber !== undefined && this.markedBars.has(marker.measureNumber)) after += 3 + drawQueryMark(rctx, after + 3, 18);
        const change = this.signatureAt.get(marker.beat);
        if (change) {
          const fifths = change.fifths !== undefined ? transposeFifths(change.fifths, this.transpose) : undefined;
          drawRulerSignature(rctx, change, fifths, after + 7, paper(Number(readTheme().roles['score-ruler-signature-alpha'])));
        }
      }
      // Section letters that don't sit on a bar line (hand-marked mid-bar) still get their box.
      for (const section of this.sections) {
        if (this.beatMarkers.some((m) => m.isDownbeat && Math.abs(m.beat - section.beat) < 1e-6)) continue;
        const x = Math.round((section.beat - originBeat) * this.pixelsPerBeat);
        if (x < -30 || x > bufCssWidth + 30) continue;
        rctx.strokeStyle = PAPER;
        rctx.lineWidth = 1.3;
        rctx.strokeRect(x + 0.5, 5.5, 17, 17);
        rctx.font = `${MARK_WEIGHT} 12px ${this.theme.fonts.mark}`;
        rctx.fillStyle = PAPER;
        rctx.textAlign = 'center';
        rctx.fillText(section.label, x + 9, 18.5);
        rctx.textAlign = 'start';
      }
      // Printed like the music, once per buffer (D51/D53): the section boxes and numbers worn too,
      // the wear anchored at beat 0 so it moves with the bars.
      if (printsMusic(this.theme)) printInPlace(rctx, { x: 0, y: 0, w: rulerBuf.width, h: rulerBuf.height }, { x: -originBeat * this.pixelsPerBeat * this.dpr, y: 0 }, this.theme, RULER_WEAR);
    }

  }

  /** Paints gridlines, notes, and slurs into a buffer strip spanning the full pitch range, using buffer-local (not screen) coordinates. */
  private paintContent(ctx: CanvasRenderingContext2D, originBeat: number, widthCss: number, heightCss: number, rowHeight: number, slice?: { x0: number; x1: number }) {
    const localBeatToX = (beat: number) => (beat - originBeat) * this.pixelsPerBeat;
    // Painting one slice, only what reaches into it is drawn at all (the caller clips to it): as it
    // was, every slice drew the whole buffer's rows, notes and slurs into its clip -- five times the
    // work, and the slurs' fade toward the words (throughClips) clipped each of them six times over.
    // (The plain fills below stay as wide as the buffer: the clip keeps them to the slice at no
    // cost, and the paper's grain then falls on exactly the same pixels however it is sliced.)
    const lo = slice ? slice.x0 : 0;
    const hi = slice ? slice.x1 : widthCss;
    ctx.clearRect(0, 0, widthCss, heightCss);
    if (LANTERN) {
      // Anchored to the music (beat 0, the top row), not to where this buffer starts, and
      // stretched with it: the holes keep their place in the paper when the roll scrolls, the next
      // buffer is swapped in, the roll is zoomed or its rows grow.
      paintPaper(ctx, 0, 0, widthCss, heightCss, this.paperFrame(-originBeat * this.pixelsPerBeat, 0, rowHeight), 'surface', LANTERN_PAPER);
    }

    // Rows shaded like piano keys: black-key rows a touch darker, and a hairline under every C, so
    // intervals and octaves can be read at a glance without a persistent keyboard.
    for (let midi = this.minMidi; midi <= this.maxMidi; midi++) {
      const pc = ((midi % 12) + 12) % 12;
      const y = this.rowY(midi) - rowHeight;
      if (BLACK_KEY_PITCH_CLASSES.has(pc)) {
        ctx.fillStyle = this.theme.color('score-row-shadow').rgba(Number(this.theme.roles[LANTERN ? 'score-row-shadow-lantern-alpha' : 'score-row-shadow-gel-alpha']));
        ctx.fillRect(0, y, widthCss, rowHeight);
      }
      if (pc === 0) {
        ctx.fillStyle = paper(Number(readTheme().roles['score-octave-edge-alpha']));
        ctx.fillRect(0, Math.round(y + rowHeight - 1), widthCss, 1);
      }
    }

    // Beat / bar gridlines as plain 1px rects (see render()'s note on fillRect vs stroke).
    for (const marker of this.beatMarkers) {
      const x = Math.round(localBeatToX(marker.beat));
      if (x < lo - 20 || x > hi + 20) continue;
      ctx.fillStyle = paper(marker.isDownbeat ? Number(readTheme().roles['score-grid-downbeat-alpha']) : Number(readTheme().roles['score-grid-beat-alpha']));
      ctx.fillRect(x, 0, 1, heightCss);
    }
    const endX = Math.round(localBeatToX(this.score.totalBeats));
    if (endX > lo - 20 && endX < hi + 20) {
      ctx.fillStyle = paper(Number(readTheme().roles['score-end-bar-alpha']));
      ctx.fillRect(endX, 0, 1, heightCss);
      ctx.fillRect(endX + 3, 0, 3, heightCss);
    }

    this.paintKeyboard(ctx, localBeatToX(0) - KEYBOARD_GAP_PX - KEYBOARD_WIDTH_PX, lo, hi, rowHeight);

    // Notes: dimmed (ducked) parts first, then normal/soloed parts on top, so a soloed voice is
    // never partly covered by a dimmed pill at the same pitch/time. One fill() per part.
    const pillH = this.pillHeight(rowHeight);
    const { of: sharedOf } = this.sharing();
    const zero = localBeatToX(0);
    const fontPx = lyricFontPx(rowHeight);
    const places = this.wordPlaces(fontPx);
    const score = LYRIC_STYLE === 'score';
    // First where everything of each part goes -- its holes and its words (syllables, hyphens,
    // extenders) -- so that the slurs, painted before them, can leave every voice's words clear.
    const layOut = (partId: string): LaidPart | null => {
      const notes = this.notesByPart.get(partId);
      if (!notes || !notes.length) return null;
      const dimmed = this.dimmedParts.has(partId);
      const color = this.partColor(partId);
      const pills: [number, number, number][] = [];
      const beads: [number, number, number, number][] = []; // gel, on a pitch shared with another voice
      const lyricNotes: { note: NoteEvent; x: number; y: number; index: number }[] = [];
      for (let index = 0; index < notes.length; index++) {
        const note = notes[index];
        const midi = note.midi + this.transpose;
        const x = localBeatToX(note.startBeat);
        const w = note.durationBeats * this.pixelsPerBeat;
        if (x + w < -10 || x > widthCss + 10) continue;
        const y = this.rowY(midi) - rowHeight + BAR_PAD_PX;
        // (A pill's edge line and a lit one's glow reach a little past it.)
        if (x + Math.max(w - 3, 7) + 1 >= lo - SLICE_PILL_REACH_PX && x + 1 <= hi + SLICE_PILL_REACH_PX) {
          const pane = sharedOf.has(note) && !LANTERN ? this.paneAt(note, note.startBeat) : undefined;
          if (pane) beads.push([x + 1, y + paneY(pane.top, pillH) + (pane.top ? 0.5 : 0), Math.max(w - 3, 7), paneY(pane.bottom, pillH) - paneY(pane.top, pillH) - 0.5]);
          else if (!sharedOf.has(note)) pills.push([x + 1, y, Math.max(w - 3, 7)]);
        }
        if (!dimmed && note.lyric) lyricNotes.push({ note, x, y, index });
      }

      // Syllables from cached bitmaps (re-shaping text per note per rebuild adds up fast), where
      // rollWords.ts gave each its place.
      const textColor = score ? towardPaper(color, Number(readTheme().roles['score-lyric-tint-mix'])) : paper(Number(readTheme().roles['score-lyric-paper-alpha']));
      const words: Word[] = [];
      for (let i = 0; i < lyricNotes.length; i++) {
        const { note, y, index } = lyricNotes[i];
        const place = places.get(note);
        if (!place || place.crowded) continue;
        const x1 = zero + place.x;
        // Painting one slice (prepareNextBuffer): syllables well away from it are left out -- not
        // even their bitmaps made, which for a new stretch of music took a whole frame -- but a held
        // one's extender may reach in.
        // (So may the hyphen to a word's next syllable, which sits midway between the two.)
        if (slice && (x1 > slice.x1 + SLICE_LYRIC_REACH_PX || (x1 < slice.x0 - SLICE_LYRIC_REACH_PX && !note.lyricExtend && !note.lyricJoin))) continue;
        const wordColor = place.together ? paper(Number(readTheme().roles['score-lyric-paper-alpha'])) : textColor;
        const bmp = this.getLyricBitmap(note.lyric!, wordColor, fontPx, 550);
        const x2 = x1 + bmp.cssWidth;
        const until = zero + place.until;
        const top = y + pillH + 1 - (place.above ? rowHeight : 0);
        words.push({ bmp, x: x1, y: top, w: bmp.cssWidth, h: bmp.cssHeight, color: wordColor });
        if (!score) continue;
        const mid = top + bmp.cssHeight * 0.58;
        // The word's next syllable, and the notes its syllable is held over, are its own voice's
        // (another voice on the staff may be singing beside it).
        let nextSyllable: (typeof lyricNotes)[number] | undefined;
        if (note.lyricJoin) for (let k = i + 1; k < lyricNotes.length && !nextSyllable; k++) if (voiceOf(lyricNotes[k].note) === voiceOf(note) && lyricNotes[k].note.startBeat > note.startBeat + SAME) nextSyllable = lyricNotes[k];
        if (nextSyllable) {
          // Hyphen, centred in the space before the word's next syllable.
          const gapStart = x2 + 3;
          const gapEnd = Math.min(nextSyllable.x - 1, until);
          const dash = Math.min(fontPx * 0.55, gapEnd - gapStart - 2);
          if (dash >= 3) words.push({ x: Math.round((gapStart + gapEnd - dash) / 2), y: Math.round(mid), w: dash, h: Math.max(1, fontPx * 0.09), color: wordColor });
        } else if (note.lyricExtend) {
          // Extender: a line under the held syllable to the end of its last note.
          let last = note;
          for (let j = index + 1; j < notes.length; j++) {
            const n = notes[j];
            if (voiceOf(n) !== voiceOf(note) || n.startBeat < note.startBeat + SAME) continue;
            if (n.lyric || n.startBeat > last.startBeat + last.durationBeats + SAME) break; // its next word, or a rest
            if (n.startBeat + n.durationBeats > last.startBeat + last.durationBeats) last = n;
          }
          const end = Math.min(localBeatToX(last.startBeat + last.durationBeats) - 4, until);
          const base = top + bmp.cssHeight - 2;
          if (end > x2 + 6) words.push({ x: x2 + 3, y: Math.round(base), w: end - x2 - 3, h: 1, color: wordColor });
        }
      }
      return { partId, dimmed, color, pills, beads, words };
    };
    const laid: LaidPart[] = [];
    for (const part of this.score.parts) if (!this.hiddenParts.has(part.id) && this.dimmedParts.has(part.id)) laid.push(layOut(part.id)!);
    for (const part of this.score.parts) if (!this.hiddenParts.has(part.id) && !this.dimmedParts.has(part.id)) laid.push(layOut(part.id)!);
    const clear = clearOfWords(laid.flatMap((l) => l?.words ?? []));
    // The slurs that can reach into what is painted: one runs from its first note into its last, by
    // up to slurReach (see paintSlurSpindles; the gel threads reach less).
    const slurReach = slice ? Math.max(60, rowHeight * 3 + 24) : 60;
    const slurLo = lo - slurReach;
    const slurHi = hi + slurReach;

    for (const part of laid) {
      if (!part) continue;
      const { partId, dimmed, color, pills, beads } = part;
      // Lantern: slurs are print on the paper, under the holes, which are then cut out of it (a
      // turned-down voice's are only marked); gel: beads with threads over them.
      if (LANTERN) {
        this.paintSlurThreads(ctx, partId, localBeatToX, slurLo, slurHi, rowHeight, color, dimmed, clear);
        if (dimmed) markHoles(ctx, pills, pillH, color, this.dpr);
        else cutHoles(ctx, pills, pillH, this.dpr);
      }
      ctx.globalAlpha = dimmed ? DIMMED_ALPHA : 1;
      if (!LANTERN) for (const [px, py, pw] of pills) gelPill(ctx, px, py, pw, pillH, color);
      if (!LANTERN) for (const [px, py, pw, ph] of beads) gelPill(ctx, px, py, pw, ph, color);
      if (!LANTERN) this.paintSlurThreads(ctx, partId, localBeatToX, slurLo, slurHi, rowHeight, color, dimmed, clear);
      ctx.globalAlpha = 1;
    }
    if (LANTERN) cutHoles(ctx, this.sharedPills(zero, rowHeight, lo, hi).map((s) => s.pill), pillH, this.dpr);
    for (const part of laid) {
      for (const w of part?.words ?? []) {
        if (w.x + w.w < lo || w.x > hi) continue;
        if (w.bmp) ctx.drawImage(w.bmp.canvas, w.x, w.y, w.w, w.h);
        else {
          ctx.fillStyle = w.color;
          ctx.fillRect(w.x, w.y, w.w, w.h);
        }
      }
    }

  }

  /** The holes several voices share (D61) that reach into lo..hi, as [x, y, w] px. */
  private sharedPills(zero: number, rowHeight: number, lo: number, hi: number): { hole: SharedHole; pill: [number, number, number] }[] {
    const out: { hole: SharedHole; pill: [number, number, number] }[] = [];
    for (const hole of this.sharing().holes) {
      const x = zero + hole.from * this.pixelsPerBeat + 1;
      const w = Math.max((hole.to - hole.from) * this.pixelsPerBeat - 3, 7);
      if (x + w < lo - 10 || x > hi + 10) continue;
      out.push({ hole, pill: [x, this.rowY(hole.midi + this.transpose) - rowHeight + BAR_PAD_PX, w] });
    }
    return out;
  }

  /** The voices' colours behind a shared hole, w x h px, running into each other: painted once per zoom and kept. */
  private sharedLight(hole: SharedHole, w: number, h: number): HTMLCanvasElement {
    const { light } = this.sharing();
    const parts = this.score.parts.filter((part) => hole.panes.some((p) => p.partId === part.id));
    const key = [w, h, this.theme.revision, ...parts.map((part) => this.partColor(part.id))].join('|');
    const kept = light.get(hole);
    if (kept?.key === key) return kept.canvas;
    const X = (beat: number) => (beat - hole.from) * this.pixelsPerBeat;
    const strands = parts.map(({ id }): Strand => {
      const panes = hole.panes.filter((p) => p.partId === id);
      const at = (beat: number) => {
        const { r, g, b } = normalizeColor(this.glassColor(this.partColor(id), this.loudness?.voice(id, beat) ?? 0));
        return [r, g, b] as const;
      };
      return [...new Set(panes.map((p) => p.note))].map((note) => {
        const own = panes.filter((p) => p.note === note);
        const [from, to] = [own[0].from, own[own.length - 1].to];
        // (From edge to edge where it is the hole's own first or last.)
        return { from: from === hole.from ? 0 : X(from) - 1.5, to: to === hole.to ? w : X(to) - 1.5, begin: at(from), end: at(from + (to - from) * 0.98) };
      });
    });
    const { data, width, height } = blendStrands(strands, w, h, wallShade(h), GLASS_SCALE, GLASS_SPILL_PX);
    const canvas = kept?.canvas ?? document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    canvas.getContext('2d')!.putImageData(new ImageData(data, width, height), 0, 0);
    light.set(hole, { key, canvas });
    return canvas;
  }

  /** Lantern style: each hole's colour filter, in the voice's colour (a turned-down voice has no holes -- see markHoles). */
  private paintGlass(ctx: CanvasRenderingContext2D, originBeat: number, widthCss: number, rowHeight: number, lo = 0, hi = widthCss) {
    ctx.clearRect(0, 0, widthCss, this.contentHeightPx());
    const pillH = this.pillHeight(rowHeight);
    const { of: sharedOf } = this.sharing();
    for (const part of this.score.parts) {
      if (this.hiddenParts.has(part.id) || this.dimmedParts.has(part.id)) continue;
      const notes = this.notesByPart.get(part.id);
      if (!notes) continue;
      const color = this.partColor(part.id);
      // By how loudly they are sung (D58): the notes of one loudness in one go, and those a hairpin
      // passes through each with its own swell. With nothing printed they all are of one loudness.
      const paths = new Map<string, Path2D>();
      for (const note of notes) {
        const x = (note.startBeat - originBeat) * this.pixelsPerBeat;
        const w = note.durationBeats * this.pixelsPerBeat;
        if (x + w < lo - 10 || x > hi + 10 || sharedOf.has(note)) continue;
        const y = this.rowY(note.midi + this.transpose) - rowHeight + BAR_PAD_PX;
        const pw = Math.max(w - 3, 7);
        const from = this.glassColor(color, this.loudness?.voice(part.id, note.startBeat) ?? 0);
        const to = this.glassColor(color, this.loudness?.voice(part.id, note.startBeat + note.durationBeats * 0.98) ?? 0);
        if (from !== to) {
          const swell = ctx.createLinearGradient(x, 0, x + pw, 0);
          swell.addColorStop(0, from);
          swell.addColorStop(1, to);
          ctx.fillStyle = swell;
          ctx.beginPath();
          ctx.roundRect(x - 0.5, y - 1.5, pw + 3, pillH + 3, (pillH + 3) / 2);
          ctx.fill();
          continue;
        }
        let path = paths.get(from);
        if (!path) paths.set(from, (path = new Path2D()));
        path.roundRect(x - 0.5, y - 1.5, pw + 3, pillH + 3, (pillH + 3) / 2);
      }
      for (const [fill, path] of paths) {
        ctx.fillStyle = fill;
        ctx.fill(path);
      }
    }
    for (const { hole, pill: [x, y, w] } of this.sharedPills(-originBeat * this.pixelsPerBeat, rowHeight, lo, hi)) {
      const d = GLASS_SPILL_PX;
      ctx.save();
      ctx.beginPath();
      ctx.roundRect(x - d, y - d, w + 2 * d, pillH + 2 * d, pillH / 2 + d);
      ctx.clip();
      ctx.drawImage(this.sharedLight(hole, w, pillH), x - d, y - d, w + 2 * d, pillH + 2 * d);
      ctx.restore();
    }
  }

  /**
   * The voice's colour as a hole shows it: dimmer where it is sung softly; where loudly, the same
   * colour with more light behind it (raised toward its own full strength -- mixing in white made
   * the voices look milky and alike).
   */
  private glassColor(color: string, loud: number): string {
    const step = Math.round(loud * 16) / 16;
    if (step < 0) return towardInk(color, -step * Number(this.theme.roles['material-lantern-glass-soft']), this.theme.color('material-lantern-occlusion'));
    if (step > 0) return brighter(color, step * Number(this.theme.roles['material-lantern-glass-loud']));
    return color;
  }

  /**
   * Slurs as threads in the logo's style: a glowing line in a light tint of the voice's colour,
   * running from inside the tail of each slurred note into the head of the next, a small dot where
   * it lands on each note. On top of the notes (lyrics are drawn over it), since back-to-back notes
   * leave no room between them for a bow of any real shape.
   */
  private paintSlurThreads(ctx: CanvasRenderingContext2D, partId: string, localBeatToX: (beat: number) => number, lo: number, hi: number, rowHeight: number, color: string, dimmed: boolean, clear: Box[][] | null) {
    const slurs = this.slursByPart.get(partId);
    const notes = this.notesByPart.get(partId);
    if (!slurs?.length || !notes?.length) return;
    if (LANTERN) {
      this.paintSlurSpindles(ctx, slurs, notes, localBeatToX, lo, hi, rowHeight, color, dimmed, clear);
      return;
    }
    const capR = this.pillHeight(rowHeight) / 2;
    const path = new Path2D();
    const dots = new Path2D();
    const reach = (n: NoteEvent) => Math.min(Math.max(capR, n.durationBeats * this.pixelsPerBeat * 0.4), capR * 6);
    // Where the threads are (each with room for its width and its dots), for throughClips.
    const around: Box[] = [];
    const room = Math.max(5, capR) / 2 + 5;
    for (const slur of slurs) {
      if (localBeatToX(slur.endBeat) < lo || localBeatToX(slur.startBeat) > hi) continue;
      const chain = slurChain(notes, slur);
      for (let i = 0; i + 1 < chain.length; i++) {
        const a = chain[i];
        const b = chain[i + 1];
        const x0 = localBeatToX(a.startBeat + a.durationBeats) - 2 - reach(a);
        const x1 = localBeatToX(b.startBeat) + 1 + reach(b);
        const y0 = this.rowY(a.midi + this.transpose) - rowHeight + BAR_PAD_PX + capR;
        const y1 = this.rowY(b.midi + this.transpose) - rowHeight + BAR_PAD_PX + capR;
        around.push({ x0: Math.min(x0, x1) - room, y0: Math.min(y0, y1) - room, x1: Math.max(x0, x1) + room, y1: Math.max(y0, y1) + room });
        const pull = (x1 - x0) * 0.5;
        path.moveTo(x0, y0);
        path.bezierCurveTo(x0 + pull, y0, x1 - pull, y1, x1, y1);
        for (const [x, y] of [[x0, y0], [x1, y1]]) {
          dots.moveTo(x + 2.4, y);
          dots.arc(x, y, 2.4, 0, Math.PI * 2);
        }
      }
    }
    if (!around.length) return; // (nothing to stroke: not through the clips for it either)
    const clips = clear && clipsAround(clear, around);
    const dim = dimmed ? DIMMED_ALPHA : 1;
    const light = towardPaper(color, Number(readTheme().roles['score-key-highlight-mix']));
    ctx.lineCap = 'round';
    ctx.strokeStyle = color;
    ctx.lineWidth = Math.max(5, capR);
    throughClips(ctx, clips, Number(readTheme().roles['score-tie-shadow-alpha']) * dim, () => ctx.stroke(path));
    ctx.strokeStyle = light;
    ctx.lineWidth = 1.6;
    throughClips(ctx, clips, Number(readTheme().roles['score-tie-ink-alpha']) * dim, () => ctx.stroke(path));
    ctx.fillStyle = light;
    throughClips(ctx, clips, Number(readTheme().roles['score-tie-dot-alpha']) * dim, () => ctx.fill(dots));
  }

  /**
   * Lantern style: slurs printed on the roll, from edge to edge -- leaving the first note along its
   * edge that faces the next one (the bottom when the line goes down, the top when it goes up),
   * swinging over in an S and running into the facing edge of the next. Drawn like an engraved
   * slur: thin at the ends, swelling in the middle. Where the line leaves from a bottom edge it
   * starts after that note's syllable, so the two don't cross.
   */
  private paintSlurSpindles(ctx: CanvasRenderingContext2D, slurs: SlurArc[], notes: NoteEvent[], localBeatToX: (beat: number) => number, lo: number, hi: number, rowHeight: number, color: string, dimmed: boolean, clear: Box[][] | null) {
    const pillH = this.pillHeight(rowHeight);
    const capR = pillH / 2;
    const gap = 1.5;
    const reachMax = Math.max(40, rowHeight * 3);
    const fontPx = lyricFontPx(rowHeight);
    const lyricColor = LYRIC_STYLE === 'score' ? towardPaper(color, Number(readTheme().roles['score-lyric-tint-mix'])) : paper(Number(readTheme().roles['score-lyric-paper-alpha'])); // as printed (same cached bitmap)
    const shape = new Path2D();
    const hole = (n: NoteEvent) => {
      const x = localBeatToX(n.startBeat) + 1;
      const top = this.rowY(n.midi + this.transpose) - rowHeight + BAR_PAD_PX;
      return { x, w: Math.max(n.durationBeats * this.pixelsPerBeat - 3, 7), top, bottom: top + pillH };
    };
    const around: Box[] = []; // where the slurs are, for throughClips
    for (const slur of slurs) {
      if (localBeatToX(slur.endBeat) < lo || localBeatToX(slur.startBeat) > hi) continue;
      const chain = slurChain(notes, slur);
      for (let i = 0; i + 1 < chain.length; i++) {
        const a = hole(chain[i]);
        const b = hole(chain[i + 1]);
        const step = chain[i + 1].midi - chain[i].midi; // > 0: up
        let x0 = clamp(a.x + a.w - Math.min(a.w * 0.45, reachMax), a.x + capR, a.x + a.w - capR * 0.5);
        let x3 = clamp(b.x + Math.min(b.w * 0.45, reachMax), b.x + capR * 0.5, b.x + b.w - capR);
        if (step < 0 && chain[i].lyric && !dimmed) {
          // Leaving from the bottom edge: start after the syllable printed there.
          const syllableEnd = a.x + 1 + this.getLyricBitmap(chain[i].lyric!, lyricColor, fontPx, 550).cssWidth + 4;
          x0 = Math.max(x0, Math.min(syllableEnd, a.x + a.w - capR * 0.5));
        }
        if (step > 0 && chain[i + 1].lyric) x3 = Math.min(x3, b.x + capR * 1.2); // arriving above its syllable
        if (x3 - x0 < 6) {
          x0 = Math.min(x0, a.x + a.w - 3);
          x3 = Math.max(x3, x0 + 6);
        }
        const y0 = step > 0 || step === 0 ? a.top - gap : a.bottom + gap;
        const y3 = step < 0 || step === 0 ? b.top - gap : b.bottom + gap;
        const pull = (x3 - x0) * 0.55;
        const lift = step === 0 ? Math.min(rowHeight * 0.45, (x3 - x0) * 0.3) : 0;
        spindle(shape, [x0, y0], [x0 + pull, y0 - lift], [x3 - pull, y3 - lift], [x3, y3]);
        around.push({ x0: x0 - 4, y0: Math.min(y0, y3) - lift - 4, x1: x3 + 4, y1: Math.max(y0, y3) + 4 });
      }
    }
    if (!around.length) return; // (nothing to fill: not through the clips for it either)
    ctx.save();
    ctx.fillStyle = towardPaper(color, Number(readTheme().roles['score-key-tint-mix']));
    throughClips(ctx, clear && clipsAround(clear, around), Number(readTheme().roles['score-articulation-alpha']) * (dimmed ? DIMMED_ALPHA : 1), () => ctx.fill(shape));
    ctx.restore();
  }

  /**
   * A small piano keyboard just before beat 0 (part of the scrolling content, so it scrolls away
   * with the piece's start): white keys with hairline joins, shorter black keys on top, C labels.
   * Uses the note rows' own geometry, so every key lines up with its pitch row.
   */
  private paintKeyboard(ctx: CanvasRenderingContext2D, x0: number, lo: number, hi: number, rowHeight: number) {
    // (Its black keys start 3 px before it, its shadow falls 10 px after it.)
    if (x0 + KEYBOARD_WIDTH_PX + KEYS_PAD < lo || x0 - 3 > hi) return;
    const rowTop = (midi: number) => this.rowY(midi) - rowHeight;
    const yTop = rowTop(this.maxMidi);
    if (Number(this.theme.roles['score-key-depth'])) {
      const keys = pianoKeys({ lo: this.minMidi, hi: this.maxMidi, rowHeight, width: KEYBOARD_WIDTH_PX, dpr: this.dpr, label: midiName });
      ctx.drawImage(keys, x0 - KEYS_PAD, yTop - KEYS_PAD, keys.width / this.dpr, keys.height / this.dpr);
      return;
    }
    const yBottom = rowTop(this.minMidi) + rowHeight;
    ctx.fillStyle = this.theme.color('score-key-light').css;
    ctx.fillRect(x0, yTop, KEYBOARD_WIDTH_PX, yBottom - yTop);
    ctx.fillStyle = this.theme.color('score-key-separator').rgba(Number(readTheme().roles['score-key-separator-alpha']));
    for (let midi = this.minMidi; midi <= this.maxMidi; midi++) {
      const pc = ((midi % 12) + 12) % 12;
      if (BLACK_KEY_PITCH_CLASSES.has(pc)) continue;
      // Between two white keys with a black key in between, the join sits mid-way through the
      // black key's row; E-F and B-C have no black key, so their join is the row boundary.
      if (BLACK_KEY_PITCH_CLASSES.has((pc + 1) % 12)) ctx.fillRect(x0, Math.round(rowTop(midi + 1) + rowHeight / 2), KEYBOARD_WIDTH_PX, 1);
      else ctx.fillRect(x0, Math.round(rowTop(midi)), KEYBOARD_WIDTH_PX, 1);
    }
    ctx.fillStyle = this.theme.color('score-key-dark').css;
    for (let midi = this.minMidi; midi <= this.maxMidi; midi++) {
      if (!BLACK_KEY_PITCH_CLASSES.has(((midi % 12) + 12) % 12)) continue;
      roundedRect(ctx, x0 - 3, rowTop(midi) + 1.5, KEYBOARD_WIDTH_PX * 0.62 + 3, rowHeight - 3, 3);
      ctx.fill();
    }
    ctx.font = `600 9px ${this.theme.fonts['canvas-mono']}`;
    ctx.fillStyle = this.theme.color('score-key-light-ink').css;
    ctx.textBaseline = 'middle';
    for (let midi = this.minMidi; midi <= this.maxMidi; midi++) {
      if (((midi % 12) + 12) % 12 === 0) ctx.fillText(midiName(midi), x0 + KEYBOARD_WIDTH_PX - 19, rowTop(midi) + rowHeight / 2);
    }
    const shadow = ctx.createLinearGradient(x0 + KEYBOARD_WIDTH_PX, 0, x0 + KEYBOARD_WIDTH_PX + 10, 0);
    shadow.addColorStop(0, this.theme.color('score-key-shadow').rgba(Number(readTheme().roles['score-key-shadow-alpha'])));
    shadow.addColorStop(1, this.theme.color('score-key-shadow').rgba(0));
    ctx.fillStyle = shadow;
    ctx.fillRect(x0 + KEYBOARD_WIDTH_PX, yTop, 10, yBottom - yTop);
  }

  /** A syllable rendered once and cached, in the given colour, size and weight. */
  private lyricWidth(text: string, fontPx: number, weight: number): number {
    const measurer = (this.lyricMeasureCtx ??= document.createElement('canvas').getContext('2d')!);
    const font = `${weight} ${fontPx.toFixed(1)}px ${this.theme.fonts['canvas-text']}`;
    measurer.font = font;
    return Math.ceil(measurer.measureText(text).width) + 2;
  }

  private getLyricBitmap(text: string, color: string, fontPx: number, weight: number): { canvas: HTMLCanvasElement; cssWidth: number; cssHeight: number } {
    const key = `${this.theme.revision}|${color}|${fontPx.toFixed(1)}|${weight}|${text}`;
    const cached = this.lyricBitmaps.get(key);
    if (cached) return cached;

    const font = `${weight} ${fontPx.toFixed(1)}px ${this.theme.fonts['canvas-text']}`;
    const cssWidth = this.lyricWidth(text, fontPx, weight);
    const cssHeight = Math.ceil(fontPx * 1.2);

    const bmp = document.createElement('canvas');
    bmp.width = Math.max(1, Math.round(cssWidth * this.dpr));
    bmp.height = Math.max(1, Math.round(cssHeight * this.dpr));
    const bctx = bmp.getContext('2d')!;
    bctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    bctx.font = font;
    bctx.fillStyle = color;
    bctx.textBaseline = 'alphabetic';
    bctx.fillText(text, 1, cssHeight - fontPx * 0.24);

    const entry = { canvas: bmp, cssWidth, cssHeight };
    this.lyricBitmaps.set(key, entry);
    return entry;
  }
}

/** Adds a rounded-rect subpath to the current path of `ctx` (for single shapes; see addRoundRectSubpath for batched ones). */
function roundedRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  const rr = Math.max(0, Math.min(r, w / 2, h / 2));
  ctx.beginPath();
  ctx.moveTo(x + rr, y);
  ctx.arcTo(x + w, y, x + w, y + h, rr);
  ctx.arcTo(x + w, y + h, x, y + h, rr);
  ctx.arcTo(x, y + h, x, y, rr);
  ctx.arcTo(x, y, x + w, y, rr);
  ctx.closePath();
}

/**
 * The notes a slur binds, in order: every note of the voice from the slur's first to its last note.
 * Where a voice has two notes at once (a divisi), the one closest in pitch to the line so far is followed.
 */
function slurChain(notes: NoteEvent[], slur: SlurArc): NoteEvent[] {
  const eps = 1e-6;
  const chain: NoteEvent[] = [];
  for (const n of notes) {
    if (n.startBeat < slur.startBeat - eps) continue;
    if (n.startBeat > slur.endBeat + eps) break;
    const last = chain.at(-1);
    if (last && Math.abs(last.startBeat - n.startBeat) < eps) {
      const target = chain.length === 1 ? slur.startMidi : chain[chain.length - 2].midi;
      if (Math.abs(n.midi - target) < Math.abs(last.midi - target)) chain[chain.length - 1] = n;
      continue;
    }
    chain.push(n);
  }
  return chain;
}

type Point = [number, number];

/**
 * Adds a cubic Bezier from p0 to p3 to `path` as a filled stroke that swells from hairline ends to
 * its widest in the middle (an engraved slur's shape).
 */
function spindle(path: Path2D, p0: Point, p1: Point, p2: Point, p3: Point) {
  const length = Math.hypot(p3[0] - p0[0], p3[1] - p0[1]);
  const mid = Math.min(1.3, 0.55 + length / 90); // half-width at the middle
  const end = 0.3;
  const n = Math.round(clamp(length / 4, 12, 48));
  const left: Point[] = [];
  const right: Point[] = [];
  for (let i = 0; i <= n; i++) {
    const t = i / n;
    const u = 1 - t;
    const x = u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * p3[0];
    const y = u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * p3[1];
    let dx = 3 * u * u * (p1[0] - p0[0]) + 6 * u * t * (p2[0] - p1[0]) + 3 * t * t * (p3[0] - p2[0]);
    let dy = 3 * u * u * (p1[1] - p0[1]) + 6 * u * t * (p2[1] - p1[1]) + 3 * t * t * (p3[1] - p2[1]);
    const d = Math.hypot(dx, dy) || 1;
    dx /= d;
    dy /= d;
    const w = end + (mid - end) * Math.pow(4 * t * u, 0.85);
    left.push([x - dy * w, y + dx * w]);
    right.push([x + dy * w, y - dx * w]);
  }
  path.moveTo(left[0][0], left[0][1]);
  for (const [x, y] of left) path.lineTo(x, y);
  for (let i = right.length - 1; i >= 0; i--) path.lineTo(right[i][0], right[i][1]);
  path.closePath();
}

/**
 * Lantern style: cuts round holes out of the paper in the content buffer (transparent there, so
 * the lamp behind shows through). Where the theme gives the card a thickness (D56) the cut shows
 * its wall and the shadow it throws; otherwise a faint dark line along each cut edge.
 */
function cutHoles(ctx: CanvasRenderingContext2D, pills: [number, number, number][], h: number, dpr: number) {
  if (!pills.length) return;
  const holes = new Path2D();
  for (const [x, y, w] of pills) holes.roundRect(x, y, w, h, Math.min(h / 2, w / 2));
  ctx.save();
  ctx.globalAlpha = 1;
  ctx.globalCompositeOperation = 'destination-out';
  const theme = readTheme();
  ctx.fillStyle = theme.color('canvas-mask').css; // any opaque colour: it's the coverage that cuts
  ctx.fill(holes);
  ctx.globalCompositeOperation = 'source-over';
  if (Number(theme.roles['score-hole-depth'])) stampSlots(ctx, pills, h, dpr, 'cut');
  else {
    ctx.strokeStyle = theme.color('score-hole-edge').rgba(Number(theme.roles['score-hole-edge-alpha']));
    ctx.lineWidth = 1;
    ctx.stroke(holes);
  }
  ctx.restore();
}

// ---- the depth of the slots (D56) ----------------------------------------------------------------
// The wall of the cut and its shadow are the same for every slot of a height, whatever the voice:
// worked out once (relief.ts) and stamped, the round ends as they are and the straight part between
// them drawn out. The wall is bare paper -- the voice's colour lies behind it and only reaches it
// where the lamp shines through (the lantern's glow, laid over the roll near the reading line).
const SLOT_PAD = 2; // CSS px of the stamp around the slot
const SLOT_MIDDLE = 6; // CSS px of straight slot between its ends in the stamp
type SlotKind = 'cut' | 'pressed';
const slotStamps = memoizeByTheme(() => new Map<string, HTMLCanvasElement>());

function slotStamp(kind: SlotKind, w: number, h: number, dpr: number): HTMLCanvasElement {
  const stamps = slotStamps();
  const key = `${kind}|${w.toFixed(2)}|${h.toFixed(2)}|${dpr}`;
  let stamp = stamps.get(key);
  if (!stamp) {
    if (stamps.size > 200) stamps.clear(); // (a long zoom goes through many heights)
    const theme = readTheme();
    const depth = Number(theme.roles['score-hole-depth']);
    const paints = { light: theme.color('print-relief-light'), dark: theme.color('print-relief-dark'), wall: theme.color('score-hole-wall') };
    const r = Math.min(h / 2, w / 2);
    const k = Math.min(1, h / 13); // a low row's slots have thinner walls
    stamp = reliefPicture(
      kind === 'cut'
        ? { w, h, r, pad: SLOT_PAD, sunk: true, height: 0, shoulder: 1, cast: 3.4 * k * depth, castAlpha: 0.92, face: 0.03, wall: 1.7 * k * depth }
        : { w, h, r, pad: SLOT_PAD, sunk: true, height: 1.1 * k * depth, shoulder: 2 * k, cast: 2 * k, castAlpha: 0.3, light: 0.55 },
      dpr, paints);
    stamps.set(key, stamp);
  }
  return stamp;
}

function stampSlots(ctx: CanvasRenderingContext2D, pills: [number, number, number][], h: number, dpr: number, kind: SlotKind) {
  const end = Math.ceil(h / 2) + 3; // a round end and what its wall throws
  const whole = 2 * end + SLOT_MIDDLE;
  const H = h + 2 * SLOT_PAD;
  for (const [x, y, w] of pills) {
    const left = x - SLOT_PAD;
    const top = y - SLOT_PAD;
    if (w <= whole) {
      ctx.drawImage(slotStamp(kind, w, h, dpr), left, top, w + 2 * SLOT_PAD, H);
      continue;
    }
    const stamp = slotStamp(kind, whole, h, dpr);
    const s = stamp.width / (whole + 2 * SLOT_PAD);
    const cap = SLOT_PAD + end;
    // (The straight part a hair wider than its place: no seam where the three meet.)
    ctx.drawImage(stamp, cap * s, 0, SLOT_MIDDLE * s, stamp.height, x + end, top, w - 2 * end, H);
    ctx.drawImage(stamp, 0, 0, cap * s, stamp.height, left, top, cap, H);
    ctx.drawImage(stamp, stamp.width - cap * s, 0, cap * s, stamp.height, x + w - end, top, cap, H);
  }
}

/** What the shadow of a hole's upper wall covers of a hole of height h (px): the voices sharing it divide the rest. */
function wallShade(h: number): number {
  return Math.min(1, h / 13) * 2.2 * Number(readTheme().roles['score-hole-depth']);
}

/** Where a pane's edge (0 the hole's upper one, 1 its lower one) lies in a hole of height h. */
function paneY(at: number, h: number): number {
  if (at === 0 || at === 1) return at * h;
  const shade = wallShade(h);
  return shade + at * (h - shade);
}

/**
 * Where slurs must not be painted so the words stay clear: a rounded shape around each word (its
 * box grown by each of WORD_CLEARANCE_PX, the ends round -- nearly an ellipse round a short word),
 * one set per distance. Painted once through the clip of each (clipsAround, throughClips), a slur
 * builds up to its strength away from the words and fades out toward them, to nothing at a word.
 * Null when there are no words.
 */
function clearOfWords(words: Word[]): Box[][] | null {
  if (!words.length) return null;
  const boxes = words.map((w) => ({ x0: w.x, y0: w.y, x1: w.x + w.w, y1: w.y + w.h })).sort((a, b) => a.x0 - b.x0);
  return WORD_CLEARANCE_PX.map((d) => {
    // Boxes that touch once grown are joined: the clip is even-odd, where an overlap of two would let the slur through again.
    const joined: Box[] = [];
    for (const b of boxes) {
      let r = { x0: b.x0 - d, y0: b.y0 - d, x1: b.x1 + d, y1: b.y1 + d };
      for (let i = joined.length - 1; i >= 0; i--) {
        const o = joined[i];
        if (o.x1 < r.x0 || o.x0 > r.x1 || o.y1 < r.y0 || o.y0 > r.y1) continue;
        r = { x0: Math.min(o.x0, r.x0), y0: Math.min(o.y0, r.y0), x1: Math.max(o.x1, r.x1), y1: Math.max(o.y1, r.y1) };
        joined.splice(i, 1);
        i = joined.length; // the bigger box may now touch others already passed
      }
      joined.push(r);
    }
    return joined;
  });
}

/**
 * The clips of clearOfWords for painting within `around` (the boxes of what is to be painted): each
 * the area around what is painted, less the words' shapes that reach into it. Not the whole buffer
 * less every word in it, as it was: a clip is worked out over all of its area for every pass, and
 * with six passes for each voice's slurs that was most of what painting the roll cost (measured in
 * software: 70% of it with the lantern's notes, 95% with the gel ones).
 */
function clipsAround(clear: Box[][], around: Box[]): Path2D[] {
  // What is painted, as areas that don't touch each other (the clip is even-odd).
  const areas: Box[] = [];
  for (const b of around) {
    let r = { ...b };
    for (let i = areas.length - 1; i >= 0; i--) {
      const o = areas[i];
      if (o.x1 < r.x0 || o.x0 > r.x1 || o.y1 < r.y0 || o.y0 > r.y1) continue;
      r = { x0: Math.min(o.x0, r.x0), y0: Math.min(o.y0, r.y0), x1: Math.max(o.x1, r.x1), y1: Math.max(o.y1, r.y1) };
      areas.splice(i, 1);
      i = areas.length;
    }
    areas.push(r);
  }
  return clear.map((joined) => {
    const clip = new Path2D();
    for (const r of areas) clip.rect(r.x0, r.y0, r.x1 - r.x0, r.y1 - r.y0);
    for (const r of joined) {
      if (!areas.some((o) => !(o.x1 < r.x0 || o.x0 > r.x1 || o.y1 < r.y0 || o.y0 > r.y1))) continue;
      clip.roundRect(r.x0, r.y0, r.x1 - r.x0, r.y1 - r.y0, Math.min(r.x1 - r.x0, r.y1 - r.y0) / 2);
    }
    return clip;
  });
}

/** Paints `draw` at `alpha` -- through each clip of clearOfWords once, the passes adding up to `alpha` away from the words. */
function throughClips(ctx: CanvasRenderingContext2D, clips: Path2D[] | null, alpha: number, draw: () => void) {
  if (!clips) {
    ctx.globalAlpha = alpha;
    draw();
    return;
  }
  const each = 1 - Math.pow(1 - Math.min(alpha, 0.999), 1 / clips.length);
  for (const clip of clips) {
    ctx.save();
    ctx.clip(clip, 'evenodd');
    ctx.globalAlpha = each;
    draw();
    ctx.restore();
  }
}

/** Lantern style, a turned-down voice: its holes only pressed into the paper, not cut -- no light. */
function markHoles(ctx: CanvasRenderingContext2D, pills: [number, number, number][], h: number, color: string, dpr: number) {
  if (!pills.length) return;
  const marks = new Path2D();
  for (const [x, y, w] of pills) marks.roundRect(x + 0.5, y + 0.5, w - 1, h - 1, Math.min(h / 2, w / 2));
  ctx.save();
  ctx.globalAlpha = 1;
  ctx.fillStyle = withAlpha(color, Number(readTheme().roles['score-muted-hole-fill-alpha']));
  ctx.fill(marks);
  if (Number(readTheme().roles['score-hole-depth'])) stampSlots(ctx, pills, h, dpr, 'pressed');
  else {
    ctx.strokeStyle = withAlpha(color, Number(readTheme().roles['score-muted-hole-stroke-alpha']));
    ctx.lineWidth = 1;
    ctx.stroke(marks);
  }
  ctx.restore();
}
