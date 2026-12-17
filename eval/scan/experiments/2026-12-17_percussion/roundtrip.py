"""Free: a GT's percussion written as PercText, read back and written in the standard; the result
scored against the GT. Tests the notation, the parser, the writer and the classification; no model.
Usage: roundtrip.py <GT MusicXML> [out.musicxml]"""
import re, sys, xml.etree.ElementTree as ET
from pathlib import Path

from scaneval import evaluate, percussion as P

gt = Path(sys.argv[1]); text = gt.read_text()
root = ET.fromstring(text)
tracks_in, drop = [], []
for pid, name, part, gm in P._parts(root):
    if not P.is_percussion_part(part):
        continue
    per = [[] for _ in part.findall("measure")]
    for h in P.hits(part, name, gm):
        per[h.measure].append(h)
    labels = [m.get("number") for m in part.findall("measure")]
    perc = P.to_text(per, labels, "X")
    tracks_in.append((name, "body" if P.is_body(name) else "vp", P.parse_text(perc, ["X"])["X"]))
    drop.append(pid)
for pid in drop:  # the voices alone, as the scan writes them before the percussion job
    root.remove(root.find(f"part[@id='{pid}']"))
    pl = root.find("part-list"); pl.remove(pl.find(f"score-part[@id='{pid}']"))
voices = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")
out, rep = P.add_parts(voices, tracks_in)
f = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("/tmp/roundtrip.musicxml")
f.write_text(out)
r = evaluate.evaluate_files(gt, f).summary()
print(gt.name, "| written:", rep["parts"], rep["hits"], "hits", rep["classes"])
print("voices", r["note_accuracy"], "| percussion", {k: {kk: v[kk] for kk in ("hit_f1", "group_f1", "class_f1")} for k, v in r["percussion"].items()})
