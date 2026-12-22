"""Re-score stored runs with the evaluation's leniencies off: split measures not merged, copied text
counted as invented, and ties, rests and spelling counted with the notes. Free (no model calls).
Usage: SCANEVAL_DATA=... uv run python experiments/2026-12-15_overfit/strict_rescore.py <run id> ..."""

import os, json, sys
from scaneval import evaluate
D=os.environ["SCANEVAL_DATA"]
runs=sys.argv[1:]
rows=[json.loads(l) for l in open(f"{D}/runs/results.jsonl")]
rows=[r for r in rows if r.get("run_id") in runs and r.get("pred_path")]
orig_merge, orig_cm = evaluate.merge_split_measures, evaluate.compare_measure
def score(r, strict):
    if strict:
        evaluate.merge_split_measures = lambda ms: ms
        evaluate.compare_measure = lambda gm, pm, part, c, errs, printed=None: orig_cm(gm, pm, part, c, errs, None)
    else:
        evaluate.merge_split_measures, evaluate.compare_measure = orig_merge, orig_cm
    res = evaluate.evaluate_files(f"{D}/benchmark/gt/{r['piece']}.musicxml", f"{D}/{r['pred_path']}")
    return res.counts
out=[]
for r in rows:
    a, b = score(r, False), score(r, True)
    std = 1 - a.note_errors / a.gt_notes
    strict = 1 - (b.note_errors + b.spelling_only + b.rest_errors + b.tie_errors) / (b.gt_notes + b.gt_rests)
    lstd = 1 - a.lyric_errors / a.gt_lyrics if a.gt_lyrics else None
    lstr = 1 - (b.lyric_errors + b.lyric_copied) / b.gt_lyrics if b.gt_lyrics else None
    d = dict(run=r["run_id"], piece=r["piece"], input=r["input"], std=std, strict=strict, lstd=lstd, lstr=lstr,
             merge=b.note_errors - a.note_errors, spell=b.spelling_only, rests=b.rest_errors, ties=b.tie_errors,
             copied=b.lyric_copied, n=a.gt_notes, rests_n=b.gt_rests)
    out.append(d)
    f = lambda x: "  -  " if x is None else f"{x*100:6.2f}"
    print(f"{r['run_id'][5:]:16}{r['piece'][:18]:19}{r['input']:6} notes {f(std)} strict {f(strict)} | +merge {d['merge']:3} spell {d['spell']:3} rests {d['rests']:3} ties {d['ties']:3} | lyr {f(lstd)} strict {f(lstr)} copied {d['copied']}", flush=True)
json.dump(out, open(os.environ.get("STRICT_OUT", "strict.json"), "w"))
