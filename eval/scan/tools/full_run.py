"""Summary of one complete run (plan step 3): held-back pieces apart from the development pieces.

    SCANEVAL_DATA=... uv run python tools/full_run.py --run 2026-12-14_step3 [--out DIR]

Free: reads the run log only, calls no model. Groups: split (test = held back, dev = the pieces the
pipeline was developed on) x input (photo, pdf). Per group: notes pooled over pieces (errors / notes
of the ground truth, with a 95 % interval), the weakest piece, lyrics, later verses, repeat signs and
endings, sung order, share of notes marked unsure and the accuracy outside the marks, cost per piece
and per system, failed jobs. Then each group against the owner's targets (--target-notes, default 99 % for every piece;
--target-ct-per-system, default 1.3 ct = 20 ct for about 5 pages x 3 systems).
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

from scaneval import evaluate, manifest, runlog


def _errs(c: dict) -> int:
    return c["pitch"] + c["duration"] + c["missing"] + c["extra"]


def summarize(rows: list[dict]) -> dict:
    ok = [r for r in rows if not r.get("error")]
    out: dict = {"jobs": len(rows), "failed": [f"{r['piece']}: {r['error'][:80]}" for r in rows if r.get("error")]}
    if not ok:
        return out
    n = sum(r["metrics"]["counts"]["gt_notes"] for r in ok)
    e = sum(_errs(r["metrics"]["counts"]) for r in ok)
    lo, hi = evaluate.wilson_interval(e, n)
    out.update(notes=n, note_errors=e, note_accuracy=1 - e / n, ci=(lo, hi))  # interval of the accuracy
    worst = min(ok, key=lambda r: r["metrics"]["note_accuracy"])
    out["weakest"] = (worst["piece"], worst["metrics"]["note_accuracy"])
    out["per_piece"] = sorted((r["piece"], r["metrics"]["note_accuracy"]) for r in ok)
    ln = sum(r["metrics"]["counts"]["gt_lyrics"] for r in ok)
    le = sum(r["metrics"]["counts"]["lyric_errors"] for r in ok)
    out["lyric_accuracy"] = 1 - le / ln if ln else None
    for key in ("verse_accuracy", "structure_accuracy", "order_accuracy"):
        vals = [(r["piece"], r["metrics"].get(key)) for r in ok if r["metrics"].get(key) is not None]
        out[key] = vals
    mk = [r["metrics"].get("marking") for r in ok]
    mk = [m for m in mk if m and "error" not in m]
    if mk:
        nm = sum(m["notes_marked"] for m in mk)
        nu = sum(m["notes_unmarked"] for m in mk)
        out["marked_share"] = nm / (nm + nu) if nm + nu else None
        out["errors_unmarked"] = sum(m["errors_unmarked"] for m in mk)
        out["accuracy_unmarked"] = 1 - out["errors_unmarked"] / nu if nu else None
    cost = sum(r["cost_usd"] or 0 for r in ok)
    systems = sum(r["extra"].get("units") or 0 for r in ok)
    out.update(cost=cost, cost_per_piece=cost / len(ok), systems=systems,
               ct_per_system=100 * cost / systems if systems else None,
               s_per_piece=sum(r["latency_s"] for r in ok) / len(ok))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--out", help="folder for full_run.json and full_run.csv")
    ap.add_argument("--target-notes", type=float, default=0.99)
    ap.add_argument("--target-ct-per-system", type=float, default=1.3)
    a = ap.parse_args()

    split = {p["id"]: p.get("split", "dev") for p in manifest.load()["pieces"]}
    rows = [r for r in runlog.load_rows() if r["run_id"] == a.run]
    if not rows:
        raise SystemExit(f"no rows for run {a.run}")
    groups: dict[tuple, list] = defaultdict(list)
    for r in rows:
        groups[(split.get(r["piece"], "?"), r["input"])].append(r)
        groups[("all", r["input"])].append(r)

    report, table = {}, []
    for key in sorted(groups, key=lambda k: ({"test": 0, "dev": 1, "all": 2}.get(k[0], 3), k[1])):
        s = summarize(groups[key])
        report[f"{key[0]}/{key[1]}"] = s
        print(f"\n== {key[0]} / {key[1]}: {s['jobs']} jobs, {len(s['failed'])} failed")
        for f in s["failed"]:
            print("   failed:", f)
        if "notes" not in s:
            continue
        below = [(p, v) for p, v in s["per_piece"] if v < a.target_notes]
        met_n = not below and not s["failed"]  # the owner's target (14 Dec): every piece, not the pool
        met_c = s["ct_per_system"] is not None and s["ct_per_system"] <= a.target_ct_per_system
        print(f"   notes     {s['note_accuracy']:.2%} ({s['note_errors']} errors in {s['notes']}, 95 % "
              f"{s['ci'][0]:.2%}-{s['ci'][1]:.2%})")
        print(f"   target    every piece {a.target_notes:.0%}: {'met' if met_n else 'NOT met'}, "
              f"{len(s['per_piece']) - len(below)} of {s['jobs']} pieces"
              + (": below " + ", ".join(f"{p} {v:.2%}" for p, v in below) if below else ""))
        print(f"   weakest   {s['weakest'][0]} {s['weakest'][1]:.2%}")
        if s.get("lyric_accuracy") is not None:
            print(f"   lyrics    {s['lyric_accuracy']:.2%}")
        for key2, label in (("verse_accuracy", "verses 2+"), ("structure_accuracy", "repeats"),
                            ("order_accuracy", "sung order")):
            if s[key2]:
                print(f"   {label:9} " + ", ".join(f"{p} {v:.0%}" for p, v in s[key2]))
        if s.get("marked_share") is not None:
            print(f"   marked    {s['marked_share']:.1%} of notes; outside the marks {s['accuracy_unmarked']:.2%} "
                  f"({s['errors_unmarked']} errors)")
        cps = f"{s['ct_per_system']:.2f} ct/system" if s["ct_per_system"] is not None else "systems unknown"
        print(f"   cost      {s['cost']:.2f} $ ({s['cost_per_piece']:.2f} $/piece, {cps}, target "
              f"{a.target_ct_per_system} ct: {'met' if met_c else 'NOT met'}), {s['s_per_piece']:.0f} s/piece")
    for r in sorted(rows, key=lambda r: (split.get(r["piece"], "?"), r["input"], r["piece"])):
        m = r["metrics"]
        table.append({"split": split.get(r["piece"], "?"), "input": r["input"], "piece": r["piece"],
                      "complexity": r["complexity"], "error": r.get("error") or "",
                      "note_accuracy": m.get("note_accuracy"), "note_errors": _errs(m["counts"]),
                      "gt_notes": m["counts"]["gt_notes"], "lyric_accuracy": m.get("lyric_accuracy"),
                      "verse_accuracy": m.get("verse_accuracy"), "structure_accuracy": m.get("structure_accuracy"),
                      "order_accuracy": m.get("order_accuracy"),
                      "marked_share": (m.get("marking") or {}).get("marked_share"),
                      "errors_unmarked": (m.get("marking") or {}).get("errors_unmarked"),
                      "cost_usd": r["cost_usd"], "systems": r["extra"].get("units"), "latency_s": r["latency_s"]})
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "full_run.json").write_text(json.dumps(report, indent=1, default=str))
        with (out / "full_run.csv").open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(table[0]))
            w.writeheader()
            w.writerows(table)
        print(f"\nwritten to {out}")


if __name__ == "__main__":
    main()
