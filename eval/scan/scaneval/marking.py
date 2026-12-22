"""Accuracy with regard to the spots a method marks as uncertain.

The goal is "no wrong note, or an honestly marked one". That needs two numbers per run:
how accurate the output is outside the marked spots, and how much of the piece is marked
(marking everything would trivially satisfy the first)."""
from __future__ import annotations

import re
from collections import Counter

from .evaluate import Result
from .events import ScoreEv


def _mnum(x) -> int | None:
    m = re.match(r"\d+", str(x)) if x is not None else None
    return int(m.group()) if m else None


def marked_metrics(gt: ScoreEv, pred: ScoreEv, result: Result, spots: list[dict]) -> dict:
    """spots: [{"first": int, "last": int, "part": prediction part index or None (all parts)}], in
    the PREDICTION's measure numbers. A GT note counts as marked if the prediction measure aligned
    to its measure (result.alignment) lies in a spot; a GT measure the prediction lacks is unmarked
    (nothing was there to mark). Every note error of the evaluation is booked on one side:
    errors_marked + errors_unmarked == the evaluation's note errors ("consistent")."""
    marked: set[tuple[int, int]] = set()  # (prediction part index, prediction measure number)
    layout = getattr(result, "pred_layout", None)  # divided voices split into lines: a spot covers all lines of its part
    for s in spots:
        parts = (range(len(pred.parts)) if s.get("part") is None else
                 [i for i, (orig, _) in enumerate(layout) if orig == s["part"]] if layout else [s["part"]])
        for pj in parts:
            for m in range(int(s["first"]), int(s["last"]) + 1):
                marked.add((pj, m))
    notes = {True: 0, False: 0}
    pred_of: dict[tuple[int, int | None], bool] = {}  # (gt part, gt measure number) -> marked?
    for gi, (pj, pairs) in result.alignment.items():
        count = Counter()
        for m in gt.parts[gi].measures:
            count[m.number] += len(m.pitched())
        for gnum, pnum in pairs:
            if gnum is None:
                continue
            is_m = pj is not None and pnum is not None and (pj, _mnum(pnum)) in marked
            pred_of[(gi, _mnum(gnum))] = is_m
            notes[is_m] += count[gnum]
    errs = {True: 0, False: 0}
    for e in result.errors:
        gi = e.part_index
        pj = result.alignment[gi][0] if gi in result.alignment else None
        if e.kind in ("pitch", "duration", "missing", "extra"):
            if e.pred_measure is not None and pj is not None:
                errs[(pj, _mnum(e.pred_measure)) in marked] += 1
            else:
                errs[pred_of.get((gi, _mnum(e.gt_measure)), False)] += 1
        elif e.kind == "measure_missing":  # a whole GT measure absent: all its notes are errors, unmarked
            errs[False] += int(re.match(r"\d+", e.gt).group()) if re.match(r"\d+", e.gt) else 0
        elif e.kind == "measure_extra":
            n = int(re.match(r"\d+", e.pred).group()) if re.match(r"\d+", e.pred) else 0
            errs[pj is not None and (pj, _mnum(e.pred_measure)) in marked] += n
    total = notes[True] + notes[False]
    acc = lambda k: max(0.0, 1 - errs[k] / notes[k]) if notes[k] else None
    return {"marked_share": notes[True] / total if total else 0.0, "accuracy_unmarked": acc(False),
            "accuracy_marked": acc(True), "notes_marked": notes[True], "notes_unmarked": notes[False],
            "errors_marked": errs[True], "errors_unmarked": errs[False],
            "consistent": errs[True] + errs[False] == result.counts.note_errors}
