"""The harness step +escalate (escalate.run_step) on stored answers, no model call.

Usage (SCANEVAL_DATA set):
  PYTHONPATH=. python experiments/2026-12-15_escalation/replay_step.py [--cap CT] <run id> ...
Prints one JSON line per escalated job: same_text = the step gives the stored escalated text (only
expected without --cap); errors before/after; marked cells before/after and error cells outside them."""
import json, shutil, sys, tempfile
from pathlib import Path

from scaneval import escalate, manifest, scoretext
from scaneval.evaluate import evaluate_files

ROOT = manifest.ROOT


def never(*a, **k):
    raise RuntimeError("no stored answer (replay must not call a model)")


def error_cells(gt, text, part_ids, tmp):
    xml = tmp / "x.musicxml"
    scoretext.to_musicxml(text, xml, pitch_mode="written")
    r = evaluate_files(gt, xml)
    cells = set()
    for e in r.errors:
        if e.kind not in escalate._NOTE_KINDS:
            continue
        p = r.alignment.get(e.part_index, (None, []))[0]
        if p is not None and r.pred_layout:
            p = r.pred_layout[p][0]
        m = e.pred_measure if e.pred_measure not in (None, "") else e.gt_measure
        try:
            cells.add((int(m), part_ids[p]))
        except (TypeError, ValueError, IndexError):
            pass
    return r.counts.note_errors, cells


def cells_of(spots, part_ids):
    return {(m, part_ids[p]) for sp in spots for m in range(int(sp["first"]), int(sp["last"]) + 1)
            for p in (range(len(part_ids)) if sp.get("part") is None else [sp["part"]]) if p < len(part_ids)}


args = sys.argv[1:]
cap = None
if args[:1] == ["--cap"]:
    cap, args = float(args[1]) / 100, args[2:]
for run in args:
    for ed in sorted((ROOT / "runs" / run / "escalate" / "gpt-6.2-sol-high").iterdir()):
        if not ed.is_dir() or not list(ed.glob("p*.json")):
            continue
        w = list((ROOT / "runs" / run / "work").glob(ed.name + "__*"))[0]
        tmp = Path(tempfile.mkdtemp()) / w.name
        tmp.mkdir()
        for f in w.iterdir():
            (tmp / f.name).symlink_to(f)
        (tmp / "escalate").mkdir()
        for f in ed.glob("p*.json"):
            shutil.copy(f, tmp / "escalate" / f.name)
        text, rep, spots = escalate.run_step(tmp, "openai", "gpt-6.2-sol", "high", never, cap_usd=cap)
        job = escalate.load_job(tmp)
        sf = ed / "escalated.scoretext.txt"
        row = {"run": run, "job": ed.name, "same_text": sf.exists() and text == sf.read_text(),
               "failed": len(rep["failed"]), "systems": rep["systems"], "systems_marked": rep["systems_marked"],
               "cost": rep["cost_usd"], "estimate": rep.get("estimate_usd"),
               "marks_before": len(escalate.marked_cells(job)), "marks_after": len(cells_of(spots, job.part_ids))}
        try:
            gt = ROOT / manifest.piece(ed.name.split("__")[0])["ground_truth"]["normalized"]
        except Exception:
            gt = None
        if gt and gt.exists():
            row["before"], eb = error_cells(gt, job.final, job.part_ids, tmp)
            row["after"], ea = error_cells(gt, text, job.part_ids, tmp)
            row["err_cells_outside_before"] = len(eb - escalate.marked_cells(job))
            row["err_cells_outside_after"] = len(ea - cells_of(spots, job.part_ids))
        shutil.rmtree(tmp.parent)
        print(json.dumps(row), flush=True)
