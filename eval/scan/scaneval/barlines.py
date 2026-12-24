"""The barlines of a system, from the ink and from what was read.

    find(page, staves, n, windows, notes) -> [(x, lean)] * (n + 1) | None

A barline and the stems of a chord that all voices sing look alike: a dark column in every staff. What tells them apart
is the reading: it says which notes stand in which measure. So every way to choose n - 1 of the dark columns is
weighed by how dark they are, whether they lie where the second reader saw a gap between two measures, and above all
by how many of a measure's note heads are found, at their height and in their order, between its two borders.

page: grey picture; staves: staffwarp's traces, top to bottom; windows: per inner border the stretches (last note
before it, first note after it) of the second reader; notes: per staff None or, per measure, None or its events
(rest?, [heights in staff spaces below the middle line], open head?). x is the column at the system's middle height,
lean the columns per row there. Checked 2026-12-24 on 445 systems of the development pieces: 58 differ from the search
by darkness alone (places._borders); looked at one by one, the earlier one stood on a stem or a time signature in nearly all.
"""

from __future__ import annotations

import cv2
import numpy as np

U = 8  # pixels per staff space in the flat strips
REACH = 7.5  # staff spaces above and below the middle line
_COMB = (-2, -1, 0, 1, 2)


def _head(filled: bool) -> np.ndarray:
    t = np.zeros((13, 17), np.float32)
    cv2.ellipse(t, (8, 6), (5, 3), -22, 0, 360, 1, -1)
    if not filled:
        cv2.ellipse(t, (8, 6), (3, 1), -30, 0, 360, 0, -1)
    return cv2.GaussianBlur(t, (0, 0), 0.7)


_HEADS = {True: _head(True), False: _head(False)}


def _flat(page: np.ndarray, q, step: float) -> tuple[np.ndarray, np.ndarray]:
    """One staff laid flat, its middle line in the middle; the page's column of every column."""
    at = np.arange(0, page.shape[1], step, dtype=np.float32)
    some = at[::8]
    y = np.interp(at, some, [float(q.y(min(max(x, q.x0), q.x1))) for x in some])
    s = np.interp(at, some, [float(q.s(min(max(x, q.x0), q.x1))) for x in some])
    r = np.arange(-REACH, REACH, 1 / U, dtype=np.float32)
    strip = cv2.remap(page, np.tile(at, (len(r), 1)), (y[None] + r[:, None] * s[None]).astype(np.float32),
                      cv2.INTER_AREA, borderMode=cv2.BORDER_REPLICATE)
    return strip.astype(np.float32), at


def _dark(strip: np.ndarray) -> np.ndarray:
    d = np.clip(cv2.GaussianBlur(strip, (0, 0), 10) - strip, 0, None)
    return np.clip(d / (np.percentile(d, 97) + 6), 0, 1)


def _heads(dark: np.ndarray) -> dict[bool, np.ndarray]:
    """How much every place looks like a filled / an open note head, 0..1."""
    p = cv2.copyMakeBorder(dark, 6, 6, 8, 8, cv2.BORDER_CONSTANT)
    return {k: np.clip(cv2.matchTemplate(p, t, cv2.TM_CCOEFF_NORMED) - 0.25, 0, 1) / 0.6 for k, t in _HEADS.items()}


def _extent(strip: np.ndarray, step: float, q) -> tuple[float, float]:
    """Where the five lines begin and end: dark on the lines and light between them, however strong."""
    b = cv2.blur(strip, (int(2.5 * U), 1))
    lo, hi = int((REACH - 2.6) * U), int((REACH + 2.6) * U)
    band = (b - cv2.blur(b, (1, 2 * U + 1)))[lo:hi]
    comb = np.cos(2 * np.pi * (np.arange(lo, hi) / U - REACH))
    on = -(band * comb[:, None]).sum(0) / np.sqrt((band ** 2).sum(0) * (comb ** 2).sum() + 60) > 0.35
    k = int(4 * U)
    run = np.flatnonzero(np.convolve(on.astype(float), np.ones(k) / k, "same") > 0.75)
    if not len(run):
        return float(q.x0), float(q.x1)
    i = max(0, run[0] - int(2.5 * U))
    j = min(len(on), run[-1] + int(2.5 * U))
    a = i + int(np.argmax(on[i:run[0] + U]))
    e = j - 1 - int(np.argmax(on[max(0, run[-1] - U):j][::-1]))
    return a * step, e * step


def _lean(x: np.ndarray, rows: np.ndarray) -> float:
    v = [(x[j] - x[i]) / (rows[j] - rows[i]) for i in range(len(rows)) for j in range(i + 1, len(rows))]
    return float(np.clip(np.median(v), -0.25, 0.25)) if v else 0.0


def _peaks(c: np.ndarray, least: float, apart: float, most: int) -> list[int]:
    out: list[int] = []
    for x in np.argsort(-c):
        if c[x] < least or len(out) >= most:
            break
        if all(abs(x - q) > apart for q in out):
            out.append(int(x))
    return sorted(out)


def _event_scores(heads: dict[bool, np.ndarray], events) -> list[np.ndarray | None]:
    """Per event how well a head of its height(s) stands at every column; None for a rest."""
    out = []
    for rest, heights, opened in events:
        seen = []
        for y in [] if rest else heights:
            r = int(round((REACH + y) * U))
            if 2 <= r < heads[True].shape[0] - 3:
                seen.append(np.maximum(heads[not opened][r - 2:r + 3].max(0), 0.7 * heads[opened][r - 2:r + 3].max(0)))
        out.append(np.mean(seen, 0) if seen else None)
    return out


def _in_order(scores: list[np.ndarray | None], a: int) -> np.ndarray:
    """The best sum for all events, one after the other from column a on, up to every column."""
    gap, best = U, np.zeros(len(next(s for s in scores if s is not None)) - a)
    for k, s in enumerate(scores):
        if k:
            best = np.concatenate([np.full(min(gap, len(best)), -1e3), best[:-gap]])
        best = np.maximum.accumulate(best if s is None else best + s[a:])
    return best


def find(page: np.ndarray, staves: list, n: int, windows: list, notes: list, bars: tuple) -> list[tuple[float, float]] | None:
    """bars: per staff its height and how much of a barline every column looks like (places._bars)."""
    if not any(ev and any(not e[0] for e in ev) for st in notes if st for ev in st):
        return None
    rows, prof = np.array(bars[0], float), bars[1]
    w, mid, cols = page.shape[1], (rows[0] + rows[-1]) / 2, np.arange(page.shape[1])
    sp = float(np.median([np.median(q.ss) for q in staves]))
    step = sp / U
    strips = [_flat(page, q, step) for q in staves]
    dark = [_dark(s) for s, _ in strips]
    ends = np.array([_extent(s, step, q) for (s, _), q in zip(strips, staves)])

    def outer(k: int, lean: float) -> float:
        return float(np.median(ends[:, k] - lean * (rows - mid)))

    leans = [_lean(ends[:, 0], rows), _lean(ends[:, 1], rows)]
    left, right = outer(0, leans[0]), outer(1, leans[1])
    tilt = np.interp(cols, [left, max(right, left + 1)], leans)  # it changes from left to right on a photo

    def across(maps, turns) -> tuple[np.ndarray, np.ndarray]:
        v = np.array([np.mean([np.interp(cols + (tilt + d) * (y - mid), cols, p, left=0, right=0)
                               for y, p in zip(rows, maps)], 0) - 0.6 * abs(d) for d in turns])
        return v.max(0), tilt + np.array(turns)[v.argmax(0)]

    if len(staves) > 1:  # the clear barlines say best how the system leans
        c, lean = across([cv2.blur(np.asarray(p, np.float32)[None], (3, 1))[0] for p in prof], [k * 0.02 for k in range(-12, 13)])
        at = np.array(_peaks(c, 0.7, 1.5 * sp, 40), int)
        pairs = [(lean[p] - lean[q]) / (p - q) for i, p in enumerate(at) for q in at[:i] if p - q > 8 * sp]
        if pairs:
            k = float(np.median(pairs))
            line = np.clip(k * cols + float(np.median(lean[at] - k * at)), -0.3, 0.3)
            if np.abs(line[at] - lean[at]).mean() <= np.abs(tilt[at] - lean[at]).mean() + 0.01:
                tilt = line
        left, right = (outer(k, float(np.interp(x, cols, tilt))) for k, x in enumerate((left, right)))
    near = (0, -0.02, 0.02, -0.04, 0.04, -0.06, 0.06) if len(staves) > 1 else (0,)
    c, lean = across(prof, near)
    dots = _peaks(c, 0.4, 0.8 * sp, 200)

    def snap(x: float, last: bool) -> float:  # the outer barline, rather inside the lines' end than beyond it
        got = [(c[q] - (0.05 if (q < x) == last else 0.12) * abs(q - x) / sp, q) for q in dots if abs(q - x) < 7 * sp]
        return float(max(got)[1]) if got and max(got)[0] > 0.1 else x

    left, right = snap(left, False), snap(right, True)
    cand = {float(q): float(c[q]) for q in dots if left + 3.5 * sp < q < right - 3 * sp}

    def add(x: float, worth: float, apart: float) -> None:
        if left + 3.5 * sp < x < right - 3 * sp and all(abs(x - q) > apart * sp for q in cand):
            cand[x] = worth

    # a pen stroke along a barline: too thick for one, yet dark from top to bottom in every staff
    a, b = int((REACH - 1.8) * U), int((REACH + 1.8) * U)
    solid, _ = across([np.interp(cols, at, cv2.blur(d[a:b], (3, 1)).mean(0)) for d, (_, at) in zip(dark, strips)], near)
    thick = np.flatnonzero(solid > 0.62)
    for run in np.split(thick, np.flatnonzero(np.diff(thick) > 2) + 1) if len(thick) else []:
        for x, worth in ((run.mean(), 0.4), (run[0], 0.35), (run[-1], 0.35)):
            add(float(x), worth, 0.6)
    for got in windows or []:  # nothing dark where the second reader saw a gap: a barline too faint to see
        if got:
            add(float(np.median([(p + 2 * q) / 3 for p, q in got])), -0.1, 1.2)
    xs = np.array([left, *sorted(cand), right])
    worth = np.array([0.0, *[cand[x] for x in sorted(cand)], 0.0])
    m = len(xs)

    fits = np.zeros((n, m, m))  # measure, its left border, its right border: how many of its notes stand there
    for st, y, d in zip(notes, rows, dark):
        if not st:
            continue
        heads = _heads(d)
        here = (xs + np.interp(xs, cols, tilt) * (y - mid)) / step
        for k, ev in enumerate(st):
            if not ev or all(e[0] for e in ev):
                continue
            scores = _event_scores(heads, ev)
            if all(s is None for s in scores):
                continue
            for i in range(m - 1):
                a = max(0, int(here[i] + (9 if i == 0 else 0.8) * U))  # clef and key at the start of the system
                if a >= heads[True].shape[1] - 4:
                    continue
                best = _in_order(scores, a)
                j = (here - 0.95 * U).astype(int) - a  # further than the stem at a head's own side
                ok = (j >= 0) & (np.arange(m) > i)
                fits[k, i, ok] += np.maximum(best[np.minimum(j[ok], len(best) - 1)], -2)

    best = {0: (0.0, [0])}
    for k in range(n):
        got = windows[k] if windows and k < n - 1 else []
        now = {}
        for j in [m - 1] if k == n - 1 else range(1, m - 1):
            own = 0.0 if k == n - 1 else 1.5 * worth[j]
            if got:
                own += float(np.mean([p - 0.6 * sp <= xs[j] <= q + 0.6 * sp for p, q in got]))
            ways = [(v + fits[k, i, j] + own, [*path, j]) for i, (v, path) in best.items() if i < j and xs[j] - xs[i] > 3.5 * sp]
            if ways:
                now[j] = max(ways, key=lambda q: q[0])
        best = now
    if m - 1 not in best:
        return None
    path = best[m - 1][1]
    return [(float(xs[j]), float(np.interp(xs[j], cols, tilt if j in (0, m - 1) else lean))) for j in path]
