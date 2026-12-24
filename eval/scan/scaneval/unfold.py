"""Write a score out as sung: repeats, endings and jumps unfolded, verse n on the n-th pass.

Works on the MusicXML tree (xml.etree), like sung.py, before the syllable rules run:

- The measures follow `structure.play_order`; each copy is renumbered in sung order. Repeat
  barlines, ending brackets and jump marks (segno, coda, D.C., D.S., Fine, To Coda) are dropped,
  since the order now says it all.
- After a jump (back to a repeat start, a D.C. ...) the measure gets the divisions, key, time and
  clefs that hold there, where they differ from where the jump came from.
- Lyrics: in the n-th pass through a measure each voice sings verse n where it has text of verse n
  in that measure, else the lowest verse it has there (text printed once for every pass; the text
  of a lower voice printed as a second line on a two-voice staff). The chosen verse becomes lyric
  line 1, the others go.
"""

from __future__ import annotations

import copy
import re
from collections import Counter
from dataclasses import dataclass, field

from . import structure

_ATTR_ORDER = ("divisions", "key", "time", "staves", "clef", "transpose")


@dataclass
class Unfolded:
    printed: int = 0  # measures printed (first part)
    sung: int = 0  # measures after unfolding
    order: list[str] = field(default_factory=list)  # printed measure numbers in sung order
    verses: int = 1  # verses in the score

    def to_json(self) -> dict:
        return {"printed": self.printed, "sung": self.sung, "verses": self.verses,
                "order": self.order if self.sung != self.printed else []}


def _verse_map(root) -> dict[str, int]:
    nums = sorted({int(ly.get("number") or 1) for ly in root.iter("lyric")
                   if (ly.findtext("text") or "").strip() and (ly.get("number") or "1").isdigit()})
    return {str(n): i + 1 for i, n in enumerate(nums)}


def _attr_states(measures) -> tuple[list[dict], list[dict]]:
    """Per measure: the attributes in force at its start, and at its end. Values are elements;
    clefs are keyed per staff ("clef:1")."""
    before, after = [], []
    st: dict = {}
    for m in measures:
        before.append(dict(st))
        for a in m.findall("attributes"):
            for el in a:
                if el.tag == "clef":
                    st[f"clef:{el.get('number') or '1'}"] = el
                elif el.tag in _ATTR_ORDER:
                    st[el.tag] = el
        after.append(dict(st))
    return before, after


def _leading_attrs(m) -> set[str]:
    """Attribute keys the measure sets itself before its first note."""
    keys = set()
    for c in m:
        if c.tag in ("note", "backup", "forward"):
            break
        if c.tag == "attributes":
            for el in c:
                keys.add(f"clef:{el.get('number') or '1'}" if el.tag == "clef" else el.tag)
    return keys


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is b
    return re.sub(r"\s+", "", _xml(a)) == re.sub(r"\s+", "", _xml(b))


def _xml(el) -> str:
    import xml.etree.ElementTree as ET

    return ET.tostring(el, encoding="unicode")


def _strip_structure(m) -> None:
    for bl in list(m.findall("barline")):
        rep, end = bl.find("repeat"), bl.find("ending")
        if rep is not None or end is not None:
            m.remove(bl)
    for d in list(m.findall("direction")):
        kinds = [c for dt in d.findall("direction-type") for c in dt]
        jump = any(c.tag in ("segno", "coda") for c in kinds) or any(
            c.tag == "words" and any(re.search(p, c.text or "", re.I) for p, _ in structure._WORDS) for c in kinds)
        if jump:
            m.remove(d)
    for s in m.iter("sound"):
        for k in ("dacapo", "dalsegno", "segno", "coda", "tocoda", "fine"):
            s.attrib.pop(k, None)


def _choose_verses(m, occurrence: int, vmap: dict[str, int]) -> None:
    by_voice: dict[str, list] = {}
    for n in m.findall("note"):
        by_voice.setdefault(n.findtext("voice") or "1", []).append(n)
    for notes in by_voice.values():
        present = sorted({vmap[ly.get("number") or "1"] for n in notes for ly in n.findall("lyric")
                          if (ly.findtext("text") or "").strip() and (ly.get("number") or "1") in vmap})
        if not present:
            chosen = None
        else:
            chosen = occurrence if occurrence in present else present[0]
        for n in notes:
            for ly in list(n.findall("lyric")):
                if chosen is not None and vmap.get(ly.get("number") or "1") == chosen:
                    ly.set("number", "1")
                else:
                    n.remove(ly)


_SOME = "some-verses"  # set on both ends of a slur that only some verses need, while unfold runs


def _slur_pairs(measures: list):
    """Every complete slur of a part: (box, element) of its start and its end, and the notes under it
    without the first one."""
    open_: dict[tuple, tuple] = {}
    sung: dict[str, list] = {}
    for m in measures:
        for note in m.iter("note"):
            voice = note.findtext("voice", "1")
            line = sung.setdefault(voice, [])
            line.append(note)
            for box in note.findall("notations"):
                for s in sorted(box.findall("slur"), key=lambda s: s.get("type") != "stop"):
                    n = (voice, s.get("number", "1"))
                    if s.get("type") == "start":
                        open_[n] = (box, s, len(line))
                    elif s.get("type") == "stop" and n in open_:
                        first, t, at = open_.pop(n)
                        yield (first, t), (box, s), line[at:]


def _mark_some_verses(measures: list, vmap: dict[str, int]) -> None:
    """Where one verse holds a syllable and another sings two, the page prints one (often dashed) slur
    for the verses that hold (In the Bleak: "In the", "What__")."""
    def text(note, verse: str) -> bool:
        return any((ly.get("number") or "1") == verse and (ly.findtext("text") or "").strip() for ly in note.findall("lyric"))

    for (_, s), (_, t), under in list(_slur_pairs(measures)):
        verses = [any(text(n, v) for n in under) for v in vmap]
        if any(verses) and not all(verses):
            s.set(_SOME, "1")
            t.set(_SOME, "1")


def _tidy_slurs(measures: list, jumps: set[int]) -> None:
    """A slur whose other end lies beyond a jump (index of the first measure after it) loses the half that
    is left; a slur for some verses goes where the verse sung here has a syllable under it."""
    open_: dict[tuple, tuple] = {}  # (voice, number) -> where it began
    for j, m in enumerate(measures):
        if j in jumps:
            for box, s in open_.values():
                box.remove(s)
            open_ = {}
        for note in m.iter("note"):
            for box in note.findall("notations"):
                for s in sorted(box.findall("slur"), key=lambda s: s.get("type") != "stop"):
                    n = (note.findtext("voice", "1"), s.get("number", "1"))
                    if s.get("type") == "start":
                        open_[n] = (box, s)
                    elif s.get("type") == "stop" and open_.pop(n, None) is None and jumps:
                        box.remove(s)
    for (box, s), (end, t), under in list(_slur_pairs(measures)):
        if s.get(_SOME) and any((ly.findtext("text") or "").strip() for n in under for ly in n.findall("lyric")):
            box.remove(s)
            end.remove(t)
    for m in measures:
        for s in m.iter("slur"):
            s.attrib.pop(_SOME, None)


def unfold(root) -> Unfolded:
    """Unfold the tree in place (see the module docstring)."""
    parts = root.findall("part")
    info = Unfolded()
    if not parts:
        return info
    order = structure.play_order(structure.bars_xml(root))
    vmap = _verse_map(root)
    info.verses = max(vmap.values(), default=1)
    first = parts[0].findall("measure")
    info.printed, info.sung = len(first), len(order)
    info.order = [first[i].get("number") or str(i + 1) for i in order]
    try:
        base = int(first[0].get("number"))
    except (TypeError, ValueError, IndexError):
        base = 1
    for p in parts:
        ms = p.findall("measure")
        before, after = _attr_states(ms)
        if len(vmap) > 1:
            _mark_some_verses(ms, vmap)
        seen: Counter = Counter()
        new, jumps = [], set()
        prev = None
        for j, k in enumerate(order):
            if k >= len(ms):
                continue
            m = copy.deepcopy(ms[k])
            seen[k] += 1
            _strip_structure(m)
            if prev is not None and k != prev + 1:
                jumps.add(len(new))
                need, have, own = before[k], after[prev], _leading_attrs(m)
                diff = [key for key in need if key not in own and not _same(need[key], have.get(key))]
                if diff:
                    import xml.etree.ElementTree as ET

                    a = ET.Element("attributes")
                    for tag in _ATTR_ORDER:
                        for key in sorted(x for x in diff if x == tag or x.startswith(tag + ":")):
                            a.append(copy.deepcopy(need[key]))
                    pos = sum(1 for c in m if c.tag == "print")
                    m.insert(pos, a)
            _choose_verses(m, seen[k], vmap)
            m.set("number", str(base + j))
            if j > 0:
                m.attrib.pop("implicit", None)
            new.append(m)
            prev = k
        _tidy_slurs(new, jumps)
        for m in ms:
            p.remove(m)
        for m in new:
            p.append(m)
    return info
