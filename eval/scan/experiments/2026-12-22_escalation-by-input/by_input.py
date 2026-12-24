"""What the escalation brings by kind of input: PDF, normal photos, photos made worse on purpose (free, stored answers).

Usage (SCANEVAL_DATA set): PYTHONPATH=. python <this file> [cap in ct, default 15, 0 = none]   # one JSON line per job, table on stderr"""
import json, shutil, sys, tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from scaneval import escalate, manifest, scoretext
from scaneval.evaluate import evaluate_files

ROOT = manifest.ROOT
CAP = float(sys.argv[1]) / 100 if len(sys.argv) > 1 else 0.15
RUNS = ["2026-12-15_v27-dev", "2026-12-17_v29-newpdf", "2026-12-17_v30-rerun", "2026-12-17_v32-perc", "2026-12-18_v34-daft"]
HELDOUT = "2026-12-21_v36-heldout"   # ran with +escalate and the 15 ct cap
# by eye from all 85 photos (2026-12-22): dirt, crumpling, tears, thick scribbles on nearly every page
WORSE = {"we-will-rock-you", "wie-kann-es-sein", "hymn-of-axciom", "chilly", "crucifixus", "i-sing-you-sing", "radio", "scarborough-fair"}


def never(*a, **k):
    raise RuntimeError("no stored answer (replay must not call a model)")


def score(piece, text, tmp):
    xml = Path(tmp) / "x.musicxml"
    scoretext.to_musicxml(text, xml, pitch_mode="written")
    r = evaluate_files(ROOT / manifest.piece(piece)["ground_truth"]["normalized"], xml)
    return r.counts.note_errors, r.counts.gt_notes, r.summary()["note_accuracy"]


def one(job):
    run, w = job[0], Path(job[1])
    piece, kind = w.name.split("__")[:2]
    group = "pdf" if kind == "pdf" else ("photo worse" if piece in WORSE else "photo normal")
    row = {"run": run, "piece": piece, "group": group, "cost": 0.0, "marks": 0}
    with tempfile.TemporaryDirectory() as t:
        if run == HELDOUT:
            b, after = w / "scoretext.before_escalation.txt", (w / "scoretext.txt").read_text()
            before = b.read_text() if b.exists() else after
            rep = json.loads((w / "log.json").read_text()).get("escalation") or {}
            row.update(cost=rep.get("cost_usd") or 0.0, marks=rep.get("cells_marked", 0))
        else:
            ed = ROOT / "runs" / run / "escalate" / "gpt-6.2-sol-high" / f"{piece}__{kind}"
            before = after = (w / "scoretext.txt").read_text()
            if ed.is_dir() and list(ed.glob("p*.json")):
                tmp = Path(t) / w.name
                (tmp / "escalate").mkdir(parents=True)
                for f in w.iterdir():
                    if f.name != "escalate":
                        (tmp / f.name).symlink_to(f)
                for f in ed.glob("p*.json"):
                    shutil.copy(f, tmp / "escalate" / f.name)
                j = escalate.load_job(tmp)
                before = j.final
                after, rep, _ = escalate.run_step(tmp, "openai", "gpt-6.2-sol", "high", never, cap_usd=CAP or None)
                assert not rep["failed"], (piece, kind, rep["failed"])
                row.update(cost=rep["cost_usd"], marks=len(escalate.marked_cells(j)))
            else:
                row["no_stored"] = True
        row["before"], row["notes"], row["acc_before"] = score(piece, before, t)
        row["after"], _, row["acc_after"] = score(piece, after, t)
    return row


if __name__ == "__main__":
    later, jobs = set(), []
    for run in [HELDOUT] + RUNS[::-1]:       # the latest run of a piece counts
        seen = set()
        for w in sorted((ROOT / "runs" / run / "work").iterdir()):
            key = tuple(w.name.split("__")[:2])
            if (w / "log.json").exists() and key not in later:
                jobs.append((run, str(w))); seen.add(key)
        later |= seen
    read = {}
    for l in open(ROOT / "runs" / "results.jsonl"):
        r = json.loads(l); read[(r["run_id"], r["piece"], r["input"])] = r
    with ProcessPoolExecutor(6) as ex:
        rows = list(ex.map(one, jobs))
    for r in rows:
        x = read.get((r["run"], r["piece"], "pdf" if r["group"] == "pdf" else "photo"), {})
        r["cost_reading"] = (x.get("cost_usd") or 0) - (r["cost"] if r["run"] == HELDOUT else 0)
        print(json.dumps(r))
    for name in ("pdf", "photo normal", "photo worse", "photo"):
        g = [r for r in rows if r["group"].startswith(name)]
        n, b, a, c = (sum(r[k] for r in g) for k in ("notes", "before", "after", "cost"))
        print(f"{name:13} jobs {len(g):2} notes {n:6} errors {b:3} -> {a:3} ({(b-a)/b if b else 0:.0%}) accuracy {1-b/n:.2%} -> {1-a/n:.2%} "
              f"per 1000 notes {1000*b/n:.1f} -> {1000*a/n:.1f} | below 99 %: {sum(r['acc_before'] < .99 for r in g)} -> {sum(r['acc_after'] < .99 for r in g)} "
              f"| better {sum(r['after'] < r['before'] for r in g)} worse {sum(r['after'] > r['before'] for r in g)} "
              f"| ct {100*c:.0f}, {100*c/len(g):.1f} per piece, {100*c/(b-a) if b > a else 0:.1f} per fixed note | reading ct {100*sum(r['cost_reading'] for r in g)/len(g):.1f} per piece", file=sys.stderr)
