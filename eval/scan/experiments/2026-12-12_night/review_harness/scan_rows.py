import json, collections, re
from pathlib import Path
rows=[json.loads(l) for l in Path("runs/results.jsonl").read_text().splitlines() if l.strip()]
print(len(rows))
for r in rows:
    mk=r["metrics"].get("marking")
    ex=r.get("extra") or {}
    if mk is None and "uncertain_spots" not in ex: continue
    c=r["metrics"]["counts"]
    ne=c["pitch"]+c["duration"]+c["missing"]+c["extra"]
    tot=(mk or {}).get("errors_marked",0)+(mk or {}).get("errors_unmarked",0) if mk and "error" not in mk else None
    ep=Path("runs")/r["run_id"]/(Path(r["pred_path"]).stem+".errors.json") if r["pred_path"] else None
    off=collections.Counter(); kinds=collections.Counter()
    if ep and ep.exists():
        for e in json.loads(ep.read_text()):
            kinds[e["kind"]]+=1
            if e["gt_measure"] is not None and e["pred_measure"] is not None and e["kind"] in("pitch","duration","missing","extra"):
                g=re.match(r"\d+",e["gt_measure"]); p=re.match(r"\d+",e["pred_measure"])
                off[int(p.group())-int(g.group())]+=1
    print(r["run_id"], r["piece"], r["input"], r["method"][-30:], "note_errors",ne,"marking_total",tot, "mm",kinds["measure_missing"],kinds["measure_extra"], "offsets",dict(off), "spots",len(ex.get("uncertain_spots") or []), mk if mk and "error" in mk else "")
