"""Inside the cells rule R3 marks: do image signals separate good from bad cells further?"""
import json, sys, numpy as np
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from rules import RULES
d = json.load(open(sys.argv[1])); R, TN, TE = d["rows"], d["total_notes"], d["total_errors"]
r3 = RULES["R3 any system: not confirmed, except arbiter->homr on normal systems"]
M = [r for r in R if r3(r)]
print("marked cells", len(M), "notes", sum(r["notes"] for r in M), "errors", sum(r["errors"] for r in M))
for f in ["st_bend", "st_tilt", "st_cover", "st_trace_off", "l_cover", "l_bend", "l_off", "l_slope", "l_comb", "l_strong", "l_trace_off", "sys_bend", "sys_cover"]:
    g = np.array([r[f] for r in M if r["errors"] == 0 and r.get(f) is not None]); b = np.array([r[f] for r in M if r["errors"] > 0 and r.get(f) is not None])
    # best single threshold: unmark the side with fewer errors; report notes freed vs errors released
    best = None
    vals = sorted(set(round(r[f], 2) for r in M if r.get(f) is not None))
    for t in vals:
        for side in ("<=", ">"):
            sel = [r for r in M if r.get(f) is not None and ((r[f] <= t) if side == "<=" else (r[f] > t))]
            n = sum(r["notes"] for r in sel); e = sum(r["errors"] for r in sel)
            if e <= 3 and (best is None or n > best[0]):
                best = (n, e, side, t, len(sel))
    if best is None: best = (0, 0, "-", 0, 0)
    print(f"{f:13} good med {np.median(g):6.2f} bad med {np.median(b):6.2f} | best unmark (<=3 errors released): {best[2]} {best[3]} frees {best[0]} notes ({best[0]/TN:.1%}), {best[4]} cells, releases {best[1]} errors")
print("\nstatus x st_ok inside marks:")
import collections
c = collections.defaultdict(lambda: [0, 0, 0, 0])
for r in M:
    k = (r["sys_ok"], r["status"], r.get("st_ok")); c[k][0] += 1; c[k][1] += r["notes"]; c[k][2] += r["errors"]; c[k][3] += r["errors"] > 0
for k in sorted(c, key=str): print(" ", k, "cells %d notes %d errors %d bad cells %d" % tuple(c[k]))
print("\nper-staff quality instead of per-system (all cells):")
for name, rule in {"staff not ok (st_ok False) + undecided": lambda r: (not r.get("st_ok", False)) or r["status"] in ("d_neither", "d_nocrop"),
                   "staff not ok AND not confirmed; + undecided": lambda r: ((not r.get("st_ok", False)) and r["status"] != "agree") or r["status"] in ("d_neither", "d_nocrop"),
                   "local: l_cover<0.6 or l_bend>0.5 ; + undecided": lambda r: (r.get("l_cover", 0) < 0.6 or r.get("l_bend", 9) > 0.5) or r["status"] in ("d_neither", "d_nocrop")}.items():
    mk = [r for r in R if rule(r)]; nm = sum(r["notes"] for r in mk); em = sum(r["errors"] for r in mk)
    print(f"  {name:50} marked {nm/TN:6.1%} errors inside {em/max(1,TE):6.1%} outside {TE-em} acc.out {1-(TE-em)/(TN-nm):.2%}")
