"""Free replay of the second channel with the stored answers of the divided-cell check.
Usage: replay_div.py <run dir> [piece ...]   (RULE=0: without check_overrules)"""
import sys, json, re, glob, os
from pathlib import Path
from types import SimpleNamespace
from scaneval import arbiter, scoretext, evaluate, marking
from scaneval.runners.harness import _uncertain_spots
ROOT = Path("<SCANEVAL_DATA>")
run = ROOT / sys.argv[1]
if os.environ.get("RULE") == "0":
    arbiter.check_overrules = lambda *a, **k: None
tot = [0, 0]; POOL = [0, 0, 0]; NREW = 0
for W in sorted(glob.glob(str(run / "work" / "*__photo__*")) + glob.glob(str(run / "work" / "*__pdf__*"))):
    W = Path(W); pid = W.name.split("__")[0]; kind = W.name.split("__")[1]
    if (len(sys.argv) > 2 and pid not in sys.argv[2:]) or not (W / "log.json").exists() or not (W / "homr/divided_checks.json").exists():
        continue
    L = json.load(open(W / "log.json"))
    stored_checks = json.load(open(W / "homr/divided_checks.json"))
    it = iter(stored_checks)
    def call(system, images, user):
        if system != arbiter.CHECK_SYSTEM:
            raise RuntimeError("free replay")
        c = next(it)
        if c["answer"] is None:
            raise RuntimeError("no stored answer")
        return SimpleNamespace(text=c["answer"], cost_usd=0.0)
    lines = (W / "scoretext.txt").read_text().splitlines()
    head = lines[0]
    part_ids = [p.split("=")[0].strip() for p in head[len("PARTS:"):].split(";")]
    units = [SimpleNamespace(label=u["unit"], index=0, staves=len(part_ids), text=u["text"], first=u["first"], last=u["last"],
                             normal=u.get("normal") or {}, image=("image/jpeg", (W / f"{u['unit']}.jpg").read_bytes())) for u in L["units"]]
    out = Path("<SCRATCH>/scarb/replay") / run.name / pid
    out.mkdir(parents=True, exist_ok=True)
    hr = arbiter.read_units(units, W / "homr")
    status, notes = {}, []
    disputes, _ = arbiter.second_channel(units, part_ids, out, (L.get("overview") or {}).get("key_fifths"), call, workers=1,
                                         homr_results=hr, status=status, notes=notes)
    new = json.load(open(out / "homr/divided_checks.json"))
    same = [(c["unit"], c["line"], c["part"], c["first"]) for c in new] == [(c["unit"], c["line"], c["part"], c["first"]) for c in stored_checks]
    rew = [c for c in new if c.get("rewritten")]
    NREW += len(rew)
    body = [ln for u in units for ln in u.text.splitlines() if re.match(r"m\d", ln)]
    m = re.search(r"time=\S+", lines[1].split("|")[0])
    if m and "time=" not in body[0].split("|")[0]:
        h, rest = body[0].split("|", 1); body[0] = f"{h.rstrip()} {m.group()} |{rest}"
    x = out / "replay.musicxml"
    scoretext.to_musicxml(head + "\n" + "\n".join(body) + "\n", x, pitch_mode="written")
    gtp = ROOT / f"benchmark/gt/{pid}.musicxml"
    stored = evaluate.evaluate_files(gtp, (glob.glob(str(run / f"{pid}__{kind}__*.musicxml")) or [str(W / "prediction.musicxml")])[0])
    r = evaluate.evaluate_files(gtp, x)
    mk = marking.marked_metrics(r.gt_ev, r.pred_ev, r, _uncertain_spots(units, disputes, status))
    tot[0] += stored.counts.note_errors; tot[1] += r.counts.note_errors
    POOL[0] += mk['notes_marked'] + mk['notes_unmarked']; POOL[1] += mk['notes_marked']; POOL[2] += mk['errors_unmarked']
    print(f"{pid:24} errors {stored.counts.note_errors:4} -> {r.counts.note_errors:4} | marked {mk['marked_share']:.1%} outside {mk['errors_unmarked']:3} | rewritten {len(rew)} | checks aligned {same}", flush=True)
    for c in rew:
        print(f"      {c['unit']} l{c['line']} {c['part']}: {c['first']}  =>  {c['rewritten']}")
print("total errors", tot[0], "->", tot[1], "| rewritten cells", NREW)
if POOL[0]:
    print(f"pooled: {POOL[0]} notes, marked {POOL[1] / POOL[0]:.1%}, errors outside {POOL[2]}, overall {1 - tot[1] / POOL[0]:.2%}")
