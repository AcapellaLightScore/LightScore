"""For every not-normal system: traced staves on the ORIGINAL region, on the two-stage flattened page,
and the trace that quality() makes on the image straighten() returned. Caches traces as pickles."""
import sys, json, pickle
from pathlib import Path
import cv2, numpy as np
from common import sw, regions, RUNS, HERE
CACHE = Path(sys.argv[1]); CACHE.mkdir(parents=True, exist_ok=True)
base = json.load(open(HERE / "baseline.json"))
bad = {k: v for k, v in base.items() if not v["ok"]}
want = {(v["pid"], v["page"], v["region"]) for v in bad.values()}
W = 1400

def panel(lab, bgr):
    im = cv2.resize(bgr, (W, max(1, int(bgr.shape[0] * W / bgr.shape[1]))), interpolation=cv2.INTER_AREA)
    bar = np.full((44, W, 3), 255, np.uint8)
    cv2.putText(bar, lab, (10, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 2)
    return [bar, im]

for pid in RUNS:
    for pi, ri, gray, systems, k0 in regions(pid):
        if (pid, pi, ri) not in want:
            continue
        f = CACHE / f"{pid}_p{pi}r{ri}.pkl"
        if f.exists():
            st, s0, flat, fst = pickle.load(open(f, "rb"))
        else:
            st, s0 = sw.trace_staves(gray); flat = sw.flatten(gray, st); fst, _ = sw.trace_staves(flat)
            pickle.dump((st, s0, flat, fst), open(f, "wb"))
        H, Wd = gray.shape
        res = sw.straighten(gray, systems, st)
        for j, (s, (img, how, q)) in enumerate(zip(systems, res)):
            key = f"{pid}_p{pi}s{k0 + j + 1}"
            if key not in bad:
                continue
            t, b = s["top"] * H, s["bottom"] * H
            m = int(0.45 * (b - t) / s["staves"]) + int(3 * s0)
            c0, c1 = max(0, int(t) - m), min(H, int(b) + m)
            stack = []
            for lab, g, tr in ((f"{key} ORIGINAL: {base[key]['one_count']} of {s['staves']} staves in window (cyan = located top/bottom)", gray, st),
                               (f"two-stage FLATTENED: {base[key]['two_count']} of {s['staves']} staves", flat, fst)):
                ov = sw.overlay(g, tr)
                for y in (t, b):
                    cv2.line(ov, (0, int(y)), (Wd, int(y)), (255, 200, 0), 3)
                stack += panel(lab, ov[c0:c1])
            if img is not None:
                qs, _ = sw.trace_staves(img)
                stack += panel(f"returned image ({how}) + quality() trace: {q}", sw.overlay(img, qs))
            cv2.imwrite(str(HERE / f"ov_{key}.jpg"), np.vstack(stack), [cv2.IMWRITE_JPEG_QUALITY, 72])
            print(key, how, q, flush=True)
