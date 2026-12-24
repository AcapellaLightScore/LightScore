"""Is the 'cover' failure of straight-looking systems an artefact of the check's scale? quality() traces the
rectified image (staff space 48 px) with the page tracer (32 px strips, 25 px line kernel, 51 px threshold block)."""
import sys, json, pickle
from pathlib import Path
import cv2, numpy as np
from common import sw, regions, RUNS, HERE
CACHE = Path(sys.argv[1])
def detail(img, n, f):
    g = img if f == 1 else cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    st, s0 = sw.trace_staves(g)
    w = g.shape[1]
    return f"scale {f}: s0={s0:.1f} " + " | ".join(f"y{np.median(t.ys)/f:.0f} bend{t.bend:.2f} tilt{abs(np.polyfit(t.xs, t.ys, 1)[0]) * w / s0:.2f} cov{t.found.mean():.2f}" for t in st), sw.quality(g, n)
for key in sys.argv[2:]:
    pid, rest = key.rsplit("_", 1); pg = int(rest[1:rest.index("s")]); k = int(rest[rest.index("s") + 1:])
    for pi, ri, gray, systems, k0 in regions(pid):
        if pi != pg or not (k0 < k <= k0 + len(systems)):
            continue
        st, s0, flat, fst = pickle.load(open(CACHE / f"{pid}_p{pi}r{ri}.pkl", "rb"))
        s = systems[k - k0 - 1]; H = gray.shape[0]
        for name, g, tr in (("one", gray, st), ("two", flat, fst)):
            mine = sw._mine(tr, s["top"] * H, s["bottom"] * H, s["staves"])
            if not mine: print(key, name, "no mine"); continue
            img = sw.rectify_system(g, mine)
            print(key, name, "page s0", round(s0, 1), "img", img.shape)
            for f in (1, 0.5, 0.33):
                d, q = detail(img, s["staves"], f); print("  ", d); print("     ->", q)
