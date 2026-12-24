from types import SimpleNamespace
from pathlib import Path
import numpy as np, cv2
from scaneval import arbiter
from scaneval.homr import Staff, Event
# finding 7
print("F7:", arbiter.rewrite_cell('[E4 C#4]/4 D4/4', [[28, 30], [30]], [[None, None], [None]], 0))
print("F7 ascending control:", arbiter.rewrite_cell('[C#4 E4]/4 D4/4', [[28, 30], [30]], [[None, None], [None]], 0))
# finding 6: bass staff read as treble by homr
OUT = Path("<SCRATCH>/verify_arbiter/f6")
img = np.full((400, 1200), 255, np.uint8)
ok, buf = cv2.imencode(".jpg", img)
u = SimpleNamespace(label="p1s1", text="m1 | B: A3/4 F3/4 D3/4 C3/4", image=("image/jpeg", buf.tobytes()))
st = [Staff("treble", [[Event(False, "4", [(s, o, None)]) for s, o in (("F", 5), ("D", 5), ("B", 4), ("G", 4))]])]
calls = []
def call(system, images, user):
    calls.append(user); return SimpleNamespace(text='{"choice": "neither"}', cost_usd=0)
# stub geometry (blank image cannot be traced)
strip = np.full((int(2 * arbiter.ABOVE * arbiter.S), 800), 255, np.uint8)
arbiter.system_geometry = lambda gray, n, hints=None: arbiter.Geometry([strip], [50, 700], -1, 0, 1.0, [], ())
d, _ = arbiter.second_channel([u], ["B"], OUT, 0, call, homr_results={"p1s1": st})
for x in d:
    print("F6:", x.clef, "octave", x.octave, "clef_fix", x.extra.get("clef_fix"), "llm", [[arbiter._name(n) for n in e] for e in x.llm], "homr", [[arbiter._name(n) for n in e] for e in x.homr], x.verdict)
    print("   no-guide labels:", [f"{s}{o + x.octave}" for s, o in arbiter.LINES[x.clef]])
    print("   rewrite on homr verdict:", arbiter.rewrite_cell("A3/4 F3/4 D3/4 C3/4", x.homr, x.homr_alters, 0))
print("calls", len(calls)); print(calls[0][:160] if calls else "")
# control: same misread in one system of many -> clef_fix path
