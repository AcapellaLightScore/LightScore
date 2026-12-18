"""Free: harness-v33's clef step (_system_clefs_from_second_reading) as the harness runs it, on the
stored final readings of a run; scored without the second channel next to the same build without it.
Free without --ask: homr's clefs alone. With --ask (paid, owner; a few tenths of a cent per piece)
the clef question on a crop, as the harness asks it (Terra, effort low); answers printed, with the
seconds each took. --model provider:model asks another model (e.g. openai:gpt-6-luna,
openrouter:anthropic/claude-haiku-5.5); --effort sets its effort (default low).
Usage: uv run python experiments/2026-12-17_clefs/replay_v33.py <run> [piece ...] [--ask]
       [--model provider:model] [--effort low]"""
import json, re, sys, tempfile
from pathlib import Path
from types import SimpleNamespace

from scaneval import evaluate, manifest, scoretext
from scaneval.runners import harness

import time


def _opt(name: str, default: str) -> str:
    if name in sys.argv:
        i = sys.argv.index(name)
        val = sys.argv[i + 1]
        del sys.argv[i:i + 2]
        return val
    return default


MODEL = _opt("--model", "openai:gpt-6.1-terra")
EFFORT = _opt("--effort", "low")
ask = "--ask" in sys.argv
sys.argv = [a for a in sys.argv if a != "--ask"]
run = sys.argv[1]
calls: list = []


def call(system, images, user):
    from scaneval import llm
    provider, model = MODEL.split(":", 1)
    t = time.monotonic()
    res = llm.complete(provider, model, system, images, user, effort=EFFORT, max_tokens=4000,
                       time_limit=harness.ARBITER_TIME_LIMIT, retries=2)
    print(f"   clef question -> {res.text.strip()[:80]}  ({time.monotonic() - t:.1f} s)", flush=True)
    return res


tmp = Path(tempfile.mkdtemp(prefix="replay_v33_"))
for W in sorted((manifest.ROOT / "runs" / run / "work").glob("*__*__*")):
    pid, kind = W.name.split("__")[:2]
    if len(sys.argv) > 2 and pid not in sys.argv[2:] or not (W / "log.json").exists():
        continue
    L = json.load(open(W / "log.json"))
    ov = L.get("overview") or {}
    stored = (W / "scoretext.txt").read_text().splitlines()
    head = [l for l in stored if not re.match(r"m\d", l) and not l.upper().startswith("CLEFS:")]
    clefs = [(p["id"], str(p.get("clef", "")).lower()) for p in ov.get("parts") or []]

    def build(units, changes, name):
        cl = clefs + [(f"{i}@{m}", c) for i, ch in changes.items() for m, c in ch]
        line = "CLEFS: " + "; ".join(f"{i}={c}" for i, c in cl if c in scoretext.CLEFS)
        body = [ln for u in units for ln in harness._measure_lines(u.text)]
        x = tmp / f"{pid}_{kind}_{name}.musicxml"
        scoretext.to_musicxml("\n".join(head + [line]) + "\n" + "\n".join(body) + "\n", x, pitch_mode="written")
        return x, evaluate.evaluate_files(manifest.ROOT / manifest.piece(pid)["ground_truth"]["normalized"], x).counts

    units = [SimpleNamespace(label=u["unit"], text=u["text"]) for u in L["units"]]
    _, before = build(units, {}, "before")
    notes, changes = harness._system_clefs_from_second_reading(units, W / "homr", ov.get("parts") or [],
                                                               len(ov.get("percussion") or []),
                                                               call=call if ask else None, calls=calls)
    x, after = build(units, changes, "v33")
    print(f"{pid:20} {kind:5} note errors {before.note_errors} -> {after.note_errors} (of {after.gt_notes}) "
          f"octave {before.octave} -> {after.octave} | changes {changes} | {[n for n in notes if 'crop' in n]} | {x}", flush=True)
if ask:
    print(f"{len(calls)} clef questions, {sum(getattr(c, 'cost_usd', 0) for c in calls):.4f} $")
