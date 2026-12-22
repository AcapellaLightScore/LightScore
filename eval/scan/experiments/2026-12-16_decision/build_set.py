"""Free: a test set of arbiter disputes with the right answer from the GT.

Every stored harness run keeps its disputes (work/<job>/homr/disputes.json: two readings of one
measure of one part, same rhythm, different staff positions), the crop the arbiter saw
(homr/<unit>_m<measure>_<part>.png) and the arbiter's verdict. The GT says which reading is right:
the prediction is aligned to the GT (evaluate.compare, parts and measures), and every note on which
the two readings differ is looked up in the GT measure at the same offset.

label: "llm" / "homr" = that reading is right on every note where they differ and the other is not;
"neither" = both wrong somewhere; "unknown" = no GT measure or notes at those offsets.
Output: one JSON line per dispute in <out.jsonl> (in the data folder: readings are score content).

Usage (from eval/scan, SCANEVAL_DATA set):
  uv run python experiments/2026-12-16_decision/build_set.py <out.jsonl> [run ...]   (default: all runs)"""
import json, re, sys
from fractions import Fraction
from pathlib import Path
from scaneval import evaluate, events, manifest, scoretext

STEPS = "CDEFGAB"


def num(spelling: str) -> int | None:
    m = re.match(r"([A-G])[#\-n]*(-?\d+)$", spelling)
    return STEPS.index(m.group(1)) + 7 * int(m.group(2)) if m else None


def gt_by_offset(meas) -> dict:
    out = {}
    for n in meas.notes:
        if n.grace:
            continue
        s = out.setdefault(n.offset, set())
        if not n.is_rest:
            s.add(num(n.spelling))
    return out


def label(d: dict, gt_meas) -> tuple[str, list]:
    if gt_meas is None:
        return "unknown", []
    G = gt_by_offset(gt_meas)
    off, rows = Fraction(0), []
    llm_ok = homr_ok = True
    for i, dur in enumerate(d["durs"]):
        a, b = d["llm"][i], d["homr"][i]
        if a != b:
            if off not in G:
                return "unknown", []
            t = G[off]
            ok = lambda x: bool(x) and (set(x) == t or (len(t) > 1 and set(x) <= t))
            rows.append({"i": i, "llm": a, "homr": b, "gt": sorted(t)})
            llm_ok &= ok(a)
            homr_ok &= ok(b)
        try:
            off += scoretext.parse_duration(dur)
        except ValueError:
            return "unknown", []
    if not rows:
        return "unknown", []
    return ("llm" if llm_ok and not homr_ok else "homr" if homr_ok and not llm_ok else
            "neither" if not llm_ok and not homr_ok else "unknown"), rows


def main(out: str, runs: list[str]) -> None:
    root = manifest.ROOT / "runs"
    runs = runs or sorted(p.name for p in root.iterdir() if (p / "work").is_dir())
    rows, gts = [], {}
    for run in runs:
        for W in sorted((root / run / "work").glob("*__*")):
            f = W / "homr" / "disputes.json"
            pred = W / "prediction.musicxml"
            if not f.exists() or not pred.exists():
                continue
            pid, kind = W.name.split("__")[:2]
            try:
                gpath = manifest.ROOT / manifest.piece(pid)["ground_truth"]["normalized"]
                if pid not in gts:
                    gts[pid] = events.extract(gpath)
                pe = events.extract(pred)
                res = evaluate.compare(gts[pid], pe)
            except Exception as e:  # noqa: BLE001
                print("skip", run, W.name[:40], repr(e)[:80], file=sys.stderr)
                continue
            g_of = {}  # (pred part index, pred measure number) -> GT measure
            for gi, (pj, pairs) in res.alignment.items():
                ms = {m.number: m for m in gts[pid].parts[gi].measures}
                for gnum, pnum in pairs:
                    if pj is not None and gnum is not None and pnum is not None:
                        g_of.setdefault((pj, str(pnum)), ms.get(gnum))
            for d in json.loads(f.read_text()):
                lab, diff = label(d, g_of.get((d["part_index"], str(d["measure"]))))
                png = W / "homr" / f"{d['unit']}_m{d['measure']}_{d['part']}.png"
                rows.append({"run": run, "piece": pid, "input": kind, "job": W.name, "unit": d["unit"],
                             "measure": d["measure"], "part": d["part"], "verdict": d["verdict"],
                             "rhythm": (d.get("extra") or {}).get("rhythm"), "label": lab, "diff": diff,
                             "crop": str(png.relative_to(manifest.ROOT)) if png.exists() else None,
                             "dispute": d})
    Path(out).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(len(rows), "disputes ->", out)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
