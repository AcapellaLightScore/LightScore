"""Free replay of the second channel on a stored run (no model calls: open disputes stay undecided).
Shows what a change in arbiter.second_channel does to stored transcriptions.
Usage: replay_free.py <run dir> [piece ...]"""
import sys, json, re, glob
from pathlib import Path
from types import SimpleNamespace
from scaneval import arbiter, scoretext, evaluate, events, marking
from scaneval.runners.harness import _uncertain_spots

ROOT = Path(__file__).resolve().parents[2]
run = ROOT / sys.argv[1]
import os
PAID = os.environ.get("REPLAY_PAID") == "1"  # REPLAY_PAID=1: real arbiter calls (a few cents per piece)
COST = [0.0]
def no_call(system, images, user):
    if not PAID:
        raise RuntimeError("free replay")
    from scaneval import llm
    r = llm.complete("openai", "gpt-6.1-terra", system, images, user, effort="low", max_tokens=4000)
    COST[0] += r.cost_usd
    return r
tot = [0, 0]
POOL = [0, 0, 0]  # notes, notes marked, errors outside the marks
for W in sorted(glob.glob(str(run / "work" / "*__photo__*"))):
    W = Path(W); pid = W.name.split("__")[0]
    if (len(sys.argv) > 2 and pid not in sys.argv[2:]) or not (W / "log.json").exists():
        continue
    L = json.load(open(W / "log.json"))
    lines = (W / "scoretext.txt").read_text().splitlines()
    head = lines[0]
    part_ids = [p.split("=")[0].strip() for p in head[len("PARTS:"):].split(";")]
    units = [SimpleNamespace(label=u["unit"], index=0, staves=len(part_ids), text=u["text"], first=u["first"], last=u["last"],
                             normal=u.get("normal") or {}, image=("image/jpeg", (W / f"{u['unit']}.jpg").read_bytes())) for u in L["units"]]
    out = Path("<SCRATCH>/replay_free") / pid
    out.mkdir(parents=True, exist_ok=True)
    hr = arbiter.read_units(units, W / "homr")
    status, notes = {}, []
    disputes, _ = arbiter.second_channel(units, part_ids, out, (L.get("overview") or {}).get("key_fifths"), no_call, homr_results=hr, status=status, notes=notes)
    body = [ln for u in units for ln in u.text.splitlines() if re.match(r"m\d", ln)]
    m = re.search(r"time=\S+", lines[1].split("|")[0])
    if m and "time=" not in body[0].split("|")[0]:
        h, rest = body[0].split("|", 1); body[0] = f"{h.rstrip()} {m.group()} |{rest}"
    x = out / "replay.musicxml"
    scoretext.to_musicxml(head + "\n" + "\n".join(body) + "\n", x, pitch_mode="written")
    gtp = ROOT / f"benchmark/gt/{pid}.musicxml"
    stored = evaluate.evaluate_files(gtp, [f for f in glob.glob(str(run / f"{pid}__photo__*.musicxml"))][0])
    r = evaluate.evaluate_files(gtp, x)  # divided voices as lines of their own on both sides
    mk = marking.marked_metrics(r.gt_ev, r.pred_ev, r, _uncertain_spots(units, disputes, status))
    tot[0] += stored.counts.note_errors; tot[1] += r.counts.note_errors
    POOL[0] += mk['notes_marked'] + mk['notes_unmarked']; POOL[1] += mk['notes_marked']; POOL[2] += mk['errors_unmarked']
    print(f"{pid:28} errors {stored.counts.note_errors:4} -> {r.counts.note_errors:4} | marked {mk['marked_share']:.1%} outside {mk['errors_unmarked']} | {notes}", flush=True)
print("total errors", tot[0], "->", tot[1], "| arbiter $", round(COST[0], 3))
if POOL[0]:
    print(f"pooled: {POOL[0]} notes, marked {POOL[1] / POOL[0]:.1%}, errors outside {POOL[2]} -> {1 - POOL[2] / (POOL[0] - POOL[1]):.2%} outside, {1 - tot[1] / POOL[0]:.2%} overall")
