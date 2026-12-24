"""Free check on stored runs: does the number of measures the LLM wrote for a system agree with the
number homr counted (barlines, per staff) and with the barlines found on the straightened image?
Lists systems where they differ, with the system's note errors (from errors.json).
Usage: measure_count_check.py <run dir>"""
import sys, json, re, glob, collections
from pathlib import Path
import cv2
from scaneval import arbiter, homr

run = Path(sys.argv[1])
def m(e): return int(re.match(r"\d+", str(e["gt_measure"] or e["pred_measure"] or "0")).group())
tot = collections.Counter()
for W in sorted(glob.glob(str(run / "work" / "*__photo__*"))):
    W = Path(W); pid = W.name.split("__")[0]
    if not (W / "log.json").exists(): continue
    L = json.load(open(W / "log.json"))
    E = [e for e in json.load(open(glob.glob(str(run / f"{pid}__photo__*.errors.json"))[0])) if e["kind"] in ("pitch", "duration", "missing", "extra", "measure_missing", "measure_extra")]
    for u in L["units"]:
        ms = [int(x) for x in re.findall(r"^m(\d+)", u["text"], re.M)]
        if not ms: continue
        S = homr.read(W / "homr" / f"{u['unit']}.jpg")
        hc = collections.Counter(len(s.measures) for s in S) if S else None
        hm = hc.most_common(1)[0] if hc else (None, 0)
        g = cv2.imread(str(W / f"{u['unit']}.jpg"), 0)
        try:
            geo = arbiter.system_geometry(g, len(S) if S else 4, arbiter.staff_hints(S) if S else None)
            bars = len(geo.bars) - 1 if geo and len(geo.bars) >= 2 else None
        except Exception:
            bars = None
        es = [e for e in E if ms[0] <= m(e) <= ms[-1]]
        rhythm = sum(e["kind"] != "pitch" for e in es)
        n = len(ms)
        agree_h = hm[0] is not None and hm[1] >= max(2, 0.6 * len(S))
        flag = agree_h and hm[0] != n
        tot[("flag" if flag else "ok", "bad" if rhythm >= 4 else "fine")] += 1
        if flag or rhythm >= 8:
            print(f"{pid:22} {u['unit']:6} llm {n:2} | homr {dict(hc) if hc else None} | barlines {bars} | errors {len(es)} (rhythm-type {rhythm}) {'FLAG' if flag else ''}", flush=True)
print(dict(tot))
