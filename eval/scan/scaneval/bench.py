"""Benchmark driver: run a Runner over (piece x input kind), time it, save,
evaluate and append to runs/results.jsonl."""

from __future__ import annotations

import datetime as dt
import re
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import inputs, manifest, runlog
from .llm import FatalLLMError
from .runners.base import Runner


METHODS = ["audiveris", "audiveris+merge", "audiveris+merge+tenorclef"]


def get_runner(method: str, **kw) -> Runner:
    if method.startswith("llm:"):
        from .runners.llm_solo import LLMSoloRunner

        _, provider, model, *rest = method.split(":")
        return LLMSoloRunner(provider=provider, model=model, effort=rest[0] if rest else "high", **kw)
    if method.startswith("harness:"):
        from .runners.harness import HarnessRunner

        return HarnessRunner.from_method(method, **kw)
    kw.pop("dry_run", None)
    base, *post = method.split("+")
    if base == "audiveris":
        from .runners.audiveris import AudiverisRunner

        return AudiverisRunner(post=post, **kw)
    raise ValueError(f"unknown method {method!r}")


def select(pieces: str = "all", kinds: str = "all", split: str | None = None) -> list[tuple[dict, str]]:
    allp = manifest.load()["pieces"]
    if pieces != "all":
        want = set(pieces.split(","))
        allp = [p for p in allp if p["id"] in want or p["complexity"] in want]
    if split:
        allp = [p for p in allp if p.get("split") == split]
    jobs = []
    for p in allp:
        for k in inputs.available(p):
            if kinds == "all" or k in kinds.split(","):
                jobs.append((p, k))
    return jobs


def run(runner: Runner, jobs: list[tuple[dict, str]], run_id: str | None = None, parallel: int = 2) -> list[dict]:
    run_id = run_id or f"{dt.date.today().isoformat()}_{runner.name}"
    cfg = runner.config()
    work = runlog.RUNS / run_id / "work"

    def one(piece: dict, kind: str) -> dict | None:
        tag = re.sub(r"[^A-Za-z0-9=+.-]+", "_", runner.name)  # parallel methods must not share a workdir
        wd = work / f"{piece['id']}__{kind}__{tag}"
        t0 = time.perf_counter()
        try:
            out = runner.run(piece, kind, wd)
        except FatalLLMError:
            raise
        except Exception as e:  # runner crash = failed run, still logged
            from .runners.base import RunOutput

            out = RunOutput(None, error=f"{e!r}\n{traceback.format_exc()[-1500:]}")
        latency = time.perf_counter() - t0
        if getattr(runner, "dry_run", False):
            print(f"[dry-run] {piece['id']:28} {kind:6} {out.extra}", flush=True)
            return None
        if out.latency_s is not None:
            latency = out.latency_s
        return runlog.record(run_id, runner.name, cfg, piece["id"], kind, out.musicxml, latency, out.cost_usd,
                             tokens=out.tokens, questions=out.questions, error=out.error, extra=out.extra)

    rows = []
    with ThreadPoolExecutor(max_workers=parallel) as ex:
        futs = {ex.submit(one, p, k): (p["id"], k) for p, k in jobs}
        for f in as_completed(futs):
            pid, k = futs[f]
            try:
                row = f.result()
            except FatalLLMError:
                ex.shutdown(wait=False, cancel_futures=True)
                raise
            if row is None:
                continue
            rows.append(row)
            m = row["metrics"]
            status = f"ERROR {row['error'][:80]}" if row["error"] else ""
            print(f"{pid:30} {k:6} notes={m['note_accuracy'] or 0:.4f} lyrics={m['lyric_accuracy'] or 0:.3f} "
                  f"{row['latency_s']:6.0f}s {status}", flush=True)
    return rows
