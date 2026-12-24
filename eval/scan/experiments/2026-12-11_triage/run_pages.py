"""Run the harness on the first N photo pages of a piece (default: Chilly, 3 pages) and score it
against the ground truth cut to the same measures. Not logged in runs/results.jsonl.
Usage: run_pages.py <piece> <pages> <run_id> [method]"""
import sys, json, re, copy
from pathlib import Path
import music21 as m21
from scaneval import manifest, evaluate
from scaneval.runners.harness import HarnessRunner

ROOT = Path(__file__).resolve().parents[2]
pid, npages, run_id = sys.argv[1], int(sys.argv[2]), sys.argv[3]
method = sys.argv[4] if len(sys.argv) > 4 else "harness:openai:gpt-6.1-terra:medium+aux=low+tight+crop=2576+warp+homr"
piece = next(p for p in manifest.load()["pieces"] if p["id"] == pid)
r = HarnessRunner.from_method(method)
orig = r.prepare_pages
r.prepare_pages = lambda pc, kind: tuple(x[:npages] for x in orig(pc, kind))
wd = ROOT / "runs" / run_id / "work" / f"{pid}__photo__p1-{npages}"
out = r.run(piece, "photo", wd)
if out.error:
    sys.exit(out.error)


def cut(src, last, dst):
    s = m21.converter.parse(src)
    for p in s.parts:
        for me in list(p.getElementsByClass("Measure")):
            if int(re.match(r"\d+", str(me.number)).group()) > last:
                p.remove(me)
    s.write("musicxml", fp=dst)
    return dst


last = max(u["last"] or 0 for u in json.loads((wd / "log.json").read_text())["units"])
last = max(last, max(int(x) for x in re.findall(r"^m(\d+)", (wd / "scoretext.txt").read_text(), re.M)))
gt = cut(ROOT / f"benchmark/gt/{pid}.musicxml", last, wd / "gt_cut.musicxml")
res = evaluate.evaluate_files(gt, out.musicxml).summary()
print(json.dumps({"measures": f"1-{last}", "note_accuracy": res["note_accuracy"], "cost_usd": round(out.cost_usd, 3),
                  "latency_s": out.latency_s, **{k: out.extra.get(k) for k in ("units", "units_warped", "units_not_normal", "uncertain", "arbiter")}},
                 indent=1, ensure_ascii=False))
