"""Error catalogue across stored photo runs: every note error is assigned to the system (unit)
it lies in and to a kind; every system gets a "normal" check on the image the LLM actually read
(warped or plain crop): are all its staves traced, straight and evenly spaced?
Writes systems.json and prints the tables."""
import glob, json, re, collections, sys
from pathlib import Path
import cv2, numpy as np
import music21 as m21
from scaneval import staffwarp as sw

ROOT = Path(__file__).resolve().parents[2]
RUNS = ["runs/2026-12-11_chilly", "runs/2026-12-11_homr-run", "runs/2026-12-11_homr-run2", "runs/2026-12-10_isys-v6"]
STAVES = {"chilly": 5, "butterfly": 6, "i-sing-you-sing": 5}
S = "CDEFGAB"


def num(p):
    m = re.match(r"([A-G])([-#]*)(\d)", p)
    return (S.index(m.group(1)) + 7 * int(m.group(3)), m.group(2)) if m else None


def kind(e):
    k = e["kind"]
    if k == "pitch":
        a, b = num(e["gt"]), num(e["pred"])
        if a and b:
            d = b[0] - a[0]
            return "pitch: accidental" if d == 0 else "pitch: octave" if d % 7 == 0 else f"pitch: {'1 step' if abs(d) == 1 else '2 steps' if abs(d) == 2 else '3+ steps'}"
        return "pitch: other"
    if k in ("duration", "missing", "extra"):
        return "rhythm (duration/missing/extra)"
    if k in ("signature",):
        return "time/key signature"
    return k


def gt_notes_per_measure(pid):
    s = m21.converter.parse(ROOT / f"benchmark/gt/{pid}.musicxml")
    c = collections.Counter()
    for p in s.parts:
        for me in p.getElementsByClass("Measure"):
            c[int(re.match(r"\d+", str(me.number)).group())] += sum(len(n.pitches) if n.isChord else 1 for n in me.recurse().notesAndRests)
    return c


def normal(img, n):
    g = cv2.imread(str(img), 0)
    try:
        st, s0 = sw.trace_staves(g)
    except Exception:
        return {"traced": 0, "ok": False}
    st = [t for t in st if t.found.mean() > 0.3]
    bend = max([float(np.ptp(t.ys - np.polyval(np.polyfit(t.xs, t.ys, 1), t.xs))) / s0 for t in st], default=99)
    tilt = max([abs(np.polyfit(t.xs, t.ys, 1)[0]) * g.shape[1] / s0 for t in st], default=99)
    cover = min([float(t.found.mean()) for t in st], default=0)
    res = {"traced": len(st), "bend": round(float(bend), 2), "tilt": round(float(tilt), 2), "cover": round(float(cover), 2)}
    res["ok"] = bool(len(st) >= n and bend < 1.0 and tilt < 1.0 and cover > 0.6)
    return res


rows = []
for run in RUNS:
    for ef in glob.glob(str(ROOT / run / "*.errors.json")):
        pid = Path(ef).name.split("__")[0]
        work = Path(glob.glob(str(ROOT / run / "work" / "*"))[0])
        log = json.load(open(work / "log.json"))
        gtn = gt_notes_per_measure(pid)
        errs = [e for e in json.load(open(ef)) if e["kind"] != "lyric"]
        for u in log["units"]:
            ms = [int(x) for x in re.findall(r"^m(\d+)", u["text"], re.M)]
            if (u.get("first") is None or u.get("last") is None) and ms:
                u["first"], u["last"] = min(ms), max(ms)
            if u.get("first") is None or u.get("last") is None:
                continue
            mine = [e for e in errs if e["gt_measure"] and re.match(r"\d+", str(e["gt_measure"])) and u["first"] <= int(re.match(r"\d+", str(e["gt_measure"])).group()) <= u["last"]]
            notes = sum(gtn[k] for k in range(u["first"], u["last"] + 1))
            nm = normal(work / f"{u['unit']}.jpg", STAVES[pid])
            rows.append({"run": run.split("/")[-1], "piece": pid, "unit": u["unit"], "first": u["first"], "last": u["last"],
                         "notes": notes, "errors": len(mine), "kinds": dict(collections.Counter(kind(e) for e in mine)), **nm})
        print(run, pid, len(log["units"]), "units", file=sys.stderr)

Path(__file__).with_name("systems.json").write_text(json.dumps(rows, indent=1))

# ---- tables
def acc(rs):
    n, e = sum(r["notes"] for r in rs), sum(r["errors"] for r in rs)
    return f"{len(rs):3} systems, {n:5} notes, {e:4} errors = {100 * (1 - e / max(n, 1)):.1f} %"
print("\nnormal vs not normal (image the LLM read)")
for pid in sorted({r["piece"] for r in rows}) + ["all"]:
    rs = [r for r in rows if pid in ("all", r["piece"])]
    print(f"  {pid:16} normal: {acc([r for r in rs if r['ok']])} | not normal: {acc([r for r in rs if not r['ok']])}")
print("\nerror kinds, normal / not normal")
for ok in (True, False):
    c = collections.Counter()
    for r in rows:
        if r["ok"] == ok:
            c.update(r["kinds"])
    print(f"  {'normal' if ok else 'not normal'}:", dict(c.most_common()))
