import sys, glob, cv2, numpy as np
from pathlib import Path
from scaneval import staffwarp as sw
ROOT = Path("<SCANEVAL_DATA>")
SETS = {"bcrop": (ROOT/"runs/2026-12-11_homr/replay/butterfly_homr", 6), "bwarp": (Path(glob.glob(str(ROOT/"runs/2026-12-11_homr-run/work/*/homr"))[0]), 6),
        "isys": (ROOT/"runs/2026-12-11_homr/replay/i-sing-you-sing_homr", 5)}
if __name__ == "__main__":
    for name, (d, n) in SETS.items():
        for img in sorted(d.glob("p?s?.jpg")):
            gray = cv2.imread(str(img), 0)
            staves, s0 = sw.trace_staves(gray)
            flag = "" if len(staves) == n else "  <-- MISSING"
            print(name, img.stem, gray.shape, "s0", round(s0, 1), "found", len(staves), "of", n, [round(float(np.median(s.ys))) for s in staves], flag)
            if flag:
                cv2.imwrite(f"{sys.argv[1]}/diag_{name}_{img.stem}.jpg", cv2.resize(sw.overlay(gray, staves), None, fx=0.6, fy=0.6))
