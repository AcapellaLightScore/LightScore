import json,re,sys
from pathlib import Path
for lp in sorted(Path("runs").glob("*/work/*/log.json")):
    try: L=json.loads(lp.read_text())
    except Exception as e: print(lp,"ERR",e); continue
    us=L.get("units",[])
    nofirst=[u["unit"] for u in us if u.get("first") is None and "s" in u["unit"]]
    empty=[u["unit"] for u in us if not u.get("text")]
    keyfix=[f for f in L.get("fixes",[]) if "key" in f]
    notnorm=[u["unit"] for u in us if u.get("normal") and not u["normal"].get("ok")]
    whole=[u["unit"] for u in us if "s" not in u["unit"]]
    # range vs first/last
    rng=[]
    for u in us:
        ms=[int(m) for m in re.findall(r"^m(\d+)",u.get("text",""),re.M)]
        if ms and u.get("first") is not None and (min(ms)!=u["first"] or (u.get("last") and max(ms)!=u["last"])):
            rng.append((u["unit"],u["first"],u.get("last"),min(ms),max(ms)))
    print(str(lp)[5:70],"units",len(us),"nofirst",nofirst,"empty",empty,"whole",whole,"keyfix",keyfix,"notnormal",len(notnorm),"rngdiff",rng[:6], "spots" , len(L.get("uncertain_spots",[])) if "uncertain_spots" in L else None)
