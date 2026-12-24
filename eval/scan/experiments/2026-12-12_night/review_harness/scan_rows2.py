import json, collections, re
from pathlib import Path
rows=[json.loads(l) for l in Path("runs/results.jsonl").read_text().splitlines() if l.strip()]
for r in rows[-45:]:
    if not r["pred_path"] or "harness" not in r["method"]: continue
    c=r["metrics"]["counts"]
    ne=c["pitch"]+c["duration"]+c["missing"]+c["extra"]
    ep=Path("runs")/r["run_id"]/(Path(r["pred_path"]).stem+".errors.json")
    off=collections.Counter(); kinds=collections.Counter()
    if ep.exists():
        for e in json.loads(ep.read_text()):
            kinds[e["kind"]]+=1
            if e["gt_measure"] is not None and e["pred_measure"] is not None and e["kind"] in("pitch","duration","missing","extra"):
                g=re.match(r"\d+",e["gt_measure"]); p=re.match(r"\d+",e["pred_measure"])
                off[int(p.group())-int(g.group())]+=1
    items=sum(kinds[k] for k in("pitch","duration","missing","extra"))
    print(r["run_id"][5:], r["piece"][:18], r["input"], "note_errors",ne,"items",items, "mm/me",kinds["measure_missing"],kinds["measure_extra"], "off",dict(off), "keys", [k for k in (r.get("extra") or {}) if "unc" in k])
