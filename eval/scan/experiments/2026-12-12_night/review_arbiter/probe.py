import sys, json, glob, copy, re, collections
from pathlib import Path
from types import SimpleNamespace
import numpy as np, cv2
sys.path.insert(0, str(Path(__file__).parent))
from dry import load, OUT
from scaneval import arbiter, homr
run = sys.argv[1]
w, log, units, hr, part_ids = load(run)
hr0 = copy.deepcopy(hr)
# 1. events without position: which
for lab, st in hr0.items():
    for si, s in enumerate(st):
        miss = [(mi, e.rest, e.dur) for mi, m in enumerate(s.measures) for e in m if e.x is None]
        if miss: print("nopos", lab, si, miss)
# 2. chords written high-to-low in LLM text
desc = 0; chords = 0
for u in units:
    for t in re.findall(r"\[([^\]]+)\]/", u.text):
        ps = [arbiter._P.match(p) for p in t.split()]
        if all(ps) and len(ps) > 1:
            n = [arbiter._num(q.group(1).upper(), int(q.group(3))) for q in ps]
            chords += 1; desc += n != sorted(n)
print("chords", chords, "not ascending", desc)
# 3. dry run, reasons for nocrop
def call(system, images, user): return SimpleNamespace(text='{"choice": "neither"}', cost_usd=0)
d, _ = arbiter.second_channel(units, part_ids, OUT / (run + "_p"), 0, call, homr_results=hr)
geo = {}
for x in d:
    u = next(q for q in units if q.label == x.unit)
    if x.unit not in geo:
        gray = cv2.imdecode(np.frombuffer(u.image[1], np.uint8), cv2.IMREAD_GRAYSCALE)
        geo[x.unit] = (arbiter.system_geometry(gray, x.extra["staves"], arbiter.staff_hints(hr[x.unit])),
                       arbiter.system_geometry(gray, x.extra["staves"], arbiter.staff_hints(hr0[x.unit])), gray.shape)
    g, g0, shape = geo[x.unit]
    if x.verdict == "nocrop" or x.extra.get("located") != "positions":
        xs = x.extra.get("xs")
        why = "nogeo" if g is None else None
        if g is not None:
            b = arbiter.measure_bounds(g.bars, g.strips[0].shape[1], x.measures_in_unit)
            sx = [None if v is None else round(g.to_strip(v)) for v in (xs or [])]
            why = f"bars={len(g.bars)} need {x.measures_in_unit+1} bounds={'y' if b else 'n'} xs={sx} cell={b[x.line:x.line+2] if b else None} prev={x.extra.get('prev_x')} next={x.extra.get('next_x')} rawxs={xs}"
        print(x.verdict, x.unit, x.key(), "staff", x.staff_index, why, "| geo with original hints:", "None" if g0 is None else "ok")
for lab, (g, g0, shape) in geo.items():
    if (g is None) != (g0 is None): print("GEOMETRY DIFFERS by mutation", lab)
    if g is not None:
        allx = [e.x for s in hr0[lab] for m in s.measures for e in m if e.x is not None]
        print(lab, "img w", shape[1], "x0", g.x0, "strip w", g.strips[0].shape[1], "homr x range", min(allx), max(allx), "-> strip", round(g.to_strip(min(allx))), round(g.to_strip(max(allx))))
