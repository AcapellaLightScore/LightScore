"""Stress test for the evaluator: inject known errors with many seeds into every
GT piece and check that the evaluator reports exactly the injected counts."""

from __future__ import annotations

from dataclasses import asdict

from . import evaluate, events, manifest
from .perturb import perturb

DEFAULT_PLAN = {"pitch": 3, "duration": 2, "delete": 2, "insert": 2, "lyric": 3, "drop_measure": 1, "dup_measure": 1}


def run(seeds: int = 40, plan: dict | None = None, verbose: bool = True) -> tuple[int, int, list[dict]]:
    plan = plan or DEFAULT_PLAN
    fails, total = [], 0
    for p in manifest.load()["pieces"]:
        g = events.extract(manifest.ROOT / p["ground_truth"]["normalized"])
        for seed in range(seeds):
            pred, exp = perturb(g, plan, seed=seed)
            c = evaluate.compare(g, pred).counts
            got = {k: getattr(c, k) for k in asdict(exp)}
            total += 1
            if got != asdict(exp):
                diff = {k: (got[k], v) for k, v in asdict(exp).items() if got[k] != v}
                fails.append({"piece": p["id"], "seed": seed, "got_vs_expected": diff})
                if verbose:
                    print(f"FAIL {p['id']} seed={seed} {diff}")
    return total - len(fails), total, fails
