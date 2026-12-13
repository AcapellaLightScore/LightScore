"""Both metrics on the same predictions: scaneval's note accuracy next to the app's note F1.

For every recorded run in $SCANEVAL_DATA/runs/results.jsonl whose prediction file still exists,
compute
  - scaneval.evaluate (note accuracy with divided voices as lines, and without the split), and
  - the app's compareMusicXML (server/reference-comparison.ts, through tools/app-metric.ts)
against the same ground truth, and write one row per prediction.

    cd eval/scan
    SCANEVAL_DATA=/path/to/data uv run python tools/two_metrics.py --out /path/outside/the/repo

Reads files only: no model call, no network, nothing written into the data folder. The output
(two_metrics.jsonl, two_metrics.csv) names pieces and numbers only, no notes.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
REPO = HERE.parent.parent.parent

from scaneval import evaluate, manifest  # noqa: E402


def _ours(job: dict) -> dict:
    out = {"id": job["id"]}
    for name, split in (("split", True), ("plain", False)):
        try:
            s = evaluate.evaluate_files(job["gt"], job["pred"], split=split).summary()
            c = s["counts"]
            out[name] = {k: s[k] for k in ("note_accuracy", "pitch_accuracy", "duration_accuracy", "lyric_accuracy",
                                           "tie_accuracy", "rest_accuracy", "measure_accuracy", "note_errors")}
            out[name].update({k: c[k] for k in ("gt_notes", "pred_notes", "pitch", "spelling_only", "duration", "missing",
                                                "extra", "gt_lyrics", "lyric_errors", "gt_measures", "gt_ties", "tie_errors")})
        except Exception as e:  # a prediction that cannot be read is a row with an error, not a crash
            out[name] = {"error": f"{type(e).__name__}: {e}"[:200]}
    return out


def app_scores(jobs: list[dict], tmp: Path) -> dict[str, dict]:
    """The app's comparison for every job ({"id", "gt", "pred"}), by id. In batches of their own
    processes: one Node process over about 75 scores runs out of memory."""
    batches = [jobs[i:i + 12] for i in range(0, len(jobs), 12)]

    def batch(n: int) -> list[dict]:
        pairs = tmp / f"pairs-{n}.json"
        pairs.write_text(json.dumps([{k: j[k] for k in ("id", "gt", "pred")} for j in batches[n]]))
        run = subprocess.run(["node", "--import", "tsx", str(HERE / "app-metric.ts"), str(pairs)], cwd=REPO,
                             capture_output=True, text=True)
        pairs.unlink()
        if run.returncode != 0:
            raise SystemExit(f"app-metric.ts failed: {run.stderr[-400:]}")
        return [json.loads(line) for line in run.stdout.splitlines()]

    with ThreadPoolExecutor(3) as ex:
        return {r["id"]: r for rows in ex.map(batch, range(len(batches))) for r in rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="folder for two_metrics.jsonl and .csv (outside the repository)")
    ap.add_argument("--runs", default="", help="comma-separated run ids; default: every run with files")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    want = {r for r in a.runs.split(",") if r}
    rows = [json.loads(line) for line in (manifest.ROOT / "runs" / "results.jsonl").read_text().splitlines() if line.strip()]
    pieces = {p["id"]: p for p in manifest.load()["pieces"]}
    jobs, seen = [], set()
    for i, r in enumerate(rows):
        pred = manifest.ROOT / r["pred_path"] if r.get("pred_path") else None
        if pred is None or not pred.is_file() or r["piece"] not in pieces or (want and r["run_id"] not in want):
            continue
        if (r["run_id"], str(pred)) in seen:  # a re-scored row of the same file
            continue
        seen.add((r["run_id"], str(pred)))
        jobs.append({"id": str(i), "run": r["run_id"], "method": r["method"], "piece": r["piece"], "input": r["input"],
                     "gt": str(manifest.ROOT / pieces[r["piece"]]["ground_truth"]["normalized"]), "pred": str(pred)})
    print(f"{len(jobs)} predictions", file=sys.stderr)

    with ProcessPoolExecutor(a.workers) as ex:
        ours = {o["id"]: o for o in ex.map(_ours, jobs, chunksize=2)}
    app = app_scores(jobs, out)

    merged = []
    for j in jobs:
        m = {k: j[k] for k in ("run", "method", "piece", "input")}
        m["ours"] = {k: ours[j["id"]][k] for k in ("split", "plain")}
        m["app"] = app.get(j["id"], {"error": "no output"})
        merged.append(m)
    (out / "two_metrics.jsonl").write_text("".join(json.dumps(m) + "\n" for m in merged))

    def g(d, *path):
        for p in path:
            d = d.get(p) if isinstance(d, dict) else None
        return d

    with (out / "two_metrics.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["run", "piece", "input", "method", "note_acc_split", "note_acc_plain", "gt_notes_plain", "errors_plain",
                    "pitch", "duration", "missing", "extra", "spelling_only", "gt_ties", "tie_errors", "lyric_acc",
                    "app_note_f1", "app_note_precision", "app_note_recall", "app_ref_notes", "app_pred_notes",
                    "app_pitch_f1", "app_duration_f1", "app_lyrics_f1", "app_rests_f1", "app_key_f1", "app_clef_f1",
                    "app_part_measures_needing_edits", "gt_part_measures", "app_error"])
        for m in merged:
            o, p, n = m["ours"]["split"], m["ours"]["plain"], g(m["app"], "metrics", "notes") or {}
            w.writerow([m["run"], m["piece"], m["input"], m["method"], o.get("note_accuracy"), p.get("note_accuracy"),
                        p.get("gt_notes"), p.get("note_errors"), p.get("pitch"), p.get("duration"), p.get("missing"),
                        p.get("extra"), p.get("spelling_only"), p.get("gt_ties"), p.get("tie_errors"), p.get("lyric_accuracy"),
                        n.get("f1"), n.get("precision"), n.get("recall"), n.get("reference"), n.get("predicted"),
                        g(m["app"], "metrics", "pitch", "f1"), g(m["app"], "metrics", "duration", "f1"),
                        g(m["app"], "metrics", "lyrics", "f1"), g(m["app"], "metrics", "rests", "f1"),
                        g(m["app"], "metrics", "key", "f1"), g(m["app"], "metrics", "clef", "f1"),
                        m["app"].get("partMeasuresNeedingEdits"), p.get("gt_measures"), m["app"].get("error")])
    print(out / "two_metrics.csv")


if __name__ == "__main__":
    main()
