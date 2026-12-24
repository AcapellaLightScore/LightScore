"""Baseline = straighten_check.py logic, plus per-stage diagnostics for every system. Writes baseline.json."""
import sys, json, time
import numpy as np
from common import sw, regions, RUNS, HERE

def desc(st, H):
    return [dict(y=round(float(np.median(s.ys))), yfrac=round(float(np.median(s.ys)) / H, 4), s=round(float(np.median(s.ss)), 1),
                 x0=int(s.x0), x1=int(s.x1), found=round(float(s.found.mean()), 2), bend=round(s.bend, 2)) for s in st]

out = {}
for pid in sys.argv[1:] or list(RUNS):
    for pi, ri, gray, systems, k0 in regions(pid):
        t0 = time.time()
        H, W = gray.shape
        st, s0 = sw.trace_staves(gray)
        flat = sw.flatten(gray, st); fst, fs0 = sw.trace_staves(flat)
        res = sw.straighten(gray, systems, st)
        for j, (s, (img, how, q)) in enumerate(zip(systems, res)):
            key = f"{pid}_p{pi}s{k0 + j + 1}"
            t, b, n = s["top"] * H, s["bottom"] * H, s["staves"]
            m = 0.25 * (b - t) / n
            row = dict(pid=pid, page=pi, region=ri, sys=k0 + j + 1, idx=j, n=n, top=s["top"], bottom=s["bottom"], H=H, W=W, s0=round(s0, 1),
                       how=how, q=q, ok=q["ok"])
            for name, tr, g in (("one", st, gray), ("two", fst, flat)):
                inwin = [x for x in tr if t - m <= float(np.median(x.ys)) <= b + m]
                row[name + "_count"] = len(inwin)
                row[name + "_staves"] = desc(inwin, H)
                mine = sw._mine(tr, t, b, n)
                row[name + "_q"] = sw.quality(sw.rectify_system(g, mine), n) if mine else None
            row["seg"] = {}
            if not q["ok"]:
                for kk in (2, 3):
                    im = sw.rectify_segments(flat, t, b, n, kk)
                    row["seg"][kk] = sw.quality(im, n) if im is not None else None
            out[key] = row
            print(key, how, q, "one", row["one_count"], row["one_q"], "two", row["two_count"], row["two_q"], row["seg"], flush=True)
        print(f"  region done {time.time() - t0:.0f}s all staves one={len(st)} two={len(fst)}", flush=True)
json.dump(out, open(HERE / "baseline.json", "w"), indent=1)
n = len(out); ok = sum(r["ok"] for r in out.values())
print("normal", ok, "/", n)
