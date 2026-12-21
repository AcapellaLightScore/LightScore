"""E1 check: the harness step (escalate.run_step) on stored answers, no model call.

Usage (SCANEVAL_DATA set): PYTHONPATH=. python experiments/2026-12-15_escalation/replay_step.py <run id> ...
Prints one JSON line per escalated job: same_text = the step gives the stored escalated text."""
import json, shutil, sys, tempfile
from pathlib import Path
from scaneval import escalate, manifest

ROOT = manifest.ROOT
def never(*a, **k):
    raise RuntimeError("no stored answer (replay must not call a model)")

tot = {}
for run in sys.argv[1:]:
    for ed in sorted((ROOT / "runs" / run / "escalate" / "gpt-6.2-sol-high").iterdir()):
        if not ed.is_dir() or not list(ed.glob("p*.json")):
            continue
        works = list((ROOT / "runs" / run / "work").glob(ed.name + "__*"))
        if len(works) != 1:
            print("skip", run, ed.name, len(works)); continue
        w = works[0]
        tmp = Path(tempfile.mkdtemp()) / w.name
        tmp.mkdir()
        for f in w.iterdir():
            (tmp / f.name).symlink_to(f)
        (tmp / "escalate").mkdir()
        for f in ed.glob("p*.json"):
            shutil.copy(f, tmp / "escalate" / f.name)
        text, rep = escalate.run_step(tmp, "openai", "gpt-6.2-sol", "high", never)
        sf = ed / "escalated.scoretext.txt"
        stored = sf.read_text() if sf.exists() else None
        same = text == stored
        rows = {}
        rf = ed.parent / "results.jsonl"
        for l in (rf.read_text().splitlines() if rf.exists() else []):
            r = json.loads(l); rows[f"{r['piece']}__{r['input']}"] = r
        st = rows.get(ed.name, {})
        row = {"run": run, "stored_before": st.get("errors_before"), "stored_after": st.get("errors_after"), "stored_version": st.get("version"), "job": ed.name, "same_text": same, "failed": len(rep["failed"]),
               "systems": rep["systems"], "changed": rep["cells_changed"], "cost": rep["cost_usd"]}
        try:
            gt = ROOT / manifest.piece(ed.name.split("__")[0])["ground_truth"]["normalized"]
        except Exception:
            gt = None
        if gt and gt.exists():
            from scaneval import scoretext
            a, b = tmp / "a.musicxml", tmp / "b.musicxml"
            scoretext.to_musicxml(escalate.load_job(tmp).final, a, pitch_mode="written")
            scoretext.to_musicxml(text, b, pitch_mode="written")
            row["before"] = escalate._errors(gt, a)[0].counts.note_errors
            row["after"] = escalate._errors(gt, b)[0].counts.note_errors
        shutil.rmtree(tmp.parent)
        print(json.dumps(row), flush=True)
