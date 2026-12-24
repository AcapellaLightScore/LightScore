"""E2/E3 data (free, stored answers): per job and escalated system the cells and how the answer treated them, errors after for policies. Usage: PYTHONPATH=. python collect.py out.jsonl (SCANEVAL_DATA set)."""
import json, shutil, sys, tempfile
from collections import Counter
from pathlib import Path
from scaneval import escalate, manifest, scoretext
from scaneval.evaluate import evaluate_files

ROOT = manifest.ROOT
RUNS = ["2026-12-15_v27-dev", "2026-12-17_v29-newpdf", "2026-12-17_v30-rerun", "2026-12-17_v32-perc", "2026-12-18_v34-daft"]
def never(*a, **k):
    raise RuntimeError("no stored answer")

def score(gt, text, part_ids, tmp, name):
    xml = tmp / f"{name}.musicxml"
    scoretext.to_musicxml(text, xml, pitch_mode="written")
    r = evaluate_files(gt, xml)
    cells = Counter()
    for e in r.errors:
        if e.kind not in escalate._NOTE_KINDS:
            continue
        p = r.alignment.get(e.part_index, (None, []))[0]
        if p is not None and r.pred_layout:
            p = r.pred_layout[p][0]
        m = e.pred_measure if e.pred_measure not in (None, "") else e.gt_measure
        pid = part_ids[p] if p is not None and p < len(part_ids) else "?"
        cells[(str(m), pid)] += 1
    s = r.summary()
    return {"errors": r.counts.note_errors, "acc": s["note_accuracy"], "cells": {f"{m}|{p}": n for (m, p), n in cells.items()}}

out = open(sys.argv[1], "w")
for run in RUNS:
    rr = {}
    for l in (ROOT / "runs" / run / "results.jsonl").read_text().splitlines() if (ROOT / "runs" / run / "results.jsonl").exists() else []:
        r = json.loads(l); rr[(r["piece"], r["input"])] = r
    for ed in sorted((ROOT / "runs" / run / "escalate" / "gpt-6.2-sol-high").iterdir()):
        if not ed.is_dir() or not list(ed.glob("p*.json")):
            continue
        piece, kind = ed.name.split("__")
        w = list((ROOT / "runs" / run / "work").glob(ed.name + "__*"))[0]
        tmp = Path(tempfile.mkdtemp()) / w.name
        tmp.mkdir()
        for f in w.iterdir():
            (tmp / f.name).symlink_to(f)
        (tmp / "escalate").mkdir()
        for f in ed.glob("p*.json"):
            shutil.copy(f, tmp / "escalate" / f.name)
        job = escalate.load_job(tmp)
        sys_ = escalate.systems(job, escalate.marked_cells(job))
        sys_.sort(key=lambda s: -len(s.cells))
        for s in sys_:
            escalate.ask(job, s, tmp / "escalate", "openai", "gpt-6.2-sol", "high", never)
        agreed = escalate.agreed_notes(job)
        gt = ROOT / manifest.piece(piece)["ground_truth"]["normalized"]
        # each system alone on the run's text (cells of different systems do not overlap)
        systems = []
        for i, s in enumerate(sys_):
            _, ch, rj = escalate.apply(job.final, s.answer, s.cells, job.part_ids, agreed)
            systems.append({"unit": s.unit["unit"], "cost": s.cost_usd, "seconds": s.seconds, "error": s.error,
                            "cells": [f"{m}|{p}" for m, p in s.cells],
                            "changed": [f"{c['measure']}|{c['part']}" for c in ch],
                            "rejected": [f"{c['measure']}|{c['part']}" for c in rj]})
        n_cells = sum(len(escalate._voices(l.split("|", 1)[1])) * 0 + len(job.part_ids) for l in escalate.measure_lines(job.final))
        row = {"run": run, "piece": piece, "kind": kind, "part_ids": job.part_ids, "n_cells": n_cells,
               "run_cost": (rr.get((piece, kind)) or {}).get("cost_usd"), "systems": systems,
               "before": score(gt, job.final, job.part_ids, tmp, "before")}
        # policies: the systems in rank order, the first k of them
        pol = {}
        for k in sorted({0, 1, 2, 3, 4, 5, 6, 8, 10, 15, len(sys_)}):
            if k > len(sys_):
                continue
            text = job.final
            for s in sys_[:k]:
                text, _, _ = escalate.apply(text, s.answer, s.cells, job.part_ids, agreed)
            pol[f"top{k}"] = score(gt, text, job.part_ids, tmp, f"top{k}")
        for mc in (2, 3, 4, 6):
            text = job.final
            for s in sys_:
                if len(s.cells) >= mc:
                    text, _, _ = escalate.apply(text, s.answer, s.cells, job.part_ids, agreed)
            pol[f"min{mc}"] = score(gt, text, job.part_ids, tmp, f"min{mc}")
        row["after"] = pol
        shutil.rmtree(tmp.parent)
        out.write(json.dumps(row) + "\n"); out.flush()
        print(run, ed.name, row["before"]["errors"], "->", pol[f"top{len(sys_)}"]["errors"], file=sys.stderr, flush=True)
