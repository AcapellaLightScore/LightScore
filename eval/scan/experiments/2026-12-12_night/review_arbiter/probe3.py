import sys, copy, re, glob
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from dry import load, ROOT
from scaneval import arbiter, homr
w, log, units, hr, part_ids = load("2026-12-11_chilly-v10")
st = hr["p2s1"][3]
for mi, m in enumerate(st.measures):
    print("log m", mi, [(("r" if e.rest else "".join(f"{s}{o}" for s, o, _ in e.pitches)), e.dur, e.x) for e in m])
xml = (w / "homr" / "p2s1.musicxml").read_text()
parts = homr.xml_positions(xml)
print("xml part 3:", [(("r" if r else "n"), d, x) for r, d, x, y in parts[3]])
pm = list(re.finditer(r'<part id="[^"]+">(.*?)</part>', xml, re.S))[3].group(1)
ms = re.findall(r"<measure.*?</measure>", pm, re.S)
print("xml measures", len(ms), "backup tags", pm.count("<backup"), "voices", set(re.findall(r"<voice>(\d+)</voice>", pm)), "staff tags", set(re.findall(r"<staff>(\d+)</staff>", pm)))
print(ms[-1][:1800])
u = next(q for q in units if q.label == "p2s1")
print(u.text.splitlines()[3][:600])
