"""Before/after sheet: sheet.py <key> <out.jpg> <name1> <name2> ... (images from the evalproto image dir)"""
import sys, json
from pathlib import Path
import cv2, numpy as np
HERE = Path(__file__).resolve().parent
IMG = Path("<SCRATCH>/nnc/img")
key, out, names = sys.argv[1], sys.argv[2], sys.argv[3:]
stack = []
for n in names:
    v = json.load(open(HERE / f"result_{n}.json"))["systems"][key]
    f = IMG / f"{n}__{key}.jpg"
    lab = f"{key} [{n}] {v['how']}: v5 check {'normal' if v['ref']['ok'] else 'NOT normal'} (bend {v['ref'].get('bend')}, tilt {v['ref'].get('tilt')}, cover {v['ref'].get('cover')}); comb-only off {v['indep']['off']}, seen {v['indep']['seen']}"
    bar = np.full((40, 1400, 3), 255, np.uint8); cv2.putText(bar, lab, (8, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (0, 0, 0), 2)
    stack.append(bar)
    if f.exists(): stack.append(cv2.imread(str(f)))
cv2.imwrite(out, np.vstack(stack), [cv2.IMWRITE_JPEG_QUALITY, 72])
