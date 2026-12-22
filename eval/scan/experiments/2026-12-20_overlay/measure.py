"""How good is the overlay as a check? Free: stored runs, judged with the GT.

For every system of the given runs: which notes it flags (red or amber, blue heads beside them), how
many of the known errors it catches, how many right notes it flags - and what it does with planted
errors (one right note per staff and measure moved by a step, one system copy per planting).

    python measure.py <out.json> <run id> [<run id> ...]     (SCANEVAL_DATA set)
"""
import copy
import json
import os
import random
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import overlay as ov

DATA = Path(os.environ["SCANEVAL_DATA"])
STEPS = "CDEFGAB"


def known(work: Path):
    """(prediction part index, measure, onset, step) of notes the GT says are on the wrong line or
    space, and the measures with a missing note"""
    from scaneval.evaluate import evaluate_files
    r = evaluate_files(DATA / "benchmark/gt" / f"{work.name.split('__')[0]}.musicxml", work / "prediction.musicxml")
    num = lambda t: (lambda m: STEPS.index(m.group(1)) + 7 * int(m.group(2)))(re.match(r"([A-G])[#b-]*?(\d)@", t))
    ons = lambda t: float(eval_frac(re.search(r"@(\S+)", t).group(1)))
    wrong, missing = {}, set()
    for e in r.errors:
        p = r.alignment.get(e.part_index, (None, []))[0]
        if p is not None and r.pred_layout:
            p = r.pred_layout[p][0]
        if e.kind in ("pitch", "extra") and e.pred:
            if e.kind == "pitch" and num(e.gt) == num(e.pred):
                wrong[(p, str(e.pred_measure), round(ons(e.pred), 3), num(e.pred))] = "sign"
            else:
                wrong[(p, str(e.pred_measure), round(ons(e.pred), 3), num(e.pred))] = e.kind
        elif e.kind == "missing":
            missing.add((p, str(e.pred_measure)))
    return wrong, missing


def eval_frac(t: str):
    from fractions import Fraction
    return Fraction(t)


def one(work: Path) -> dict:
    out = Counter()
    rows = []
    try:
        wrong, missing = known(work)
    except Exception as e:
        return {"work": work.name, "failed": repr(e)}
    rng = random.Random(work.name)
    log = json.loads((work / "log.json").read_text())
    confirmed = log.get("cell_status", {})
    # what the app shows as uncertain today
    marked = {(s["part"], m) for s in log.get("uncertain_spots", []) for m in range(s["first"], s["last"] + 1)}
    for sy in ov.systems(work):
        found = ov.heads(sy)
        ov.check(sy, [[copy.copy(h) for h in hs] for hs in found])
        first = {}
        for n in sy.notes:
            first.setdefault(n.measure, len(first))
        bad_meas = {(p, m) for p, m, *_ in wrong} | missing
        for n in sy.notes:
            k = wrong.get((n.part, n.measure, round(n.onset, 3), n.step))
            st = confirmed.get(f"{sy.unit}|{sorted(first, key=int).index(n.measure)}|{n.part}", "?")
            kind = k or ("near" if (n.part, n.measure) in bad_meas else "right")
            out[f"{kind}:{n.verdict}"] += 1
            spot = (n.part, int(n.measure)) in marked
            if kind in ("right", "pitch"):
                out[f"{'marked' if spot else 'unmarked'} {kind}:{n.verdict}"] += 1
            if kind == "pitch":
                rows.append((sy.unit, n.measure, n.part, n.verdict, st))
        out["blue"] += len(sy.blue)
        out["systems"] += 1
        base = {id(n) for n in sy.notes if n.verdict == "ok"}
        cand = [n for n in sy.notes if id(n) in base and (n.part, n.measure) not in bad_meas]
        rng.shuffle(cand)
        for by in (1, -1, 2, -2):  # planted: up to one note per staff at a time
            used, moved = set(), []
            for n in cand:
                if n.staff not in used and not any(m.staff == n.staff and m.measure == n.measure and m.onset == n.onset
                                                   and m is not n for m in sy.notes):
                    used.add(n.staff)
                    moved.append(n)
            cand = [n for n in cand if n not in moved]
            for n in moved:
                n.step += by
            ov.check(sy, [[copy.copy(h) for h in hs] for hs in found])
            for n in moved:
                out[f"planted{abs(by)}:{n.verdict}"] += 1
                n.step -= by
    return {"work": work.name.split("__harness")[0], **out, "pitch_rows": rows}


if __name__ == "__main__":
    works = [w for run in sys.argv[2:] for w in sorted((DATA / "runs" / run / "work").iterdir())]
    with ProcessPoolExecutor(8) as ex:
        res = list(ex.map(one, works))
    Path(sys.argv[1]).write_text(json.dumps(res, indent=1))
    for kind in ("pdf", "photo"):
        t = Counter()
        for r in res:
            if f"__{kind}" in r["work"]:
                t.update({k: v for k, v in r.items() if isinstance(v, int)})
        print(kind, dict(sorted(t.items())))
    for r in res:
        print(r["work"], {k: v for k, v in r.items() if k in ("failed", "right:ok", "right:red", "right:amber", "pitch:ok", "pitch:red", "pitch:amber", "blue")})
