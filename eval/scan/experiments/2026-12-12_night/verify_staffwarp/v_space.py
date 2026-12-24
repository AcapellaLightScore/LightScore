"""F4: on stored unit images (as quality() sees them in the harness): estimate_space default (hi=45) vs hi=70."""
import sys, glob, cv2, numpy as np
from scaneval import staffwarp as sw
for run in sys.argv[1:]:
    fs = sorted(glob.glob(f"runs/{run}/work/*/p*s*.jpg"))
    for f in fs:
        g = cv2.imread(f, 0)
        if g is None: print(f, "unreadable"); continue
        xs, p = sw._profiles(sw._line_mask(g))
        a = sw.estimate_space(p); b = sw.estimate_space(p, hi=70)
        q = sw.quality(g, None)
        print(run, f.split("/")[-1], g.shape, "s0 default", round(a, 1), "s0 hi=70", round(b, 1), q, flush=True)
