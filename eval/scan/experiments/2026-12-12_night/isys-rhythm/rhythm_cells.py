"""List every measure x part cell of the v7 replay that has a rhythm error, GT vs prediction text."""
import json, re, collections
from pathlib import Path
OUT = Path(__file__).parent
errs = json.load(open(OUT / "v7_replay.errors.json"))
def cells(path):
    d = {}
    for ln in open(path).read().splitlines()[1:]:
        m = re.match(r"m(\d+)([^|]*)\|(.*)", ln)
        if not m: continue
        segs = [s.split(":", 1)[1].strip() for s in m.group(3).split(" | ")] if " | " in m.group(3) else [s.split(":",1)[1].strip() for s in m.group(3).split("|")]
        d[int(m.group(1))] = (m.group(2).strip(), segs)
    return d
g, p = cells(OUT / "gt_scoretext.txt"), cells(OUT / "v7_replay.scoretext.txt")
PARTS = ["Sop.", "Sopran", "Alt", "Tenor", "Bass"]
cnt = collections.defaultdict(collections.Counter)
for e in errs:
    if e["kind"] in ("pitch", "duration", "missing", "extra"):
        cnt[(int(e["gt_measure"]), e["part"])][e["kind"]] += 1
strip = lambda s: re.sub(r'"[^"]*"', "", s)
tot = collections.Counter()
for (m, part), c in sorted(cnt.items(), key=lambda x: (x[0][0], PARTS.index(x[0][1]))):
    rh = c["duration"] + c["missing"] + c["extra"]
    tot["rhythm"] += rh; tot["pitch"] += c["pitch"]
    if rh:
        i = PARTS.index(part)
        print(f"m{m} [{g[m][0]} / {p[m][0]}] {part}: {dict(c)}\n     GT  {strip(g[m][1][i])}\n     PRD {strip(p[m][1][i])}")
print(tot)
