"""Free: stored predictions of runs scored again with the current evaluation, next to the numbers
stored in runs/results.jsonl. Usage: uv run python experiments/2026-12-17_newpdf/rescore.py <run> ..."""
import json, sys

from scaneval import evaluate, manifest

rows = [json.loads(l) for l in open(manifest.ROOT / "runs" / "results.jsonl")]
for run in sys.argv[1:]:
    for r in rows:
        if r["run_id"] != run or not r.get("pred_path"):
            continue
        p = manifest.ROOT / r["pred_path"]
        if not p.exists():
            continue
        res = evaluate.evaluate_files(manifest.ROOT / manifest.piece(r["piece"])["ground_truth"]["normalized"], p)
        old, new = r["metrics"], res.summary()
        if (old["note_errors"], old["counts"]["lyric_errors"]) != (new["note_errors"], new["counts"]["lyric_errors"]):
            print(f"{run[:16]} {r['piece']:20} {r['input']:5} note errors {old['note_errors']} -> {new['note_errors']}, "
                  f"lyric errors {old['counts']['lyric_errors']} -> {new['counts']['lyric_errors']}", flush=True)
print("done")
