import json, sys
from collections import Counter
S = json.load(open(sys.argv[1]))
tot = sum(s["errors"] for s in S)
print("systems", len(S), "with errors", sum(1 for s in S if s["errors"]), "errors", tot)
allst = Counter()
for s in S: allst.update(s["status"])
print("cell status overall", allst.most_common())
# error concentration
es = sorted((s["errors"] for s in S), reverse=True)
for k in (5, 10, 20, 44):
    print(f"top {k} systems by TRUE errors hold {sum(es[:k])}/{tot}")
# per status code: error rate of systems containing it
def risk(s, w):
    c = s["status"]; cells = s["cells"]
    r = sum(w.get(k, 0) * v for k, v in c.items())
    r += w.get("_repaired", 0) * s["repaired"] + w.get("_problems", 0) * s["problems_left"] + w.get("_notnormal", 0) * (not s["normal_ok"])
    return r / (cells if w.get("_per_cell") else 1)
W = {
 "count unconfirmed": {k: 1 for k in allst if k != "confirmed"},
 "share unconfirmed": {**{k: 1 for k in allst if k != "confirmed"}, "_per_cell": 1},
 "weighted": {"unread": 1, "rhythm": 1, "crossing": 1, "llm": 2, "llm~": 3, "homr~": 3, "homr": 0.5, "neither": 3, "nocrop": 3, "unchecked": 2, "system": 3, "_repaired": 2, "_problems": 3, "_notnormal": 3},
}
for name, w in W.items():
    print("\n==", name)
    for scope in ("pdf", "photo", "all"):
        T = [s for s in S if scope == "all" or s["input"] == scope]
        te = sum(s["errors"] for s in T)
        R = sorted(T, key=lambda s: -risk(s, w))
        line = []
        for frac in (0.05, 0.10, 0.20, 0.30):
            k = round(frac * len(R)); line.append(f"{int(frac*100)}%->{sum(s['errors'] for s in R[:k])}/{te}")
        print(f"  {scope:5} ({len(T)} sys):", "  ".join(line))
    # per job: escalate top 1 / 2 systems
    jobs = {}
    for s in S: jobs.setdefault((s["piece"], s["input"]), []).append(s)
    for k in (1, 2, 3):
        caught = 0
        for j, T in jobs.items():
            R = sorted(T, key=lambda s: -risk(s, w)); caught += sum(s["errors"] for s in R[:k])
        print(f"  top {k} per piece: {caught}/{tot}")
