"""First pages only: the whole harness with another model in Terra's place (paid, started by the owner).

    uv run python experiments/2026-12-20_helium/page1.py baseline
        free: stored full Terra runs, cut to page 1, scored against page 1 of the GT
    uv run python experiments/2026-12-20_helium/page1.py run --model openrouter:google/gemini-helium:minimal [--dry-run]
        paid: reads page 1 of the selected pieces; finished pages are kept, a second call pays nothing for them
    uv run python experiments/2026-12-20_helium/page1.py report
        free: table of everything read so far

The GT and the predictions are cut to the measures of page 1 (counted from the stored Terra reading).
Everything is written under $SCANEVAL_DATA/runs/2026-12-20_helium-page1 (sheet music: not in the repo),
not to runs/results.jsonl, because these are not whole pieces."""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.etree import ElementTree as ET

from scaneval import evaluate, inputs, llm, manifest
from scaneval.runners.harness import HarnessRunner

OUT = manifest.ROOT / "runs" / "2026-12-20_helium-page1"
STORED = ["2026-12-18_v34-daft", "2026-12-17_v30-rerun", "2026-12-15_v27-dev"]  # first that has the piece
OPTS = "+aux=low+tight+crop=2576+warp+homr+structure"
# development pieces only (held-back pieces stay out); photos first, they are the main use case
PAGES = [("chilly", "photo"), ("crucifixus", "photo"), ("hymn-of-axciom", "photo"), ("radio", "photo"),
         ("scarborough-fair", "photo"), ("mondlicht", "photo"), ("in-the-bleak", "photo"),
         ("feeling-good", "pdf"), ("daft-punk", "pdf"), ("misty", "pdf")]
CALL_LIMIT_S = 240  # Gemini 4 Neon once thought for 30 minutes over one page (2026-12-09)
MAX_TOKENS = 16_000  # a system needs 1-3k; caps what a runaway answer can cost (about 12 ct with Helium)


class Page1Runner(HarnessRunner):
    def _call(self, system, images, user, effort=None, max_tokens=128000, stage="transcribe",
              time_limit=None, retries=4):
        res = super()._call(system, images, user, effort=effort, max_tokens=min(max_tokens, MAX_TOKENS),
                            stage=stage, time_limit=time_limit or CALL_LIMIT_S, retries=min(retries, 1))
        return res


def stored(piece: str, kind: str) -> Path | None:
    for r in STORED:
        for w in sorted((manifest.ROOT / "runs" / r / "work").glob(f"{piece}__{kind}__*")):
            if (w / "log.json").exists() and (w / "prediction.musicxml").exists():
                return w
    return None


def n_measures(piece: str, kind: str) -> int:
    units = json.loads((stored(piece, kind) / "log.json").read_text())["units"]
    if all(u["unit"].startswith("p1s") for u in units):
        return 10_000  # the piece has one page: nothing to cut (In the Bleak)
    return sum(len(re.findall(r"(?m)^m\S+", u["text"])) for u in units if u["unit"].startswith("p1s"))


def cut(src: Path, dst: Path, n: int) -> Path:
    tree = ET.parse(src)
    for part in tree.getroot().findall("part"):
        for m in part.findall("measure")[n:]:
            part.remove(m)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tree.write(dst, encoding="utf-8", xml_declaration=True)
    return dst


def score(piece: str, kind: str, pred: Path, tag: str) -> dict:
    n = n_measures(piece, kind)
    gt = cut(manifest.ROOT / manifest.piece(piece)["ground_truth"]["normalized"], OUT / "gt" / f"{piece}__{kind}.musicxml", n)
    r = evaluate.evaluate_files(gt, cut(pred, OUT / tag / f"{piece}__{kind}.p1.musicxml", n))
    s = r.summary()
    return {"measures": n, "errors": r.counts.note_errors, "gt_notes": r.counts.gt_notes,
            "lyric_errors": r.counts.lyric_errors, "gt_lyrics": r.counts.gt_lyrics,
            "note_accuracy": s["note_accuracy"], "lyric_accuracy": s["lyric_accuracy"]}


def page1(piece: str, kind: str) -> dict:
    """The manifest entry with page 1 as its only page."""
    p = copy.deepcopy(manifest.piece(piece))
    src = inputs._source(p, kind)
    if kind == "pdf":
        import pymupdf

        one = OUT / "input" / f"{piece}.pdf"
        if not one.exists():
            one.parent.mkdir(parents=True, exist_ok=True)
            with pymupdf.open(src) as doc, pymupdf.open() as new:
                new.insert_pdf(doc, from_page=0, to_page=0)
                new.save(one)
        p["inputs"]["pdf"] = str(one.relative_to(manifest.ROOT))
    else:
        p["inputs"]["photos"] = {"kind": "images", "files": [str(Path(src[0]).relative_to(manifest.ROOT))]}
    p["cache_dir"] = str(OUT / "cache" / f"{piece}__{kind}")
    return p


def tag_of(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9.-]+", "_", model)


def run(model: str, pages: list, dry: bool, parallel: int) -> None:
    tag = tag_of(model)
    runner = Page1Runner.from_method(f"harness:{model}{OPTS}")
    todo = [(p, k) for p, k in pages if not (OUT / tag / f"{p}__{k}.json").exists()]
    print(f"{model}: {len(todo)} of {len(pages)} pages to read")
    for p, k in todo:
        page1(p, k)
        print(f"  {p:22} {k:6} measures 1-{n_measures(p, k)}")
    if dry or not todo:
        return
    try:
        print("model:", llm.preflight(runner.provider, runner.model))
    except llm.FatalLLMError as e:
        sys.exit(f"aborted before any request: {e}")

    def one(job):
        piece, kind = job
        ledger: list = []
        r = copy.copy(runner)
        base = Page1Runner._call

        def call(self, *a, **kw):
            res = base(self, *a, **kw)
            ledger.append(res)
            return res
        r.__class__ = type("Logged", (Page1Runner,), {"_call": call})
        t0 = time.perf_counter()
        out = r.run(page1(piece, kind), kind, OUT / tag / "work" / f"{piece}__{kind}")
        row = {"model": model, "piece": piece, "input": kind, "seconds": round(time.perf_counter() - t0, 1),
               "cost_usd": out.cost_usd, "error": out.error, "calls": len(ledger),
               "thinking_tokens": sum(c.meta.get("reasoning_tokens") or 0 for c in ledger),
               "output_tokens": sum(c.output_tokens for c in ledger)}
        (OUT / tag).mkdir(parents=True, exist_ok=True)
        (OUT / tag / f"{piece}__{kind}.calls.json").write_text(json.dumps(
            [{"stage": c.meta.get("stage"), "in": c.input_tokens, "out": c.output_tokens, "stop": c.stop_reason,
              "thinking": c.meta.get("reasoning_tokens"), "cost": c.cost_usd, "text": c.text} for c in ledger],
            ensure_ascii=False, indent=1))
        if out.musicxml is None:
            print(f"  {piece:22} {kind:6} FAILED {str(out.error)[:160]}", flush=True)
            (OUT / tag / f"{piece}__{kind}.failed.json").write_text(json.dumps(row, indent=1))
            return
        row.update(score(piece, kind, Path(out.musicxml), tag))
        (OUT / tag / f"{piece}__{kind}.json").write_text(json.dumps(row, indent=1))
        print(f"  {piece:22} {kind:6} errors {row['errors']:4}/{row['gt_notes']:<4} notes {row['note_accuracy']:.2%} "
              f"lyrics {row['lyric_accuracy'] or 0:.1%} {row['seconds']:5.0f} s {row['cost_usd'] * 100:5.1f} ct", flush=True)

    with ThreadPoolExecutor(parallel) as ex:
        list(ex.map(one, todo))
    report()


def baseline(pages: list) -> None:
    for p, k in pages:
        if stored(p, k) is None:
            continue
        s = score(p, k, stored(p, k) / "prediction.musicxml", "stored-terra")
        print(f"{p:28} {k:6} measures {s['measures']:3} errors {s['errors']:4}/{s['gt_notes']:<4} "
              f"lyrics {s['lyric_errors']:3}/{s['gt_lyrics']}")


def report() -> None:
    rows = [json.loads(f.read_text()) for f in sorted(OUT.glob("*/*.json")) if "." not in f.stem]
    models = sorted({r["model"] for r in rows})
    by = {(r["model"], r["piece"], r["input"]): r for r in rows}
    keys = sorted({(r["piece"], r["input"]) for r in rows}, key=lambda x: (x[1] != "photo", x[0]))
    print("\n| page 1 | " + " | ".join(models) + " |\n|---" * 1 + "|---" * len(models) + "|")
    for k in keys:
        print(f"| {k[0]} {k[1]} | " + " | ".join(
            (lambda r: f"{r['errors']}/{r['gt_notes']} ({r['note_accuracy']:.1%})" if r else "-")(by.get((m, *k))) for m in models) + " |")
    common = [k for k in keys if all((m, *k) in by for m in models)]
    print(f"\npages read by all models: {len(common)}")
    for m in models:
        rs = [by[(m, *k)] for k in common]
        if rs:
            e, n = sum(r["errors"] for r in rs), sum(r["gt_notes"] for r in rs)
            le, ln = sum(r["lyric_errors"] for r in rs), sum(r["gt_lyrics"] for r in rs)
            print(f"  {m}: {e}/{n} notes wrong ({1 - e / n:.2%}), lyrics {1 - le / max(ln, 1):.2%}, "
                  f"{sum(r['cost_usd'] for r in rs) / len(rs) * 100:.1f} ct and {sum(r['seconds'] for r in rs) / len(rs):.0f} s per page, "
                  f"{sum(r['thinking_tokens'] for r in rs)} thinking tokens")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["baseline", "run", "report"])
    ap.add_argument("--model", help="<provider>:<model>:<effort>")
    ap.add_argument("--pages", help="comma-separated piece:kind, default: the selection above")
    ap.add_argument("--all-dev", action="store_true", help="baseline: every stored development reading")
    ap.add_argument("--parallel", type=int, default=3)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    sel = [tuple(x.split(":")) for x in a.pages.split(",")] if a.pages else PAGES
    if a.what == "baseline":
        if a.all_dev:
            sel = [(p["id"], k) for p in manifest.load()["pieces"] if p.get("split") == "dev" for k in ("photo", "pdf")]
        baseline(sel)
    elif a.what == "run":
        run(a.model, sel, a.dry_run, a.parallel)
    else:
        report()
