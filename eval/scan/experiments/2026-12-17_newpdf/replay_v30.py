"""Free: harness-v30's two changes on a stored run, applied to the stored readings. Page order and
pickup (_reorder_units, fixed for PDFs) on the readings before the second channel, then the system
keys (_system_keys_from_second_reading); scored without the second channel (no model calls), next to
the stored result. An approximation: the second channel would also run on the new text.
Usage: uv run python experiments/2026-12-17_newpdf/replay_v30.py <run> [piece ...]"""
import json, re, sys, tempfile
from pathlib import Path
from types import SimpleNamespace

from scaneval import evaluate, manifest, scoretext
from scaneval.runners import harness

run = sys.argv[1]
tmp = Path(tempfile.mkdtemp(prefix="replay_v30_"))
for W in sorted((manifest.ROOT / "runs" / run / "work").glob("*__*__*")):
    pid, kind = W.name.split("__")[:2]
    if len(sys.argv) > 2 and pid not in sys.argv[2:] or not (W / "log.json").exists():
        continue
    L = json.load(open(W / "log.json"))
    stored = (W / "scoretext.txt").read_text().splitlines()
    head = [l for l in stored if not re.match(r"m\d", l)]
    t0 = re.search(r"time=\S+", next(l for l in stored if re.match(r"m\d", l)).split("|")[0])
    loc = {}
    for pi, page in enumerate(L.get("located") or []):
        for sheet in page:
            for si, s in enumerate(sheet["systems"]):
                loc[(pi + 1, si + 1)] = s.get("first")

    def build(units, name):
        body = [ln for u in units for ln in harness._measure_lines(u.text)]
        if t0 and "time=" not in body[0].split("|")[0]:
            h, rest = body[0].split("|", 1)
            body[0] = f"{h.rstrip()} {t0.group()} |{rest}"
        x = tmp / f"{pid}_{kind}_{name}.musicxml"
        scoretext.to_musicxml("\n".join(head) + "\n" + "\n".join(body) + "\n", x, pitch_mode="written")
        return evaluate.evaluate_files(manifest.ROOT / manifest.piece(pid)["ground_truth"]["normalized"], x).counts

    units = []
    for u in L["units"]:
        mm = re.match(r"p(\d+)s(\d+)$", u["unit"])
        key = (int(mm.group(1)), int(mm.group(2))) if mm else (0, 0)
        units.append(SimpleNamespace(label=u["unit"], page=key[0], index=0, first=loc.get(key),
                                     text=u.get("first_text") or u["text"], sort=key))
    units.sort(key=lambda u: u.sort) if kind == "pdf" else None
    before = build(units, "before")
    units, notes = harness._reorder_units(units, fixed=kind == "pdf")
    notes += harness._renumber(units)
    notes += harness._system_keys_from_second_reading(units, W / "homr", (L.get("overview") or {}).get("key_fifths"))
    after = build(units, "after")
    print(f"{pid:20} {kind:5} note errors without second channel: stored order {before.note_errors} -> v30 {after.note_errors} "
          f"(of {after.gt_notes}) | {[n for n in notes if 'pickup' in n or 'key=' in n][:4]}", flush=True)
