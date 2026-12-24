"""For images quality() calls normal: how much of the width do its traces span, how long is the
longest stretch without detected lines, and is a second same-height track dropped by the merge?"""
import sys, json
from pathlib import Path
import cv2, numpy as np
from scaneval import staffwarp as sw
SCR = Path(sys.argv[1])
for f in sorted(SCR.glob("real_*.json")):
    for row in json.load(open(f)):
        if not row["q"].get("ok"): continue
        img = cv2.imread(str(SCR / (row["name"] + ".png")), 0)
        st, s0 = sw.trace_staves(img)
        w = img.shape[1]
        out = []
        for t in st:
            run = best = 0
            for o in ~t.found:
                run = run + 1 if o else 0; best = max(best, run)
            out.append(f"{(t.x1 - t.x0) / w:.2f}/{best}")
        print(row["name"], row["how"], "bend", row["q"]["bend"], "cover", row["q"]["cover"], "extent/longest-unfound-run(strips of 32px):", " ".join(out), flush=True)
