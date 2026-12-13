"""The structure a performance follows, read from a music21 score: repeat signs, endings, jump
marks (segno, coda, Fine, D.C., D.S. ...) and the verses under the notes.

Used by ScoreText (`from_score(..., structure=True)` writes it, the parser reads it back), by the
round-trip check (`tools/structure_check.py`) and later by the evaluation and the sung output
(unfolding). Nothing here plays anything or unfolds: it only says what is printed, per measure.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction

import music21 as m21

# jump marks, as written in a ScoreText measure head. segno and coda are signs at the start of a
# measure (coda: the coda begins here); the others stand at its end.
MARKS = ("segno", "coda", "to-coda", "fine", "dc", "dc-al-fine", "dc-al-coda", "ds", "ds-al-fine", "ds-al-coda")
_AT_START = ("segno", "coda")

_CLASS = {
    "Segno": "segno", "Fine": "fine", "DaCapo": "dc", "DaCapoAlFine": "dc-al-fine",
    "DaCapoAlCoda": "dc-al-coda", "DalSegno": "ds", "DalSegnoAlFine": "ds-al-fine",
    "DalSegnoAlCoda": "ds-al-coda",
}
# words as engravers write them; checked in this order (longest first)
_WORDS = [
    (r"\b(d\.?\s*s\.?|dal\s+segno)\s+al\s+coda\b", "ds-al-coda"),
    (r"\b(d\.?\s*s\.?|dal\s+segno)\s+al\s+fine\b", "ds-al-fine"),
    (r"\b(d\.?\s*c\.?|da\s+capo)\s+al\s+coda\b", "dc-al-coda"),
    (r"\b(d\.?\s*c\.?|da\s+capo)\s+al\s+fine\b", "dc-al-fine"),
    (r"\b(d\.\s*s\.|dal\s+segno)", "ds"),
    (r"\b(d\.\s*c\.|da\s+capo)", "dc"),
    (r"\bto\s+coda\b", "to-coda"),
    (r"^\s*fine\s*$", "fine"),
]


@dataclass(frozen=True)
class Bar:
    """What one measure carries for the order of performance."""

    repeat_start: bool = False
    repeat_end: int = 0  # passes through the repeated section (2 = once repeated); 0 = no end sign
    ending: tuple[int, ...] = ()  # numbers of the ending bracket this measure lies under
    marks: tuple[str, ...] = ()  # from MARKS, in MARKS order

    def head(self) -> str:
        """The words of a ScoreText measure head for this bar ("" if none)."""
        w = []
        if self.repeat_start:
            w.append("repeat-start")
        if self.ending:
            w.append("ending=" + ",".join(map(str, self.ending)))
        if self.repeat_end:
            w.append("repeat-end" if self.repeat_end == 2 else f"repeat-end={self.repeat_end}")
        w += list(self.marks)
        return " ".join(w)


def mark_of(el) -> str | None:
    """The MARKS name of a music21 repeat expression or text direction, None if it is none."""
    name = type(el).__name__
    text = ""
    if hasattr(el, "getText"):
        text = el.getText() or ""
    elif hasattr(el, "content"):
        text = str(el.content or "")
    if name == "Coda":
        return "to-coda" if re.search(r"\bto\b", text, re.I) else "coda"
    if name in _CLASS:
        return _CLASS[name]
    if isinstance(el, m21.expressions.TextExpression):
        for pat, mark in _WORDS:
            if re.search(pat, text, re.I):
                return mark
    return None


def bars(score: m21.stream.Score) -> list[Bar]:
    """One Bar per measure index (the measures of the first part), merged over all parts: a repeat
    sign, bracket or mark in any part counts for the whole measure."""
    parts = list(score.parts)
    if not parts:
        return []
    mlists = [list(p.getElementsByClass(m21.stream.Measure)) for p in parts]
    n = max(len(ml) for ml in mlists)
    start = [False] * n
    end = [0] * n
    ending: list[tuple[int, ...]] = [()] * n
    marks: list[set] = [set() for _ in range(n)]
    for p, ml in zip(parts, mlists):
        index = {id(m): i for i, m in enumerate(ml)}
        for i, m in enumerate(ml):
            for b in (m.leftBarline, m.rightBarline):
                if isinstance(b, m21.bar.Repeat):
                    if b.direction == "start":
                        start[i] = True
                    elif b.direction == "end":
                        end[i] = max(end[i], b.times or 2)
            for el in m.recurse().getElementsByClass([m21.repeat.RepeatExpression, m21.expressions.TextExpression]):
                mk = mark_of(el)
                if mk:
                    marks[i].add(mk)
        for rb in p.recurse().getElementsByClass(m21.spanner.RepeatBracket):
            idx = [index[id(m)] for m in rb.getSpannedElements() if id(m) in index]
            nums = tuple(int(x) for x in re.findall(r"\d+", str(rb.number)))
            if idx and nums:
                for i in range(min(idx), max(idx) + 1):
                    ending[i] = tuple(sorted(set(ending[i]) | set(nums)))
    return [Bar(start[i], end[i], ending[i], tuple(mk for mk in MARKS if mk in marks[i])) for i in range(n)]


def verse_numbers(score: m21.stream.Score) -> dict[int, int]:
    """Lyric line numbers present in the score -> verse 1, 2, 3 ... in order (a score may number its
    lines 1, 2, 8)."""
    nums = sorted({ly.number or 1 for n in score.recurse().notes for ly in n.lyrics if ly.text})
    return {num: i + 1 for i, num in enumerate(nums)}


def verses(score: m21.stream.Score) -> dict[tuple, tuple[tuple[str, str], ...]]:
    """(part index, measure index, onset, pitch) -> ((text, syllabic) per verse, "" where a verse has
    none), for every sung note with any text. Chords count once (their lowest pitch). Keyed by pitch,
    not by voice number, since the order of the voices in a measure may differ between files."""
    vmap = verse_numbers(score)
    k = max(vmap.values(), default=0)
    out = {}
    for pi, p in enumerate(score.parts):
        for mi, m in enumerate(p.getElementsByClass(m21.stream.Measure)):
            conts = list(m.voices) or [m]
            for c in conts:
                for n in c.notes:
                    if n.duration.isGrace or not n.lyrics:
                        continue
                    row = [("", "")] * k
                    for ly in n.lyrics:
                        if ly.text and (ly.number or 1) in vmap:
                            row[vmap[ly.number or 1] - 1] = (ly.text, ly.syllabic or "single")
                    if any(t for t, _ in row):
                        pitch = min(n.pitches).nameWithOctave
                        out[(pi, mi, Fraction(n.offset).limit_denominator(960), pitch)] = tuple(row)
    return out


def apply(parts: list[m21.stream.Part], measures: list[list[m21.stream.Measure]], bar_list: list[Bar],
          bar_lens: list[Fraction]) -> None:
    """Write bar_list into music21 measures: repeat barlines in every part, ending brackets per part,
    jump marks in the first part. measures[i][pi] is measure line i of part pi."""
    for i, b in enumerate(bar_list):
        for m in measures[i]:
            if b.repeat_start:
                m.leftBarline = m21.bar.Repeat(direction="start")
            if b.repeat_end:
                m.rightBarline = m21.bar.Repeat(direction="end", times=b.repeat_end if b.repeat_end != 2 else None)
        if b.marks and measures[i]:
            m = measures[i][0]
            for mk in b.marks:
                m.insert(0 if mk in _AT_START else float(bar_lens[i]), _expression(mk))
    # a bracket: consecutive measures with the same ending numbers
    i = 0
    while i < len(bar_list):
        e = bar_list[i].ending
        if not e:
            i += 1
            continue
        j = i
        while j + 1 < len(bar_list) and bar_list[j + 1].ending == e and not bar_list[j].repeat_end:
            j += 1
        for pi, p in enumerate(parts):
            ms = [measures[x][pi] for x in range(i, j + 1) if pi < len(measures[x])]
            if ms:
                p.insert(0, m21.spanner.RepeatBracket(ms, number=",".join(map(str, e))))
        i = j + 1


def _expression(mark: str):
    return {
        "segno": lambda: m21.repeat.Segno(),
        "coda": lambda: m21.repeat.Coda(),
        "to-coda": lambda: m21.repeat.Coda("To Coda"),
        "fine": lambda: m21.repeat.Fine(),
        "dc": lambda: m21.repeat.DaCapo(),
        "dc-al-fine": lambda: m21.repeat.DaCapoAlFine(),
        "dc-al-coda": lambda: m21.repeat.DaCapoAlCoda(),
        "ds": lambda: m21.repeat.DalSegno(),
        "ds-al-fine": lambda: m21.repeat.DalSegnoAlFine(),
        "ds-al-coda": lambda: m21.repeat.DalSegnoAlCoda(),
    }[mark]()


# ---------------------------------------------------------------- the same from the MusicXML text

def bars_xml(root) -> list[Bar]:
    """bars() read straight from a MusicXML tree (xml.etree), without music21: what sung.py works on."""
    parts = root.findall("part")
    if not parts:
        return []
    n = max(len(p.findall("measure")) for p in parts)
    start = [False] * n
    end = [0] * n
    ending: list[set] = [set() for _ in range(n)]
    marks: list[set] = [set() for _ in range(n)]
    for p in parts:
        open_end: tuple[int, set] | None = None  # (first measure, numbers) of a bracket not yet closed
        for i, m in enumerate(p.findall("measure")):
            starts_here = None
            for bl in m.findall("barline"):
                r = bl.find("repeat")
                if r is not None:
                    if r.get("direction") == "forward":
                        start[i] = True
                    elif r.get("direction") == "backward":
                        end[i] = max(end[i], int(r.get("times") or 2))
                e = bl.find("ending")
                if e is not None:
                    nums = {int(x) for x in re.findall(r"\d+", e.get("number") or "")}
                    if e.get("type") == "start":
                        starts_here = nums
                        open_end = (i, nums)
                    elif e.get("type") in ("stop", "discontinue") and open_end is not None:
                        for x in range(open_end[0], i + 1):
                            ending[x] |= open_end[1]
                        open_end = None
            if open_end is not None and starts_here is None:
                pass  # inside an open bracket: filled in when it closes
            for d in m.iter("direction"):
                if d.find(".//segno") is not None:
                    marks[i].add("segno")
                if d.find(".//coda") is not None:
                    marks[i].add("coda")
                text = " ".join((w.text or "") for w in d.iter("words")).strip()
                for pat, mark in _WORDS:
                    if text and re.search(pat, text, re.I):
                        marks[i].add(mark)
                        break
        if open_end is not None:  # bracket never closed: to the end of the part
            for x in range(open_end[0], len(p.findall("measure"))):
                ending[x] |= open_end[1]
    return [Bar(start[i], end[i], tuple(sorted(ending[i])), tuple(mk for mk in MARKS if mk in marks[i])) for i in range(n)]


def play_order(bars_: list[Bar]) -> list[int]:
    """Measure indices in the order they are sung.

    - A repeat goes back to the last start-repeat sign, or to the measure after the last completed
      repeat, or to the beginning; `repeat_end` = passes in all. A start sign with no end sign
      repeats nothing.
    - A measure under an ending bracket is sung in the passes its numbers name.
    - D.C. goes to the beginning, D.S. to the segno, once. After such a jump repeats are not taken
      again and only the last bracket of a set of endings is sung; "al Fine" stops after the
      measure marked fine, "al Coda" goes from the measure marked to-coda to the one marked coda.
    """
    n = len(bars_)
    if n == 0:
        return []
    # the last bracket of each set of adjacent brackets (sung after a jump)
    last_bracket = [False] * n
    i = 0
    while i < n:
        if not bars_[i].ending:
            i += 1
            continue
        j = i
        while j + 1 < n and bars_[j + 1].ending:
            j += 1
        lastset = bars_[j].ending
        k = j
        while k >= i and bars_[k].ending == lastset:
            last_bracket[k] = True
            k -= 1
        i = j + 1
    segno = next((x for x, b in enumerate(bars_) if "segno" in b.marks), None)
    coda = next((x for x, b in enumerate(bars_) if "coda" in b.marks), None)

    order: list[int] = []
    i, start, cur = 0, 0, 1
    done: dict[int, int] = {}
    jumped, stop_at_fine, to_coda = False, False, False
    came_back = False
    while i < n and len(order) < 20 * n:
        b = bars_[i]
        if b.repeat_start and not came_back and not jumped:
            start, cur = i, 1
        came_back = False
        if b.ending:
            sing_it = last_bracket[i] if jumped else cur in b.ending
            if not sing_it:
                i += 1
                continue
        order.append(i)
        if jumped and stop_at_fine and "fine" in b.marks:
            break
        if jumped and to_coda and "to-coda" in b.marks and coda is not None and coda > i:
            i = coda
            continue
        if b.repeat_end and not jumped:
            passes = done.get(i, 1)
            if passes < b.repeat_end:
                done[i] = passes + 1
                cur = passes + 1
                i, came_back = start, True
                continue
            start, cur = i + 1, 1
        jump = next((mk for mk in b.marks if mk.startswith(("dc", "ds"))), None)
        if jump and not jumped:
            jumped = True
            stop_at_fine = jump.endswith("al-fine")
            to_coda = jump.endswith("al-coda")
            i = 0 if jump.startswith("dc") or segno is None else segno
            continue
        i += 1
    return order
