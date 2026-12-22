"""E6a/E6c check (free): api.escalate() on every stored job, model calls refused, stored answers only.
- jobs of the v36 held-back run (cap 15 ct): the same files as the run wrote with +escalate
- the other stored escalations (no cap): the same files as written from the stored escalated text
- which jobs the suggestion picks
Usage (SCANEVAL_DATA set): PYTHONPATH=. python <this file>"""
import json, shutil, sys, tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from by_input import HELDOUT, ROOT, RUNS
from rebuild_check import FILES, norm
from scaneval import api, escalate, llm
from scaneval.runners import harness


def refuse(*a, **k):
    raise RuntimeError("no stored answer (this check must not call a model)")


def one(job):
    run, w = job[0], Path(job[1])
    piece, kind = w.name.split("__")[:2]
    llm.complete = refuse
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t) / "job"
        tmp.mkdir()
        for f in w.iterdir():
            if f.name not in ("escalate", "log.json", "scoretext.txt", "result.json") and not f.name.startswith("prediction"):
                (tmp / f.name).symlink_to(f)
        (tmp / "escalate").mkdir()
        log, text = json.loads((w / "log.json").read_text()), (w / "scoretext.txt").read_text()
        if run == HELDOUT:  # back to the state before the escalation
            log.pop("escalation", None)
            log["uncertain_spots"] = log.pop("uncertain_spots_before_escalation", log["uncertain_spots"])
            b = w / "scoretext.before_escalation.txt"
            text = b.read_text() if b.exists() else text
            answers, want, cap = w / "escalate", w, 15.0
        else:
            answers, cap = ROOT / "runs" / run / "escalate" / "gpt-6.2-sol-high" / f"{piece}__{kind}", None
            want = Path(t) / "want"
        (tmp / "log.json").write_text(json.dumps(log))
        (tmp / "scoretext.txt").write_text(text)
        if want != w and log["uncertain_spots"] and not list(answers.glob("p*.json")):
            return None  # an older run of the piece that was never escalated
        for f in answers.glob("p*.json") if answers.is_dir() else []:
            shutil.copy(f, tmp / "escalate" / f.name)
        sug = escalate.suggestion(tmp, kind, harness.ESCALATE_MODELS["openai"], 0.15)
        api._finish(api.Result(ok=True, workdir=tmp, second_reading="ok", escalation=sug), 0.0)
        before = {f: (tmp / f).read_bytes() for f in ("log.json", "scoretext.txt", "result.json")}
        if want != w:
            st = answers / "escalated.scoretext.txt"
            harness.rewrite_outputs(tmp, st.read_text() if st.exists() else text, want, [])
        res = api.escalate(tmp, cap_ct=cap)
        got = tmp / "escalated"
        same = res.ok and all(norm(want / f) == norm(got / f) for f in FILES)
        kept = all((tmp / f).read_bytes() == b for f, b in before.items())
        return {"run": run, "job": f"{piece} {kind}", "same_files": same, "first_kept": kept, "error": res.error, "paid": res.cost_usd,
                "changed": len(res.escalation.get("changed", [])), "marks": [sug["cells_marked"], res.escalation.get("marks_after")],
                "suggestion": sug}


if __name__ == "__main__":
    jobs = [(r, str(w)) for r in [HELDOUT] + RUNS for w in sorted((ROOT / "runs" / r / "work").iterdir()) if (w / "log.json").exists()]
    with ProcessPoolExecutor(6) as ex:
        for x in filter(None, ex.map(one, jobs)):
            s = x["suggestion"]
            print("ok  " if x["same_files"] and x["first_kept"] and not x["error"] and not x["paid"] else "BAD ", x["run"][5:], x["job"],
                  f"changed {x['changed']} marks {x['marks']} share {s['share']:.1%} -> {'SUGGESTED' if s['suggested'] else s['reason']}",
                  f"{s['systems']}/{s['systems_marked']} systems {100 * s['estimate_usd']:.1f} ct", x["error"] or "")
