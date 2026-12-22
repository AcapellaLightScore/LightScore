"""Free: apply the current escalate rules to the stored answers of a run (no model call). Usage (from eval/scan, SCANEVAL_DATA set): uv run python experiments/2026-12-15_escalation/replay_rules.py <out.json>"""
import json, sys
from pathlib import Path
from scaneval import escalate, manifest
run = manifest.ROOT / "runs" / "2026-12-15_v27-dev"; out = run / "escalate" / "gpt-6.2-sol-high"
def never(*a, **k): raise RuntimeError("not stored")
rows = []
for w in sorted((run / "work").glob("*__*")):
    job = escalate.load_job(w)
    gt = manifest.ROOT / manifest.piece(job.piece)["ground_truth"]["normalized"]
    r = escalate.escalate_job(job, out / f"{job.piece}__{job.kind}", "openai", "gpt-6.2-sol", "high", call=never, gt=gt)
    assert not r["failed"], r["failed"]
    rows.append(r)
    print(f"{job.piece:28} {job.kind:5} chg {r['cells_changed']:3} rej {r['cells_rejected']:2} err {r['errors_before']:3}->{r['errors_after']:3} (fixed {r['fixed']}, new {r['introduced']}) lyr {r['lyric_errors_before']}->{r['lyric_errors_after']}  acc {r['accuracy_before']:.4f}->{r['accuracy_after']:.4f}", flush=True)
json.dump(rows, open(sys.argv[1], "w"), indent=0)
for kind in ("pdf", "photo"):
    R = [r for r in rows if r["input"] == kind and r["piece"] != "in-the-bleak"]
    s = lambda k: sum(r[k] for r in R)
    print(kind, "errors", s("errors_before"), "->", s("errors_after"), "fixed", s("fixed"), "new", s("introduced"), "lyrics", s("lyric_errors_before"), "->", s("lyric_errors_after"), "changed", s("cells_changed"), "rejected", s("cells_rejected"))
