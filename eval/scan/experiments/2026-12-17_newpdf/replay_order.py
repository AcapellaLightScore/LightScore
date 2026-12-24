"""Free: harness-v30's page order and pickup rule (_reorder_units) on stored runs, from the located
numbers and the measure counts of the stored readings. Prints every unit whose first measure would
differ from what the run used, and the GT's first measure number (0 = the piece starts with a pickup).
Usage: uv run python experiments/2026-12-17_newpdf/replay_order.py <run> ..."""
import json, re, sys
from types import SimpleNamespace

import music21

from scaneval import manifest
from scaneval.runners import harness

for run in sys.argv[1:]:
    for W in sorted((manifest.ROOT / "runs" / run / "work").glob("*__*__*")):
        pid, kind = W.name.split("__")[:2]
        if not (W / "log.json").exists():
            continue
        L = json.load(open(W / "log.json"))
        loc, n = {}, 0
        for pi, page in enumerate(L.get("located") or []):
            for sheet in page:
                for si, s in enumerate(sheet["systems"]):
                    loc[(pi + 1, si + 1)] = s.get("first")
        units = []
        for u in L["units"]:
            mm = re.match(r"p(\d+)s(\d+)$", u["unit"])
            if not mm:
                continue
            key = (int(mm.group(1)), int(mm.group(2)))
            units.append(SimpleNamespace(label=u["unit"], page=key[0], index=0, first=loc.get(key),
                                         text=u.get("first_text") or u["text"], used=u["first"], sort=key))
        units.sort(key=lambda u: u.sort)
        if not units:
            continue
        out, notes = harness._reorder_units(units, fixed=kind == "pdf")
        harness._renumber(out)
        gt = music21.converter.parse(str(manifest.ROOT / manifest.piece(pid)["ground_truth"]["normalized"]))
        g0 = gt.parts[0].getElementsByClass(music21.stream.Measure)[0].number
        diffs = []
        for u in out:
            ml = harness._measure_lines(u.text)
            new = int(re.match(r"m(\d+)", ml[0]).group(1)) if ml else None
            if str(new) != str(u.used):
                diffs.append((u.label, u.used, new))
        if diffs or notes:
            print(f"{run[:16]} {pid:20} {kind:5} GT starts m{g0} | {notes[:2]} | first measure stored -> now: {diffs[:6]}")
