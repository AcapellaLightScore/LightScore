"""The sung output (scaneval.sung) on stored harness runs, without any model call.

For every stored result: the final ScoreText written again with the current code, divided voices
split into lines, then sung (what the app would import). The ground truth goes the same way.
Measured per result:

- sung notes without a syllable (neither printed, nor filled in, nor held in a melisma), in the
  prediction and in the ground truth;
- scaneval lyric accuracy of the printed text and of the sung text (both sides sung, divided
  voices as lines of their own), and note accuracy as a check that singing moves no note.

    cd eval/scan
    SCANEVAL_DATA=/path/to/data uv run python tools/sung_runs.py --runs 2026-12-13_v20 --out /tmp/sr

Output: sung_runs.jsonl and sung_runs.csv in --out (numbers only), files in --out/xml/.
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

from scaneval import divisi, evaluate, events, manifest, scoretext, sung  # noqa: E402
from rerender import with_clefs  # noqa: E402


def _split_then_sing(src: Path, dst_split: Path, dst_sung: Path) -> dict:
    sc = events.parse(src)
    need = divisi.needs(sc)
    if need:
        divisi.split(sc, need)[0].write("musicxml", fp=str(dst_split))
        base = dst_split
    else:
        base = src
    return sung.sing_file(base, dst_sung, unfold=False).to_json()


def _scores(gt: Path, pred: Path) -> dict:
    s = evaluate.evaluate_files(gt, pred, split=True).summary()
    c = s["counts"]
    return {"note_accuracy": s["note_accuracy"], "lyric_accuracy": s["lyric_accuracy"],
            "gt_lyrics": c["gt_lyrics"], "lyric_errors": c["lyric_errors"]}


def job(j: dict) -> dict:
    out = Path(j["out"]) / "xml"
    tag = f"{j['run']}__{j['piece']}__{j['input']}"
    try:
        pred = out / f"{tag}.musicxml"
        scoretext.to_musicxml(with_clefs(Path(j["scoretext"]).read_text(), json.loads(Path(j["log"]).read_text())),
                              pred, pitch_mode="written")
        rep_p = _split_then_sing(pred, out / f"{tag}.split.musicxml", out / f"{tag}.sung.musicxml")
        gt = Path(j["gt"])
        rep_g = _split_then_sing(gt, out / f"{j['piece']}.gt.split.musicxml", out / f"{j['piece']}.gt.sung.musicxml")
        # lyric accuracy: printed against printed, sung against sung (both before the split; the
        # comparison splits them the same way)
        pred_s, gt_s = out / f"{tag}.plain-sung.musicxml", out / f"{j['piece']}.gt.plain-sung.musicxml"
        sung.sing_file(pred, pred_s, unfold=False)
        sung.sing_file(gt, gt_s, unfold=False)
        return {**{k: j[k] for k in ("run", "piece", "input")}, "pred": rep_p, "gt": rep_g,
                "printed": _scores(gt, pred), "sung": _scores(gt_s, pred_s)}
    except Exception as e:  # one unreadable result is a row with an error, not a crash
        return {**{k: j[k] for k in ("run", "piece", "input")}, "error": f"{type(e).__name__}: {e}"[:300]}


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
            st, logf = w / "scoretext.txt", w / "log.json"
            piece, kind = w.name.split("__")[:2]
            if not (st.is_file() and logf.is_file()) or piece not in pieces or pieces[piece].get("split") != "dev":
                continue
            jobs.append({"run": run, "piece": piece, "input": kind, "scoretext": str(st), "log": str(logf),
                         "gt": str(manifest.ROOT / pieces[piece]["ground_truth"]["normalized"]), "out": str(out)})
    with ProcessPoolExecutor(a.workers) as ex:
        rows = list(ex.map(job, jobs))
    (out / "sung_runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    with (out / "sung_runs.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["run", "piece", "input", "sung_notes", "printed_syllables", "filled_parallel", "filled_vocable", "filled_repeat",
                    "melisma_notes", "unresolved", "gt_sung_notes", "gt_unresolved", "note_acc_printed",
                    "note_acc_sung", "lyric_acc_printed", "gt_lyrics_printed", "lyric_acc_sung", "gt_lyrics_sung", "error"])
        for r in rows:
            if "error" in r:
                w.writerow([r["run"], r["piece"], r["input"]] + [""] * 15 + [r["error"]])
                continue
            p, g = r["pred"], r["gt"]
            w.writerow([r["run"], r["piece"], r["input"], p["sung_notes"], p["with_syllable_before"], p["filled_parallel"],
                        p["filled_vocable"], p["filled_repeat"], p["melisma_notes"], p["unresolved"], g["sung_notes"], g["unresolved"],
                        r["printed"]["note_accuracy"], r["sung"]["note_accuracy"], r["printed"]["lyric_accuracy"],
                        r["printed"]["gt_lyrics"], r["sung"]["lyric_accuracy"], r["sung"]["gt_lyrics"], ""])
    print(out / "sung_runs.csv")


if __name__ == "__main__":
    main()
