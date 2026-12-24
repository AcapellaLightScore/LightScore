import json, glob, re, collections, cv2
from pathlib import Path
from scaneval import homr, arbiter
w = Path(glob.glob("runs/2026-12-11_chilly-v10/work/*")[0])
n12 = 0; nonepos = collections.Counter(); tot=0; sm=set(); alln=0
for lg in sorted((w/"homr").glob("*.homr.log")):
    t = lg.read_text()
    n12 += sum(tok.startswith(("note_12","rest_12")) for s in homr.parse_tokens(t) for tok in s)
    st = homr.read(lg.with_name(lg.name.replace(".homr.log",".jpg")))
    for si, s in enumerate(st or []):
        for mi, m in enumerate(s.measures):
            for e in m:
                alln += 1
                if e.x is None:
                    nonepos[e.dur]+=1; sm.add((lg.name[:4], si, mi))
print("note/rest_12 tokens", n12, "events", alln, "without x by dur", nonepos, "staff-measures", len(sm))
print(sorted(sm)[:8])
# xml for p2s1 staff1: time-modification?
xml = (w/"homr/p2s1.musicxml").read_text()
print("time-modification count in p2s1 xml", xml.count("<time-modification"))
m = re.search(r"<note[^>]*>(?:(?!</note>).)*time-modification.*?</note>", xml, re.S)
print(m.group(0)[:600] if m else None)
# LLM triplet notation
log2 = json.load(open(w/"log.json"))
txt = "\n".join(u['text'] for u in log2['units'])
print("LLM durs with t:", collections.Counter(re.findall(r"/(\d+t\.?)", txt)).most_common(5))
print("LLM /12:", len(re.findall(r"/12\b", txt)))
# crop sizes
hs = []
for p in (w/"homr").glob("*_m*_*.png"):
    im = cv2.imread(str(p)); hs.append(im.shape[:2])
import statistics
print(len(hs), "crops; widths", collections.Counter(wd for _,wd in hs).most_common(3), "heights min/med/max", min(h for h,_ in hs), statistics.median(h for h,_ in hs), max(h for h,_ in hs))
