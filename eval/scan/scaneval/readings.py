"""What else was read at an uncertain place: for people who check a result and choose.

    find(workdir) -> [{"measure", "part", "notes": [[duration, pitches], ...]}, ...]

measure  index into the measures of musicxml (as printed), from 0
part     index into its parts
notes    the whole measure of that part in this other reading: duration as in the score text ("4", "8.", "8t" for a
         triplet), pitches as they sound, "F#4", of a chord "C4 E4", lowest first; "" for a rest

Two readings can differ from the result: the second reader's (homr) and the first one of the model, where another took its
place. Only readings that fill the measure exactly as the result does are given, and only of parts with one voice there.
Taken from the work folder after the reading: no model call, no note of the result changes.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import arbiter, homr
from .scoretext import key_alter, parse_duration

_KEY = re.compile(r"key=(-?\d+)")
_SIGN = {2: "##", 1: "#", 0: "", -1: "b", -2: "bb"}
Reading = list[list[str]]


def _name(n: int, alter: int) -> str:
    return f"{arbiter.STEPS[n % 7]}{_SIGN.get(alter, '')}{n // 7}"


def _of_cell(cell: arbiter.Cell | None, key: int) -> Reading | None:
    """A cell of the score text as it sounds."""
    if cell is None:
        return None
    steps = [sorted(arbiter._num(s, o) for s, o in ps) for _, _, _, ps in cell.events]
    alters = arbiter.sounding(steps, arbiter.cell_signs(cell), key)
    return [[dur.rstrip("~"), " ".join(map(_name, ns, al))] for (_, _, dur, _), ns, al in zip(cell.events, steps, alters)]


def _of_homr(measure: list[homr.Event], up: int) -> Reading:
    """up: staff steps to add; an accidental on a note that moves to another letter says nothing any more."""
    out = []
    for e in measure:
        notes = sorted((arbiter._num(s, o) + up, a or 0) for s, o, a in e.pitches)
        out.append([e.dur, " ".join(_name(n, a) for n, a in notes)])
    return out


def _long(r: Reading):
    """How long a reading is; None if a duration in it is none (homr can write a dotted triplet)."""
    try:
        return sum(parse_duration(d) for d, _ in r)
    except ValueError:
        return None


def find(workdir: Path, spots: list[dict] | None = None) -> list[dict]:
    """spots: where to look, by default the uncertain_spots of the log (part: index into the parts, None for all)."""
    from .runners.harness import _measure_lines, _num as number

    workdir = Path(workdir)
    log = json.loads((workdir / "log.json").read_text())
    spots = log.get("uncertain_spots") or [] if spots is None else spots
    ids = [p.split("=")[0].strip() for p in (workdir / "scoretext.txt").read_text().splitlines()[0].removeprefix("PARTS:").split(";")]
    marked = {(m, p) for s in spots for m in range(int(s["first"]), int(s["last"]) + 1)
              for p in (range(len(ids)) if s["part"] is None else [s["part"]])}
    key, at = 0, 0
    found, cells_of, pairs = [], [], {p: [] for p in ids}
    for u in log["units"]:
        lines, first = _measure_lines(u["text"] or ""), _measure_lines(u.get("first_text") or "")
        cells = [arbiter.split_line(ln)[1] for ln in lines]
        before = [arbiter.split_line(ln)[1] for ln in first] if len(first) == len(lines) else [{}] * len(lines)
        keys = []
        for ln in lines:
            m = _KEY.search(ln.split("|")[0])
            key = int(m.group(1)) if m else key
            keys.append(key)
        logf = workdir / "homr" / f"{u['unit']}.homr.log"
        staves = homr.read(logf.with_name(f"{u['unit']}.jpg")) or [] if logf.exists() else []
        if len(staves) < len(ids):
            staves = arbiter.split_voice_staves(staves, len(ids))
        parsed = {p: [arbiter.parse_cell(c.get(p, "")) for c in cells] for p in ids}
        rhythms = [[[e[2] for e in (c or arbiter.Cell([], [])).events] for c in parsed[p]] for p in ids]
        on = arbiter.assign_staves(staves, rhythms) if staves and lines else [None] * len(ids)
        for pi, (p, w) in enumerate(zip(ids, on)):
            staff = staves[w] if w is not None else None
            if staff and len(staff.measures) != len(lines):
                staff = arbiter.resegment(staff, parsed[p])
            for li, cell in enumerate(parsed[p]):
                seen = staff.measures[li] if staff else []
                cells_of.append((at + li, pi, number(lines[li]), cell, seen, arbiter.parse_cell(before[li].get(p, "")), keys[li],
                                 (u["unit"], p)))
                if cell and seen and arbiter.same_shape(cell, seen):
                    pairs[p] += [min(arbiter._num(s, o) for s, o in ps) - e.steps()[0]
                                 for (_, rest, _, ps), e in zip(cell.events, seen) if not rest]
                    found.append(((u["unit"], p), cell, seen))
        at += len(lines)
    shift = arbiter.octave_shifts(pairs)
    # a whole system read under another clef: the same distance everywhere
    moved: dict[tuple, int] = {}
    for where in {f[0] for f in found}:
        d = [min(arbiter._num(s, o) for s, o in ps) - e.steps()[0] - 7 * shift[where[1]]
             for k, cell, seen in found if k == where for (_, rest, _, ps), e in zip(cell.events, seen) if not rest]
        common = max(set(d), key=d.count) if d else 0
        if common and len(d) >= 4 and d.count(common) >= 0.6 * len(d):
            moved[where] = common
    out = []
    for at, pi, nr, cell, seen, first_cell, k, where in cells_of:
        ours = _of_cell(cell, k)
        if ours is None or (nr, pi) not in marked:
            continue
        others = [_of_homr(seen, 7 * shift[where[1]] + moved.get(where, 0))] if seen and not moved.get(where) else []
        others += [r] if (r := _of_cell(first_cell, k)) else []
        known = [ours]
        for r in others:
            if r not in known and any(p for _, p in r) and _long(r) == _long(ours) is not None:
                known.append(r)
                out.append({"measure": at, "part": pi, "notes": r})
    return out
