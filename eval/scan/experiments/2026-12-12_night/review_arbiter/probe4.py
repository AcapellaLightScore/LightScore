import sys, copy, re
from pathlib import Path
from types import SimpleNamespace
import numpy as np
sys.path.insert(0, str(Path(__file__).parent))
from dry import load, OUT
from scaneval import arbiter, homr
from scaneval.homr import Event, Staff
n = lambda s: arbiter._num(s[0], int(s[1]))
# 1 chord written high-to-low, homr agrees on it, another note changes
print("chord:", arbiter.rewrite_cell("[E4 C#4]/4 D4/4", [[n("C4"), n("E4")], [n("E4")]], [[None, None], [None]], key=0))
# 2 real runs: which (unit, part) get a clef fix, and of what size
orig = arbiter.clef_offsets
for run in ("2026-12-11_homr-run2", "2026-12-11_chilly-v10"):
    w, log, units, hr, part_ids = load(run)
    seen = {}
    def spy(found, pids, shift, **k):
        r = orig(found, pids, shift, **k); seen.update(r); seen["shift"] = dict(shift); return r
    arbiter.clef_offsets = spy
    d, _ = arbiter.second_channel(units, part_ids, OUT / "c", 0, lambda *a: SimpleNamespace(text='{"choice":"neither"}', cost_usd=0), homr_results=hr)
    arbiter.clef_offsets = orig
    print(run, seen)
    print("  disputes with fix:", [(x.unit, x.key(), x.extra["clef_fix"], x.clef, [a for e in x.homr_alters for a in e]) for x in d if x.extra.get("clef_fix")])
    w, log, units, hr0, part_ids = load(run)
    for x in d:
        if x.extra.get("clef_fix"):
            print("  homr's own alters there:", [[p[2] for p in e.pitches] for e in hr0[x.unit][x.staff_index].measures[x.line]] if len(hr0[x.unit][x.staff_index].measures) > x.line else "regrouped")
# 3 one system, bass staff read in treble clef by homr (12 steps up), arbiter stub follows the labelled lines = homr
import cv2
arbiter.system_geometry = lambda g, n_, hints=None: arbiter.Geometry([np.zeros((10, 100), np.uint8)] * n_, [0, 99], -1, 0, 1.0, [])
arbiter.crop_png = lambda *a, **k: b"png"
arbiter.cv2.imdecode = lambda *a: np.zeros((10, 100), np.uint8)
ev = lambda s: Event(False, "4", [(s[0], int(s[1]), None)])
truth = ["A3", "F3", "D3", "B2"]                      # top line, 2nd, 3rd, 4th line of a bass staff
as_treble = ["F5", "D5", "B4", "G4"]                 # the same positions read with a treble clef
u = [SimpleNamespace(label="p1s1", index=0, image=("image/jpeg", b""), staves=1, text="m1 key=0 | B: A3/4 F3/4 D3/4 C3/4")]  # LLM: last note one step off
asked = []
def call(s, i, us): asked.append(us); return SimpleNamespace(text='{"choice": "%s"}' % ("1" if "1: F3" in us else "2"), cost_usd=0)
d, _ = arbiter.second_channel(u, ["B"], OUT / "d", 0, call, homr_results={"p1s1": [Staff("treble", [[ev(x) for x in as_treble]])]})
print("bass-as-treble:", [(x.key(), x.clef, x.octave, x.extra.get("clef_fix"), [[arbiter._name(q) for q in e] for e in x.homr]) for x in d])
print(asked[0][:420] if asked else "no dispute")
print("text after homr verdict:", u[0].text)
