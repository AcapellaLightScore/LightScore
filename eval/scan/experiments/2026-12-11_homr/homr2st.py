"""Turn homr's token log (one long staff sequence per page) into ScoreText with absolute pitch.

Staves are assigned to parts by position inside the located systems; measures are numbered from
each system's first measure. Octave of each part is aligned to a reference reading (Terra) because
homr writes treble-clef male voices at written pitch when it misses the small 8.
"""
import re, json, sys, statistics
from fractions import Fraction

BAR = re.compile(r"^(barline|doublebarline|bolddoublebarline|repeat\S*|endbar\S*)")
STEP = {"C": 0, "D": 1, "E": 2, "F": 3, "G": 4, "A": 5, "B": 6}


def staves_of(log: str) -> list[list[str]]:
    t = open(log).read()
    toks = t[t.index("Writing XML [[") + 14:t.rindex("]]")].split(", ")
    out = [[]]
    for x in toks:
        if x.startswith("newline"):
            out.append([])
        else:
            out[-1].append(x)
    return [s for s in out if s]


def measures_of(staff: list[str]) -> list[list[tuple]]:
    """list of measures; each a list of events (kind, dur, pitch, acc, chord_with_prev)"""
    ms, cur, chord = [], [], False
    for x in staff:
        f = x.split()
        if BAR.match(f[0]):
            if cur:
                ms.append(cur)
            cur = []
            continue
        if f[0] == "chord":
            chord = True
            continue
        m = re.match(r"(note|rest)_(\d+)(\.*)(G?)", f[0])
        if m:
            if m.group(4):  # grace note
                chord = False
                continue
            dur = m.group(2) + m.group(3)
            pitch = f[1] if m.group(1) == "note" and len(f) > 1 and re.match(r"[A-G]\d", f[1]) else None
            acc = f[2] if len(f) > 2 and f[2] in ("#", "b", "##", "bb", "N") else ""
            cur.append((m.group(1), dur, pitch, acc, chord))
            chord = False
    if cur:
        ms.append(cur)
    return ms


def dia(p):
    return STEP[p[0]] + 7 * int(p[-1])


def to_tokens(ev: list[tuple], oct_shift: int) -> str:
    out = []
    for kind, dur, pitch, acc, chord in ev:
        if kind == "rest":
            out.append(f"r/{dur}")
            continue
        if pitch is None:
            continue
        a = {"#": "#", "b": "b", "##": "##", "bb": "bb", "N": "", "": ""}[acc]
        p = f"{pitch[0]}{a}{int(pitch[-1]) + oct_shift}"
        if chord and out and not out[-1].startswith("r/"):
            prev = out.pop()
            head, d = prev.rsplit("/", 1)
            notes = head.strip("[]").split()
            out.append(f"[{' '.join(notes + [p])}]/{d}")
        else:
            out.append(f"{p}/{dur}")
    return " ".join(out) or "R"
