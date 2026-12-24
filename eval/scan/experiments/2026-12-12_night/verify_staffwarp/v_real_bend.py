"""F3 on real data: the straightened chilly images with bend near 1.0 that pass - where do the lines run?"""
import sys, cv2, numpy as np
from scaneval import staffwarp as sw
for f in sys.argv[1:]:
    img = cv2.imread(f, 0)
    if img is None: print(f, "missing"); continue
    print(f.split("/")[-1], img.shape, sw.quality(img, 5))
    st, s0 = sw.trace_staves(img)
    for i, t in enumerate(st):
        lin = np.polyval(np.polyfit(t.xs, t.ys, 1), t.xs)
        d = (t.ys - lin) / np.median(t.ss)
        # deviation from the staff's median row in SPACE units, sampled at 12 points along the width
        samp = np.interp(np.linspace(t.xs[0], t.xs[-1], 12), t.xs, (t.ys - np.median(t.ys)) / 48.0)
        print(f"  staff {i+1}: bend {t.bend:.2f} found {t.found.mean():.2f} dev from median row (spaces):", " ".join(f"{v:+.2f}" for v in samp))
