"""compare.py <name>...: per system, v5 verdict (N/-), how, comb-only numbers, for base and each run; only systems that are not normal or change anywhere."""
import sys, json
from pathlib import Path
HERE = Path(__file__).resolve().parent
names = ["base"] + sys.argv[1:]
R = {n: json.load(open(HERE / f"result_{n}.json"))["systems"] for n in names}
short = lambda h: {"one-stage": "1", "two-stage": "2", "three-stage": "3", "two-stage, 2 slices": "2/2", "two-stage, 3 slices": "2/3", "none": "x"}[h]
print("system".ljust(22) + "".join(n.ljust(26) for n in names))
for k in R["base"]:
    cells = [R[n][k] for n in names]
    if all(c["ref"]["ok"] for c in cells): continue
    print(k.ljust(22) + "".join(f"{'N' if c['ref']['ok'] else '-'}{'n' if c['q']['ok'] else '-'} {short(c['how']):3} off{c['indep']['off']:.3f} seen{c['indep']['seen']:.2f}".ljust(26) for c in cells))
for n in names:
    v = R[n]; b = R["base"]
    gain = [k.replace("i-sing-you-sing", "isys") for k in v if v[k]["ref"]["ok"] and not b[k]["ref"]["ok"]]
    lost = [k for k in v if not v[k]["ref"]["ok"] and b[k]["ref"]["ok"]]
    q = sum(c["q"]["ok"] for c in v.values())
    print(f"{n:8} v5-normal {sum(c['ref']['ok'] for c in v.values())}/51  own-check-normal {q}/51  gained {gain}  lost {lost}")
