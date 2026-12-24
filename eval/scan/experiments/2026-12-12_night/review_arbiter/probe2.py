import sys, copy, re, collections
from pathlib import Path
from types import SimpleNamespace
import numpy as np, cv2
sys.path.insert(0, str(Path(__file__).parent))
from dry import load, OUT
from scaneval import arbiter, homr
w, log, units, hr, part_ids = load("2026-12-11_chilly-v10")
hr0 = copy.deepcopy(hr)
call = lambda *a: SimpleNamespace(text='{"choice": "neither"}', cost_usd=0)
# A: mutation -> hints
d, _ = arbiter.second_channel(units, part_ids, OUT / "a", 0, call, homr_results=hr)
u = next(q for q in units if q.label == "p4s4")
gray = cv2.imdecode(np.frombuffer(u.image[1], np.uint8), cv2.IMREAD_GRAYSCALE)
for name, h in (("original", hr0), ("after second_channel", hr)):
    hints = arbiter.staff_hints(h["p4s4"])
    g = arbiter.system_geometry(gray, 5, hints)
    print("p4s4", name, "hint points per staff", [len(x) for x in hints], "events/measure", [[len(m) for m in s.measures] for s in h["p4s4"]],
          "geometry", None if g is None else ("ok guessed", g.guessed, "weak", g.weak, "guided", [st.guided for st in g.staves]))
print("p4s4 disputes in the run:", [(x.key(), x.verdict, x.extra.get("located")) for x in d if x.unit == "p4s4"])
print("p4s4 text:\n" + u.text[:1500])
# B: only the last system (few-system input): clef misread becomes the majority
w, log, units, hr, part_ids = load("2026-12-11_chilly-v10")
one = [q for q in units if q.label == "p6s4"]
asked = []
call = lambda s, i, us: (asked.append(us), SimpleNamespace(text='{"choice": "neither"}', cost_usd=0))[1]
d, _ = arbiter.second_channel(one, part_ids, OUT / "b", 0, call, homr_results={"p6s4": hr["p6s4"]})
for x in d:
    print("only p6s4:", x.key(), "clef", x.clef, "octave", x.octave, "fix", x.extra.get("clef_fix"), "llm", [[arbiter._name(n) for n in e] for e in x.llm][:6], "homr", [[arbiter._name(n) for n in e] for e in x.homr][:6])
for a in asked:
    if "bass" in a or "treble clef)" in a: print(a[:330]); break
