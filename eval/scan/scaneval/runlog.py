"""Run logging: every pipeline output is evaluated and appended to
runs/results.jsonl, one row per (method, piece, input kind). Phase-1 runners
only need to call `record(...)`.

Row schema (results.jsonl):
  run_id        str   groups rows of one benchmark run (e.g. "2026-12-08_audiveris-v1")
  method        str   e.g. "audiveris", "audiveris+llm", "llm-solo", "harness"
  config        dict  everything needed to reproduce (model, prompt version, params)
  config_hash   str   sha1 of config, to group identical setups
  piece         str   manifest id
  complexity    str   leicht | mittel | schwer
  input         str   pdf | scan | photo
  pred_path     str   saved prediction (MusicXML)
  latency_s     float wall clock for the whole piece
  cost_usd      float API + compute cost
  tokens        dict  {"input": int, "output": int} (optional)
  questions     int   user questions asked (HITL), 0 if none
  metrics       dict  evaluate.Result.summary()
  timestamp     str   ISO time
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
from collections import defaultdict
from pathlib import Path

import threading

from . import evaluate, events, manifest

_LOCK = threading.Lock()

RUNS = manifest.ROOT / "runs"
RESULTS = RUNS / "results.jsonl"


def config_hash(config: dict) -> str:
    return hashlib.sha1(json.dumps(config, sort_keys=True, default=str).encode()).hexdigest()[:10]


def record(
    run_id: str,
    method: str,
    config: dict,
    piece_id: str,
    input_kind: str,
    pred_file: str | Path | None,
    latency_s: float,
    cost_usd: float,
    tokens: dict | None = None,
    questions: int = 0,
    error: str | None = None,
    extra: dict | None = None,
) -> dict:
    """pred_file=None records a failed run: every GT note counts as missing."""
    piece = manifest.piece(piece_id)
    out_dir = RUNS / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    gt_path = manifest.ROOT / piece["ground_truth"]["normalized"]
    saved = out_dir / f"{piece_id}__{input_kind}__{method.replace('/', '_')}.musicxml"  # "openai/gpt-..." via OpenRouter
    if pred_file is not None:
        if Path(pred_file).resolve() != saved.resolve():
            shutil.copyfile(pred_file, saved)
        try:
            result = evaluate.evaluate_files(gt_path, saved)
        except Exception as e:  # unparseable prediction = failed run
            error = (error + " | " if error else "") + f"unparseable prediction: {e!r}"
            result = evaluate.compare(events.extract(gt_path), events.ScoreEv("", "", []))
    else:
        result = evaluate.compare(events.extract(gt_path), events.ScoreEv("", "", []))
    (out_dir / f"{saved.stem}.errors.json").write_text(
        json.dumps([e.__dict__ for e in result.errors], ensure_ascii=False, indent=1)
    )
    metrics = result.summary()
    metrics["divisi_split"] = result.pred_layout is not None  # False: comparison as before 2026-12-12
    if pred_file is not None and (extra or {}).get("uncertain_spots") is not None and not error:
        from . import marking
        try:
            metrics["marking"] = marking.marked_metrics(result.gt_ev or events.extract(gt_path),
                                                        result.pred_ev or events.extract(saved), result,
                                                        extra["uncertain_spots"])
        except Exception as e:
            metrics["marking"] = {"error": repr(e)}
    row = {
        "run_id": run_id,
        "method": method,
        "config": config,
        "config_hash": config_hash(config),
        "piece": piece_id,
        "complexity": piece["complexity"],
        "input": input_kind,
        "pred_path": str(saved.relative_to(manifest.ROOT)) if pred_file is not None else None,
        "error": error,
        "extra": extra or {},
        "latency_s": latency_s,
        "cost_usd": cost_usd,
        "tokens": tokens or {},
        "questions": questions,
        "metrics": metrics,
        "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
    }
    with _LOCK, RESULTS.open("a") as f:
        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
    return row


def load_rows() -> list[dict]:
    if not RESULTS.exists():
        return []
    return [json.loads(line) for line in RESULTS.read_text().splitlines() if line.strip()]


def report(rows: list[dict] | None = None, split: str | None = None) -> str:
    """Pooled accuracy per (method/config, input, complexity) with 95 % CI.

    Pooling = sum of errors / sum of GT notes over pieces, so long pieces weigh
    more (that is what 'x % of notes correct' means)."""
    rows = rows if rows is not None else load_rows()
    if split:
        ids = {p["id"] for p in manifest.load()["pieces"] if p.get("split") == split}
        rows = [r for r in rows if r["piece"] in ids]
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        groups[(f"{r['method']}#{r['config_hash']}", r["input"], r["complexity"])].append(r)
    lines = [
        "| method#config | input | complexity | pieces | note acc | 95% CI | lyric acc | errors/GT notes | s/piece | $/piece |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for key in sorted(groups):
        g = groups[key]
        errs = sum(r["metrics"]["counts"]["pitch"] + r["metrics"]["counts"]["duration"]
                   + r["metrics"]["counts"]["missing"] + r["metrics"]["counts"]["extra"] for r in g)
        n = sum(r["metrics"]["counts"]["gt_notes"] for r in g)
        le = sum(r["metrics"]["counts"]["lyric_errors"] for r in g)
        ln = sum(r["metrics"]["counts"]["gt_lyrics"] for r in g)
        lo, hi = evaluate.wilson_interval(errs, n)
        acc = max(0.0, 1 - errs / n) if n else 0
        lacc = 1 - le / ln if ln else float("nan")
        lat = sum(r["latency_s"] for r in g) / len(g)
        cost = sum(r["cost_usd"] for r in g) / len(g)
        lines.append(
            f"| {key[0]} | {key[1]} | {key[2]} | {len(g)} | {acc:.4%} | {lo:.3%}–{hi:.3%} | {lacc:.3%} "
            f"| {errs}/{n} | {lat:.0f} | {cost:.3f} |"
        )
    return "\n".join(lines)
