"""Cross-check: feed a rule's cells as uncertain_spots into scaneval.marking.marked_metrics (the official definition)."""
import sys, json, glob
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from rules import RULES
from scaneval import events, evaluate, marking
for run, piece, table in [("runs/2026-12-11_chilly-v10", "chilly", "cells_chilly.json"), ("runs/2026-12-11_homr-run2", "butterfly", "cells_butterfly.json")]:
    gt = events.extract(f"benchmark/gt/{piece}.musicxml"); pred = events.extract(glob.glob(f"{run}/*.musicxml")[0])
    res = evaluate.compare(gt, pred)
    R = json.load(open(Path(__file__).parent / table))["rows"]
    for name, rule in RULES.items():
        if name[:3] in ("R0 ", "R3 ", "R8 ", "R9 "):
            spots = [{"first": r["measure"], "last": r["measure"], "part": r["pi"]} for r in R if rule(r)]
            m = marking.marked_metrics(gt, pred, res, spots)
            print(piece, name[:3], {k: (round(v, 4) if isinstance(v, float) else v) for k, v in m.items()})
