"""ScoreText: a compact, line-based notation that LLMs write and we convert to
MusicXML deterministically. Far fewer tokens than MusicXML, and every line is
one measure, so a mistake stays local.

    PARTS: S=Soprano; A=Alto; T=Tenor; B=Bass
    m1 key=-4 time=3/8 | S: r/8 Eb4/8"Die" | A: r/8 C4/8"Die" | T: R | B: R
    m2 | S: C5/4"Nach-" Ab4/16."ti-" ...

GRAMMAR (also given to the model, see SPEC below)

Written by code only, never asked of the model: an optional second header line
    CLEFS: S=treble; A=treble; T=treble8; B=bass
with the clef of each part (treble, treble8 = treble sounding an octave lower, bass); "A@25=treble8"
changes A's clef from measure 25 on (display only, the pitches in the text stay what they are). The
pitches stay sounding pitches either way; the clef goes into the MusicXML. Parts without an
entry get the clef that suits their notes.

STRUCTURE (scoretext-v2, see SPEC_STRUCTURE): repeat signs, ending brackets and jump marks as
words in the measure head (`m10 repeat-start`, `m18 ending=1 repeat-end`, `m30 ds-al-coda`), and
every verse of a note as one quoted syllable after the other (`C4/4"Sing""Hum"`). The parser
always reads them; `from_score(..., structure=True)` writes them. A text without them is plain
ScoreText v1 and reads as before. The model is not asked for them yet (SPEC stays v1).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction

import music21 as m21

from . import divisi
from . import structure as _st

SPEC = r"""
ScoreText format (one line per measure, all parts on that line):

Header (first line):
  PARTS: <id>=<name>; <id>=<name>; ...      one entry per sung voice, top to bottom
                                            (split shared staves: soprano and alto on one
                                            staff become two parts S and A)
Measure line:
  m<number>[ key=<fifths>][ time=<n>/<d>] | <id>: <events> | <id>: <events> | ...
  - key=<fifths>: number of sharps (positive) or flats (negative); give it in the first
    measure and wherever it changes. time= likewise.
  - every part appears in every measure line.
  - a second voice inside the same part (divisi, written on one staff with separate
    rhythms): separate with " & " -> "T: C4/2 D4/2 & A3/1". Write the voice whose note
    stems point UP first, the voice with stems DOWN second, even where the stems-down
    voice is momentarily the higher one (the voices cross).

Events (space separated, in time order):
  note      <pitch><octave>/<duration>     C4/4  F#3/8  Bb4/2.  (scientific pitch, C4 = middle C)
            write SOUNDING pitch. Male voice parts (tenor, lead, baritone, bass, or any part
            of a men's choir / TTBB / barbershop score) written in a treble clef sound one
            octave BELOW the written note, whether or not the clef shows a small 8
            (treble second line = G3, not G4). Female voices and bass clef: as written.
            accidentals: # b ## bb n (n = natural, optional). Every pitch is ABSOLUTE: apply
            the key signature and any earlier accidental in the same measure and staff (in
            key=-4, a note on the E line is Eb4, not E4). Accidentals last only until the
            barline (or across it only through a tie); the next measure falls back to the key.
  rest      r/<duration>                   r/4  r/8.
  bar rest  R                              whole-measure rest (any time signature)
  chord     [<pitch> <pitch> ...]/<duration>   [C4 E4]/4   (same part, same rhythm)
  duration  1 2 4 8 16 32 64 = whole..64th; append "." per dot (4. = dotted quarter);
            append "t" for triplet (8t = eighth-note triplet, three per quarter);
            "q=<n>/<d>" for anything else, in quarter notes (q=5/4)
  tie       "~" right after the duration: the note is tied to the next note of the same pitch
            C4/2~ C4/8
  lyric     "<syllable>" right after duration/tie, first verse only; end with "-" when the
            word continues: C4/4"Nach-" D4/8"ti-" E4/8"gall"   (melisma: just no lyric)
  grace     g<pitch>/<duration>            gD5/8  (takes no time)
  dynamic   !<mark> before the note it applies to: !p !mf !ff !sfz !fp
"""

# Addendum for the model once it reads the structure (step D of the plan in docs/PLAN.md). Not part
# of any prompt yet.
SPEC_STRUCTURE = r'''
Repeats, endings, jumps (words in the measure head, after key=/time=):
  repeat-start              the measure begins with a start-repeat sign  ||:
  repeat-end                the measure ends with an end-repeat sign  :||
  repeat-end=<n>            ... played n times in all ("x3" over the sign: repeat-end=3)
  ending=<n>[,<n>...]       the measure lies under the bracket of ending n (1., 2., 1.-3. ->
                            ending=1,2,3); give it in EVERY measure under the bracket
  segno  coda               the segno sign / the coda sign stands at the start of the measure
  to-coda  fine             "To Coda" / "Fine" at the end of the measure
  dc  dc-al-fine  dc-al-coda  ds  ds-al-fine  ds-al-coda
                            D.C. / D.C. al Fine / D.C. al Coda / D.S. ... at the end of the measure
  m17 ending=1 | ...
  m18 ending=1 repeat-end | ...
  m19 ending=2 | ...
Verses: a note with text in more than one verse (lines of text stacked under the staff) gets one
  quoted syllable per verse, top line first, with no space between: C4/4"Sing""Hum". A verse
  without a syllable on that note: "" (C4/4"""Hum" = nothing in verse 1, "Hum" in verse 2).
  Leave out empty verses at the end. "-" at the end of a syllable as in verse 1.
'''

# ---------------------------------------------------------------- parsing

_DUR = re.compile(r"^(?:q=(\d+)/(\d+)|(1|2|4|8|16|32|64)(\.*)(t?))$")
_PITCH = re.compile(r"^([A-Ga-g])(##|bb|#|b|n)?(-?\d)$")
_TOKEN = re.compile(
    r"""
    (?P<dyn>![a-z]+)
    | (?P<barrest>R)(?=\s|$)
    | (?P<body>g?(?:\[[^\]]+\]|[A-Ga-g](?:\#\#|bb|\#|b|n)?-?\d|r))
      /(?P<dur>q=\d+/\d+|\d+\.*t?)
      (?P<tie>~)?
      (?P<lyric>(?:"[^"]*")*)
    """,
    re.X,
)


def parse_duration(tok: str) -> Fraction:
    m = _DUR.match(tok)
    if not m:
        raise ValueError(f"bad duration {tok!r}")
    if m.group(1):
        return Fraction(int(m.group(1)), int(m.group(2)))
    base = Fraction(4, int(m.group(3)))
    d, total = base, base
    for _ in m.group(4):
        d /= 2
        total += d
    if m.group(5):
        total *= Fraction(2, 3)
    return total


def parse_pitch(tok: str) -> m21.pitch.Pitch:
    m = _PITCH.match(tok)
    if not m:
        raise ValueError(f"bad pitch {tok!r}")
    step, acc, octv = m.group(1).upper(), m.group(2) or "", int(m.group(3))
    name = step + {"#": "#", "##": "##", "b": "-", "bb": "--", "n": "", "": ""}[acc]
    p = m21.pitch.Pitch(f"{name}{octv}")
    if acc == "n":
        p.accidental = m21.pitch.Accidental("natural")
    return p


_KEY_SHARPS, _KEY_FLATS = "FCGDAEB", "BEADGCF"
CLEFS = {"treble": m21.clef.TrebleClef, "treble8": m21.clef.Treble8vbClef, "bass": m21.clef.BassClef}


def clef_name(c) -> str | None:
    """"treble", "treble8" or "bass" for a music21 clef, None for any other."""
    if c is None:
        return None
    key = (c.sign, c.line, c.octaveChange or 0)
    return {("G", 2, 0): "treble", ("G", 2, -1): "treble8", ("F", 4, 0): "bass"}.get(key)
_ALTER = {"#": 1, "##": 2, "b": -1, "bb": -2, "n": 0}


def key_alter(fifths: int, step: str) -> int:
    if fifths > 0 and step in _KEY_SHARPS[:fifths]:
        return 1
    if fifths < 0 and step in _KEY_FLATS[:-fifths]:
        return -1
    return 0


class WrittenAccidentals:
    """Engraving rules for one staff: key signature, accidentals last until the barline,
    a tie carries its pitch across the barline. Shared by parser and serializer so that
    'written' ScoreText (only printed accidentals) round-trips exactly."""

    def __init__(self, fifths: int = 0):
        self.fifths = fifths
        self.measure: dict[tuple[str, int], int] = {}

    def new_measure(self, fifths: int | None = None):
        if fifths is not None:
            self.fifths = fifths
        self.measure = {}

    def implied(self, step: str, octave: int, carry: dict) -> int:
        if (step, octave) in carry:
            return carry[(step, octave)]
        if (step, octave) in self.measure:
            return self.measure[(step, octave)]
        return key_alter(self.fifths, step)

    def resolve(self, tok: str, carry: dict) -> m21.pitch.Pitch:
        m = _PITCH.match(tok)
        if not m:
            raise ValueError(f"bad pitch {tok!r}")
        step, acc, octv = m.group(1).upper(), m.group(2), int(m.group(3))
        if acc:
            alter = _ALTER[acc]
            self.measure[(step, octv)] = alter
        else:
            alter = self.implied(step, octv, carry)
        p = m21.pitch.Pitch(step=step, octave=octv)
        if alter:
            p.accidental = m21.pitch.Accidental(alter)
        return p

    def write(self, p: m21.pitch.Pitch, carry: dict) -> str:
        alter = int(p.accidental.alter) if p.accidental is not None else 0
        if alter == self.implied(p.step, p.octave, carry):
            return f"{p.step}{p.octave}"
        self.measure[(p.step, p.octave)] = alter
        return f"{p.step}{ {1: '#', 2: '##', -1: 'b', -2: 'bb', 0: 'n'}[alter]}{p.octave}"


_ACC_TOKEN = re.compile(r'"[^"]*"|(?<![^\s\[g])([A-Ga-g])(##|bb|#|b|n)?(-?\d)(?=[/\]\s~]|$)')


def implausible_accidentals(text: str, fifths: int = 0) -> tuple[str, list[str], int]:
    """harness-v24 (2026-12-14, experiments/2026-12-14_accidentals). Rewrites two printed
    accidentals in WRITTEN ScoreText that a choir score practically never prints but the model
    writes when it misreads a sign:
      R1  a flat on a note that is sharp at that point (key signature or an earlier sign in the
          measure) becomes a natural: the printed sign was a natural (Chilly m68: the key went to
          three sharps, naturals before C and G were read as flats);
      R2  a double flat / double sharp becomes a single one (Chilly m64, m81: a flat read as bb).
    What we thought (the owner asked for this note, in case it causes trouble later): in all 17
    ground truths (1516 printed accidentals) neither pattern occurs once; on 9 stored runs R1 fired
    6 times and R2 4 times, every time right (27 errors fewer, all of them outside the marks).
    All of it was in one piece (Chilly), so the evidence is thin. Where it can go wrong: real
    double flats/sharps (late-romantic or jazz writing, enharmonic spelling), a flat that really
    lowers a sharpened note by two semitones, or a tie from the previous measure that carries an
    accidental (ties are not followed here). The rewritten notes are NOT marked as uncertain.
    Every change goes to the run log (fixes: "accidental ..."). To switch it off: skip the call in
    runners/harness.py (two places, both marked harness-v24).
    A third rule (a sharp on a flattened note -> natural) was tried and dropped: Bohemian Rhapsody
    prints 7 such sharps, and on the runs it fired once, wrongly.

    fifths: the key at the start of text (measure heads with key= change it). Returns the text,
    one note per change, and the key at the end (for the next system)."""
    out, notes = [], []
    state: dict[str, WrittenAccidentals] = {}
    for ln in text.splitlines():
        hm = re.match(r"^m(\d+)(.*)$", ln.split("|")[0].strip()) if "|" in ln else None
        if not hm:
            out.append(ln)
            continue
        km = re.search(r"key=(-?\d+)", hm.group(2))
        if km:
            fifths = int(km.group(1))
        head, *segs = ln.split("|")
        new = []
        for seg in segs:
            if ":" not in seg:
                new.append(seg)
                continue
            pid, ev = seg.split(":", 1)
            wa = state.setdefault(pid.strip(), WrittenAccidentals(fifths))
            wa.new_measure(fifths)

            def fix(m, pid=pid.strip(), wa=wa, num=hm.group(1)):
                if not m.group(1):
                    return m.group(0)  # a lyric
                step, acc, octv = m.group(1), m.group(2), int(m.group(3))
                if not acc:
                    return m.group(0)
                before = wa.implied(step.upper(), octv, {})
                to = acc[0] if acc in ("bb", "##") else "n" if acc == "b" and before == 1 else acc
                wa.measure[(step.upper(), octv)] = _ALTER[to]
                if to != acc:
                    notes.append(f"accidental m{num} {pid}: {m.group(0)} -> {step}{to}{octv} "
                                 + ("(double sign, R2)" if len(acc) == 2 else "(flat on a sharp note, R1)"))
                return f"{step}{to}{octv}"
            new.append(f"{pid}:{_ACC_TOKEN.sub(fix, ev)}")
        out.append("|".join([head] + new))
    return "\n".join(out), notes, fifths


@dataclass
class ParseReport:
    measures: int = 0
    bad_tokens: list[str] = field(default_factory=list)
    bad_lines: list[str] = field(default_factory=list)
    duration_mismatches: list[str] = field(default_factory=list)
    # words in a measure head that are neither key=/time= nor structure (kept apart from bad_tokens:
    # a reading without structure never had them checked)
    unknown_head: list[str] = field(default_factory=list)


def _extract_body(text: str) -> str:
    """Accept raw ScoreText or text wrapping it in a ``` block."""
    blocks = re.findall(r"```(?:[a-zA-Z]*)\n(.*?)```", text, re.S)
    if blocks:
        return max(blocks, key=len)
    return text


def parse(text: str, pitch_mode: str = "absolute") -> tuple[m21.stream.Score, ParseReport]:
    """Tolerant parser: bad tokens/lines are skipped and reported, never fatal.

    pitch_mode "absolute": every pitch is the sounding pitch incl. key signature.
    pitch_mode "written": only printed accidentals are given; key signature, measure
    accidentals and ties are applied here (see WrittenAccidentals)."""
    rep = ParseReport()
    body = _extract_body(text)
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    part_ids: list[str] = []
    names: dict[str, str] = {}
    for ln in lines:
        if ln.upper().startswith("PARTS:"):
            for item in ln.split(":", 1)[1].split(";"):
                if "=" in item:
                    pid, name = item.split("=", 1)
                    pid = pid.strip()
                    if pid and pid not in names:
                        part_ids.append(pid)
                        names[pid] = name.strip()
            break

    clef_of: dict[str, str] = {}
    clef_changes: dict[str, list[tuple[str, str]]] = {}  # "A@25=treble8": from measure 25 on
    for ln in lines:
        if ln.upper().startswith("CLEFS:"):
            for item in ln.split(":", 1)[1].split(";"):
                if "=" in item:
                    pid, c = item.split("=", 1)
                    pid, at, num = pid.strip().partition("@")
                    if at:
                        clef_changes.setdefault(pid, []).append((num.strip(), c.strip().lower()))
                    else:
                        clef_of[pid] = c.strip().lower()
            break

    measure_lines = [ln for ln in lines if re.match(r"^m\d+", ln)]
    if not part_ids:  # infer from the first measure line
        for ln in measure_lines[:1]:
            for seg in ln.split("|")[1:]:
                if ":" in seg:
                    pid = seg.split(":", 1)[0].strip()
                    part_ids.append(pid)
                    names[pid] = pid

    score = m21.stream.Score()
    parts = {pid: m21.stream.Part(id=pid) for pid in part_ids}
    for pid, p in parts.items():
        p.partName = names.get(pid, pid)
        score.insert(0, p)

    cur_time = m21.meter.TimeSignature("4/4")
    pending_ties: dict[tuple[str, int], set[int]] = {}  # (part, voice) -> midi of open ties
    acc_state = {pid: WrittenAccidentals() for pid in part_ids} if pitch_mode == "written" else {}
    wties: dict[tuple[str, int], dict] = {}  # (part, voice) -> {(step, octave): alter} of open ties
    lyr_open: dict[tuple, bool] = {}  # (part, voice, verse) -> the last syllable's word goes on
    # per measure line: (bar length, {part: (filled, only a bar rest, measure)}) to find pickup bars
    filled_lines: list[tuple[Fraction, dict]] = []
    bar_list: list[_st.Bar] = []  # repeat signs, brackets, marks per measure line
    for ln in measure_lines:
        head, *segs = ln.split("|")
        hm = re.match(r"^m(\d+)(.*)$", head.strip())
        if not hm:
            rep.bad_lines.append(ln[:80])
            continue
        num, attrs = int(hm.group(1)), hm.group(2)
        bar_list.append(_head_bar(attrs, rep, num))
        km = re.search(r"key=(-?\d+)", attrs)
        tm = re.search(r"time=(\d+)/(\d+)", attrs)
        new_time = None
        if tm:
            new_time = m21.meter.TimeSignature(f"{tm.group(1)}/{tm.group(2)}")
            cur_time = new_time
        bar_len = Fraction(cur_time.barDuration.quarterLength).limit_denominator(64)
        rep.measures += 1
        seen = set()
        filled_line: dict = {}
        filled_lines.append((bar_len, filled_line))
        for seg in segs:
            if ":" not in seg:
                continue
            pid, ev = seg.split(":", 1)
            pid = pid.strip()
            if pid not in parts:
                rep.bad_tokens.append(f"m{num}: unknown part {pid}")
                continue
            seen.add(pid)
            if pitch_mode == "written":
                acc_state[pid].new_measure(int(km.group(1)) if km else None)
            meas = m21.stream.Measure(number=num)
            if km:
                meas.insert(0, m21.key.KeySignature(int(km.group(1))))
            if new_time is not None:
                meas.insert(0, m21.meter.TimeSignature(new_time.ratioString))
            voices_txt = [v for v in ev.split("&")]
            most = Fraction(0)
            for vi, vtxt in enumerate(voices_txt):
                container = m21.stream.Voice(id=str(vi + 1)) if len(voices_txt) > 1 else meas
                filled = _fill(container, vtxt, bar_len, (pid, vi), pending_ties, rep, num,
                               acc_state.get(pid), wties, lyr_open)
                most = max(most, filled)
                if filled != bar_len and filled != 0:
                    rep.duration_mismatches.append(f"m{num} {pid}{'/' + str(vi + 1) if vi else ''}: {filled} vs {bar_len}")
                if container is not meas:
                    for n in container.notes:  # the order of the voices carries the stems: first = stems up
                        n.stemDirection = "up" if vi == 0 else "down"
                    meas.insert(0, container)
            parts[pid].append(meas)
            filled_line[pid] = (most, all(v.strip() == "R" for v in voices_txt), meas)
        for pid in parts:
            if pid not in seen:  # missing part in this line: bar rest
                if pitch_mode == "written":
                    acc_state[pid].new_measure(int(km.group(1)) if km else None)
                meas = m21.stream.Measure(number=num)
                if new_time is not None:
                    meas.insert(0, m21.meter.TimeSignature(new_time.ratioString))
                if km:
                    meas.insert(0, m21.key.KeySignature(int(km.group(1))))
                meas.append(m21.note.Rest(quarterLength=bar_len))
                parts[pid].append(meas)
                filled_line[pid] = (bar_len, True, meas)
    if any(b != _st.Bar() for b in bar_list):
        order = list(parts)
        _st.apply([parts[pid] for pid in order],
                        [[line[pid][2] for pid in order if pid in line] for _, line in filled_lines],
                        bar_list, [bl for bl, _ in filled_lines])
    if filled_lines:
        _pickup(filled_lines[0], "left")
    if len(filled_lines) > 1:
        _pickup(filled_lines[-1], "right")
    for pid, part in parts.items():
        first = part.getElementsByClass(m21.stream.Measure).first()
        if first is None:
            continue
        if clef_of.get(pid) in CLEFS:
            first.insert(0, CLEFS[clef_of[pid]]())
        else:  # no clef given: the one that suits the notes
            first.insert(0, m21.clef.bestClef(part, allowTreble8vb=True, recurse=True))
        for num, c in clef_changes.get(pid, []):
            meas = next((m for m in part.getElementsByClass(m21.stream.Measure) if str(m.number) == num), None)
            if meas is not None and c in CLEFS:
                for old in list(meas.getElementsByClass(m21.clef.Clef)):
                    meas.remove(old)
                meas.insert(0, CLEFS[c]())
    return score, rep


def _head_bar(attrs: str, rep: ParseReport, num: int) -> _st.Bar:
    """Repeat signs, ending numbers and jump marks among the words of a measure head."""
    start, end, ending, marks = False, 0, (), []
    for w in attrs.split():
        lw = w.lower()
        if lw.startswith(("key=", "time=")):
            continue
        if lw == "repeat-start":
            start = True
        elif re.fullmatch(r"repeat-end(=\d+)?", lw):
            end = int(lw.split("=")[1]) if "=" in lw else 2
        elif re.fullmatch(r"ending=\d+(,\d+)*", lw):
            ending = tuple(sorted({int(x) for x in lw.split("=")[1].split(",")}))
        elif lw in _st.MARKS:
            marks.append(lw)
        else:
            rep.unknown_head.append(f"m{num}: head word {w}")
    return _st.Bar(start, end, ending, tuple(mk for mk in _st.MARKS if mk in marks))


def _pickup(line: tuple[Fraction, dict], side: str) -> None:
    """A first (or last) measure that every part with notes fills to the same length short of the
    bar is a pickup bar (or its complement at the end): it keeps that length, instead of being
    padded with a hidden rest when written. Parts with only a bar rest there shrink to the same
    length. Anything else (parts disagree) stays as it is, padded. The parse report still lists
    the short measures."""
    bar_len, info = line
    lens = {f for f, only_rest, _ in info.values() if not only_rest}
    if len(lens) != 1:
        return
    d = lens.pop()
    if not 0 < d < bar_len:
        return
    for f, only_rest, meas in info.values():
        if only_rest:
            for r in meas.recurse().getElementsByClass(m21.note.Rest):
                r.quarterLength = d
        if side == "left":
            meas.paddingLeft = float(bar_len - d)
        else:
            meas.paddingRight = float(bar_len - d)


def _fill(container, txt: str, bar_len: Fraction, key, pending_ties, rep: ParseReport, num: int,
          acc: WrittenAccidentals | None = None, wties: dict | None = None,
          lyr_open: dict | None = None) -> Fraction:
    off = Fraction(0)
    wties = {} if wties is None else wties
    lyr_open = {} if lyr_open is None else lyr_open
    mkp = parse_pitch if acc is None else (lambda t: acc.resolve(t, wties.get(key, {})))
    dyn: str | None = None
    open_ties = pending_ties.setdefault(key, set())
    pos = 0
    txt = txt.strip()
    while pos < len(txt):
        if txt[pos].isspace():
            pos += 1
            continue
        m = _TOKEN.match(txt, pos)
        if not m:
            end = txt.find(" ", pos)
            end = len(txt) if end < 0 else end
            rep.bad_tokens.append(f"m{num}: {txt[pos:end]}")
            pos = end
            continue
        pos = m.end()
        if m.group("dyn"):
            dyn = m.group("dyn")[1:]
            continue
        if m.group("barrest"):
            container.insert(float(off), m21.note.Rest(quarterLength=bar_len))
            off += bar_len
            continue
        body = m.group("body")
        grace = body.startswith("g")
        if grace:
            body = body[1:]
        try:
            dur = parse_duration(m.group("dur"))
            if body == "r":
                el = m21.note.Rest(quarterLength=dur)
            elif body.startswith("["):
                pitches = [mkp(t) for t in body[1:-1].split()]
                el = m21.chord.Chord(pitches, quarterLength=dur)
            else:
                el = m21.note.Note(mkp(body), quarterLength=dur)
        except ValueError as e:
            rep.bad_tokens.append(f"m{num}: {m.group(0)} ({e})")
            continue
        if grace and not isinstance(el, m21.note.Rest):
            el = el.getGrace()
        if not isinstance(el, m21.note.Rest):
            notes = el.notes if isinstance(el, m21.chord.Chord) else [el]
            new_open = set()
            for n in notes:
                was_open = n.pitch.midi in open_ties
                if m.group("tie"):
                    n.tie = m21.tie.Tie("continue" if was_open else "start")
                    new_open.add(n.pitch.midi)
                elif was_open:
                    n.tie = m21.tie.Tie("stop")
            if not grace:
                open_ties.clear()
                open_ties.update(new_open)
                wties[key] = ({(n.pitch.step, n.pitch.octave): int(n.pitch.alter) for n in notes}
                              if m.group("tie") else {})
            lyrics = []
            for vi, lyr in enumerate(re.findall(r'"([^"]*)"', m.group("lyric") or "")):
                text = lyr.strip()
                cont = text.endswith("-")
                text = text.rstrip("-").strip()
                if text:
                    ly = m21.note.Lyric(text=text, number=vi + 1)
                    prev = lyr_open.get((*key, vi), False)  # the word of the syllable before goes on
                    ly.syllabic = ("middle" if cont else "end") if prev else ("begin" if cont else "single")
                    lyr_open[(*key, vi)] = cont
                    lyrics.append(ly)
            if lyrics:
                el.lyrics = lyrics
            if dyn:
                container.insert(float(off), m21.dynamics.Dynamic(dyn))
                dyn = None
        container.insert(float(off), el)
        if not grace:
            off += dur
    return off


def to_musicxml(text: str, path, pitch_mode: str = "absolute") -> ParseReport:
    score, rep = parse(text, pitch_mode)
    score.write("musicxml", fp=str(path))
    return rep


# ---------------------------------------------------------------- serializing (GT -> ScoreText)

_REV = {Fraction(4): "1", Fraction(2): "2", Fraction(1): "4", Fraction(1, 2): "8", Fraction(1, 4): "16",
        Fraction(1, 8): "32", Fraction(1, 16): "64"}


def fmt_duration(ql: Fraction) -> str:
    for base, name in _REV.items():
        for dots in range(0, 3):
            total, d = base, base
            for _ in range(dots):
                d /= 2
                total += d
            if total == ql:
                return name + "." * dots
            if total * Fraction(2, 3) == ql:
                return name + "." * dots + "t"
    return f"q={ql.numerator}/{ql.denominator}"


def _fmt_pitch(p: m21.pitch.Pitch) -> str:
    acc = ""
    if p.accidental is not None:
        acc = {"sharp": "#", "double-sharp": "##", "flat": "b", "double-flat": "bb"}.get(p.accidental.name, "")
    return f"{p.step}{acc}{p.octave}"


def _fmt_voice(elements, bar_len: Fraction, acc: WrittenAccidentals | None = None,
               wties: dict | None = None, key=None, vmap: dict | None = None) -> str:
    """vmap: lyric number -> verse (all verses written); None: the first verse only."""
    out = []
    wties = {} if wties is None else wties
    fp = _fmt_pitch if acc is None else (lambda p: acc.write(p, wties.get(key, {})))
    for el in elements:
        if isinstance(el, m21.harmony.Harmony):
            continue
        if isinstance(el, m21.dynamics.Dynamic):
            out.append(f"!{el.value}")
            continue
        if not isinstance(el, m21.note.GeneralNote):
            continue
        grace = el.duration.isGrace
        if grace:  # grace notes have zero length; keep their written value
            typ = el.duration.type if el.duration.type not in (None, "zero") else "eighth"
            ql = Fraction(m21.duration.convertTypeToQuarterLength(typ)).limit_denominator(960)
        else:
            ql = Fraction(el.quarterLength).limit_denominator(960)
        d = fmt_duration(ql)
        if isinstance(el, m21.note.Rest):
            if acc is not None and not grace:
                wties[key] = {}
            if el.style.hideObjectOnPrint:
                tok = f"r/{d}"
            elif ql == bar_len and len([e for e in elements if isinstance(e, m21.note.GeneralNote)]) == 1:
                out.append("R")
                continue
            else:
                tok = f"r/{d}"
            out.append(tok)
            continue
        if isinstance(el, m21.chord.Chord):
            body = "[" + " ".join(fp(p) for p in el.pitches) + "]"
            tied = any(n.tie is not None and n.tie.type in ("start", "continue") for n in el.notes) or (
                el.tie is not None and el.tie.type in ("start", "continue"))
        else:
            body = fp(el.pitch)
            tied = el.tie is not None and el.tie.type in ("start", "continue")
        tok = ("g" if grace else "") + f"{body}/{d}" + ("~" if tied else "")
        if not grace and acc is not None:
            ps = el.pitches if isinstance(el, m21.chord.Chord) else [el.pitch]
            wties[key] = {(p.step, p.octave): int(p.alter) for p in ps} if tied else {}
        if el.lyrics and vmap is None:
            ly = min(el.lyrics, key=lambda x: x.number or 1)
            if ly.text:
                cont = ly.syllabic in ("begin", "middle")
                tok += f'"{ly.text.replace(chr(34), "")}{"-" if cont else ""}"'
        elif el.lyrics:
            row = [""] * max(vmap.values(), default=0)
            for ly in el.lyrics:
                if ly.text and (ly.number or 1) in vmap:
                    cont = ly.syllabic in ("begin", "middle")
                    row[vmap[ly.number or 1] - 1] = ly.text.replace(chr(34), "") + ("-" if cont else "")
            while row and not row[-1]:
                row.pop()
            tok += "".join(f'"{t}"' for t in row)
        out.append(tok)
    return " ".join(out) if out else "R"


def from_score(score: m21.stream.Score, pitch_mode: str = "absolute", structure: bool = False) -> str:
    """ScoreText of a score. structure=True adds repeat signs, endings, jump marks and all verses
    (scoretext-v2); False writes v1 (first verse only, no structure)."""
    parts = list(score.parts)
    bar_list = _st.bars(score) if structure else []
    vmap = _st.verse_numbers(score) if structure else None
    written = pitch_mode == "written"
    accs = [WrittenAccidentals() for _ in parts]
    wties: dict = {}
    ids = [f"P{i + 1}" for i in range(len(parts))]
    lines = ["PARTS: " + "; ".join(f"{pid}={(p.partName or pid).replace(';', ',')}" for pid, p in zip(ids, parts))]
    clefs = [(pid, clef_name(p.recurse().getElementsByClass(m21.clef.Clef).first())) for pid, p in zip(ids, parts)]
    if any(c for _, c in clefs):
        lines.append("CLEFS: " + "; ".join(f"{pid}={c}" for pid, c in clefs if c))
    mlists = [list(p.getElementsByClass(m21.stream.Measure)) for p in parts]
    ts = None
    for i in range(max(len(ml) for ml in mlists)):
        ref = mlists[0][i] if i < len(mlists[0]) else None
        head = f"m{ref.number if ref is not None else i + 1}"
        if ref is not None:
            if ref.keySignature is not None:
                head += f" key={ref.keySignature.sharps}"
            if ref.timeSignature is not None:
                ts = ref.timeSignature
                head += f" time={ts.ratioString}"
        if i < len(bar_list) and bar_list[i].head():
            head += " " + bar_list[i].head()
        bar_len = Fraction(ts.barDuration.quarterLength).limit_denominator(64) if ts else Fraction(4)
        segs = []
        new_key = ref.keySignature.sharps if ref is not None and ref.keySignature is not None else None
        for pi, (pid, ml) in enumerate(zip(ids, mlists)):
            acc = accs[pi] if written else None
            if acc is not None:
                acc.new_measure(new_key)
            if i >= len(ml):
                segs.append(f"{pid}: R")
                continue
            meas = ml[i]
            voices = divisi.upper_first(list(meas.voices))
            if voices:
                vt = [_fmt_voice(_with_gaps(v), bar_len, acc, wties, (pid, vi), vmap) for vi, v in enumerate(voices)]
                segs.append(f"{pid}: " + " & ".join(vt))
            else:
                segs.append(f"{pid}: " + _fmt_voice(_with_gaps(meas), bar_len, acc, wties, (pid, 0), vmap))
        lines.append(head + " | " + " | ".join(segs))
    return "\n".join(lines) + "\n"


def _with_gaps(container) -> list:
    """Elements in time order, with explicit rests for gaps (hidden rests / incomplete voices)."""
    els = [e for e in container.getElementsByClass([m21.note.GeneralNote, m21.dynamics.Dynamic])
           if not isinstance(e, m21.harmony.Harmony)]
    els.sort(key=lambda e: (e.offset, 0 if isinstance(e, m21.dynamics.Dynamic) else 1))
    out, t = [], Fraction(0)
    for e in els:
        off = Fraction(e.offset).limit_denominator(960)
        if isinstance(e, m21.note.GeneralNote) and not e.duration.isGrace:
            if off > t:
                out.append(m21.note.Rest(quarterLength=off - t))
            t = max(t, off + Fraction(e.quarterLength).limit_denominator(960))
        out.append(e)
    return out
