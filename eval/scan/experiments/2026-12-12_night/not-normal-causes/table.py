import sys, json
from pathlib import Path
HERE = Path(__file__).resolve().parent
def show(name, only_diff=False):
    d = json.load(open(HERE / f"result_{name}.json"))["systems"]
    for k, v in d.items():
        r, r16, ind = v["ref"], v["ref16"], v["indep"]
        if only_diff and r["ok"] and r16["ok"] and ind["off"] < 0.03 and ind["seen"] > 0.6: continue
        f = lambda q: f"{'N' if q['ok'] else '-'} tr{q.get('traced','-')} b{q.get('bend','-')} t{q.get('tilt','-')} c{q.get('cover','-')}"
        print(f"{k:22} {v['how'][:18]:18} ref[{f(r):30}] ref16[{f(r16):30}] indep rows{ind['rows']} off{ind['off']:.3f} seen{ind['seen']:.2f}")
if __name__ == "__main__":
    show(sys.argv[1], len(sys.argv) > 2)
