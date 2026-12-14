"""Free replay of harness-v24 (implausible accidentals, scoretext.implausible_accidentals) on top of
v23. ACC=0 switches v24 off. Otherwise the same as experiments/2026-12-14_nocrop/replay_nocrop.py:
Free replay of the harness-v23 rule (an uncropped dispute takes homr's pitches, cell stays marked).
log.json keeps the systems' text AFTER the second channel, so the disputes homr already won are
gone from it. The replay sends that text through arbiter.second_channel again with the stored
verdicts (per unit, measure and part; no model call) and the divided-cell check off; the remaining
disputes are the ones the LLM kept, and only the v23 rule can still change the text. RULE=0 switches
the rule off (must reproduce the stored errors). Marks are the run's stored ones.
Usage (from eval/scan, SCANEVAL_DATA set): uv run python experiments/2026-12-14_nocrop/replay_nocrop.py <run> [piece ...]"""
import glob, json, os, re, sys, tempfile
from pathlib import Path
from types import SimpleNamespace
from scaneval import arbiter, evaluate, marking, scoretext
from scaneval.runners.harness import _fix_accidentals

ROOT = Path(os.environ["SCANEVAL_DATA"])
run = ROOT / "runs" / sys.argv[1]
if os.environ.get("RULE") == "0":
    arbiter.take_unchecked = lambda disputes: None
tmp = Path(tempfile.mkdtemp(prefix="replay_nocrop_"))
tot = [0, 0, 0, 0]  # notes, errors, marked notes, errors outside marks
for W in sorted(glob.glob(str(run / "work" / "*__*"))):
    W = Path(W); pid, kind = W.name.split("__")[:2]
    if (len(sys.argv) > 2 and pid not in sys.argv[2:]) or not (W / "homr/disputes.json").exists():
        continue
    L = json.load(open(W / "log.json"))
    verdict = {(d["unit"], d["measure"], d["part"]): d["verdict"] for d in json.load(open(W / "homr/disputes.json"))}

    def decide(d, png, call, seed="1"):
        d.verdict = verdict.get((d.unit, d.measure, d.part), "neither")
    arbiter.decide = decide
    lines = (W / "scoretext.txt").read_text().splitlines()
    head = lines[0]
    part_ids = [p.split("=")[0].strip() for p in head[len("PARTS:"):].split(";")]
    units = [SimpleNamespace(label=u["unit"], index=0, staves=len(part_ids), text=u["text"], first=u["first"],
                             last=u["last"], normal=u.get("normal") or {},
                             image=("image/jpeg", (W / f"{u['unit']}.jpg").read_bytes())) for u in L["units"]]
    out = tmp / pid / kind
    out.mkdir(parents=True, exist_ok=True)

    acc = [] if os.environ.get("ACC") == "0" else _fix_accidentals(units, (L.get("overview") or {}).get("key_fifths"))

    def no_call(*a):
        raise RuntimeError("free replay: no model call")
    disputes, _ = arbiter.second_channel(units, part_ids, out, (L.get("overview") or {}).get("key_fifths"), no_call,
                                         workers=1, homr_results=arbiter.read_units(units, W / "homr"),
                                         status={}, check_divided=False)
    new = [(d.unit, d.measure, d.part) for d in disputes if (d.unit, d.measure, d.part) not in verdict]
    body = [ln for u in units for ln in u.text.splitlines() if re.match(r"m\d", ln)]
    m = re.search(r"time=\S+", lines[1].split("|")[0])
    if m and "time=" not in body[0].split("|")[0]:
        h, rest = body[0].split("|", 1); body[0] = f"{h.rstrip()} {m.group()} |{rest}"
    x = out / "replay.musicxml"
    scoretext.to_musicxml(head + "\n" + "\n".join(body) + "\n", x, pitch_mode="written")
    r = evaluate.evaluate_files(ROOT / f"benchmark/gt/{pid}.musicxml", x)
    mk = marking.marked_metrics(r.gt_ev, r.pred_ev, r, L.get("uncertain_spots") or [])
    n = mk["notes_marked"] + mk["notes_unmarked"]
    tot = [tot[0] + n, tot[1] + r.counts.note_errors, tot[2] + mk["notes_marked"], tot[3] + mk["errors_unmarked"]]
    took = [f"m{d.measure} {d.part}" for d in disputes if d.extra.get("system_status") == "unchecked"]
    print(f"{pid:28} {kind:5} errors {r.counts.note_errors:4} ({1 - r.counts.note_errors / max(n, 1):.2%}) "
          f"| outside marks {mk['errors_unmarked']:3} | new disputes {len(new)} | {'; '.join(acc) or '-'}",
          flush=True)
print(f"total: {tot[0]} notes, {tot[1]} errors ({1 - tot[1] / max(tot[0], 1):.2%}), "
      f"marked {tot[2] / max(tot[0], 1):.1%}, errors outside marks {tot[3]}")
