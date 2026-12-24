"""Do pages from the app's renderer read as well as the harness's own preparation?

Each piece is read twice with the current harness, through the call the app uses (api.recognize):
  own   the original photos / the PDF, as in every measurement so far
  app   the pages the app's bounded renderer makes of them (render.mjs; gray, normalised, 4400 px)

    uv run python experiments/2026-12-22_app-pages/compare.py run [piece__input ...]     paid, started by the owner
    uv run python experiments/2026-12-22_app-pages/compare.py dry [piece__input ...]     free: stored model answers, real homr
    uv run python experiments/2026-12-22_app-pages/compare.py report [dry]               free: the table again

Finished readings are kept: a second call pays nothing for them. No new reading starts once STOP_USD is spent.
Everything is written under $SCANEVAL_DATA/runs/2026-12-22_app-pages (sheet music: not in the repo), not to
runs/results.jsonl. Development pieces only; In the Bleak's photo is left out because it swings between 81 and 96 % from run to run."""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scaneval import api, evaluate, inputs, llm, manifest
from scaneval.runners import harness as H

OUT = manifest.ROOT / "runs" / "2026-12-22_app-pages"
STORED = manifest.ROOT / "runs" / "2026-12-15_v27-dev" / "work"
JOBS = ["we-will-rock-you__photo", "nachtigall__photo", "crucifixus__photo", "nachtigall__pdf"]
WAYS = ["own", "app"]
STOP_USD = 1.50


def source(job: str, way: str) -> dict:
    pid, kind = job.split("__")
    if way == "app":
        pages = sorted((OUT / "pages" / job).glob("page-*.png"))
        if not pages:
            sys.exit(f"no rendered pages for {job}: run render.mjs first")
        return {"photos" if kind == "photo" else "pdf_pages": pages}
    src = inputs._source(manifest.piece(pid), kind)
    return {"photos": src} if kind == "photo" else {"pdf": src}


def saved(folder: Path) -> dict | None:
    try:
        r = json.loads((folder / "result.json").read_text())
    except (OSError, ValueError):
        return None
    return r


def read(job: str, way: str, base: Path) -> None:
    folder = base / f"{job}__{way}"
    old = saved(folder)
    if old and old["ok"]:
        print(f"{job} {way}: kept", flush=True)
        return
    spent = sum((saved(f) or {}).get("cost_usd", 0) for f in base.glob("*__*"))
    if spent > STOP_USD:
        print(f"{job} {way}: not started, {spent:.2f} $ spent already", flush=True)
        return
    print(f"{job} {way}: reading ...", flush=True)
    r = api.recognize(**source(job, way), workdir=folder)
    print(f"{job} {way}: {'done' if r.ok else f'FAILED {r.error_kind}: {r.error}'}, {r.seconds:.0f} s, {100 * r.cost_usd:.1f} ct", flush=True)


def recorded(job: str) -> None:
    """The model's answers from a stored run; nothing leaves this computer."""
    log = json.loads((next(STORED.glob(job + "__*")) / "log.json").read_text())
    text = {u["unit"]: u["first_text"] or u["text"] for u in log["units"]}
    llm.complete = lambda *a, **k: llm.LLMResult(text="{}", model="stored")
    prepare, order = recorded.prepare, {}

    def prepare_pages(self, piece, kind):
        got = prepare(self, piece, kind)
        order.update({id(p): i for i, p in enumerate(got[0])})
        return got
    R = H.HarnessRunner
    R.prepare_pages = prepare_pages
    R._overview = lambda self, pages: (log["overview"], self._call("", [], "o"))
    R._locate = lambda self, page: (log["located"][order[id(page)]], self._call("", [], "l"))

    def transcribe(self, u, user):
        u.calls.append(self._call("", [], "t"))
        u.text = "\n".join(H._measure_lines(text[u.label]))
    R._transcribe = transcribe


recorded.prepare = H.HarnessRunner.prepare_pages


def report(base: Path, jobs: list[str]) -> None:
    print(f"\n{'piece':<25}{'pages':<6}{'note errors':>14}{'correct':>9}{'lyric err.':>12}{'marked':>8}{'cost':>9}{'time':>7}")
    total = {w: [0, 0, 0, 0, 0.0] for w in WAYS}
    for job in jobs:
        gt = manifest.ROOT / manifest.piece(job.split("__")[0])["ground_truth"]["normalized"]
        both = {}
        for way in WAYS:
            r = saved(base / f"{job}__{way}")
            if not r or not r["ok"]:
                print(f"{job:<25}{way:<6}   {'not read' if not r else r['error_kind']}")
                continue
            c = evaluate.evaluate_files(gt, r["musicxml"]).counts
            both[way] = (c, r)
            print(f"{job:<25}{way:<6}{c.note_errors:>6} of {c.gt_notes:<5}{100 * (1 - c.note_errors / c.gt_notes):>7.2f} %"
                  f"{c.lyric_errors:>5} of {c.gt_lyrics:<4}{len(r['uncertain']):>7}{100 * r['cost_usd']:>7.1f} ct{r['seconds']:>5.0f} s")
        if len(both) == len(WAYS):  # totals only over pieces read both ways
            for way, (c, r) in both.items():
                for i, v in enumerate((c.note_errors, c.gt_notes, c.lyric_errors, c.gt_lyrics, r["cost_usd"])):
                    total[way][i] += v
    for way, (e, n, le, ln, usd) in total.items():
        if n:
            print(f"{'all, read both ways':<25}{way:<6}{e:>6} of {n:<5}{100 * (1 - e / n):>7.2f} %{le:>5} of {ln:<4}{'':>7}{100 * usd:>7.1f} ct")


def main() -> None:
    mode, *rest = sys.argv[1:] or [""]
    if mode not in ("run", "dry", "report"):
        sys.exit(__doc__)
    base = OUT / ("dry" if mode == "dry" or rest == ["dry"] else "read")
    jobs = [j for j in JOBS if j in rest] or JOBS
    todo = [(j, w) for j in jobs for w in WAYS]
    if mode == "dry":
        for job, way in todo:  # one at a time: the stored answers are put in per piece
            recorded(job)
            read(job, way, base)
    elif mode == "run":
        with ThreadPoolExecutor(2) as ex:  # each reading already asks in parallel and runs homr beside it
            list(ex.map(lambda t: read(*t, base), todo))
    report(base, jobs)


if __name__ == "__main__":
    main()
