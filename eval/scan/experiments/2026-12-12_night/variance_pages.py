"""Run the harness on selected pages of one piece (variance_pages.json: the page with most errors
so far plus one random page) and score those pages against the ground truth. The whole ground
truth is aligned by content; counted are the GT measures each page covers (from the first to the
last GT measure its systems were aligned to), plus measures the reading has too many.
Usage: variance_pages.py <run id> <piece> [method]     -> runs/<run id>/pages/<piece>.json"""
import sys, json, re
from pathlib import Path
from scaneval import manifest, evaluate
from scaneval.runners import harness
from scaneval.runners.harness import HarnessRunner

ROOT = Path(__file__).resolve().parents[2]
run_id, pid = sys.argv[1], sys.argv[2]
method = sys.argv[3] if len(sys.argv) > 3 else "harness:openrouter:openai/gpt-6.1-terra:none+aux=low+tight+crop=2576+warp+homr"
sel = json.load(open(Path(__file__).with_name("variance_pages.json")))[pid]
want = sorted({sel["critical"], sel["random"]} - {None})
piece = next(p for p in manifest.load()["pieces"] if p["id"] == pid)

orig = harness._order_sheets
def only_selected(sheets):
    ordered, note = orig(sheets)
    keep = [s for i, s in enumerate(ordered, start=1) if i in want]
    return keep, note + [f"variance test: pages {want} of {len(ordered)} kept"]
harness._order_sheets = only_selected

r = HarnessRunner.from_method(method)
wd = ROOT / "runs" / run_id / "work" / f"{pid}__photo__pages"
out = r.run(piece, "photo", wd)
res_path = ROOT / "runs" / run_id / "pages"; res_path.mkdir(parents=True, exist_ok=True)
if out.error or not out.musicxml:
    json.dump({"piece": pid, "error": str(out.error)[:300], "cost_usd": out.cost_usd}, open(res_path / f"{pid}.json", "w"))
    sys.exit(f"{pid}: {out.error}")

L = json.loads((wd / "log.json").read_text())
num = lambda x: int(re.match(r"\d+", str(x)).group())
res = evaluate.evaluate_files(ROOT / f"benchmark/gt/{pid}.musicxml", out.musicxml)
per_unit = []
for u in L["units"]:
    ms = [int(x) for x in re.findall(r"^m(\d+)", u["text"], re.M)]
    per_unit.append((u["unit"], set(ms)))
covered = {}  # gt part index -> set of gt measure numbers
for gi, (pj, pairs) in res.alignment.items():
    cov = set()
    for label, ms in per_unit:
        g = [num(a) for a, b in pairs if a is not None and b is not None and num(b) in ms]
        if g:
            cov |= set(range(min(g), max(g) + 1))
    covered[gi] = cov
notes = sum(len(m.pitched()) for gi, part in enumerate(res.gt_ev.parts) for m in part.measures if num(m.number) in covered.get(gi, ()))
errs = 0
for e in res.errors:
    cov = covered.get(e.part_index, set())
    if e.kind in ("pitch", "duration", "missing", "extra") and e.gt_measure is not None and num(e.gt_measure) in cov:
        errs += 1
    elif e.kind in ("pitch", "duration", "missing", "extra") and e.gt_measure is None:
        errs += 1
    elif e.kind == "measure_missing" and num(e.gt_measure) in cov:
        errs += int(re.match(r"\d+", e.gt).group())
    elif e.kind == "measure_extra":
        errs += int(re.match(r"\d+", e.pred).group())
units = [(u["unit"], (re.findall(r"^m(\d+)", u["text"], re.M) or [None])[0], len(re.findall(r"^m\d+", u["text"], re.M))) for u in L["units"]]
row = {"piece": pid, "pages": want, "notes": notes, "errors": errs, "accuracy": 1 - errs / notes if notes else None,
       "cost_usd": round(out.cost_usd, 4), "units": units, "fixes": L.get("fixes", [])[:6],
       "gt_measures": {str(k): [min(v), max(v)] if v else None for k, v in list(covered.items())[:1]}}
json.dump(row, open(res_path / f"{pid}.json", "w"), indent=1)
print(json.dumps({k: row[k] for k in ("piece", "pages", "notes", "errors", "accuracy", "cost_usd")}))
