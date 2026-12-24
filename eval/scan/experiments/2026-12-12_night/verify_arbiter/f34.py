import sys, json, glob, copy, re, collections
from pathlib import Path
from types import SimpleNamespace
import numpy as np, cv2
from scaneval import arbiter, homr
OUT = Path("<SCRATCH>/verify_arbiter")
def load(run):
    w = Path(glob.glob(f"runs/{run}/work/*")[0])
    log = json.load(open(w / "log.json"))
    units, hr = [], {}
    for x in log["units"]:
        img = w / "homr" / f"{x['unit']}.jpg"
        if not img.exists(): img = w / f"{x['unit']}.jpg"
        units.append(SimpleNamespace(label=x["unit"], text=x["text"], image=("image/jpeg", img.read_bytes())))
        if (w / "homr" / f"{x['unit']}.homr.log").exists():
            st = homr.read(w / "homr" / f"{x['unit']}.jpg")
            if st: hr[x["unit"]] = st
    head = (w / "scoretext.txt").read_text().splitlines()[0]
    pids = [p.split("=")[0].strip() for p in head[len("PARTS:"):].split(";")]
    return units, hr, pids
def call(system, images, user): return SimpleNamespace(text='{"choice": "neither"}', cost_usd=0)
run = sys.argv[1]
units, hr, pids = load(run)
hr0 = copy.deepcopy(hr)
d, _ = arbiter.second_channel(units, pids, OUT / run, 0, call, homr_results=hr)
print(run, "disputes", len(d), collections.Counter((x.verdict, x.extra.get("located")) for x in d))
mut = [l for l in hr if hr[l] != hr0[l]]
print("mutated units:", mut)
# finding 3: nocrop disputes where all known xs are inside barline cell
for x in d:
    if x.verdict == "nocrop":
        xs = x.extra.get("xs")
        gray = cv2.imdecode(np.frombuffer(next(u for u in units if u.label==x.unit).image[1], np.uint8), 0)
        g = arbiter.system_geometry(gray, x.extra["staves"], arbiter.staff_hints(hr[x.unit]))
        if g is None: print(" nocrop", x.unit, x.key(), "geometry None"); continue
        b = arbiter.measure_bounds(g.bars, g.strips[0].shape[1], x.measures_in_unit)
        sx = [None if v is None else round(g.to_strip(v)) for v in (xs or [])]
        cell = (b[x.line], b[x.line+1]) if b else None
        known = [v for v in sx if v is not None]
        ins = [v for v in known if cell and cell[0] <= v <= cell[1]]
        print(" nocrop", x.unit, x.key(), "xs", sx, "cell", cell, f"inside {len(ins)}/{len(known)} known of {len(sx)}", "pos_bounds", arbiter.position_bounds(x, g) is not None)
# finding 4: second call with same dict
units2, _, _ = load(run)
d2, _ = arbiter.second_channel(units2, pids, OUT / (run + "_2"), 0, call, homr_results=hr)
k = lambda x: (x.unit, x.key())
print("2nd call disputes", len(d2), "only in 2nd:", sorted(set(map(k, d2)) - set(map(k, d))), "only in 1st:", sorted(set(map(k, d)) - set(map(k, d2))))
# hints: geometry with original vs mutated
for l in mut:
    u = next(u for u in units if u.label == l)
    gray = cv2.imdecode(np.frombuffer(u.image[1], np.uint8), 0)
    h0, h1 = arbiter.staff_hints(hr0[l]), arbiter.staff_hints(hr[l])
    n0, n1 = [len(h) for h in h0], [len(h) for h in h1]
    if n0 == n1: print(" ", l, "hints same count", n0); continue
    g0 = arbiter.system_geometry(gray, len(hr0[l]), h0); g1 = arbiter.system_geometry(gray, len(hr[l]), h1)
    print(" ", l, "hints", n0, "->", n1, "geometry orig:", None if g0 is None else len(g0.staves), "mutated:", None if g1 is None else len(g1.staves))
