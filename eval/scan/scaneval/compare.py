"""What it takes to lay the original and the notes that were read beside each other, line by line and measure by measure.

    [{"page", "numbers", "widths", "staves", "of", "notes"}]    from places.located, stored as Result.compare

One entry per system, in the order of the result; together their measures are the measures of musicxml (as printed: the
file before voices are divided and repeats sung out). Worked out after the reading, no model call, no notes changed.

  page     the caller's picture, from 1; None if the system could not be placed (then only "numbers" is there)
  numbers  the printed measure numbers
  widths   per measure its width in staff spaces
  staves   per printed staff, top to bottom, 4 * measures + 1 points along the middle line, from the first barline to the
           last, 4 to a measure: [x, y, dx, dy], fractions of the picture; (dx, dy) leads 4 staff spaces down, along the
           leaning barlines. With it any strip of the photo can be laid straight.
  of       per staff line of musicxml (a piano has two) its printed staff (index into staves), None if it has none here
  notes    per staff line of musicxml and measure [[beat, place], ...]: where the notes and rests of
           a beat (in quarters from the start of the measure) stand, 0 at its first barline, 1 at its last

A note is looked for at its own height, near where the second reader saw it or where its beat would stand, all in order.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np

from . import barlines

_MIDDLE = {"G": 34, "F": 22, "C": 28}  # the middle line as a diatonic step (C4 = 28), on the clef's usual line
_PART = 4  # points per measure along a staff


def lines_of(musicxml: Path) -> tuple[list[int], list[list[list[tuple]]], list[float]]:
    """(the part of every staff line, per staff line and measure its beats [(beat, [heights], open head?)], how long
    every measure is). Beats in quarters, heights in staff spaces below the middle line, none for a rest."""
    part_of: list[int] = []
    out: list[list[list[tuple]]] = []
    length: list[float] = []
    for p, part in enumerate(ET.parse(musicxml).getroot().findall("part")):
        count = max([1, *(int(s.text or 1) for s in part.iter("staves"))])
        lines: list[list[list[tuple]]] = [[] for _ in range(count)]
        middle = [_MIDDLE["G"]] * count
        div = 1
        for nr, m in enumerate(part.findall("measure")):
            at, before = Fraction(0), Fraction(0)
            beats: list[dict[Fraction, tuple[list[float], bool]]] = [{} for _ in range(count)]
            for e in m:
                if e.tag == "attributes":
                    div = int(e.findtext("divisions") or div)
                    for c in e.findall("clef"):
                        i = min(count, int(c.get("number") or 1)) - 1
                        middle[i] = _MIDDLE.get(c.findtext("sign") or "", 34) + 7 * int(c.findtext("clef-octave-change") or 0)
                elif e.tag in ("backup", "forward"):
                    at += Fraction(int(e.findtext("duration") or 0), div) * (1 if e.tag == "forward" else -1)
                elif e.tag == "note" and e.find("grace") is None:
                    if e.find("chord") is None:
                        before = at
                        at += Fraction(int(e.findtext("duration") or 0), div)
                    i = min(count, int(e.findtext("staff") or 1)) - 1
                    step, octave = (e.findtext(f"{k}/{v}{w}") for k, v, w in
                                    ((("pitch", "", "step"), ("pitch", "", "octave")) if e.find("pitch") is not None else
                                     (("unpitched", "display-", "step"), ("unpitched", "display-", "octave"))))
                    heights, _ = beats[i].setdefault(before, ([], e.findtext("type") in ("half", "whole", "breve")))
                    if step and octave:
                        heights.append((middle[i] - "CDEFGAB".index(step) - 7 * int(octave)) / 2)
                if nr == len(length):
                    length.append(0.0)
                length[nr] = max(length[nr], float(at))
            for i, b in enumerate(beats):
                lines[i].append([(float(k), *v) for k, v in sorted(b.items())])
        part_of += [p] * count
        out += lines
    return part_of, out, length


class _Line:
    """One printed staff laid flat, and what stands on it."""

    def __init__(self, page: np.ndarray, q, edges: list[float]):
        """edges: the page's columns of the measures' borders on this staff."""
        u = barlines.U
        self.step = float(np.median(q.ss)) / u
        self.edges = [e / self.step for e in edges]
        dark = barlines._dark(barlines._flat(page, q, self.step)[0])
        self.heads = barlines._heads(dark)
        # a rest: ink between the staff lines, about as wide as a head
        rows = np.arange(dark.shape[0]) / u - barlines.REACH
        inside = (np.abs(rows) < 1.8) & (np.abs((rows + 10.5) % 1 - 0.5) > 0.22)
        self.rests = np.clip(cv2.blur(dark[inside].mean(0)[None].astype(np.float32), (u + 1, 1))[0] * 2, 0, 0.5)

    def places(self, k: int, events: list[tuple], whole: float, hints: dict[float, float], pull: float) -> list:
        """[[beat, place 0..1], ...] in measure k, whole quarters long. hints: beat -> place; pull: how much a hint
        holds a note, per eighth of a staff space."""
        u = barlines.U
        a, b = self.edges[k], self.edges[k + 1]
        if not events or b - a < 3 * u or (len(events) == 1 and not events[0][1]):
            return []  # nothing, or a rest for the whole measure: it stands in the middle anyway
        start, end = min(a + (12 if k == 0 else 1.2) * u, (a + b) / 2), b - 1.2 * u
        known = {0.0: start, max(whole, events[-1][0] + 0.25): end, **{t: a + v * (b - a) for t, v in hints.items()}}
        prior = np.interp([e[0] for e in events], sorted(known), [known[t] for t in sorted(known)])
        x = np.arange(max(0, int(a + 0.7 * u)), min(len(self.rests), int(b - 0.5 * u)))
        gap = u  # two beats never stand closer than a head
        if len(x) < (len(events) + 1) * gap:
            return []
        best, back = None, []
        for (beat, heights, opened), p in zip(events, prior):
            s = -(pull if any(abs(beat - t) < 0.02 for t in hints) else 0.009) * np.abs(x - p)
            got = barlines._event_scores(self.heads, [(not heights, heights, opened)])[0]
            s = s + (self.rests if got is None else got)[x]
            if best is not None:
                top = np.maximum.accumulate(best)
                where = np.maximum.accumulate(np.where(best >= top, np.arange(len(x)), 0))
                back.append(np.concatenate([np.zeros(gap, int), where[:-gap]]))
                s = s + np.concatenate([np.full(gap, -1e6), top[:-gap]])
            best = s
        i = int(np.argmax(best))
        path = [i]
        for before in back[::-1]:
            i = int(before[i])
            path.append(i)
        return [[round(e[0], 4), round(float((x[i] - a) / (b - a)), 4)] for e, i in zip(events, path[::-1])]


def _seen(read: list, n: int, to_place) -> dict[int, list[dict[float, float]]]:
    """Per printed staff and measure: beat -> place (0..1) of the second reader's notes. On a photo they can be off by
    half a measure: where one lies outside its measure they say nothing. to_place(staff, measure, x) -> place."""
    out: dict[int, list[dict[float, float]]] = {}
    for i, st in enumerate(read):
        k = st.phys if st.phys is not None else i
        if len(st.measures) != n or k in out:
            continue
        out[k] = []
        for j, m in enumerate(st.measures):
            at, beats = Fraction(0), {}
            for e in m:
                d = re.match(r"(\d+)(\.*)$", e.dur)
                if not d:  # a triplet or a grace note: its beats are not told, the measure is left to the picture
                    beats = {}
                    break
                if e.x is not None and (not beats or to_place(k, j, e.x) > max(beats.values())):
                    beats[float(at)] = to_place(k, j, e.x)
                at += Fraction(4, int(d.group(1))) * (2 - Fraction(1, 2 ** len(d.group(2))))
            out[k].append(beats if all(0 < v < 1 for v in beats.values()) else {})
    return out


def _filled(of: list, sounding: list[bool], n: int) -> list:
    """Parts without a staff (percussion, which the second reader does not see) get the staves left over between their
    neighbours, in their order, where the numbers agree: of all of them, or of those that have notes here."""
    of = list(of)
    i = 0
    while i < len(of):
        j = i
        while j < len(of) and of[j] is None:
            j += 1
        if j > i:
            free = list(range(of[i - 1] + 1 if i else 0, of[j] if j < len(of) else n))
            for who in (list(range(i, j)), [p for p in range(i, j) if sounding[p]]):
                if free and len(who) == len(free):
                    for p, k in zip(who, free):
                        of[p] = k
                    break
        i = j + 1
    return of


def system(page: np.ndarray, staves: list, borders: list[tuple[float, float]], of: list, read: list, to_page,
           part_of: list[int], notes: list[list[list[tuple]]], length: list[float], back) -> dict:
    """staves: staffwarp's traces; borders: (column at the system's middle height, lean); notes: per staff line the
    beats of this system's measures, length: theirs (lines_of); back: point on this page -> fraction of the caller's picture."""
    n = len(borders) - 1
    mid = (float(np.median(staves[0].ys)) + float(np.median(staves[-1].ys))) / 2
    sp = float(np.median([np.median(q.ss) for q in staves]))
    at = np.linspace(0, n, _PART * n + 1)
    bx, lean = (np.interp(at, range(n + 1), [b[i] for b in borders]) for i in (0, 1))
    lines = []
    for q in staves:
        x = bx
        for _ in range(3):  # where the leaning column meets the bending line
            y = q.y(np.clip(x, q.x0, q.x1))
            x = bx + lean * (y - mid)
        s = 4 * q.s(np.clip(x, q.x0, q.x1))
        points = []
        for a, b, c, d in zip(x, y, lean * s, s):
            (u, v), (u1, v1) = back(a, b), back(a + c, b + d)
            points.append([round(float(w), 5) for w in (u, v, u1 - u, v1 - v)])
        lines.append(points)
    edges = [[b[0] + b[1] * (float(np.median(q.ys)) - mid) for b in borders] for q in staves]

    def to_place(k: int, m: int, x: float) -> float:
        if k >= len(staves):
            return -1.0
        a, b = edges[k][m], edges[k][m + 1]
        return (to_page(x) - a) / max(1.0, b - a)

    seen = _seen(read, n, to_place)
    flat: dict[int, _Line] = {}
    on: list[int | None] = []
    parts = range(max(part_of, default=-1) + 1)
    of = [*of, *[None] * (len(parts) - len(of))]  # percussion comes after the parts the reading knows
    if len(part_of) == len(parts) == len(of):
        of = _filled(of, [any(heights for m in notes[p] for _, heights, _ in m) for p in parts], len(staves))
    for i, p in enumerate(part_of):
        k = of[p]
        if k is not None and part_of.count(p) > 1:  # a piano: its second line stands below its first
            k += i - part_of.index(p)
        on.append(k if k is not None and k < len(staves) else None)
        if on[-1] is not None and k not in flat:
            flat[k] = _Line(page, staves[k], edges[k])

    def look(hints, pull: float) -> list[list[list]]:
        return [[[] if k is None else flat[k].places(m, notes[i][m], length[m], hints(k, m), pull) for m in range(n)]
                for i, k in enumerate(on)]

    places = look(lambda k, m: seen[k][m] if k in seen else {}, 0.014)
    # notes of one beat stand below each other: looked for once more, near where most lines have theirs
    beats: list[dict[float, list[float]]] = [{} for _ in range(n)]
    for line in places:
        for m, got in enumerate(line):
            for beat, x in got:
                beats[m].setdefault(beat, []).append(x)
    shared = [{t: float(np.median(v)) for t, v in b.items() if len(v) > 1} for b in beats]
    places = look(lambda k, m: shared[m], 0.03)
    return {"widths": [round((b[0] - a[0]) / sp, 2) for a, b in zip(borders, borders[1:])], "staves": lines,
            "of": on, "notes": places}
