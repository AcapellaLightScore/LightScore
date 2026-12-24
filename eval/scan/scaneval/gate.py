"""Photo gate: is a photographed page good enough to read, judged before any model call?

Played through on 66 pages of the dev pieces (experiments/2026-12-13_gate): two measures predict
note errors, how large the staves are in the image and how blurred the staff lines are. The pages
below these thresholds (all of them shots with two pages on one photo) carried 62 % of all errors;
re-photographed one page per photo, I Sing You Sing went from 87 % to 100 % and Butterfly from
98 % to 99.9 %. Tilt, perspective and waves are NOT reasons to reject: the straightening handles
them, and a rule on them would have turned away mostly pages that read fine.

    check(gray) -> {"ok": bool, "reasons": [...], "message": str, measures...}
"""
from __future__ import annotations

import numpy as np

from . import staffwarp as sw

VERSION = "gate-v1"  # raise with the measures or thresholds: cached verdicts are then taken afresh
MIN_SPACE_PX = 12.0   # staff space in px; one page per photo of a 12 MP camera gives 13-25, two pages ~10
MAX_LINE_WIDTH = 0.36  # dark width of a staff line / staff space; sharp print 0.19-0.34, blurred 0.4-0.5

MESSAGES = {
    "too_small": "The notes are too small in the photo. Please photograph one page per photo and move closer.",
    "blurred": "The photo is blurred. Please hold the phone still, tap to focus on the notes and try again.",
    "no_staves": "No staves were found in the photo. Please photograph the sheet upright, with the whole page visible.",
}


def measures(gray: np.ndarray) -> dict:
    """Image measures of one photo, without any model: staves found, staff space in px, relative
    width of the staff lines (blur), share of strips in which the five lines are clearly seen."""
    out: dict = {"width_px": int(gray.shape[1]), "staves": 0}
    try:
        staves, s0, xs, p = sw._trace(gray)
    except Exception:
        return out
    out["staves"] = len(staves)
    if not staves:
        return out
    out["staff_space_px"] = round(float(np.median([np.median(t.ss) for t in staves])), 1)
    clear = []
    for t in staves:
        for i, x in enumerate(xs):
            if not (t.xs[0] <= x <= t.xs[-1]):
                continue
            y, sp = int(round(float(t.y(x)))), float(t.s(x))
            lo, hi = max(0, y - 3), min(p.shape[1], y + 4)
            if hi > lo:
                clear.append(max(float(sw._comb(p[i], f * sp)[lo:hi].max()) for f in (0.94, 1.0, 1.06)) >= 0.45)
    out["clear_strips"] = round(float(np.mean(clear)), 2) if clear else 0.0
    widths = []
    for t in staves[:: max(1, len(staves) // 6)]:
        for x in np.linspace(t.x0 + 0.2 * (t.x1 - t.x0), t.x1 - 0.2 * (t.x1 - t.x0), 9).astype(int):
            y, sp = int(round(float(t.y(x)))), float(t.s(x))
            col = gray[max(0, y - int(0.5 * sp)):y + int(0.5 * sp) + 1, max(0, x - 6):x + 7].astype(np.float32).mean(axis=1)
            if len(col) >= 5 and col.max() - col.min() >= 25:
                widths.append(float((col < (col.max() + col.min()) / 2).sum()) / sp)
    out["line_width_rel"] = round(float(np.median(widths)), 2) if widths else None
    return out


def check(gray: np.ndarray) -> dict:
    m = measures(gray)
    reasons = []
    if not m["staves"]:
        reasons.append("no_staves")
    else:
        if m["staff_space_px"] < MIN_SPACE_PX:
            reasons.append("too_small")
        if m.get("line_width_rel") is not None and m["line_width_rel"] > MAX_LINE_WIDTH:
            reasons.append("blurred")
    return {"ok": not reasons, "reasons": reasons, "message": " ".join(MESSAGES[r] for r in reasons), **m}
