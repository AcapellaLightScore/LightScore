"""harness-v37's new clef step (_plain_clefs_from_second_reading) on stored readings, scored next to
the same reading without it. Free by default: the model's answers come from a stub.
  (default)  right answers for Human Heart (looked up in the picture); for every other piece the worst
             opening answer ("treble" everywhere) and, as in print, no clef inside a staff
  --trust    how it would be on homr and the opening clef alone: every search finds a clef at the
             edge of the system (shows what the search for the printed change is there for)
  --ask      the real questions (paid, owner): Terra, effort low, as the harness asks them
Usage: uv run python experiments/2026-12-22_clef-up/replay_v37.py <run>[,<run> ...] [piece ...] [--trust | --ask]"""
import json, re, sys, tempfile, time
from pathlib import Path
from types import SimpleNamespace

from count import folders
from scaneval import evaluate, manifest, scoretext
from scaneval.runners import harness

flags = {a for a in sys.argv if a.startswith("--")}
run, *only = [a for a in sys.argv[1:] if a not in flags]
calls: list = []
asked: list = []


def ask(system, images, user):
    from scaneval import llm
    t = time.monotonic()
    res = llm.complete("openai", "gpt-6.1-terra", system, images, user, effort="low", max_tokens=4000,
                       time_limit=harness.ARBITER_TIME_LIMIT, retries=2)
    print(f"   {'search' if 'ruler' in user else 'opening clef'} -> {res.text.strip()[:140]}  ({time.monotonic() - t:.1f} s)", flush=True)
    return res


def stub(pid):
    def call(system, images, user):
        search = "ruler" in user
        asked.append("search" if search else "opening")
        text = '{"clef": "treble"}'
        if search and "--trust" in flags:
            text = '{"clefs": [{"clef": "%s", "at": 64}]}' % ("treble" if asked[-2] == "opening" else "treble8")
        elif search and pid == "human-heart":
            text = '{"clefs": [{"clef": "%s", "at": 52}]}' % ("treble" if asked[-2] == "opening" else "treble8")
        elif search:
            text = '{"clefs": []}'
        return SimpleNamespace(text=text, cost_usd=0)
    return call


tmp = Path(tempfile.mkdtemp(prefix="replay_v37_"))
for run, W in ((r, W) for r in run.split(",") for W in folders(r)):
    pid, kind = (W.name.split("__") + ["photo"])[:2]
    if only and pid not in only:
        continue
    L = json.load(open(W / "log.json"))
    ov = L.get("overview") or {}
    stored = (W / "scoretext.txt").read_text().splitlines()
    head = [l for l in stored if not re.match(r"m\d", l)]
    units = [SimpleNamespace(label=u["unit"], text=u["text"] or "") for u in L["units"]]
    before_text = [u.text for u in units]

    def score(texts, changes, name):
        h = [l + "".join(f"; {i}@{m}={c}" for i, ch in changes.items() for m, c in ch) if l.startswith("CLEFS:") else l for l in head]
        x = tmp / f"{pid}_{kind}_{name}.musicxml"
        scoretext.to_musicxml("\n".join(h + [ln for t in texts for ln in harness._measure_lines(t)]) + "\n", x, pitch_mode="written")
        return x, evaluate.evaluate_files(manifest.ROOT / manifest.piece(pid)["ground_truth"]["normalized"], x).counts

    asked.clear()
    notes, changes = harness._plain_clefs_from_second_reading(
        units, W / "homr", ov.get("parts") or [], len(ov.get("percussion") or []),
        call=ask if "--ask" in flags else stub(pid), calls=calls)
    line = f"{run} {pid} {kind}: "
    if asked:
        line += f"{asked.count('opening')} opening + {asked.count('search')} search questions; "
    if [u.text for u in units] == before_text and not changes:
        print(line + "unchanged", *notes, sep="\n   " if notes else "", flush=True)
        continue
    b, (x, a) = score(before_text, {}, "before")[1], score([u.text for u in units], changes, "after")
    print(line + f"note errors {b.note_errors} -> {a.note_errors} (octave {b.octave} -> {a.octave}) of {a.gt_notes}; "
          f"{changes}; {x}", *notes, sep="\n   ", flush=True)
if "--ask" in flags:
    print(f"{len(calls)} questions, {sum(getattr(c, 'cost_usd', 0) or 0 for c in calls):.4f} $")
