"""Compare a run with the structure option against the latest earlier run of the same pieces (free).

Both predictions are scored again with the current comparison, so the old run gets the verse,
structure and order numbers too. Per piece and input: notes, first-verse lyrics, verses 2+,
structure, order, cost; plus the totals. Writes structure_runs.csv into --out.

    SCANEVAL_DATA=... uv run python tools/structure_runs.py --run 2026-12-14_structure \
        --baseline 2026-12-13_v20,2026-12-13_v21,2026-12-13_pdf-smoke --out DIR
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from scaneval import evaluate, manifest, runlog

KEYS = ("note_accuracy", "lyric_accuracy", "verse_accuracy", "structure_accuracy", "order_accuracy")


def _score(piece: str, pred_rel: str | None) -> dict:
    if not pred_rel:
        return {}
    gt = manifest.ROOT / manifest.piece(piece)["ground_truth"]["normalized"]
    s = evaluate.evaluate_files(gt, manifest.ROOT / pred_rel).summary()
    c = s.get("structure_counts", {})
    return {**{k: s.get(k) for k in KEYS}, "gt_notes": s["counts"]["gt_notes"], "note_errors": s["note_errors"],
            "gt_later": c.get("gt_later_syllables", 0), "gt_items": c.get("gt_structure_items", 0),
            "gt_sung": c.get("gt_sung_measures"), "pred_sung": c.get("pred_sung_measures")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--baseline", required=True, help="earlier run ids, later ones win")
    ap.add_argument("--out")
    a = ap.parse_args()
    rows = runlog.load_rows()
    new = [r for r in rows if r["run_id"] == a.run]
    base: dict = {}
    for rid in a.baseline.split(","):
        for r in rows:
            if r["run_id"] == rid:
                base[(r["piece"], r["input"])] = r
    out = []
    for r in new:
        b = base.get((r["piece"], r["input"]))
        sn, sb = _score(r["piece"], r.get("pred_path")), _score(r["piece"], b.get("pred_path") if b else None)
        row = {"piece": r["piece"], "input": r["input"], "baseline": b["run_id"] if b else None,
               "error": r.get("error"), "cost_new": r.get("cost_usd"), "cost_old": b.get("cost_usd") if b else None,
               **{f"{k}_new": v for k, v in sn.items()}, **{f"{k}_old": v for k, v in sb.items() if k in KEYS + ("note_errors", "pred_sung")}}
        out.append(row)
        f = lambda v: "-" if v is None else f"{v:.4f}" if isinstance(v, float) else str(v)
        print(f"{r['piece']:28} {r['input']:5} " + "  ".join(
            f"{k.split('_')[0]} {f(row.get(k + '_old'))}->{f(row.get(k + '_new'))}" for k in KEYS)
            + f"  $ {f(row['cost_old'])}->{f(row['cost_new'])}", flush=True)
    if not out:
        print(f"no rows for run {a.run}")
        return
    tot = lambda key: sum(x.get(key) or 0 for x in out)
    print(json.dumps({"pieces": len(out), "note_errors_old": tot("note_errors_old"), "note_errors_new": tot("note_errors_new"),
                      "gt_notes": tot("gt_notes_new"), "cost_old": round(tot("cost_old"), 2), "cost_new": round(tot("cost_new"), 2)}))
    if a.out:
        Path(a.out).mkdir(parents=True, exist_ok=True)
        with open(Path(a.out) / "structure_runs.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=sorted({k for x in out for k in x}))
            w.writeheader()
            w.writerows(out)


if __name__ == "__main__":
    main()
