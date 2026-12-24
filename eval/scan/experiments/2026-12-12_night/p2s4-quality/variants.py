"""Candidate changes, evaluated on the stored straightened images of all 51 systems (survey.py):
 A  quality(): cover counts a strip as seen if the trace was found there OR the five-line comb
    answers >= 0.25 within +-0.15 staff spaces of the trace (direct evidence instead of tracker bookkeeping)
 C  A + staff-space estimate allowed up to 60 px (estimate_space caps at 45 < SPACE = 48)
 B  straighten(): polish pass - if not normal but all n staves are traced on the straightened image,
    rectify that image once more along those traces; keep it only if quality (A) then says normal."""
import sys, json
from pathlib import Path
import cv2, numpy as np
from scaneval import staffwarp as sw
SCR = Path(sys.argv[1]); OUT = Path(__file__).parent

def seen_cover(t, xs, p):
    seen = t.found.copy()
    for j in np.where(~t.found)[0]:
        i = int(t.xs[j] // sw.STRIP)
        if not 0 <= i < len(p): continue
        y, s = float(t.ys[j]), float(t.ss[j])
        d = max(2, int(round(0.15 * s)))
        lo, hi = max(0, int(round(y)) - d), int(round(y)) + d + 1
        seen[j] = max(float(sw._comb(p[i], f * s)[lo:hi].max(initial=0)) for f in (0.94, 1.0, 1.06)) >= 0.25
    return float(seen.mean())

def quality_a(gray, n, ret_traces=False):
    try:
        staves, s0 = sw.trace_staves(gray)
    except Exception:
        return ({"ok": False, "traced": 0}, []) if ret_traces else {"ok": False, "traced": 0}
    staves = [t for t in staves if t.found.mean() > 0.3 and len(t.xs) > 3]
    if not staves:
        return ({"ok": False, "traced": 0}, []) if ret_traces else {"ok": False, "traced": 0}
    xs, p = sw._profiles(sw._line_mask(gray))
    w = gray.shape[1]
    bend = max(t.bend for t in staves)
    tilt = max(abs(float(np.polyfit(t.xs, t.ys, 1)[0])) * w / s0 for t in staves)
    cover_old = min(float(t.found.mean()) for t in staves)
    cover = min(seen_cover(t, xs, p) for t in staves)
    ok = len(staves) >= (n or 1) and bend < 1.0 and tilt < 1.0 and cover > 0.6
    q = {"ok": bool(ok), "traced": len(staves), "bend": round(bend, 2), "tilt": round(tilt, 2), "cover": round(cover, 2), "cover_old": round(cover_old, 2)}
    return (q, staves) if ret_traces else q

if __name__ == "__main__":
    rows = json.load(open(SCR / "survey.json"))
    orig_est = sw.estimate_space
    res = []
    for r in rows:
        name, n = r["name"], r["n"]
        if r["shape"] is None:
            print(name, "no image"); res.append(dict(name=name, old=False, A=False, C=False, B=False)); continue
        img = cv2.imread(str(SCR / f"{name}.png"), 0)
        old = sw.quality(img, n)
        qa, tr = quality_a(img, n, True)
        sw.estimate_space = lambda p: orig_est(p, 8, 60)
        qc = quality_a(img, n)
        sw.estimate_space = orig_est
        qb = None
        if not qa["ok"] and len(tr) == n:
            img2 = sw.rectify_system(img, tr, pad=0)
            qb = quality_a(img2, n)
            cv2.imwrite(str(SCR / f"{name}_polish.png"), img2)
        res.append(dict(name=name, old=old["ok"], A=qa["ok"], C=qc["ok"], B=qa["ok"] or bool(qb and qb["ok"]), qa=qa, qc=qc, qb=qb, stored=r["q"]))
        flag = "" if old["ok"] == qa["ok"] == qc["ok"] and qb is None else "   <<<"
        print(name, "old", old["ok"], "| A", qa, "| C", qc["ok"], qc.get("bend"), qc.get("tilt"), qc.get("cover"), "| B", qb, flag, flush=True)
    json.dump(res, open(SCR / "variants.json", "w"), indent=1)
    for pid in ("chilly", "butterfly", "i-sing-you-sing"):
        rr = [x for x in res if x["name"].startswith(pid)]
        print(pid, len(rr), {k: sum(x[k] for x in rr) for k in ("old", "A", "C", "B")})
