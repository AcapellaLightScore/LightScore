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
import numpy as np

STRIP = 32  # px width of the column strips in which lines are assumed straight
SPACE = 48  # px staff space in the rectified output
ABOVE, BELOW = 7.0, 9.0  # staff spaces kept above / below the middle line (ledger lines, lyrics)


@dataclass
class StaffTrace:
    xs: np.ndarray  # strip centres across the staff's extent
    ys: np.ndarray  # smoothed middle-line y at xs
    ss: np.ndarray  # smoothed staff space at xs
    found: np.ndarray  # per strip: lines actually detected there (False = interpolated)
    x0: int
    x1: int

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


def _line_mask(gray: np.ndarray) -> np.ndarray:
    """Ink that belongs to horizontal runs (staff lines, also beams and ties)."""
    b = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 51, 12)
    return cv2.morphologyEx(b, cv2.MORPH_OPEN, np.ones((1, 25), np.uint8))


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


def trace_staves(gray: np.ndarray) -> tuple[list[StaffTrace], float]:
    """Find every staff on the page and follow it from strip to strip."""
    xs, p = _profiles(_line_mask(gray))
    s0 = estimate_space(p)
    # per strip: staff candidates with a locally refined staff space
    cand: list[list[tuple[float, float]]] = []
    for row in p:
        best_r, best_s = None, None
        for s in np.arange(0.88 * s0, 1.13 * s0, 0.04 * s0):
            r = _comb(row, s)
            if best_r is None:
                best_r, best_s = r, np.full(len(r), s)
            else:
                better = r > best_r
                best_r = np.where(better, r, best_r)
                best_s = np.where(better, s, best_s)
        cand.append([(float(y), float(best_s[y])) for y in _peaks(best_r, 5 * s0, 0.25)])
    # link candidates into tracks, left to right; a track survives gaps of a few strips
    tracks: list[list[tuple[int, float, float]]] = []
    for i, cs in enumerate(cand):
        for y, s in cs:
            near = [t for t in tracks if i - t[-1][0] <= 6 and abs(t[-1][1] - y) < 0.6 * s0 * max(1, (i - t[-1][0]) ** 0.5)]
            if near:
                min(near, key=lambda t: abs(t[-1][1] - y)).append((i, y, s))
            else:
                tracks.append([(i, y, s)])
    long = [t for t in tracks if len(t) >= 0.35 * len(xs)]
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
        idx = np.array(sorted(got))
        full = np.arange(idx.min(), idx.max() + 1)
        ty = np.interp(full, idx, [got[i][0] for i in idx])
        ts = np.interp(full, idx, [got[i][1] for i in idx])
        # reject outliers against a smooth version, then smooth again
        sm = _smooth(ty, 9)
        ok = np.abs(ty - sm) < 0.3 * s0
        if ok.sum() > 5:
            ty = np.interp(full, full[ok], ty[ok])
        staves.append(StaffTrace(xs[full], _smooth(ty), _smooth(ts, 9), np.isin(full, idx),
                                 int(xs[full[0]] - STRIP / 2), int(xs[full[-1]] + STRIP / 2)))
    staves.sort(key=lambda st: float(np.median(st.ys)))
    return _fill_from_neighbours(staves, xs), s0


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
        out.append(StaffTrace(grid, ys, ss, found, int(grid[0] - STRIP / 2), int(grid[-1] + STRIP / 2)))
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
