"""Prototype: straighten every staff along its own five lines.

Phone photos of sheet music are curved and perspective-distorted, and the transcription model
then mis-registers the staff grid by one step for whole measures. The staff lines themselves are
the reference: trace them locally (a 30 px wide column strip is straight even on a badly curved
page), fit a smooth centre line y(x) and staff space s(x) per staff, and resample each staff into
a strip in which the five lines are horizontal and exactly SPACE px apart.

No model calls. Usage:
    python -m scaneval.staffwarp <page.png> <outdir>      # overlay + one strip per staff
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import cv2
from functools import lru_cache

import numpy as np

VERSION = "staffwarp-v7"  # v7: last resort for a system that does not straighten: perspective undone, sharpened, missing staves from the page layout; faint lines drawn in; v6: track pieces of one staff joined across folds; straighten(): third stage + polish pass; quality(): looks at the image along the trace (lines beside it, line slip), cover second opinion, knows SPACE; v5: _refine: best path through the comb response, follows short waves; v4: straighten(): coarse surface, then slices, only where needed; v3: line mask keeps slanted lines (wavy photos), duplicate tracks merged
STRIP = 32  # px width of the column strips in which lines are assumed straight
SPACE = 48  # px staff space in the rectified output
ABOVE, BELOW = 7.0, 9.0  # staff spaces kept above / below the middle line (ledger lines, lyrics)
# Staff space searched per strip, relative to the page's global estimate. Perspective shrinks the
# staves at the far end of a photographed page well below the global value: with 0.88..1.13 the
# top staff of a page was never even a candidate (5 of 41 system images lost a staff, 1 with this).
SPACE_RANGE = (0.60, 1.30, 0.03)
WAVE_RESPONSE = 0.45  # comb response from which a strip off the smooth course counts as a real wave
MASK_C = 12  # adaptive threshold offset of the line mask
LINK_GAP = 6  # strips a track may skip (creases, shadows)
MIN_TRACK = 0.35  # a track must cover this share of the strips


@dataclass
class StaffTrace:
    xs: np.ndarray  # strip centres across the staff's extent
    ys: np.ndarray  # smoothed middle-line y at xs
    ss: np.ndarray  # smoothed staff space at xs
    found: np.ndarray  # per strip: lines actually detected there (False = interpolated)
    x0: int
    x1: int
    guided: bool = False  # found only by the guided search around a hint (trace_staves(hints=...))
    slip: float = 0.0  # a second track of this staff ran this many staff spaces beside it and was dropped

    def y(self, x):
        return np.interp(x, self.xs, self.ys)

    def s(self, x):
        return np.interp(x, self.xs, self.ss)

    @property
    def bend(self) -> float:
        """How far the staff departs from a straight line, in staff spaces (peak to peak)."""
        return float(np.ptp(self.ys - np.polyval(np.polyfit(self.xs, self.ys, 1), self.xs)) / np.median(self.ss))


def _smooth(v: np.ndarray, k: int = 5) -> np.ndarray:
    """Running median (kills single-strip outliers) followed by a short moving average."""
    pad = np.pad(v, k // 2, mode="edge")
    med = np.median(np.lib.stride_tricks.sliding_window_view(pad, k), axis=1)
    pad = np.pad(med, k // 2, mode="edge")
    return np.convolve(pad, np.ones(k) / k, mode="valid")


MASK_SLOPES = (-0.24, -0.16, -0.08, 0.0, 0.08, 0.16, 0.24)  # local line slopes the mask keeps


@lru_cache(maxsize=None)
def _line_kernel(slope: float, n: int = 25) -> np.ndarray:
    """A one-pixel line of n pixels' width at the given slope."""
    h = int(round(abs(slope) * (n - 1))) + 1
    k = np.zeros((h, n), np.uint8)
    for x in range(n):
        y = int(round(slope * x)) + (h - 1 if slope < 0 else 0)
        k[y, x] = 1
    return k


def _line_mask(gray: np.ndarray) -> np.ndarray:
    """Ink that belongs to long thin runs (staff lines, also beams and ties). Openings with line
    kernels at several slopes, so that staff lines on a curved or tilted photo survive: a purely
    horizontal opening loses them wherever the paper waves (Chilly p4s1, slopes of 10-15 %)."""
    b = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 51, MASK_C)
    out = None
    for sl in MASK_SLOPES:
        o = cv2.morphologyEx(b, cv2.MORPH_OPEN, _line_kernel(sl))
        out = o if out is None else cv2.max(out, o)
    return out


def _profiles(mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Row profile of every column strip: (strip centres, array [strip, y] in 0..1)."""
    h, w = mask.shape
    n = w // STRIP
    p = mask[:, : n * STRIP].reshape(h, n, STRIP).mean(axis=2).T / 255.0
    p = cv2.GaussianBlur(np.ascontiguousarray(p, dtype=np.float32), (7, 1), 1.2)  # blur along y
    return (np.arange(n) + 0.5) * STRIP, p


def _comb(p: np.ndarray, s: float) -> np.ndarray:
    """Five-line comb response for one strip profile: weakest of the five lines minus the ink
    between them. Requiring all five lines rejects lyrics, beams and single ledger lines."""
    y = np.arange(len(p), dtype=np.float32)
    at = lambda d: np.interp(y + d, y, p, left=0, right=0)
    lines = np.min([at(k * s) for k in (-2, -1, 0, 1, 2)], axis=0)
    gaps = np.mean([at((k + 0.5) * s) for k in (-2, -1, 0, 1)], axis=0)
    return lines - gaps


def _peaks(r: np.ndarray, min_dist: float, thr: float) -> list[int]:
    out = []
    for i in np.argsort(r)[::-1]:
        if r[i] < thr:
            break
        if all(abs(i - j) >= min_dist for j in out):
            out.append(int(i))
    return sorted(out)


def estimate_space(p: np.ndarray, lo: float = 8, hi: float = 45) -> float:
    """Global staff space: the comb spacing with the strongest total response."""
    sample = p[:: max(1, len(p) // 24)]
    cands = np.arange(lo, hi, 0.5)
    score = [sum(np.sort(_comb(row, s))[-8:].sum() for row in sample) for s in cands]
    s = cands[int(np.argmax(score))]
    fine = np.arange(s - 0.5, s + 0.5, 0.1)
    score = [sum(np.sort(_comb(row, f))[-8:].sum() for row in sample) for f in fine]
    return float(fine[int(np.argmax(score))])


def _finish(xs: np.ndarray, got: dict[int, tuple[float, float]], s0: float, guided: bool = False,
            p: np.ndarray | None = None) -> StaffTrace:
    """Per-strip (y, staff space) -> trace over the strips from the first to the last hit.

    Outliers are single strips that jump away from both neighbours (a beam or text fooled the
    comb). A run of strips that leaves the smooth course together is a real wave in the paper
    and is kept if the five lines are clearly seen there (p: strip profiles): rejecting
    everything 0.3 spaces off a 9-strip median, as before v5, flattened every short wave, and
    the trace then ran up to a full staff space beside the lines (Chilly p6s4, tenor)."""
    idx = np.array(sorted(got))
    full = np.arange(idx.min(), idx.max() + 1)
    ty = np.interp(full, idx, [got[i][0] for i in idx])
    ts = np.interp(full, idx, [got[i][1] for i in idx])
    smooth_ok = np.abs(ty - _smooth(ty, 9)) < 0.3 * s0
    if p is None:
        ok = smooth_ok
    else:
        pad = np.pad(ty, 1, mode="edge")
        spike = np.abs(ty - np.median(np.lib.stride_tricks.sliding_window_view(pad, 3), axis=1)) > 0.3 * s0
        strong = np.zeros(len(full), bool)
        for j, i in enumerate(full):
            if i in got:
                r = _comb(p[i], got[i][1])
                y = int(round(got[i][0]))
                strong[j] = 0 <= y < len(r) and r[max(0, y - 1):y + 2].max() >= WAVE_RESPONSE
        ok = ~spike & (smooth_ok | strong)
    if ok.sum() > 5:
        ty = np.interp(full, full[ok], ty[ok])
    return StaffTrace(xs[full], _smooth(ty, 3 if p is not None else 5), _smooth(ts, 9), np.isin(full, idx),
                      int(xs[full[0]] - STRIP / 2), int(xs[full[-1]] + STRIP / 2), guided)


def _refine(got: dict[int, tuple[float, float]], p: np.ndarray, s0: float) -> dict[int, tuple[float, float]]:
    """Precise course of one staff from its rough track. The track is built by linking per-strip
    hits and breaks or locks onto a false hit (beam, text) where the paper bends steeply; bridged
    straight, it then runs up to a staff space beside the real lines. Here the track only gives a
    corridor (+-2.5 staff spaces around it); inside, the path with the strongest five-line
    response overall that moves at most 0.8 staff spaces per strip is taken (dynamic programming),
    so a clear wave wins over a weak false hit and no strip can jump a line."""
    idx = np.array(sorted(got))
    full = np.arange(idx.min(), idx.max() + 1)
    cy = np.interp(full, idx, [got[i][0] for i in idx])
    cs = np.interp(full, idx, [got[i][1] for i in idx])
    half = int(2.5 * s0)
    offs = np.arange(-half, half + 1)
    n, h = len(offs), p.shape[1]
    resp = np.zeros((len(full), n), np.float32)
    for k, i in enumerate(full):
        r = np.max([_comb(p[i], f * cs[k]) for f in (0.94, 1.0, 1.06)], axis=0)
        yy = np.clip(np.rint(cy[k]).astype(int) + offs, 0, h - 1)
        resp[k] = np.clip(r[yy], 0, None)
    step = max(1, int(0.8 * s0))
    score = resp[0].astype(np.float64)
    back = []
    for k in range(1, len(full)):
        shift = int(round(cy[k] - cy[k - 1]))  # the corridor itself moves between strips
        best = np.full(n, -np.inf); arg = np.zeros(n, int)
        j = np.arange(n)
        for d in range(-step, step + 1):
            src_j = j + shift - d  # previous offset index that lands on j with a move of d px
            ok = (src_j >= 0) & (src_j < n)
            cand = np.full(n, -np.inf)
            cand[ok] = score[src_j[ok]] - 0.02 * abs(d)
            better = cand > best
            best[better] = cand[better]; arg[better] = src_j[better]
        back.append(arg)
        score = best + resp[k]
    j = int(np.argmax(score))
    path = [j]
    for arg in reversed(back):
        j = int(arg[j]); path.append(j)
    path.reverse()
    out = {}
    for k, i in enumerate(full):
        if resp[k][path[k]] >= 0.2:
            out[int(i)] = (float(np.rint(cy[k]) + offs[path[k]]), float(cs[k]))
    return out if len(out) >= 0.5 * len(got) else got


def _robust_poly(x, y, deg: int) -> np.ndarray:
    """Least squares that drops points far from the fit (three rounds)."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    keep = np.ones(len(x), bool)
    c = np.array([float(np.median(y))])
    for _ in range(3):
        c = np.polyfit(x[keep], y[keep], min(deg, max(0, int(keep.sum()) - 1)))
        r = np.abs(y - np.polyval(c, x))
        keep = r < max(3 * (float(np.median(r[keep])) + 1e-6), 1.0)
    return c


def _trace_near(xs: np.ndarray, p: np.ndarray, s0: float, pts: np.ndarray) -> StaffTrace | None:
    """Guided search for one staff the free search missed (smudged, blurred, weak print). `pts`
    are points known to lie on or near that staff, e.g. where another reader saw its notes; they
    only need to be right to about two staff spaces. The five-line comb is searched near them
    with any staff space, a line is fitted through the hits, and then weaker hits close to that
    line are accepted too."""
    lo_s, hi_s, step = SPACE_RANGE
    spaces = np.arange(lo_s * s0, hi_s * s0, step * s0)
    resp = np.stack([[_comb(row, s) for s in spaces] for row in p])  # [strip, staff space, y]
    h = resp.shape[2]
    c0 = _robust_poly(pts[:, 0], pts[:, 1], 2 if len(pts) >= 8 else 1 if len(pts) >= 3 else 0)
    hits = []
    for i, x in enumerate(xs):
        y0 = np.polyval(c0, x)
        lo, hi = max(0, int(y0 - 2.5 * s0)), min(h, int(y0 + 2.5 * s0) + 1)
        if hi - lo < 3:
            continue
        win = resp[i, :, lo:hi]
        k = np.unravel_index(int(np.argmax(win)), win.shape)
        if win[k] > 0.12:
            hits.append((x, lo + k[1], spaces[k[0]]))
    if len(hits) < 6:
        return None
    hx, hy, hs = np.array(hits).T
    cy, cs = _robust_poly(hx, hy, 2), _robust_poly(hx, hs, 1)
    got: dict[int, tuple[float, float]] = {}
    for i, x in enumerate(xs):
        y0, sf = float(np.polyval(cy, x)), float(np.polyval(cs, x))
        sel = np.where(np.abs(spaces - sf) <= 0.08 * sf)[0]
        lo, hi = max(0, int(y0 - 0.7 * sf)), min(h, int(y0 + 0.7 * sf) + 1)
        if hi - lo < 3 or len(sel) == 0:
            continue
        win = resp[i, sel, lo:hi]
        k = np.unravel_index(int(np.argmax(win)), win.shape)
        if win[k] > 0.06:
            got[i] = (float(lo + k[1]), float(spaces[sel[k[0]]]))
    if len(got) < 0.25 * len(xs):
        return None
    return _finish(xs, got, s0, guided=True, p=p)


def _link(p: np.ndarray, s0: float) -> list[list[tuple[int, float, float]]]:
    """Per strip the staff candidates (five-line comb peaks with a locally refined staff space),
    linked left to right into tracks of (strip, y, staff space); a track survives gaps of a few
    strips."""
    lo_s, hi_s, step = SPACE_RANGE
    cand: list[list[tuple[float, float]]] = []
    for row in p:
        best_r, best_s = None, None
        for s in np.arange(lo_s * s0, hi_s * s0, step * s0):
            r = _comb(row, s)
            if best_r is None:
                best_r, best_s = r, np.full(len(r), s)
            else:
                better = r > best_r
                best_r = np.where(better, r, best_r)
                best_s = np.where(better, s, best_s)
        cand.append([(float(y), float(best_s[y])) for y in _peaks(best_r, 5 * s0, 0.25)])
    tracks: list[list[tuple[int, float, float]]] = []
    for i, cs in enumerate(cand):
        for y, s in cs:
            near = [t for t in tracks if i - t[-1][0] <= LINK_GAP and abs(t[-1][1] - y) < 0.6 * s0 * max(1, (i - t[-1][0]) ** 0.5)]
            if near:
                min(near, key=lambda t: abs(t[-1][1] - y)).append((i, y, s))
            else:
                tracks.append([(i, y, s)])
    return tracks


CHAIN_GAP = 12  # strips a chain may bridge between two track pieces
CHAIN_DY = 3.0  # staff spaces between the end of one piece and the start of the next, at most
CHAIN_MIN = 0.06  # pieces shorter than this share of the strips (or 4 strips) are not joined


def _chain(tracks: list[list[tuple[int, float, float]]], n: int, s0: float) -> list[list[tuple[int, float, float]]]:
    """Join the track pieces of one staff. A fold or blot breaks the linking (a jump of more than
    0.6 staff spaces per strip, or some strips without a candidate); each piece then covers less
    than MIN_TRACK and the whole staff was lost, or only its longest piece survived and the rest
    was bridged flat (Chilly p2s1, p2s4, p4s1, p4s3, p4s4, p6s1). Piece B may follow piece A if it
    starts 1..CHAIN_GAP strips after A ends and within CHAIN_DY staff spaces of where A ends or
    of where A's last slope points; nearest pairs first. Staves are at least ~8 staff spaces
    apart, so a piece of the neighbouring staff does not qualify. Pieces that were not joined
    are returned unchanged."""
    ok = [len(t) >= max(4, CHAIN_MIN * n) for t in tracks]
    pairs = []
    for ia, a in enumerate(tracks):
        if not ok[ia]:
            continue
        tail = a[-5:]
        slope = np.polyfit([h[0] for h in tail], [h[1] for h in tail], 1)[0] if len(tail) > 2 else 0.0
        for ib, b in enumerate(tracks):
            gap = b[0][0] - a[-1][0]
            if ia == ib or not ok[ib] or not (1 <= gap <= CHAIN_GAP):
                continue
            d = min(abs(b[0][1] - a[-1][1]), abs(b[0][1] - (a[-1][1] + slope * gap)))
            if d < CHAIN_DY * s0:
                pairs.append((d, ia, ib))
    succ: dict[int, int] = {}
    pred: dict[int, int] = {}
    for _, ia, ib in sorted(pairs):
        if ia not in succ and ib not in pred:
            succ[ia], pred[ib] = ib, ia
    out = []
    for i, t in enumerate(tracks):
        if i in pred:
            continue
        c, j = list(t), i
        while j in succ:
            j = succ[j]
            c += tracks[j]
        out.append(c)
    return out


def trace_staves(gray: np.ndarray, hints: list[np.ndarray] | None = None) -> tuple[list[StaffTrace], float]:
    """Find every staff on the page and follow it from strip to strip.

    hints: optionally, per expected staff, an array of (x, y) points near it (two staff spaces
    off is fine). A hinted staff that the free search did not find is searched for again around
    its points (StaffTrace.guided is set on those). Without hints nothing changes."""
    staves, s0, _, _ = _trace(gray, hints)
    return staves, s0


def _trace(gray: np.ndarray, hints: list[np.ndarray] | None = None, chain: bool = True,
           space: float | None = None, known: float | None = None) -> tuple[list[StaffTrace], float, np.ndarray, np.ndarray]:
    """trace_staves plus the strip centres and profiles it worked on. chain=False: v5 behaviour
    (track pieces are not joined). space: the staff space, where the caller knows it; known: a
    staff space the image may have (that of rectified images), taken if the comb answers better
    at it than at the estimate."""
    xs, p = _profiles(_line_mask(gray))
    s0 = float(space) if space else estimate_space(p)
    if known and not space:
        # estimate_space searches up to 45 px only; a rectified image has SPACE = 48 px
        sample = p[:: max(1, len(p) // 24)]
        score = lambda sp: sum(np.sort(_comb(row, sp))[-8:].sum() for row in sample)
        if score(known) > score(s0):
            s0 = float(known)
    tracks = _link(p, s0)
    if chain:
        tracks = _chain(tracks, len(xs), s0)
    long = [t for t in tracks if len(t) >= MIN_TRACK * len(xs)]
    staves = []
    for t in long:
        got = {i: (y, s) for i, y, s in t}
        # extend the track to both sides with a guided, more tolerant search: predict the next
        # strip from the last few, accept a weaker comb response close to the prediction
        for step in (1, -1):
            i, misses = (max(got) if step > 0 else min(got)) + step, 0
            while 0 <= i < len(xs) and misses < 8:
                last = sorted(got)[-6:] if step > 0 else sorted(got)[:6]
                ly = np.array([got[j][0] for j in last])
                slope = np.polyfit(last, ly, 1)[0] if len(last) > 2 else 0.0
                near = last[-1] if step > 0 else last[0]
                pred, s = got[near][0] + slope * (i - near), float(np.median([got[j][1] for j in last]))
                r = _comb(p[i], s)
                lo, hi = max(0, int(pred - 0.4 * s)), min(len(r), int(pred + 0.4 * s) + 1)
                y = lo + int(np.argmax(r[lo:hi])) if hi > lo else 0
                if hi > lo and r[y] > 0.08:
                    got[i], misses = (float(y), s), 0
                else:
                    misses += 1
                i += step
        got = _refine(got, p, s0)
        staves.append(_finish(xs, got, s0, p=p))
    # the slanted mask kernels can let one staff yield two tracks a line apart: keep the better one
    staves.sort(key=lambda st: -int(st.found.sum()))
    kept: list[StaffTrace] = []
    for st in staves:
        dup = next((k for k in kept if abs(float(np.median(st.y(k.xs))) - float(np.median(k.ys))) < 3 * s0), None)
        if dup is None:
            kept.append(st)
            continue
        # a dropped track half a space to a space and a half beside the kept one is no harmless
        # double: the lines were followed one line off on part of the width (line slip)
        xo = dup.xs[(dup.xs >= st.xs[0]) & (dup.xs <= st.xs[-1])]
        if len(xo):
            d = float(np.median(np.abs(st.y(xo) - dup.y(xo)))) / s0
            if 0.5 <= d <= 1.5:
                dup.slip = max(dup.slip, round(d, 2))
    staves = sorted(kept, key=lambda st: float(np.median(st.ys)))
    for pts in hints or []:
        pts = np.asarray(pts, float).reshape(-1, 2)
        pts = pts[np.isfinite(pts).all(axis=1)]
        if len(pts) == 0:
            continue
        xm, ym = float(np.median(pts[:, 0])), float(np.median(pts[:, 1]))
        if any(abs(float(st.y(xm)) - ym) < 4 * s0 for st in staves):
            continue  # this staff was found
        st = _trace_near(xs, p, s0, pts)
        if st is not None and not any(abs(float(o.y(xm)) - float(st.y(xm))) < 3 * s0 for o in staves):
            staves.append(st)
    staves.sort(key=lambda st: float(np.median(st.ys)))
    return _fill_from_neighbours(staves, xs), s0, xs, p


def _fill_from_neighbours(staves: list[StaffTrace], xs: np.ndarray) -> list[StaffTrace]:
    """Staves of one page share its curvature. Where a staff could not be traced (stain, shadow,
    weak print) but others could, continue it with the shape of the nearest traced staves."""
    if len(staves) < 2:
        return staves
    lo, hi = min(st.xs[0] for st in staves), max(st.xs[-1] for st in staves)
    grid = xs[(xs >= lo) & (xs <= hi)]
    out = []
    for st in staves:
        ys, ss, found = np.interp(grid, st.xs, st.ys), np.interp(grid, st.xs, st.ss), np.zeros(len(grid), bool)
        inside = (grid >= st.xs[0]) & (grid <= st.xs[-1])
        found[inside] = np.interp(grid[inside], st.xs, st.found.astype(float)) > 0.5
        for side, edge in (("left", st.xs[0]), ("right", st.xs[-1])):
            miss = grid < edge if side == "left" else grid > edge
            if not miss.any():
                continue
            # neighbours that cover the missing part, nearest first; use up to two
            refs = sorted((o for o in staves if o is not st and (o.xs[0] <= grid[miss].min() + STRIP)
                           and (o.xs[-1] >= grid[miss].max() - STRIP)), key=lambda o: abs(o.y(edge) - st.y(edge)))[:2]
            if refs:
                w = np.array([1 / (abs(o.y(edge) - st.y(edge)) + 1) for o in refs])
                shift = sum(wi * (o.y(grid[miss]) - o.y(edge)) for wi, o in zip(w, refs)) / w.sum()
                ys[miss] = st.y(edge) + shift
        out.append(StaffTrace(grid, ys, ss, found, int(grid[0] - STRIP / 2), int(grid[-1] + STRIP / 2), st.guided, st.slip))
    return out


def rectify(gray: np.ndarray, st: StaffTrace, pad: int = 0, above: float = ABOVE, below: float = BELOW,
            x0: int | None = None, x1: int | None = None, scale: float | None = None) -> np.ndarray:
    """Resample one staff so that its lines are horizontal and SPACE px apart. `pad` extends the
    strip horizontally beyond the traced range; x0/x1/scale override the horizontal mapping (used
    to give all staves of a system the same x axis, so barlines stay vertically aligned)."""
    x0 = max(0, st.x0 - pad) if x0 is None else x0
    x1 = min(gray.shape[1], st.x1 + pad) if x1 is None else x1
    scale = scale or SPACE / float(np.median(st.ss))
    w, h = int((x1 - x0) * scale), int(round((above + below) * SPACE))
    src_x = x0 + np.arange(w, dtype=np.float32) / scale
    xc = np.clip(src_x, st.xs[0], st.xs[-1])  # hold the trace constant beyond its range
    v = (np.arange(h, dtype=np.float32) - above * SPACE) / SPACE  # staff spaces from the middle line
    map_y = st.y(xc)[None, :] + v[:, None] * st.s(xc)[None, :]
    map_x = np.repeat(src_x[None, :], h, axis=0)
    return cv2.remap(gray, map_x.astype(np.float32), map_y.astype(np.float32), cv2.INTER_CUBIC,
                     borderMode=cv2.BORDER_REPLICATE)


def rectify_system(gray: np.ndarray, staves: list[StaffTrace], pad: int = 3 * STRIP, split: float = 0.55) -> np.ndarray:
    """One straightened image of a whole system: the rectified strips of its staves stacked top
    to bottom on a common x axis. The cut between two staves lies at `split` of the way down
    (lyrics stay with the staff above, upper ledger lines with the staff below), so nothing is
    shown twice."""
    staves = sorted(staves, key=lambda st: float(np.median(st.ys)))
    x0 = max(0, min(st.x0 for st in staves) - pad)
    x1 = min(gray.shape[1], max(st.x1 for st in staves) + pad)
    scale = SPACE / float(np.median([np.median(st.ss) for st in staves]))
    xm = np.linspace(max(st.xs[0] for st in staves), min(st.xs[-1] for st in staves), 40)
    gaps = [float(np.median((b.y(xm) - a.y(xm)) / ((a.s(xm) + b.s(xm)) / 2))) for a, b in zip(staves, staves[1:])]
    strips = []
    for i, st in enumerate(staves):
        above = ABOVE if i == 0 else (1 - split) * gaps[i - 1]
        below = BELOW if i == len(staves) - 1 else split * gaps[i]
        strips.append(rectify(gray, st, above=above, below=below, x0=x0, x1=x1, scale=scale))
    return np.vstack(strips)


def surface(gray: np.ndarray, staves: list[StaffTrace]) -> np.ndarray:
    """Coarse page deformation as a smooth surface D (size of gray), input y = output y + D:
    per column, the displacements of the staves actually seen there are interpolated over their
    mean height (held beyond the outermost ones), then smoothed. Lets the tracer later find
    staves it lost in a strong wave or crease (they lie between ones it did find)."""
    h, w = gray.shape
    ref = [float(np.median(st.ys)) for st in staves]
    cols = np.arange(0, w, 16)
    D = np.full((h, len(cols)), np.nan, np.float32)
    yy = np.arange(h)
    for j, x in enumerate(cols):
        pts = []
        for st, r in zip(staves, ref):
            if st.xs[0] - 16 <= x <= st.xs[-1] + 16:
                i = int(np.argmin(np.abs(st.xs - x)))
                if st.found[max(0, i - 1):i + 2].any():
                    pts.append((r, float(st.y(x)) - r))
        if pts:
            pts.sort()
            D[:, j] = np.interp(yy, [p[0] for p in pts], [p[1] for p in pts])
    ok = ~np.isnan(D[0])
    if not ok.any():
        return np.zeros((h, w), np.float32)
    idx = np.arange(len(cols))
    D = np.stack([np.interp(idx, idx[ok], row[ok]) for row in D]).astype(np.float32)
    D = cv2.GaussianBlur(D, (0, 0), sigmaX=2, sigmaY=8)
    return cv2.resize(D, (w, h), interpolation=cv2.INTER_LINEAR)


def flatten(gray: np.ndarray, staves: list[StaffTrace]) -> np.ndarray:
    D = surface(gray, staves)
    h, w = gray.shape
    mx, my = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return cv2.remap(gray, mx, my + D, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def _mine(staves, t, b, n):
    m = 0.25 * (b - t) / max(1, n or 4)
    mine = [st for st in staves if t - m <= float(np.median(st.ys)) <= b + m]
    return mine if mine and (not n or len(mine) == n) else None


def _by_order(staves, systems: list[dict]) -> list[list] | None:
    """Staves assigned to the located systems by counting from the top, when the page has exactly
    as many traced staves as the systems need. The located bounds (fractions of the page height
    from an LLM call) are loose and, on a strongly slanted photo, overlap: by bounds a system then
    gets a staff too many and was not straightened at all (Hymn of Acxiom page 2, top two systems,
    180 of the piece's 194 errors)."""
    ns = [s.get("staves") for s in systems]
    if not ns or any(not n for n in ns) or sum(ns) != len(staves):
        return None
    st = sorted(staves, key=lambda x: float(np.median(x.ys)))
    out, k = [], 0
    for n in ns:
        out.append(st[k:k + n]); k += n
    return out


SEAM_LOG: list[float] = []  # rejected seams, in staff spaces (diagnostics)


def rectify_segments(gray: np.ndarray, t: float, b: float, n: int | None, k: int, overlap: float = 0.12,
                     max_seam: float = 0.4):
    """Straighten a system in k vertical slices, each traced on its own (a sharp kink spoils one
    smooth trace over the full width, not a trace over a third of it). The slices share scale
    and staff gaps, so they join into one image of the usual layout. None if a slice fails."""
    h, w = gray.shape
    pad = int(0.6 * (b - t) / max(1, n or 4))
    ct, cb = max(0, int(t) - pad), min(h, int(b) + pad)
    edges = np.linspace(0, w, k + 1).astype(int)
    parts = []
    for a, z in zip(edges, edges[1:]):
        ov = int(overlap * (z - a))
        sa, sz = max(0, a - ov), min(w, z + ov)
        try:
            st, _ = trace_staves(gray[ct:cb, sa:sz])
        except Exception:
            return None
        mine = _mine(st, t - ct, b - ct, n)
        if mine is None:
            return None
        parts.append((sa, a, z, sorted(mine, key=lambda x: float(np.median(x.ys)))))
    if len({len(ms) for *_, ms in parts}) != 1:
        return None  # (n unknown) the slices do not agree on the number of staves
    # seams: in the overlap, neighbouring slices must put every staff at the same height. A
    # slice locked one line off looks seamless (lines continue) but shifts all its notes.
    for (sa1, a1, z1, m1), (sa2, a2, z2, m2) in zip(parts, parts[1:]):
        hi = min(w, z1 + int(overlap * (z1 - a1)))
        xs = np.linspace(sa2 + 0.2 * (hi - sa2), hi - 0.2 * (hi - sa2), 7)  # inside both slices
        for st1, st2 in zip(m1, m2):
            d = np.abs(st1.y(xs - sa1) - st2.y(xs - sa2))
            if float(np.max(d)) > max_seam * float(np.median(st1.ss)):
                SEAM_LOG.append(float(np.max(d)) / float(np.median(st1.ss)))
                return None
    allst = [st for *_, ms in parts for st in ms]
    scale = SPACE / float(np.median([np.median(st.ss) for st in allst]))
    nst = len(parts[0][3])
    gaps = []
    for i in range(nst - 1):
        g = []
        for *_, ms in parts:
            a_, b_ = ms[i], ms[i + 1]
            xm = np.linspace(max(a_.xs[0], b_.xs[0]), min(a_.xs[-1], b_.xs[-1]), 20)
            g.append(float(np.median((b_.y(xm) - a_.y(xm)) / ((a_.s(xm) + b_.s(xm)) / 2))))
        gaps.append(float(np.median(g)))
    split = 0.55
    cols = []
    for sa, a, z, ms in parts:
        sub = gray[ct:cb, sa:]
        strips = []
        for i, st in enumerate(ms):
            above = ABOVE if i == 0 else (1 - split) * gaps[i - 1]
            below = BELOW if i == nst - 1 else split * gaps[i]
            strips.append(rectify(sub, st, above=above, below=below, x0=a - sa, x1=z - sa, scale=scale))
        cols.append(np.vstack(strips))
    hgt = min(c.shape[0] for c in cols)
    return np.hstack([c[:hgt] for c in cols])


def straighten(gray: np.ndarray, systems: list[dict], staves: list[StaffTrace] | None = None) -> list[tuple]:
    """Best straightened image per located system (dicts with top/bottom as fractions, staves):
    one stage (trace + rectify) where that gives a normal image; else two stages (coarse surface,
    then trace again); else three stages (the flattened page flattened once more with its own,
    better traces); else the flattened system in 2, then 3 slices; else a polish pass over the
    candidates so far (how ends in " + polish"). An image that is normal only just is polished
    too. Returns per system (image or None, how, quality); when nothing is normal, the first
    image that exists is kept."""
    h = gray.shape[0]
    if staves is None:
        staves, _ = trace_staves(gray)
    flat = flat_st = flat2 = flat2_st = None
    out = []
    order: dict[int, list | None] = {}
    persp: dict = {}

    def pick(key: int, traced, si: int, t, b, n):
        if key not in order:
            order[key] = _by_order(traced, systems)
        return _mine(traced, t, b, n) or (order[key][si] if order[key] else None)

    for si, s in enumerate(systems):
        t, b, n = s["top"] * h, s["bottom"] * h, s.get("staves")
        cands = []  # (image, how, quality, traces the check found on the image)

        def add(img, how):
            q, tr = _quality(img, n)
            cands.append((img, how, q, tr))
            return q["ok"]

        mine = pick(0, staves, si, t, b, n)
        done = bool(mine) and add(rectify_system(gray, mine), "one-stage")
        if not done:
            if flat is None:
                flat = flatten(gray, staves)
                flat_st, _ = trace_staves(flat)
            mine = pick(1, flat_st, si, t, b, n)
            done = bool(mine) and add(rectify_system(flat, mine), "two-stage")
        if not done:
            # after stage two more staves are traced correctly, so a second surface is better
            if flat2 is None:
                flat2 = flatten(flat, flat_st)
                flat2_st, _ = trace_staves(flat2)
            mine = pick(2, flat2_st, si, t, b, n)
            done = bool(mine) and add(rectify_system(flat2, mine), "three-stage")
        for k in (2, 3):
            if done:
                break
            img = rectify_segments(flat, t, b, n, k)
            done = img is not None and add(img, f"two-stage, {k} slices")
        if not done:
            for img, how, _, tr in list(cands):
                img2 = _polish(img, tr, n)
                if img2 is not None and add(img2, how + " + polish"):
                    break
        if not done:
            # last resort: the page as a rectangle. Perspective undone (vanishing points of staff
            # lines and barlines), sharpened, and staves the tracer still misses searched where the
            # page layout says they must be. Only tried here: on pages that work without it the
            # estimate can be wrong and lose staves (Everybody Wants to Be a Cat p2: 12 -> 6).
            if "page" not in persp:
                persp["page"] = _perspective_page(gray, systems)
            pg, groups = persp["page"]
            if groups is not None:
                img = rectify_system(pg, groups[si])
                if add(img, "perspective"):
                    done = True
                else:
                    img2 = _polish(img, cands[-1][3], n)
                    done = img2 is not None and add(img2, "perspective + polish")
        best = next((c for c in cands if c[2]["ok"]), cands[0] if cands else (None, "none", {"ok": False}, []))
        worst = lambda q: max(q["bend"], q["tilt"], q["step"] * POLISH_FROM / POLISH_STEP)
        if best[2]["ok"] and worst(best[2]) >= POLISH_FROM and "polish" not in best[1]:
            # normal, but only just (waves of most of a staff space, or a short sharp kink at a
            # fold): polish, and keep that if it is normal and better
            img2 = _polish(best[0], best[3], n)
            if img2 is not None:
                q2, tr2 = _quality(img2, n)
                if q2["ok"] and worst(q2) < worst(best[2]):
                    best = (img2, best[1] + " + polish", q2, tr2)
        if best[0] is not None and best[2].get("ok") and best[2].get("cover", 1.0) < WEAK_COVER and best[3]:
            # lines only faintly there (blur, weak print): draw them where the check traced them
            best = (draw_lines(best[0], best[3]), best[1] + " + lines", {**best[2], "lines_drawn": True}, best[3])
        out.append(best[:3])
    return out


WEAK_COVER = 0.9  # share of strips with the five lines found, below which the lines are drawn in


def draw_lines(img: np.ndarray, traces: list[StaffTrace]) -> np.ndarray:
    """The image with the five lines of every traced staff drawn as thin dark lines along the
    trace. For systems whose printed lines are blurred or faint: the reader then judges "on a
    line or between" against a clear line."""
    out = img.copy()
    for st in traces:
        x = np.arange(st.x0, st.x1, 4)
        for k in (-2, -1, 0, 1, 2):
            pts = np.stack([x, st.y(x) + k * st.s(x)], axis=1).astype(np.int32)
            cv2.polylines(out, [pts], False, 0, 2, cv2.LINE_AA)
    return out


def _perspective_page(gray: np.ndarray, systems: list[dict]):
    """(rectified and sharpened page, staves per system) or (None, None) if that does not give
    exactly the staves the systems need."""
    from . import perspective
    counts = [s.get("staves") for s in systems]
    if not counts or any(not c for c in counts):
        return None, None
    try:
        page, _, info = perspective.rectify(gray)
        page = perspective.sharpen(page)
        st, _ = trace_staves(page)
        if len(st) != sum(counts):
            hints = perspective.layout_hints(st, counts, page.shape[1])
            if hints is not None:
                st, _ = trace_staves(page, hints)
        if len(st) != sum(counts):
            return None, None
        return page, _by_order(st, systems)
    except Exception:
        return None, None


POLISH_FROM = 0.75  # bend or tilt (staff spaces) from which a normal image is polished as well
POLISH_STEP = 0.4  # ... or step (staff spaces within three spaces of width): a sharp local kink


def _polish(img: np.ndarray, traces: list[StaffTrace], n: int | None) -> np.ndarray | None:
    """Rectify a straightened image once more along the traces the check found on it. On the
    rectified image (48 px staff space) the tracer finds lines it lost on the page (~15 px), e.g.
    a stretch that was continued with a neighbour's shape (Chilly p2s4 bass). Only where the
    check traced exactly the expected staves; the caller keeps the result only if it is normal."""
    if not traces or (n and len(traces) != n):
        return None
    try:
        return rectify_system(img, traces, pad=10 ** 6)  # pad: keep the full width
    except Exception:
        return None


def residual(strip: np.ndarray) -> tuple[float, float]:
    """Check a rectified strip: where is the five-line comb actually found, strip by strip?
    Returns (median absolute deviation from the expected row in staff steps, share of strips
    within a quarter step). One step = half a staff space = one line/space position; a reading
    error needs a deviation of about half a step. Strips where beams or text fool the comb count
    as deviations, so this is a pessimistic check."""
    xs, p = _profiles(_line_mask(strip))
    exp = ABOVE * SPACE
    dev = []
    for row in p:
        r = _comb(row, SPACE)
        lo, hi = int(exp - SPACE), int(exp + SPACE)
        y = lo + int(np.argmax(r[lo:hi]))
        if r[y] > 0.25:
            dev.append(abs(y - exp) / (SPACE / 2))
    if not dev:
        return float("nan"), 0.0
    d = np.array(dev)
    return float(np.median(d)), float((d <= 0.25).mean())


SEEN_COVER = 0.85  # share of the width on which the lines must be visibly on the trace (second opinion)


def _seen(t: StaffTrace, p: np.ndarray) -> float:
    """Share of the trace's strips where its five lines are there: found by the tracer, or the
    comb answers clearly (>= 0.25) within 0.15 staff spaces of the trace."""
    seen = t.found.copy()
    for j in np.where(~t.found)[0]:
        i = int(t.xs[j] // STRIP)
        if not 0 <= i < len(p):
            continue
        y, s = float(t.ys[j]), float(t.ss[j])
        d = max(2, int(round(0.15 * s)))
        lo, hi = max(0, int(round(y)) - d), int(round(y)) + d + 1
        seen[j] = max(float(_comb(p[i], f * s)[lo:hi].max(initial=0)) for f in (0.94, 1.0, 1.06)) >= 0.25
    return float(seen.mean())


def quality(gray: np.ndarray, n: int | None) -> dict:
    """Is this system image "normal", i.e. as easy as a clean scan: all n staves traced, each
    straight (bend) and level (tilt) to within one staff space over the width, and its lines
    actually seen on most of the width (cover)? On the stored photo runs, systems that pass read
    at ~96 % (Chilly 99.7 %), systems that fail at ~71 %, nearly all of it pitch errors
    (experiments/2026-12-11_triage).

    v6 also looks at the image along the trace, since bend, tilt and cover only describe the
    trace: off = longest run of strips with the lines beside the trace (not normal from OFF_RUN),
    step = largest move of a trace within three staff spaces of width (not normal from STEP: a
    stretch one line off), slip = a second track of a staff was dropped that distance beside it.
    cover is counted over at least SPAN of the image width. Where cover alone fails, seen (lines
    visibly on the trace, found by the tracer or not) decides. Not caught: a crease so steep
    that the comb sees no lines in it at all (slopes above ~0.3) under a trace that bridges it."""
    return _quality(gray, n)[0]


def _off_trace(t: StaffTrace, p: np.ndarray) -> int:
    """Longest run of strips in which the five lines are clearly not on the trace but beside it:
    no comb response within a quarter staff space of the trace, a clear one (>= 0.25) half a
    space to 1.75 spaces above or below. That is a stretch the trace bridged or continued with
    the wrong shape (Chilly p6s1 after polishing: the last measure of S1 runs off downwards under
    a level trace). A note head, beam or ledger line that shifts the comb by one line leaves
    part of the response on the trace and does not count. A run of strong responses (>= 0.4)
    counts one strip longer: where the lines run off steeply the comb only sees the first
    strips of it."""
    best = run = strong = 0
    for j, x in enumerate(t.xs):
        i = int(x // STRIP)
        if not 0 <= i < len(p):
            continue
        y, s = int(round(float(t.ys[j]))), float(t.ss[j])
        r = np.max([_comb(p[i], f * s) for f in (0.94, 1.0, 1.06)], axis=0)
        q, near, far = max(2, int(round(0.25 * s))), int(0.5 * s), int(1.75 * s)
        on = float(r[max(0, y - q):max(0, y + q + 1)].max(initial=0))
        off = max(float(r[max(0, y - far):max(0, y - near)].max(initial=0)),
                  float(r[max(0, y + near + 1):max(0, y + far + 1)].max(initial=0)))
        run = run + 1 if (on < 0.1 and off >= 0.25) else 0
        strong = strong + 1 if (on < 0.1 and off >= 0.4) else 0
        best = max(best, run, strong + 1 if strong >= OFF_RUN - 1 else 0)
    return best


def _step(t: StaffTrace) -> float:
    """Largest move of the trace within three staff spaces of width, in staff spaces. A staff
    whose lines jump by one line somewhere (a slice or a stretch one line off) has a bend of
    just under 1.0 and, near an edge, hardly any tilt; the step itself gives it away."""
    s = float(np.median(t.ss))
    k = max(1, int(round(3 * s / STRIP)))
    return float(np.max(np.abs(t.ys[k:] - t.ys[:-k]))) / s if len(t.ys) > k else 0.0


OFF_RUN = 3  # strips in a row with the lines beside the trace: not normal
SPAN = 0.75  # a staff is expected on at least this share of the image width (real images: 0.76-0.94)
STEP = 0.75  # staff spaces a trace may move within three staff spaces of width (normal images: up to 0.54)


def _quality(gray: np.ndarray, n: int | None) -> tuple[dict, list[StaffTrace]]:
    """quality() and the traces it judged (for the polish pass)."""
    try:
        staves, s0, xs, p = _trace(gray, known=SPACE)
    except Exception:
        return {"ok": False, "traced": 0}, []
    staves = [t for t in staves if t.found.mean() > 0.3 and len(t.xs) > 3]
    if not staves:
        return {"ok": False, "traced": 0}, []
    w = gray.shape[1]
    bend = max(t.bend for t in staves)
    tilt = max(abs(float(np.polyfit(t.xs, t.ys, 1)[0])) * w / s0 for t in staves)
    # cover: strips with the lines found, of the trace's extent - but of at least SPAN of the
    # image width, so that a staff traced on a part of the width only does not count as covered
    cover = min(float(t.found.sum()) / max(len(t.xs), SPAN * len(xs)) for t in staves)
    shape_ok = len(staves) >= (n or 1) and bend < 1.0 and tilt < 1.0
    q = {"ok": bool(shape_ok and cover > 0.6), "traced": len(staves), "bend": round(bend, 2), "tilt": round(tilt, 2),
         "cover": round(cover, 2)}
    if shape_ok and not q["ok"]:
        # second opinion where cover alone fails: the tracer lost the staff for a stretch (blot)
        # and the trace was continued from the neighbours, but the lines are visibly on it
        q["seen"] = round(min(_seen(t, p) * len(t.xs) / max(len(t.xs), SPAN * len(xs)) for t in staves), 2)
        q["ok"] = bool(q["seen"] >= SEEN_COVER)
    # the image itself against the trace: bend, tilt and cover only describe the trace
    q["off"] = max(_off_trace(t, p) for t in staves)
    q["slip"] = float(max(t.slip for t in staves))
    q["step"] = round(max(_step(t) for t in staves), 2)
    if q["off"] >= OFF_RUN or q["slip"] or q["step"] >= STEP:
        q["ok"] = False
    return q, staves


def overlay(gray: np.ndarray, staves: list[StaffTrace]) -> np.ndarray:
    out = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    for st in staves:
        x = np.arange(st.x0, st.x1, 4)
        for k in (-2, -1, 0, 1, 2):
            pts = np.stack([x, st.y(x) + k * st.s(x)], axis=1).astype(np.int32)
            cv2.polylines(out, [pts], False, (0, 0, 255) if k else (0, 160, 0), 2)
        for xm in st.xs[~st.found]:  # blue ticks: not traced here, shape taken from neighbours
            cv2.circle(out, (int(xm), int(st.y(xm))), 5, (255, 0, 0), -1)
    return out


def main(page: str, outdir: str) -> None:
    gray = cv2.imread(page, cv2.IMREAD_GRAYSCALE)
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    staves, s0 = trace_staves(gray)
    stem = Path(page).stem
    cv2.imwrite(str(out / f"{stem}_overlay.jpg"), overlay(gray, staves), [cv2.IMWRITE_JPEG_QUALITY, 80])
    print(f"{page}: staff space {s0:.1f} px, {len(staves)} staves")
    for i, st in enumerate(staves, start=1):
        strip = rectify(gray, st, pad=3 * STRIP)
        med, good = residual(strip)
        cv2.imwrite(str(out / f"{stem}_staff{i:02d}.jpg"), strip, [cv2.IMWRITE_JPEG_QUALITY, 88])
        print(f"  staff {i:2d}: x {st.x0}-{st.x1}, bend {st.bend:.2f} spaces, traced {st.found.mean():.0%}, after: median {med:.2f} steps, {good:.0%} of strips within 1/4 step")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
