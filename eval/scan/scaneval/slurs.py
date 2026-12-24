"""Slurs: read by homr, laid on the notes of the reading.

The model that reads the page writes ties (`~`) but no slurs, and asking it for them would change
a prompt that every measured number rests on. homr (the second reading, free, always along) does mark
them: every note of its log carries slurStart / slurStop. This module takes only those marks and
places them on the notes of the finished reading, whose pitches, durations and text stay as they are.

  1. homr's marks -> arcs (first note, last note) per staff of a system. homr learns slurs and ties
     as one class, so an arc between equal neighbouring pitches is a tie and is left out.
  2. homr's notes and the reading's notes of that staff are aligned as two sequences (pitch name and
     duration), which also holds where homr missed a barline or a note.
  3. An arc still open at the end of a system is joined with one that only ends in the next system.

Nothing here can change a note: a slur that finds no place is dropped.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from fractions import Fraction

from . import arbiter, homr
from .scoretext import parse_duration

STEPS = "CDEFGAB"
MIN_FIT = 0.6  # share of the reading's notes in a staff that homr must have at the same place to be believed


@dataclass
class Note:
    """One sounding moment of a staff: a chord, a note or a rest."""
    steps: list[int]  # staff steps, lowest first; empty for a rest
    dur: str
    marks: list[str] = field(default_factory=list)  # homr only, per step: "", "start", "stop", "both"
    grace: bool = False
    # the reading only: where it stands
    line: int = 0  # measure line, counted through the whole piece
    onset: Fraction = Fraction(0)  # in quarters from the start of the measure
    ties: list[bool] = field(default_factory=list)  # per step: tied to the next note
    text: bool = False  # carries a syllable
    # homr only: 0, or 1 + ... the index of the first note of the system before, on the first note of a system
    cut: int = 0


@dataclass(frozen=True)
class Spot:
    """A note of the reading: measure line, onset in the measure, staff step (C4 = 28)."""
    line: int
    onset: Fraction
    step: int


@dataclass(frozen=True)
class Slur:
    part: str
    first: Spot
    last: Spot


# ---------------------------------------------------------------- homr's side

def _mark(value: str) -> str:
    s, e = "slurStart" in value, "slurStop" in value
    return "both" if s and e else "start" if s else "stop" if e else ""


def staff_notes(tokens: list[str]) -> list[Note]:
    """A staff of homr's log -> its notes and rests in order, with the slur marks of every note head."""
    out: list[Note] = []
    chord = False
    for x in tokens:
        f = x.split()
        if f[0] == "chord":
            chord = True
            continue
        m = homr._EV.match(f[0])
        if not m:
            continue
        joined, chord = chord, False
        dur = homr._TRIPLET.get(m.group(2), m.group(2)) + m.group(3)
        if m.group(1) == "rest":
            if not joined:
                out.append(Note([], dur, grace=bool(m.group(4))))
            continue
        if len(f) < 2 or not re.fullmatch(r"[A-G]\d", f[1]):
            continue
        step, mark = arbiter._num(f[1][0], int(f[1][1])), _mark(f[4]) if len(f) > 4 else ""
        if joined and out and out[-1].grace == bool(m.group(4)):
            last = out[-1]
            if not last.steps:  # a rest of one voice under a note of the other
                last.dur = dur
            k = sum(s < step for s in last.steps)
            last.steps.insert(k, step)
            last.marks.insert(k, mark)
        else:
            out.append(Note([step], dur, [mark], grace=bool(m.group(4))))
    return out


def voice_lines(notes: list[Note]) -> tuple[list[Note], list[Note]]:
    """Two parts on one staff: the upper and the lower note of every chord (see arbiter.split_voice_staves)."""
    def one(n: Note, k: int) -> Note:
        return n if len(n.steps) < 2 else Note([n.steps[k]], n.dur, [n.marks[k]], n.grace)
    return [one(n, -1) for n in notes], [one(n, 0) for n in notes]


def arcs(notes: list[Note]) -> tuple[list[tuple], list[tuple], list[tuple]]:
    """homr's notes of one part, all systems in a row -> (arcs, starts without an end, ends without a
    start); an end is (index of the note, staff step). The arcs opened last end first."""
    done: list[tuple] = []
    open_: list[tuple[int, int]] = []
    lost_starts: list[tuple[int, int]] = []
    lost_stops: list[tuple[int, int]] = []
    for i, n in enumerate(notes):
        if n.cut:  # an arc may lead into the next system, not beyond it
            lost_starts += [a for a in open_ if a[0] < n.cut - 1]
            open_ = [a for a in open_ if a[0] >= n.cut - 1]
        heads: dict[int, str] = {}  # two heads on one step (two voices in unison) count as one
        for s, m in zip(n.steps, n.marks):
            heads[s] = "both" if {heads.get(s, m), m} >= {"start", "stop"} else m or heads.get(s, "")
        stops = sorted((s for s, m in heads.items() if m in ("stop", "both")), reverse=True)
        for s in list(stops):  # a chord: every head ends the arc that began on its own step just before
            a = next((a for a in open_ if open_[-1][0] == a[0] and a[1] == s), None)
            if a:
                open_.remove(a)
                stops.remove(s)
                done.append((a, (i, s)))
        for s in stops:  # of several arcs opened on one chord, the one nearest in height
            if not open_:
                lost_stops.append((i, s))
                continue
            a = min((a for a in open_ if a[0] == open_[-1][0]), key=lambda a: abs(a[1] - s))
            open_.remove(a)
            done.append((a, (i, s)))
        open_ += [(i, s) for s, m in sorted(heads.items()) if m in ("start", "both")]
    return done, lost_starts + open_, lost_stops


# ---------------------------------------------------------------- the reading's side

_VOICES = re.compile(r'&(?=(?:[^"]*"[^"]*")*[^"]*$)')


def cell_notes(body: str, line: int) -> list[Note] | None:
    """One cell of the reading (all its voices) -> its moments in time order; None if it cannot be read."""
    at: dict[Fraction, Note] = {}
    rests: dict[Fraction, str] = {}
    for v in _VOICES.split(body):
        if v.strip() in ("", "R"):
            continue
        cell = arbiter.parse_cell(v)
        if cell is None:
            return None
        t = Fraction(0)
        for k, rest, dur, ps in cell.events:
            if rest:
                rests.setdefault(t, dur)
            else:
                n = at.setdefault(t, Note([], dur, line=line, onset=t))
                for s in sorted(arbiter._num(a, o) for a, o in ps):
                    j = sum(x < s for x in n.steps)
                    n.steps.insert(j, s)
                    n.ties.insert(j, "~" in cell.tokens[k].split('"')[0])
                n.text |= bool(cell.tokens[k].replace('""', "").count('"'))
            t += parse_duration(dur)
    for t, dur in rests.items():
        if t not in at:
            at[t] = Note([], dur, line=line, onset=t)
    return [at[t] for t in sorted(at)]


def _alike(a: Note, b: Note) -> float:
    if bool(a.steps) != bool(b.steps):
        return -1.0
    same = 0.4 if a.dur == b.dur else 0.0
    if not a.steps:
        return 0.4 + same
    x, y = {s % 7 for s in a.steps}, {s % 7 for s in b.steps}  # note names: homr reads a tenor clef an octave up
    return same + (1.6 * 2 * len(x & y) / (len(x) + len(y)) if x & y else -0.2)


def align(theirs: list[Note], mine: list[Note]) -> dict[int, int]:
    """Index of homr's note -> index of the reading's note, in order (gaps on both sides allowed)."""
    n, m, gap = len(theirs), len(mine), -0.35
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        best[i][0] = i * gap
    for j in range(1, m + 1):
        best[0][j] = j * gap
    for i in range(1, n + 1):
        row, up, a = best[i], best[i - 1], theirs[i - 1]
        for j in range(1, m + 1):
            row[j] = max(up[j - 1] + _alike(a, mine[j - 1]), up[j] + gap, row[j - 1] + gap)
    out, i, j = {}, n, m
    while i and j:
        if abs(best[i][j] - best[i - 1][j - 1] - _alike(theirs[i - 1], mine[j - 1])) < 1e-9:
            out[i - 1] = j - 1
            i, j = i - 1, j - 1
        elif abs(best[i][j] - best[i - 1][j] - gap) < 1e-9:
            i -= 1
        else:
            j -= 1
    return out


def _head(n: Note, step: int) -> int:
    """Which note head of the reading's chord a mark of homr's belongs to."""
    return min(range(len(n.steps)), key=lambda k: ((n.steps[k] - step) % 7 != 0, abs(n.steps[k] - step)))


def _held(mine: list[Note], i: int, j: int) -> bool:
    """Nothing but one pitch (or chord) from note i to note j."""
    return all(mine[k].steps == mine[i].steps for k in range(i, j + 1))


def _is_tie(mine: list[Note], i: int, j: int, step: int, to: int) -> bool:
    """The arc from note i to note j holds one pitch: a tie, which the reading has itself. The reading's
    pitches count, not homr's: where homr is a step off, its tie looks like a slur."""
    a, b = _head(mine[i], step), _head(mine[j], to)
    if j == i + 1 and (mine[i].ties[a] or mine[i].steps[a] == mine[j].steps[b]):
        return True
    return mine[i].ties[a] and (step - to) % 7 == 0 or _held(mine, i, j)


def _rest_between(mine: list[Note], i: int, j: int) -> bool:
    return any(not mine[k].steps for k in range(i, j + 1))


def _with_ties(mine: list[Note], ties: list[tuple[int, int]], starts: list[tuple], stops: list[tuple]) -> list[tuple]:
    """homr marks a note head once, also where a tie and a slur begin (or end) on it, so the slur over
    `E~ E D C` arrives as a tie and an end without a start. The syllables say where such a slur begins or
    ends: it spans the notes of one syllable."""
    out = []
    for j, step in stops:
        s = next((k for k in range(j - 1, -1, -1) if mine[k].text), None)
        begins = [i for i, e in ties if e < j and (s is None or i >= s) and not _rest_between(mine, i, j)]
        if begins and not _held(mine, max(begins), j):
            i = s if s in begins else max(begins)
            out.append(((i, step), (j, step)))
    for i, step in starts:
        n = next((k for k in range(i + 1, len(mine)) if mine[k].text or not mine[k].steps), len(mine))
        ends = [e for a, e in ties if a > i and e < n]
        if ends and not _held(mine, i, max(ends)):
            out.append(((i, step), (max(ends), step)))
    return out


# ---------------------------------------------------------------- the piece

def _staff_notes_of(log: str, cells: list[dict[str, str]], part_ids: list[str]) -> dict[str, list[Note]]:
    """homr's notes per part of one system."""
    tokens = homr.parse_tokens(log)
    if not tokens or not cells:
        return {}
    staves, measures = [staff_notes(t) for t in tokens], homr.parse_log(log)
    if len(staves) * 2 == len(part_ids):
        staves = [line for st in staves for line in voice_lines(st)]
        measures = arbiter.split_voice_staves(measures, len(part_ids))
    empty = arbiter.Cell([], [])
    rhythms = [[[e[2] for e in (arbiter.parse_cell(c.get(p, "")) or empty).events] for c in cells] for p in part_ids]
    return {p: staves[w] for p, w in zip(part_ids, arbiter.assign_staves(measures, rhythms)) if w is not None}


def find(units: list[tuple[str, str]], logs: dict[str, str], part_ids: list[str]) -> tuple[list[Slur], dict]:
    """units: (label, ScoreText) per system in order; logs: label -> homr's log. Returns the slurs and a
    small report: arcs seen, ties among them, slurs placed (with_ties: completed by _with_ties), staves
    read and staves left out because homr's notes are not the reading's."""
    rep = {"arcs": 0, "ties": 0, "placed": 0, "with_ties": 0, "staves": 0, "staves_unlike": 0}
    mine: dict[str, list[Note]] = {p: [] for p in part_ids}
    theirs: dict[str, list[Note]] = {p: [] for p in part_ids}
    to: dict[str, dict[int, int]] = {p: {} for p in part_ids}
    begun: dict[str, int] = {p: 0 for p in part_ids}  # index of the first note of the system before
    base = 0
    for label, text in units:
        lines = [ln for ln in text.splitlines() if re.match(r"m\d", ln)]
        cells = [arbiter.split_line(ln)[1] for ln in lines]
        found = _staff_notes_of(logs.get(label, ""), cells, part_ids)
        for pid in part_ids:
            ours = [n for li, c in enumerate(cells) for n in cell_notes(c.get(pid, ""), base + li) or []]
            at, full = len(mine[pid]), found.get(pid, [])
            mine[pid] += ours
            plain = [i for i, n in enumerate(full) if not n.grace]
            pairs = {plain[i]: j for i, j in align([full[i] for i in plain], ours).items()}
            sung = sum(bool(n.steps) for n in ours)
            fit = sum(bool({s % 7 for s in full[i].steps} & {s % 7 for s in ours[j].steps}) for i, j in pairs.items())
            rep["staves"] += bool(sung and full)
            if not sung or fit < MIN_FIT * sung:
                rep["staves_unlike"] += bool(sung and full)
                full, pairs = [Note([], "1")], {}  # nothing leads into or out of a system that was not understood
            start = len(theirs[pid])
            full[0].cut = begun[pid] + 1 if start else 0
            begun[pid] = start
            theirs[pid] += full
            to[pid].update({start + i: at + j for i, j in pairs.items()})
        base += len(lines)
    out: set[Slur] = set()
    for pid in part_ids:
        notes, here = theirs[pid], to[pid]

        def placed(e: tuple[int, int]) -> tuple[int, int] | None:
            j = here.get(e[0])
            return (j, e[1]) if j is not None and mine[pid][j].steps and not notes[e[0]].grace else None

        whole, starts, stops = arcs(notes)
        rep["arcs"] += len(whole)
        ties, slurs = [], []
        for a, b in whole:
            p, q = placed(a), placed(b)
            if not p or not q or p[0] >= q[0]:
                continue
            if _is_tie(mine[pid], p[0], q[0], p[1], q[1]):
                ties.append((p, q))
            elif _rest_between(mine[pid], p[0], q[0]):  # two halves that do not belong together
                starts.append(a)
                stops.append(b)
            else:
                slurs.append((p, q))
        rep["ties"] += len(ties)
        more = _with_ties(mine[pid], [(p[0], q[0]) for p, q in ties], [e for e in map(placed, starts) if e],
                          [e for e in map(placed, stops) if e])
        rep["with_ties"] += len(more)
        for (i, s), (j, t) in slurs + more:
            a, b = mine[pid][i], mine[pid][j]
            out.add(Slur(pid, Spot(a.line, a.onset, a.steps[_head(a, s)]), Spot(b.line, b.onset, b.steps[_head(b, t)])))
    rep["placed"] = len(out)
    return sorted(out, key=lambda s: (part_ids.index(s.part), s.first.line, s.first.onset, s.last.line, s.last.onset, s.first.step)), rep


# ---------------------------------------------------------------- into the MusicXML

def _attacks(measure: ET.Element, div: Fraction) -> tuple[dict[Fraction, list[tuple[int, str, ET.Element]]], Fraction]:
    """onset -> (staff step, voice, first <note> of its chord) for the notes of a measure; the divisions after it."""
    at: dict[Fraction, list[tuple[int, str, ET.Element]]] = {}
    cur = onset = Fraction(0)
    head = None
    for el in measure:
        if el.tag == "attributes" and el.findtext("divisions"):
            div = Fraction(el.findtext("divisions").strip())
        elif el.tag in ("backup", "forward"):
            cur += (1 if el.tag == "forward" else -1) * Fraction(el.findtext("duration", "0")) / div
        elif el.tag == "note" and el.find("grace") is None:
            if el.find("chord") is None:
                onset, head = cur, el
                cur += Fraction(el.findtext("duration", "0")) / div
            p = el.find("pitch")
            if p is not None:
                at.setdefault(onset, []).append(
                    (arbiter._num(p.findtext("step"), int(p.findtext("octave"))), el.findtext("voice", "1"), head))
    return at, div


def add(xml_text: str, slurs: list[Slur], part_ids: list[str], lines: list[int] | None = None) -> tuple[str, int]:
    """The slurs written into a MusicXML of the reading. lines: for every <part> the index of the part it
    comes from (a divided voice has several lines, and a slur goes to each line that has both of its
    notes); None: the parts in order. Returns the text and the number of slurs that found their notes."""
    from .sung import _notations

    root = ET.fromstring(xml_text)
    parts = root.findall("part")
    lines = list(range(len(parts))) if lines is None else lines
    done: set[int] = set()
    for part, pi in zip(parts, lines):
        wanted = [(k, s) for k, s in enumerate(slurs) if pi < len(part_ids) and s.part == part_ids[pi]]
        if not wanted:
            continue
        notes, div = [], Fraction(1)
        for m in part.findall("measure"):
            at, div = _attacks(m, div)
            notes.append(at)
        busy: list[tuple[int, tuple, tuple, ET.Element]] = []  # (number, start, stop, first note): overlapping slurs need different numbers
        for k, s in wanted:
            if s.last.line >= len(notes):
                continue
            a = [(v, el) for st, v, el in notes[s.first.line].get(s.first.onset, []) if st == s.first.step]
            b = [(v, el) for st, v, el in notes[s.last.line].get(s.last.onset, []) if st == s.last.step]
            if not a or not b:
                continue
            (_, x), (_, y) = next(((p, q) for p in a for q in b if p[0] == q[0]), (a[0], b[0]))
            t0, t1 = (s.first.line, s.first.onset), (s.last.line, s.last.onset)
            if any((t0, t1) == (p, q) and x is e for _, p, q, e in busy):
                done.add(k)  # both heads of a chord are slurred: one curve
                continue
            number = next((n for n in range(1, 7) if all(n != o or q < t0 or p > t1 for o, p, q, _ in busy)), None)
            if number is None:
                continue
            ET.SubElement(_notations(x), "slur", {"type": "start", "number": str(number)})
            ET.SubElement(_notations(y), "slur", {"type": "stop", "number": str(number)})
            busy.append((number, t0, t1, x))
            done.add(k)
    if not done:
        return xml_text, 0
    head = xml_text[: xml_text.find("<score-partwise")] if "<score-partwise" in xml_text else ""
    return head + ET.tostring(root, encoding="unicode"), len(done)


# ---------------------------------------------------------------- measured against a reference

def _printed(score) -> list[list[tuple[tuple, tuple, bool]]]:
    """Per part of a music21 score: (start, stop, joins several syllables) of its slurs; a place is
    (measure index, onset). Not counted: slurs over tied notes only, and from or to a grace note."""
    import music21 as m21

    out = []
    for part in score.parts:
        of = {}
        for mi, meas in enumerate(part.getElementsByClass(m21.stream.Measure)):
            for n in meas.recurse().notes:
                of[id(n)] = (mi, Fraction(n.getOffsetInHierarchy(meas)).limit_denominator(960), n)
        flat = sorted((x for x in of.values() if not x[2].duration.isGrace), key=lambda x: x[:2])
        mine: dict[tuple, bool] = {}
        for s in part.recurse().getElementsByClass(m21.spanner.Slur):
            x, y = of.get(id(s.getFirst())), of.get(id(s.getLast()))
            if x is None or y is None or x[2].duration.isGrace or y[2].duration.isGrace:
                continue
            held = [n for mi, t, n in flat if x[:2] < (mi, t) <= y[:2]]
            if held and all(n.tie is not None and n.tie.type in ("stop", "continue") for n in held):
                continue
            mine[(x[:2], y[:2])] = any(n.lyric for n in held)
        out.append([(a, b, several) for (a, b), several in mine.items()])
    return out


def soft(gt, pred) -> dict:
    """The slurs of a reading against the reference (music21 scores without piano and percussion), next to
    the note scores and not part of them. Both ends must be right. several: the slurs that join more
    than one syllable; those over a single syllable are also added by scaneval.sung, wherever they are missing."""
    from . import evaluate, events

    ge, pe = events.extract(gt), events.extract(pred)
    g, p = _printed(gt), _printed(pred)
    same = len(ge.parts) == len(pe.parts)  # else voices share staves on one side: compared without the part
    want: dict[tuple, bool] = {}
    have: set[tuple] = set()
    for gi, pi in evaluate.match_parts(ge, pe):
        if gi < len(g):
            want.update({(gi if same else 0, a, b): several for a, b, several in g[gi]})
        if pi is None:
            continue
        gm, pm = evaluate.normalize_pickup(ge.parts[gi].measures, pe.parts[pi].measures)
        to = {y: x for x, y in evaluate.align_measures(gm, pm) if x is not None and y is not None}
        for a, b, _ in (p[pi] if same else [s for part in p for s in part]):
            have.add((gi if same else 0, (to.get(a[0], ("extra", a[0])), a[1]), (to.get(b[0], ("extra", b[0])), b[1])))
    hit = want.keys() & have
    return {"gt": len(want), "read": len(have), "right": len(hit),
            "several_gt": sum(want.values()), "several_right": sum(want[k] for k in hit)}
