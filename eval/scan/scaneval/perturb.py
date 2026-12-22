"""Inject known errors into an event-level score, with the exact error counts
the evaluator must report. Used for self-tests, and later handy for checking
that a metric change does not silently move numbers."""

from __future__ import annotations

import copy
import random
from collections import Counter
from dataclasses import dataclass, replace
from fractions import Fraction

from .events import MeasureEv, NoteEv, ScoreEv

KINDS = ("pitch", "duration", "delete", "insert", "lyric", "drop_measure", "dup_measure")


@dataclass
class Expected:
    note_errors: int = 0
    pitch: int = 0
    duration: int = 0
    missing: int = 0
    extra: int = 0
    lyric_errors: int = 0
    measures_missing: int = 0
    measures_extra: int = 0


def _unique_at(m: MeasureEv, n: NoteEv, key) -> bool:
    return Counter(key(x) for x in m.pitched())[key(n)] == 1


def perturb(score: ScoreEv, plan: dict[str, int], seed: int = 0) -> tuple[ScoreEv, Expected]:
    """Each perturbation hits a different measure, away from the score edges,
    so the expected counts are unambiguous."""
    rng = random.Random(seed)
    s = copy.deepcopy(score)
    exp = Expected()
    used: set[tuple[int, int]] = set()
    structural: list[tuple[str, int, int]] = []

    def pick(pred) -> tuple[int, int, MeasureEv, NoteEv] | None:
        cands = []
        for pi, part in enumerate(s.parts):
            for mi, m in enumerate(part.measures[2:-2], start=2):
                if (pi, mi) in used or (pi, mi - 1) in used or (pi, mi + 1) in used:
                    continue
                for n in m.pitched():
                    if not n.grace and pred(m, n):
                        cands.append((pi, mi, m, n))
        if not cands:
            return None
        c = rng.choice(cands)
        used.add((c[0], c[1]))
        return c

    for kind, k in plan.items():
        for _ in range(k):
            if kind == "pitch":
                c = pick(lambda m, n: _unique_at(m, n, lambda x: (x.offset, x.duration))
                         and all(x.midi != n.midi + 1 for x in m.pitched() if x.offset == n.offset))
                if not c:
                    continue
                _, _, m, n = c
                m.notes[m.notes.index(n)] = replace(n, midi=n.midi + 1, spelling=f"pert{n.midi + 1}")
                exp.pitch += 1
            elif kind == "duration":
                c = pick(lambda m, n: _unique_at(m, n, lambda x: (x.offset, x.midi)))
                if not c:
                    continue
                _, _, m, n = c
                m.notes[m.notes.index(n)] = replace(n, duration=n.duration + Fraction(1, 4))
                exp.duration += 1
            elif kind == "delete":
                c = pick(lambda m, n: not n.tie)
                if not c:
                    continue
                _, _, m, n = c
                m.notes.remove(n)
                exp.missing += 1
                if n.lyric:
                    exp.lyric_errors += 1
            elif kind == "insert":
                c = pick(lambda m, n: True)
                if not c:
                    continue
                _, _, m, n = c
                # a note no GT note can be paired with: odd onset & duration
                m.notes.append(NoteEv(n.offset + Fraction(1, 7), 127, "G9", Fraction(1, 7), "", ""))
                exp.extra += 1
            elif kind == "lyric":
                c = pick(lambda m, n: bool(n.lyric))
                if not c:
                    continue
                _, _, m, n = c
                m.notes[m.notes.index(n)] = replace(n, lyric=n.lyric + "x")
                exp.lyric_errors += 1
            elif kind in ("drop_measure", "dup_measure"):
                # not one half of a measure written in two pieces ("4", "4b"): the evaluation
                # compares those as one measure, so dropping a half is not a whole missing measure
                nos = {m.number for part in s.parts for m in part.measures}
                c = pick(lambda m, n: not m.number.endswith("b") and f"{m.number}b" not in nos)
                if not c:
                    continue
                structural.append((kind, c[0], c[1]))

    # apply structural edits last, highest index first so indices stay valid
    for kind, pi, mi in sorted(structural, key=lambda t: -t[2]):
        part = s.parts[pi]
        m = part.measures[mi]
        notes = len(m.pitched())
        if kind == "drop_measure":
            if m.time_sig or m.key_sig is not None:
                continue  # would also create a signature error; keep test exact
            del part.measures[mi]
            exp.measures_missing += 1
            exp.missing += notes
            exp.lyric_errors += sum(1 for n in m.pitched() if n.lyric)
        else:
            dup = copy.deepcopy(m)
            dup.time_sig, dup.key_sig = None, None
            part.measures.insert(mi + 1, dup)
            exp.measures_extra += 1
            exp.extra += notes
    exp.note_errors = exp.pitch + exp.duration + exp.missing + exp.extra
    return s, exp
