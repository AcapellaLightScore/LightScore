import json,re
from pathlib import Path
n=nopipe=bad=0; sep=0
for lp in sorted(Path("runs").glob("*/work/*/log.json")):
    L=json.loads(lp.read_text())
    for u in L.get("units",[]):
        for ln in u.get("text","").splitlines():
            n+=1
            if "|" not in ln: nopipe+=1; print("NOPIPE",lp,ln[:80])
            if re.search(r"\S\||\|\S",ln): sep+=1
        bad+=sum("unreadable token" in p for p in u.get("problems_left",[]))
        for p in u.get("problems_left",[]):
            if "unreadable" in p: print(str(lp)[5:40],u["unit"],p[:100])
print(n,"lines; no pipe",nopipe,"; pipe without spaces",sep,"; unreadable tokens left",bad)
