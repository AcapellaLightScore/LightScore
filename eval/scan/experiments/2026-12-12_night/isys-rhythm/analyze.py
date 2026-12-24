"""Free local analysis: GT scoretext, re-evaluation, per-unit / per-measure error attribution."""
import json, sys, collections
from pathlib import Path
from scaneval import events, evaluate, scoretext
OUT = Path(__file__).parent
RUN = Path("runs/2026-12-10_isys-v6")
W = next((RUN / "work").iterdir())
PRED = W / "prediction.musicxml"
GT = Path("benchmark/gt/i-sing-you-sing.musicxml")
gt_txt = scoretext.from_score(events.parse(GT), pitch_mode="written")
(OUT / "gt_scoretext.txt").write_text(gt_txt)
log = json.loads((W / "log.json").read_text())
# unit -> measure range from unit text
import re
unit_of = {}
for u in log["units"]:
    for ln in u["text"].splitlines():
        m = re.match(r"m(\d+)", ln)
        if m: unit_of[int(m.group(1))] = u["unit"]
g, p = events.extract(GT), events.extract(PRED)
res = evaluate.compare(g, p)
print("summary", {k: v for k, v in res.summary().items() if k != "counts"})
print("counts", res.summary()["counts"])
NOTE = {"pitch", "duration", "missing", "extra"}
per_unit = collections.defaultdict(collections.Counter)
per_meas = collections.defaultdict(collections.Counter)
for e in res.errors:
    if e.kind in ("measure_missing", "measure_extra"):
        print("STRUCT", e); continue
    if e.kind not in NOTE: continue
    pm = int(e.pred_measure) if e.pred_measure else None
    u = unit_of.get(pm, "?")
    per_unit[u][e.kind] += 1
    per_meas[(e.gt_measure, e.pred_measure)][e.kind] += 1
# notes from unaligned measures are not in errors as items; count separately
print("\nper unit (note errors from aligned measures):")
tot = 0
for u in sorted(per_unit):
    s = sum(per_unit[u].values()); tot += s
    print(f"  {u}: {s:4d} {dict(per_unit[u])}")
print("  total", tot)
print("\nmeasure alignment per part (gt->pred where numbers differ):")
for gp, pp in zip(g.parts, p.parts):
    gm, pm = evaluate.normalize_pickup(gp.measures, pp.measures)
    pairs = evaluate.align_measures(gm, pm)
    odd = [(gm[a].number if a is not None else None, pm[b].number if b is not None else None) for a, b in pairs
           if a is None or b is None or gm[a].number != pm[b].number]
    print(" ", gp.name, len(gm), len(pm), odd)
json.dump({f"{k[0]}->{k[1]}": dict(v) for k, v in per_meas.items()}, open(OUT / "per_measure_errors.json", "w"), indent=0)
print("\nper measure (gt->pred): errors")
for k in sorted(per_meas, key=lambda k: int(k[0] or 0)):
    print(f"  m{k[0]}->{k[1]} [{unit_of.get(int(k[1]) if k[1] else -1)}] {sum(per_meas[k].values())} {dict(per_meas[k])}")
