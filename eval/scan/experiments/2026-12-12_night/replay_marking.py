"""Replay the second channel on a stored harness run (paid: only the arbiter calls for cells that
still differ, a few cents) and score the per-cell marking. Usage: replay_marking.py <run dir> <piece>"""
import sys, json, re, glob
from pathlib import Path
from types import SimpleNamespace
from scaneval import arbiter, llm, scoretext, evaluate, events, marking
from scaneval.runners.harness import _uncertain_spots, _uncertain

ROOT = Path(__file__).resolve().parents[2]
run, pid = ROOT / sys.argv[1], sys.argv[2]
W = Path(glob.glob(str(run / "work" / "*"))[0])
L = json.load(open(W / "log.json"))
head = (W / "scoretext.txt").read_text().splitlines()[0]
part_ids = [p.split("=")[0].strip() for p in head[len("PARTS:"):].split(";")]
units = [SimpleNamespace(label=u["unit"], index=0, staves=len(part_ids), text=u["text"], first=u["first"], last=u["last"],
                         normal=u.get("normal") or {}, image=("image/jpeg", (W / f"{u['unit']}.jpg").read_bytes()))
         for u in L["units"]]
out = Path("<SCRATCH>") / f"replay_marking_{pid}_{run.name}"
hr = arbiter.read_units(units, W / "homr")
status = {}
call = lambda s, i, u: llm.complete("openai", "gpt-6.1-terra", s, i, u, effort="low", max_tokens=4000)
disputes, res = arbiter.second_channel(units, part_ids, out, (L.get("overview") or {}).get("key_fifths"), call, homr_results=hr, status=status)
text = head + "\n" + "\n".join(u.text for u in units)
time_sig = (L.get("overview") or {}).get("time")
if time_sig and "time=" not in text.splitlines()[1].split("|")[0]:
    ln = text.splitlines(); ln[1] = ln[1].replace(" |", f" time={time_sig} |", 1); text = "\n".join(ln)
x = out / "replay.musicxml"
scoretext.to_musicxml(text, x, pitch_mode="written")
gt = events.extract(ROOT / f"benchmark/gt/{pid}.musicxml"); pr = events.extract(x)
r = evaluate.compare(gt, pr)
import collections
print(pid, run.name, "accuracy", round(r.summary()["note_accuracy"], 4), "arbiter $", round(sum(c.cost_usd for c in res), 3),
      "status", dict(collections.Counter(status.values())))
for name, spots in [("cells (v11)", _uncertain_spots(units, disputes, status)), ("systems (v10)", _uncertain_spots(units, disputes, None))]:
    m = marking.marked_metrics(gt, pr, r, spots)
    print(f"  {name:14} marked {m['marked_share']:.1%} | outside {m['accuracy_unmarked']:.2%} ({m['errors_unmarked']} errors) | inside {m['accuracy_marked']:.1%} ({m['errors_marked']}) | consistent {m['consistent']}")
print("  e.g.", _uncertain(_uncertain_spots(units, disputes, status), part_ids)[:4])
