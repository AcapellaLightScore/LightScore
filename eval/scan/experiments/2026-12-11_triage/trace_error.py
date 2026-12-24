"""How well does a staff trace follow the real lines? Independent of the trace's own smoothing:
per column strip, the strongest five-line comb response within +-1.5 staff spaces of the trace is
taken as the truth where it is strong (>= 0.5); reported per image set: share of such strips where
the trace is off by more than a quarter / half staff space (half a space = one pitch step).
Usage: trace_error.py [--overlay]"""
import sys, glob
import cv2, numpy as np
from scaneval import staffwarp as sw

SETS = {"chilly v10": "runs/2026-12-11_chilly-v10/work/*/p?s?.jpg",
        "butterfly": "runs/2026-12-11_homr-run2/work/*/p?s?.jpg",
        "i-sing": "runs/2026-12-10_isys-v6/work/*/p?s?.jpg"}


def errors(gray, staves, s0):
    xs, p = sw._profiles(sw._line_mask(gray))
    lo_s, hi_s, step = sw.SPACE_RANGE
    spaces = np.arange(lo_s * s0, hi_s * s0, step * s0)
    out = []
    for t in staves:
        for i, x in enumerate(xs):
            if not (t.xs[0] <= x <= t.xs[-1]):
                continue
            yt = float(t.y(x)); lo, hi = max(0, int(yt - 1.5 * s0)), min(p.shape[1], int(yt + 1.5 * s0) + 1)
            if hi - lo < 3:
                continue
            best = max(((float(r[lo:hi].max()), lo + int(r[lo:hi].argmax())) for r in (sw._comb(p[i], s) for s in spaces)))
            if best[0] >= 0.5:
                out.append(abs(best[1] - yt) / s0)
    return np.array(out)


if __name__ == "__main__":
    for name, pat in SETS.items():
        allv = []; worst = []
        for f in sorted(glob.glob(pat)):
            g = cv2.imread(f, 0)
            st, s0 = sw.trace_staves(g)
            e = errors(g, st, s0); allv.append(e)
            worst.append((float((e > 0.5).mean()) if len(e) else 0, f[-8:-4], len(st)))
        e = np.concatenate(allv)
        print(f"{name:11} strips {len(e):5}  off > 1/4 space: {(e > .25).mean():6.1%}   off > 1/2 space: {(e > .5).mean():6.1%}   worst:",
              ", ".join(f"{u} {v:.0%}" for v, u, _ in sorted(worst, reverse=True)[:4]), flush=True)
