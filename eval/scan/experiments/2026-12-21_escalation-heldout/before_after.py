"""One run with +escalate: note errors before and after the escalation, cost, time, marks (free).
Usage (SCANEVAL_DATA set): PYTHONPATH=. python <this file> <run id>   # one JSON line per job"""
import json, sys, tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from scaneval import escalate, manifest, scoretext
from scaneval.evaluate import evaluate_files

RUN = manifest.ROOT / "runs" / sys.argv[1]


def score(gt, text, part_ids, name, tmp):
    xml = Path(tmp) / f"{name}.musicxml"
    scoretext.to_musicxml(text, xml, pitch_mode="written")
    r = evaluate_files(gt, xml)
    cells, detail = set(), []
    for e in r.errors:
        if e.kind not in escalate._NOTE_KINDS:
            continue
        p = r.alignment.get(e.part_index, (None, []))[0]
        if p is not None and r.pred_layout:
            p = r.pred_layout[p][0]
        m = e.pred_measure if e.pred_measure not in (None, "") else e.gt_measure
        pid = part_ids[p] if p is not None and p < len(part_ids) else "?"
        detail.append((str(m), pid, e.kind, e.gt, e.pred))
        try:
            cells.add((int(m), pid))
        except (TypeError, ValueError):
            pass
    return r.counts.note_errors, r.summary()["note_accuracy"], cells, detail


def cells_of(spots, ids):
    return {(m, ids[p]) for s in spots or [] for m in range(int(s["first"]), int(s["last"]) + 1)
            for p in (range(len(ids)) if s.get("part") is None else [s["part"]]) if p < len(ids)}


def one(w):
    w = Path(w)
    piece, kind = w.name.split("__")[:2]
    gt = manifest.ROOT / manifest.piece(piece)["ground_truth"]["normalized"]
    log = json.loads((w / "log.json").read_text())
    after = (w / "scoretext.txt").read_text()
    b = w / "scoretext.before_escalation.txt"
    before = b.read_text() if b.exists() else after
    ids = [p.split("=")[0].strip() for p in after.splitlines()[0][len("PARTS:"):].split(";")]
    m1 = cells_of(log.get("uncertain_spots"), ids)
    m0 = cells_of(log.get("uncertain_spots_before_escalation") or log.get("uncertain_spots"), ids)
    with tempfile.TemporaryDirectory() as t:
        eb, ab, cb, db = score(gt, before, ids, "b", t)
        ea, aa, ca, da = score(gt, after, ids, "a", t)
    ch = w / "escalate" / "changes.json"
    ch = json.loads(ch.read_text()) if ch.exists() else []
    changed = {(int(c["measure"]), c["part"]) for s in ch for c in s["changed"]}
    rejected = {(int(c["measure"]), c["part"]) for s in ch for c in s["rejected"]}
    asked = {(int(m), p) for s in ch if not s["error"] for m, p in s["cells"]}
    same = asked - changed - rejected
    return {"job": f"{piece} {kind}", "before": eb, "after": ea, "acc_before": ab, "acc_after": aa,
            "marks": [len(m0), len(m1)], "err_cells_unmarked": [len(cb - m0), len(ca - m1)],
            "same": [len(same & ca), len(same)], "changed": [len(changed & ca), len(changed)],
            "rejected": [len(rejected & ca), len(rejected)], "escalation": log.get("escalation"),
            "new": [d for d in da if d not in db], "gone": len([d for d in db if d not in da]), "left": da}


if __name__ == "__main__":
    works = [str(w) for w in sorted((RUN / "work").iterdir()) if (w / "log.json").exists()]
    res = {}
    for l in open(manifest.ROOT / "runs" / "results.jsonl"):
        r = json.loads(l)
        if r["run_id"] == sys.argv[1]:
            res[f"{r['piece']} {r['input']}"] = r
    with ProcessPoolExecutor(4) as ex:
        for x in ex.map(one, works):
            r = res.get(x["job"], {})
            x.update(cost=r.get("cost_usd"), seconds=r.get("latency_s"), stages=(r.get("extra") or {}).get("cost_by_stage"))
            print(json.dumps(x, ensure_ascii=False), flush=True)
