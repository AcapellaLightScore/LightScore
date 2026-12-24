"""Write the ground truths of the dev pieces with divided voices as lines of their own
(benchmark/gt_split/<piece>.musicxml; the files in benchmark/gt stay the source), and compare the
stored runs of a run folder in both ways of counting. Usage: divisi_export.py <run dir>"""
import sys, glob, json
from pathlib import Path
import yaml
from scaneval import divisi, events, evaluate

ROOT = Path(__file__).resolve().parents[2]
out = ROOT / "benchmark" / "gt_split"; out.mkdir(exist_ok=True)
pieces = [p for p in yaml.safe_load(open(ROOT / "benchmark/manifest.yaml"))["pieces"] if p.get("split") == "dev"]
run = ROOT / sys.argv[1] if len(sys.argv) > 1 else None
T = [0, 0, 0, 0]
for p in pieces:
    gt = ROOT / p["ground_truth"]["normalized"]
    s = events.parse(gt); need = divisi.needs(s)
    names = [x.partName for x in s.parts]
    line = f"{p['id']:28} lines added: {({names[i]: n for i, n in need.items()} or '-')}"
    if need:
        s2, _ = divisi.split(s)
        s2.write("musicxml", fp=str(out / f"{p['id']}.musicxml"))
    if run:
        f = glob.glob(str(run / f"{p['id']}__photo__*.musicxml"))
        if f:
            a = evaluate.evaluate_files(gt, f[0], split=False).counts; b = evaluate.evaluate_files(gt, f[0]).counts
            T[0] += a.note_errors; T[1] += a.gt_notes; T[2] += b.note_errors; T[3] += b.gt_notes
            line += f" | before {a.note_errors}/{a.gt_notes} = {1 - a.note_errors / a.gt_notes:.2%} | split {b.note_errors}/{b.gt_notes} = {1 - b.note_errors / b.gt_notes:.2%}"
    print(line, flush=True)
if T[1]:
    print(f"total before {T[0]}/{T[1]} = {1 - T[0] / T[1]:.2%} | split {T[2]}/{T[3]} = {1 - T[2] / T[3]:.2%}")
