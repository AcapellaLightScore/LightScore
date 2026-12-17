"""Free replay of the grace-note rule (harness-v29): which cells a stored run would mark "grace", with the
GT's grace notes in that measure. Usage: uv run python experiments/2026-12-17_accidentals/replay_grace.py <run> ..."""
import json, os, re, sys, tempfile
from pathlib import Path
from types import SimpleNamespace
import music21
from scaneval import arbiter, manifest
ROOT = Path(os.environ["SCANEVAL_DATA"])
arbiter.decide = lambda d, png, call, seed="1", notes=None: (setattr(d, "verdict", "neither") or [])
tmp = Path(tempfile.mkdtemp(prefix="replay_grace_"))
gtc = {}
def gt_graces(pid, part_i, meas):
    if pid not in gtc:
        s = music21.converter.parse(str(ROOT / manifest.piece(pid)["ground_truth"]["normalized"]))
        gtc[pid] = [{int(re.match(r"\d+", str(m.number)).group()): sum(1 for n in m.recurse().notes if n.duration.isGrace)
                     for m in p.getElementsByClass(music21.stream.Measure) if re.match(r"\d+", str(m.number))} for p in s.parts]
    ps = gtc[pid]
    return ps[part_i].get(meas) if part_i < len(ps) else None
tot = 0
for run in sys.argv[1:]:
    for W in sorted((ROOT / "runs" / run / "work").glob("*__*__*")):
        pid, kind = W.name.split("__")[:2]
        L = json.load(open(W / "log.json"))
        lines = (W / "scoretext.txt").read_text().splitlines()
        part_ids = [p.split("=")[0].strip() for p in lines[0][len("PARTS:"):].split(";")]
        located = [s["staves"] for page in L.get("located") or [] for sheet in page for s in sheet.get("systems", [])]
        units = [SimpleNamespace(label=u["unit"], index=0, staves=located[i] if i < len(located) else None,
                                 text=u.get("first_text") or u["text"], first=u["first"], last=u["last"], normal=u.get("normal") or {},
                                 image=("image/jpeg", (W / f"{u['unit']}.jpg").read_bytes())) for i, u in enumerate(L["units"])]
        status = {}
        out = tmp / pid / kind; out.mkdir(parents=True, exist_ok=True)
        try:
            arbiter.second_channel(units, part_ids, out, (L.get("overview") or {}).get("key_fifths"), lambda *a: None,
                                   workers=1, homr_results=arbiter.read_units(units, W / "homr"), status=status, check_divided=False)
        except Exception as e:
            print("fail", pid, kind, e); continue
        for (lab, li, pi), st in status.items():
            if st != "grace": continue
            u = next(x for x in units if x.label == lab)
            ln = [l for l in u.text.splitlines() if re.match(r"m\d", l)][li]
            m = int(re.match(r"m(\d+)", ln).group(1)); tot += 1
            cell = arbiter.split_line(ln)[1].get(part_ids[pi], "")
            print(f"{run} {pid} {kind} m{m} {part_ids[pi]}: GT graces {gt_graces(pid, pi, m)} | {cell[:80]}")
print("grace-marked cells:", tot)
