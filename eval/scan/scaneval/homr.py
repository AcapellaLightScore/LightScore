"""homr (open-source OMR, github.com/liebharc/homr, AGPL-3.0) as an independent pitch channel.

homr runs as a separate program in its own environment (default `.homr.nosync/bin/homr`, or the
path in $SCANEVAL_HOMR); this module only starts it and reads its log. homr prints its result as
one token sequence ("Writing XML [[...]]") in which "newline" separates staves; we parse that
instead of its MusicXML because the token list keeps one staff per segment, top to bottom.

Run it on a system crop (one image = one system): on whole pages it chains all staves of a page
into one long staff and the voice assignment is lost.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STEPS = "CDEFGAB"
_BAR = re.compile(r"^(barline|doublebarline|bolddoublebarline|repeat\S*|endbar\S*)")
_TRIPLET = {"3": "2t", "6": "4t", "12": "8t", "24": "16t", "48": "32t"}  # ScoreText: "8t" = eighth triplet
_EV = re.compile(r"^(note|rest)_(\d+)(\.*)(G?)$")
_ALTER = {"#": 1, "##": 2, "b": -1, "bb": -2, "N": 0}


def binary() -> str | None:
    from . import manifest  # the data folder ($SCANEVAL_DATA) may hold the homr environment too

    for p in (os.environ.get("SCANEVAL_HOMR"), ROOT / ".homr.nosync" / "bin" / "homr",
              manifest.ROOT / ".homr.nosync" / "bin" / "homr"):
        if p and Path(p).exists():
            return str(p)
    return shutil.which("homr")


@dataclass
class Event:
    rest: bool
    dur: str  # ScoreText duration: "8", "4.", ...
    pitches: list[tuple[str, int, int | None]]  # (step, octave, alter or None if not printed)
    x: float | None = None  # position in the input image (from homr's MusicXML), x is reliable,
    y: float | None = None  # y only roughly (about 2 staff steps off on average)

    def steps(self) -> list[int]:
        """diatonic step numbers (C4 = 28), lowest first"""
        return sorted(STEPS.index(s) + 7 * o for s, o, _ in self.pitches)


@dataclass
class Staff:
    clef: str  # "treble", "treble8" or "bass"
    measures: list[list[Event]]
    phys: int | None = None  # for a voice line cut out of a staff (arbiter.split_voice_staves): its staff
    phys_n: int | None = None  # and the number of staves in the image
    graces: list[int] = field(default_factory=list)  # grace notes per measure (empty: not known, e.g. regrouped)


def parse_tokens(log: str) -> list[list[str]]:
    """homr's console log -> list of staves, each a list of tokens"""
    i = log.find("Writing XML [[")
    if i < 0:
        return []
    body = log[i + 14:log.rindex("]]")]
    staves: list[list[str]] = [[]]
    for tok in body.split(", "):
        tok = tok.strip("[] ")  # homr prints one bracketed list per staff
        if not tok:
            continue
        if tok.startswith("newline"):
            staves.append([])
        else:
            staves[-1].append(tok)
    return [s for s in staves if s]


def parse_staff(tokens: list[str], clef: str = "treble") -> Staff:
    """clef: in effect from the staff above (homr writes a clef token only where it changes)"""
    measures, cur, chord = [], [], False
    graces, g = [], 0
    for x in tokens:
        f = x.split()
        if f[0].startswith("clef_"):
            clef = "bass" if f[0].startswith("clef_F") else "treble8" if "8vb" in f[0] else "treble"
            continue
        if _BAR.match(f[0]):
            if cur:
                measures.append(cur)
                graces.append(g)
            cur, g = [], 0
            continue
        if f[0] == "chord":
            chord = True
            continue
        m = _EV.match(f[0])
        if not m:
            continue
        if m.group(4):  # grace note: takes no time, not compared note by note; counted per measure
            g += not chord
            chord = False
            continue
        dur = _TRIPLET.get(m.group(2), m.group(2)) + m.group(3)  # the log counts triplets as 12ths, 24ths, ...
        if m.group(1) == "rest":
            cur.append(Event(True, dur, []))
        elif len(f) > 1 and re.fullmatch(r"[A-G]\d", f[1]):
            p = (f[1][0], int(f[1][1]), _ALTER.get(f[2]) if len(f) > 2 else None)
            if chord and cur and not cur[-1].rest:
                cur[-1].pitches.append(p)
            else:
                cur.append(Event(False, dur, [p]))
        chord = False
    if cur:
        measures.append(cur)
        graces.append(g)
    return Staff(clef, measures, graces=graces)


def read(image: Path, timeout: int = 300) -> list[Staff] | None:
    """Run homr on one system image; the log is kept next to it (<image>.homr.log) and reused."""
    log = image.with_suffix(".homr.log")
    if not log.exists():
        exe = binary()
        if exe is None:
            return None
        try:
            r = subprocess.run([exe, image.name], cwd=image.parent, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return None
        log.write_text(r.stdout + r.stderr)
    staves = parse_log(log.read_text())
    xml = image.with_suffix(".musicxml")
    if xml.exists():
        attach_positions(staves, xml_positions(xml.read_text()))
    return staves


_TYPE = {"whole": "1", "half": "2", "quarter": "4", "eighth": "8", "16th": "16", "32nd": "32", "64th": "64"}


def xml_positions(text: str) -> list[list[tuple[bool, str, float, float]]]:
    """homr's MusicXML -> per part (= staff, top to bottom): (rest, duration, x, y) of every note and
    rest in order; chord notes are folded into their first note, grace notes are left out.
    homr writes the image position of each symbol as a comment <!-- imgpos: x, y -->."""
    parts = []
    for pm in re.finditer(r'<part id="[^"]+">(.*?)</part>', text, re.S):
        evs: list[tuple[bool, str, float, float]] = []
        for nm in re.finditer(r"<note[^>]*>(.*?)</note>", pm.group(1), re.S):
            b = nm.group(1)
            if "<grace" in b or "<chord" in b:
                continue
            pos = re.search(r"imgpos: (-?[\d.]+), (-?[\d.]+)", b)
            t = re.search(r"<type>([^<]+)</type>", b)
            dur = _TYPE.get(t.group(1), "?") + ("t" if "<time-modification" in b else "") + "." * b.count("<dot") if t else "?"
            evs.append(("<rest" in b, dur, float(pos.group(1)) if pos else float("nan"),
                        float(pos.group(2)) if pos else float("nan")))
        parts.append(evs)
    return parts


def attach_positions(staves: list["Staff"], parts: list[list[tuple[bool, str, float, float]]]) -> int:
    """Give the log's events the image positions from the MusicXML. The two outputs split measures
    differently at times, so the event sequences are aligned per staff (rest/duration), not matched
    by measure index. Returns the number of events that got a position."""
    import difflib
    import math
    if len(parts) != len(staves):
        return 0
    n = 0
    for st, evs in zip(staves, parts):
        flat = [e for m in st.measures for e in m]
        a = [(e.rest, e.dur) for e in flat]
        b = [(r, d) for r, d, _, _ in evs]
        for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
            for k in range(blk.size):
                _, _, x, y = evs[blk.b + k]
                if not math.isnan(x):
                    flat[blk.a + k].x, flat[blk.a + k].y = x, y
                    n += 1
    return n


def parse_log(text: str) -> list[Staff]:
    out: list[Staff] = []
    for t in parse_tokens(text):
        out.append(parse_staff(t, out[-1].clef if out else "treble"))
    return out
