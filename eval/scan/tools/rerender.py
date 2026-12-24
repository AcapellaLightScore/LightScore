"""Write stored predictions again with the current output code, and score old and new.

Every harness run keeps its final ScoreText (work/<job>/scoretext.txt) and the overview with the
parts' clefs (work/<job>/log.json). This tool turns that text into MusicXML again with the current
scaneval.scoretext, puts the overview's clefs in (runs before harness-v21 did not store them in the
text), and scores the stored prediction and the new one with scaneval and with the app's
comparison. It measures changes to the output code without any model call.

    cd eval/scan
    SCANEVAL_DATA=/path/to/data uv run python tools/rerender.py --runs 2026-12-13_v20 --out /tmp/rr

Output: rerender.jsonl and rerender.csv in --out (numbers only), new predictions in --out/xml/.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from scaneval import manifest, scoretext  # noqa: E402
from two_metrics import _ours, app_scores  # noqa: E402


def with_clefs(text: str, log: dict) -> str:
    """The text with a CLEFS line from the overview, unless it has one."""
    lines = text.splitlines()
    if any(ln.upper().startswith("CLEFS:") for ln in lines):
        return text
    parts = (log.get("overview") or {}).get("parts") or []
    clefs = [(str(p.get("id", "")).strip(), str(p.get("clef", "")).strip().lower()) for p in parts]
    clefs = [(i, c) for i, c in clefs if i and c in scoretext.CLEFS]
    if not clefs:
        return text
    at = next((k + 1 for k, ln in enumerate(lines) if ln.upper().startswith("PARTS:")), 0)
    lines.insert(at, "CLEFS: " + "; ".join(f"{i}={c}" for i, c in clefs))
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", required=True, help="comma-separated run ids under $SCANEVAL_DATA/runs")
    ap.add_argument("--out", required=True, help="folder outside the repository")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    out = Path(a.out)
    (out / "xml").mkdir(parents=True, exist_ok=True)
    pieces = {p["id"]: p for p in manifest.load()["pieces"]}
    jobs = []
    for run in a.runs.split(","):
        for w in sorted((manifest.ROOT / "runs" / run / "work").glob("*/")):
            st, pred, logf = w / "scoretext.txt", w / "prediction.musicxml", w / "log.json"
            piece, kind = w.name.split("__")[:2]
            if not (st.is_file() and pred.is_file() and logf.is_file()) or piece not in pieces:
                continue
            new = out / "xml" / f"{run}__{piece}__{kind}.musicxml"
            scoretext.to_musicxml(with_clefs(st.read_text(), json.loads(logf.read_text())), new, pitch_mode="written")
            gt = str(manifest.ROOT / pieces[piece]["ground_truth"]["normalized"])
            for side, path in (("old", pred), ("new", new)):
                jobs.append({"id": f"{run}|{piece}|{kind}|{side}", "run": run, "piece": piece, "input": kind,
                             "side": side, "gt": gt, "pred": str(path)})
    print(f"{len(jobs) // 2} predictions", file=sys.stderr)
    with ProcessPoolExecutor(a.workers) as ex:
        ours = {o["id"]: o for o in ex.map(_ours, jobs, chunksize=2)}
    app = app_scores(jobs, out)
    rows = []
    for j in jobs:
        rows.append({k: j[k] for k in ("run", "piece", "input", "side")} | {"ours": ours[j["id"]], "app": app[j["id"]]})
    (out / "rerender.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))

    def f1(r, cat):
        m = r["app"].get("metrics")
        return m[cat]["f1"] if m else None

    with (out / "rerender.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        cats = ("notes", "rests", "ties", "lyrics", "clef", "key", "voices")
        w.writerow(["run", "piece", "input", "side", "note_acc_split", "note_acc_plain", "tie_acc", "lyric_acc"]
                   + [f"app_{c}_f1" for c in cats] + ["app_part_measures_needing_edits", "gt_part_measures", "app_error"])
        for r in rows:
            o, p = r["ours"]["split"], r["ours"]["plain"]
            w.writerow([r["run"], r["piece"], r["input"], r["side"], o.get("note_accuracy"), p.get("note_accuracy"),
                        p.get("tie_accuracy"), p.get("lyric_accuracy")] + [f1(r, c) for c in cats]
                       + [r["app"].get("partMeasuresNeedingEdits"), p.get("gt_measures"), r["app"].get("error")])
    print(out / "rerender.csv")


if __name__ == "__main__":
    main()
