import sys, importlib.util, numpy as np
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
from evalproto import load
import prototypes
from common import regions
flags = {k: True for k in sys.argv[1:]}
mod = prototypes.apply(load("sw_mod"), **flags)
for pi, ri, gray, systems, k0 in regions("chilly"):
    if pi != 5: continue
    H = gray.shape[0]; s = systems[3]; t, b, n = s["top"] * H, s["bottom"] * H, s["staves"]
    st, s0 = mod.trace_staves(gray)
    d = lambda tr: [(round(float(np.median(x.ys))), round(float(x.found.mean()), 2), x.guided, round(x.bend, 1)) for x in tr if t - 200 < np.median(x.ys) < b + 200]
    print("window", round(t), round(b)); print("one", len(st), d(st))
    mine = mod._mine(st, t, b, n)
    if mine: print(" one q", mod.quality(mod.rectify_system(gray, mine), n))
    flat = mod.flatten(gray, st); fst, _ = mod.trace_staves(flat); print("two", len(fst), d(fst))
    mine = mod._mine(fst, t, b, n)
    if mine: print(" two q", mod.quality(mod.rectify_system(flat, mine), n))
    for k in (2, 3):
        mod.SEAM_LOG.clear(); img = mod.rectify_segments(flat, t, b, n, k)
        print(" slices", k, None if img is None else mod.quality(img, n), "seams rejected", mod.SEAM_LOG)
