import sys, collections
from pathlib import Path
import cv2, numpy as np
HERE = Path(__file__).parent; sys.path.insert(0, str(HERE))
from guided import guided, trace_wide, quality, notes, sw, SETS
tot = collections.Counter(); q = []; devs = []
for name, (d, n) in SETS.items():
    for img in sorted(d.glob("p?s?.jpg")):
        gray = cv2.imread(str(img), 0)
        old, _ = sw.trace_staves(gray); wide, s0 = trace_wide(gray)
        # regression check: staves both find
        for o in old:
            w = min(wide, key=lambda w_: abs(np.median(w_.ys) - np.median(o.ys)))
            xm = np.linspace(max(o.xs[0], w.xs[0]), min(o.xs[-1], w.xs[-1]), 30)
            devs.append((float(np.max(np.abs(o.y(xm) - w.y(xm)) / (o.s(xm) / 2))), name, img.stem))
        hyb = list(wide)
        if len(wide) < n:
            ns = notes(str(img.with_suffix(".musicxml")))
            parts = sorted({k[0] for k in ns}, key=lambda k: int(k[1:]))
            pri = [np.array([k[6] for k in ns if k[0] == pp and k[6]], float) for pp in parts]
            miss = [xy for xy in pri if not any(abs(np.median(w.ys) - np.median(xy[:, 1])) < 4 * s0 for w in wide)]
            add, _ = guided(gray, miss)
            hyb += [a for a in add if a is not None]
            hyb.sort(key=lambda st: float(np.median(st.ys)))
            print(name, img.stem, "wide", len(wide), "-> hybrid", len(hyb), "of", n, "quality of added:", [tuple(round(v, 2) for v in quality(gray, a)) for a in add if a is not None])
            cv2.imwrite(str(HERE / f"hybrid_{name}_{img.stem}.jpg"), cv2.resize(sw.overlay(gray, hyb), None, fx=0.6, fy=0.6))
        tot["systems"] += 1; tot["old"] += len(old) == n; tot["wide"] += len(wide) == n; tot["hybrid"] += len(hyb) == n; tot["too_many"] += len(hyb) > n
print(dict(tot))
dv = np.array([v[0] for v in devs]); print("old vs wide on", len(dv), "staves: max deviation median", np.median(dv).round(2), "p95", np.percentile(dv, 95).round(2), "over 1 step:", [(round(a, 1), b, c) for a, b, c in devs if a > 1])
