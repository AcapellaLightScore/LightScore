"""Free: how often the clef question of the other direction would come (overview treble8, homr plain
treble and the part's notes an octave below homr's), on stored readings. No scoring, no paid call.
Usage: uv run python experiments/2026-12-22_clef-up/count.py <run> [run ...]"""
import json, sys
from pathlib import Path

from scaneval import arbiter, manifest
from scaneval.runners import harness


def folders(run):
    R = manifest.ROOT / "runs" / run
    for W in sorted((R / "work").glob("*__*__*")) if (R / "work").exists() else sorted(p for p in R.iterdir() if p.is_dir()):
        if (W / "log.json").exists():
            yield W


for run in sys.argv[1:] if __name__ == "__main__" else []:
    for W in folders(run):
        L = json.load(open(W / "log.json"))
        ov = L.get("overview") or {}
        parts = ov.get("parts") or []
        n_perc = len(ov.get("percussion") or [])
        ids = [p["id"] for p in parts]
        out = []
        for pi, p in enumerate(parts):
            if str(p.get("clef", "")).lower() != "treble8":
                continue
            row = []
            for u in L["units"]:
                hc = harness._homr_clefs(W / "homr" / f"{u['unit']}.musicxml")
                ml = harness._measure_lines(u["text"])
                if not hc or len(hc) not in (len(ids), len(ids) + n_perc):
                    row.append("?")
                    continue
                best = None
                for off in sorted({0, len(hc) - len(ids)}):
                    clefs, pit = hc[pi + off]
                    if len(clefs) != len(ml):
                        continue
                    low = same = oth = 0
                    for li, ln in enumerate(ml):
                        mine = harness._cell_steps(arbiter.split_line(ln)[1].get(p["id"], ""))
                        if len(mine) != len(pit[li]):
                            continue
                        for a, b in zip(mine, pit[li]):
                            low += a - b == -7
                            same += a == b
                            oth += a - b not in (0, -7)
                    s = "".join({"G": "g", "G-1": "8", "F": "F"}.get(c, "x") for c in clefs)
                    s = "".join(ch for i, ch in enumerate(s) if i == 0 or s[i - 1] != ch)
                    r = (low + same, f"{s}:{low}/{same}/{oth}")
                    best = max(best, r) if best else r
                row.append(best[1] if best else "-")
            out.append(f"   {p['id']:4} " + " ".join(row))
        if out:
            print(run, W.name[:60])
            print("\n".join(out), flush=True)
