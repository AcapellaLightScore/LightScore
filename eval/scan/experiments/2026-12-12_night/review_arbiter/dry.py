"""Free dry replay of arbiter.second_channel on stored runs: the arbiter call is a stub (no LLM)."""
import sys, json, glob, copy, re
from pathlib import Path
from types import SimpleNamespace
from scaneval import arbiter, homr
ROOT = Path("<SCANEVAL_DATA>")
OUT = Path("<SCRATCH>/review_arbiter")

def load(run):
    w = Path(glob.glob(str(ROOT / "runs" / run / "work/*"))[0])
    log = json.load(open(w / "log.json"))
    units, hr = [], {}
    for x in log["units"]:
        img = w / "homr" / f"{x['unit']}.jpg"
        if not img.exists():
            img = w / f"{x['unit']}.jpg"
        units.append(SimpleNamespace(label=x["unit"], index=0, staves=None, text=x["text"], image=("image/jpeg", img.read_bytes())))
        lg = w / "homr" / f"{x['unit']}.homr.log"
        if lg.exists():
            st = homr.read(w / "homr" / f"{x['unit']}.jpg")
            if st: hr[x["unit"]] = st
    head = (w / "scoretext.txt").read_text().splitlines()[0]
    part_ids = [p.split("=")[0].strip() for p in head[len("PARTS:"):].split(";")]
    return w, log, units, hr, part_ids

if __name__ == "__main__":
    run = sys.argv[1]
    w, log, units, hr, part_ids = load(run)
    print(run, part_ids, len(units), "units", len(hr), "homr")
    for lab, st in hr.items():
        print(lab, [(s.clef, len(s.measures), sum(e.x is not None for m in s.measures for e in m), sum(len(m) for m in s.measures)) for s in st],
              "lines", len([l for l in next(u for u in units if u.label == lab).text.splitlines() if re.match(r"m\d", l)]))
    calls = []
    def call(system, images, user):
        calls.append(user); return SimpleNamespace(text='{"choice": "neither"}', cost_usd=0)
    hr0 = copy.deepcopy(hr)
    d, _ = arbiter.second_channel(units, part_ids, OUT / run, 0, call, homr_results=hr)
    import collections
    print("disputes", len(d), collections.Counter((x.verdict, x.extra.get("located")) for x in d))
    print("clef_fix", [(x.unit, x.part, x.extra.get("clef_fix"), x.clef) for x in d if x.extra.get("clef_fix")])
    changed = [l for l in hr if [len(s.measures) for s in hr[l]] != [len(s.measures) for s in hr0[l]]]
    print("homr_results mutated for", changed)
    d2, _ = arbiter.second_channel(units, part_ids, OUT / (run + "_2"), 0, call, homr_results=hr)
    print("second pass disputes", len(d2), "keys only in 2nd:", sorted(set((x.unit, x.key()) for x in d2) - set((x.unit, x.key()) for x in d)))
