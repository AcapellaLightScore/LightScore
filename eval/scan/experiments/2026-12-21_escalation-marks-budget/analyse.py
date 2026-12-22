"""E2/E3 tables from collect.py output: python analyse.py data.jsonl (SCANEVAL_DATA set)."""
import json, sys
from scaneval import manifest
from collections import Counter, defaultdict
rows = [json.loads(l) for l in open(sys.argv[1])]
runcost = {}
for l in open(manifest.ROOT / "runs" / "results.jsonl"):
    r = json.loads(l); runcost[(r["run_id"], r["piece"], r.get("input"))] = r.get("cost_usd")
def group(r):
    if r["run"] == "2026-12-15_v27-dev":
        return "dev-" + r["kind"] + ("-bleak" if r["piece"] == "in-the-bleak" else "")
    return "newpdf"
# ---- E2: error cells after full escalation, by kind of cell
E2 = defaultdict(Counter)
for r in rows:
    g = group(r)
    full = max(r["after"], key=lambda k: int(k[3:]) if k.startswith("top") else -1)
    after = r["after"][full]["cells"]; before = r["before"]["cells"]
    marked = set()
    for s in r["systems"]:
        for c in s["cells"]:
            marked.add(c)
            kind = "changed" if c in s["changed"] else "rejected" if c in s["rejected"] else "same"
            if s["error"]: kind = "failed"
            E2[g][kind] += 1; E2[g][kind + "_err"] += after.get(c, 0) > 0; E2[g][kind + "_errn"] += after.get(c, 0)
            E2[g][kind + "_errbefore"] += before.get(c, 0) > 0
    unm_err = sum(n > 0 for c, n in after.items() if c not in marked)
    E2[g]["unmarked"] += r["n_cells"] - len(marked); E2[g]["unmarked_err"] += unm_err
    E2[g]["unmarked_errn"] += sum(n for c, n in after.items() if c not in marked)
print("E2: cells with >=1 note error after escalation")
for g, c in sorted(E2.items()):
    print(" ", g)
    for k in ("changed", "same", "rejected", "failed", "unmarked"):
        if c[k]:
            print(f"    {k:9} {c[k]:6} cells, with error after {c[k+'_err']:4} ({100*c[k+'_err']/c[k]:.1f} %), errors {c[k+'_errn']}"
                  + (f", with error before {c[k+'_errbefore']}" if k != "unmarked" else ""))
# ---- E3
print("\nE3: policies (errors after, escalation cost, pieces >= 99 %)")
pols = ["top0", "top1", "top2", "top3", "top5", "top8", "all", "min2", "min3", "min4", "min6"]
for g in sorted({group(r) for r in rows}):
    rs = [r for r in rows if group(r) == g]
    print(" ", g, len(rs), "jobs")
    for p in pols:
        err = cost = n99 = worst = 0; secs = []
        for r in rs:
            n = len(r["systems"])
            if p == "all": key = f"top{n}"; sel = r["systems"]
            elif p.startswith("top"):
                k = min(int(p[3:]), n); key = f"top{k}" if f"top{k}" in r["after"] else f"top{n}"; sel = r["systems"][:k]
            else:
                key = p; sel = [s for s in r["systems"] if len(s["cells"]) >= int(p[3:])]
            a = r["after"][key]; err += a["errors"]; n99 += a["acc"] >= 0.99
            c = sum(s["cost"] for s in sel); cost += c; worst = max(worst, c)
        print(f"    {p:5} errors {err:4}  cost {100*cost:6.1f} ct ({100*cost/len(rs):4.1f}/piece, max {100*worst:4.1f})  >=99 %: {n99}/{len(rs)}")

print("\nE3: cap in ct per piece (systems in rank order while the sum stays under the cap; a prefix not scored is")
print("rounded down to the nearest scored one, errors then an upper bound)")
for cap in (5, 10, 15, 20, 30):
    out = {}
    for r in rows:
        cum = k = 0
        for s in r["systems"]:
            if cum + s["cost"] * 100 > cap:
                break
            cum += s["cost"] * 100; k += 1
        kk = max(int(x[3:]) for x in r["after"] if x.startswith("top") and int(x[3:]) <= k)
        a = r["after"][f"top{kk}"]; o = out.setdefault(group(r), [0, 0, 0, 0, 0])
        o[0] += a["errors"]; o[1] += sum(s["cost"] for s in r["systems"][:kk]) * 100; o[2] += 1; o[3] += kk != k; o[4] += a["acc"] >= 0.99
    print(f"  cap {cap:2} ct: " + "; ".join(f"{g} errors {v[0]}, {v[1]/v[2]:.1f} ct/piece, >=99 % {v[4]}/{v[2]}, rounded {v[3]}" for g, v in sorted(out.items())))
for grp in sorted({group(r) for r in rows}):
    cs = [runcost.get((r["run"], r["piece"], r["kind"])) for r in rows if group(r) == grp]
    cs = [c for c in cs if c]
    if cs:
        print(f"  reading cost {grp}: {100*sum(cs)/len(cs):.1f} ct per piece (max {100*max(cs):.1f})")
