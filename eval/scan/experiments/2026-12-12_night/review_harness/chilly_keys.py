import json,re
from pathlib import Path
for run in ["2026-12-11_chilly-v10","2026-12-12_chilly-v5"]:
    for lp in Path("runs",run,"work").glob("*/log.json"):
        L=json.loads(lp.read_text())
        print(run, L.get("fixes"), list(L.keys()))
        for u in L["units"]:
            ks=[(m.group(1),m.group(2)) for m in re.finditer(r"^m(\d+)[^|]*?key=(-?\d+)",u["text"],re.M)]
            print(" ",u["unit"],u["first"],u["last"],u["normal"].get("ok"),ks)
        print(L.get("uncertain"))
        print(L.get("uncertain_spots"))
