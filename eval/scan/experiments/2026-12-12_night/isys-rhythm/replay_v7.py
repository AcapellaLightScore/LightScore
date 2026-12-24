"""Free replay of the harness post-processing (no model call) on the stored unit texts of isys-v6:
_renumber + _stabilize_keys + _fix_rhythm_scale + _merge -> MusicXML -> evaluate. Optional text patches
simulate candidate fixes. Writes only into this folder."""
import json, re, sys, collections
from pathlib import Path
from types import SimpleNamespace
from scaneval import events, evaluate, scoretext
from scaneval.runners import harness as H
OUT = Path(__file__).parent
W = next(Path("runs/2026-12-10_isys-v6/work").iterdir())
GT = Path("benchmark/gt/i-sing-you-sing.musicxml")
log = json.loads((W / "log.json").read_text())
HEAD = (W / "scoretext.txt").read_text().splitlines()[0]
FIRST_TIME = log["overview"]["time"]

def units(patch=None):
    us = []
    for u in log["units"]:
        m = re.match(r"p(\d+)s(\d+)", u["unit"])
        t = u["text"]
        if patch: t = patch(u["unit"], t)
        # texts in the log are already renumbered; first=number of first line so _renumber is a no-op
        x = SimpleNamespace(label=u["unit"], text=t, first=H._num(H._measure_lines(t)[0]), start=None)
        us.append(x)
    return us

def build(us, name, scale=True):
    notes = H._fix_rhythm_scale(us, FIRST_TIME) if scale else []
    final = H.HarnessRunner._merge(HEAD, us, FIRST_TIME)
    (OUT / f"{name}.scoretext.txt").write_text(final)
    out = OUT / f"{name}.musicxml"
    rep = scoretext.to_musicxml(final, out, pitch_mode="written")
    return notes, final, out

def unit_map(us):
    d = {}
    for u in us:
        for ln in H._measure_lines(u.text): d[H._num(ln)] = u.label
    return d

NOTE = ("pitch", "duration", "missing", "extra")
def evaluate_run(out):
    res = evaluate.compare(events.extract(GT), events.extract(out))
    return res

def report(name, patch=None, scale=True, verbose=False):
    us = units(patch)
    notes, final, out = build(us, name, scale)
    res = evaluate_run(out)
    c = res.counts
    um = unit_map(us)
    pu = collections.defaultdict(collections.Counter)
    for e in res.errors:
        if e.kind in NOTE:
            pu[um.get(int(e.pred_measure) if e.pred_measure else -1, "?")][e.kind] += 1
    print(f"== {name}: acc {100*(1-c.note_errors/c.gt_notes):.2f} %  errors {c.note_errors}  "
          f"(pitch {c.pitch} dur {c.duration} missing {c.missing} extra {c.extra})  fixes={notes}")
    if verbose:
        for u in sorted(pu): print(f"   {u}: {sum(pu[u].values()):3d} {dict(pu[u])}")
    return res, um

if __name__ == "__main__":
    report("v6_stored", scale=False, verbose=True)
    res, um = report("v7_replay", verbose=True)
    json.dump([e.__dict__ | {"unit": um.get(int(e.pred_measure) if e.pred_measure else -1)} for e in res.errors],
              open(OUT / "v7_replay.errors.json", "w"), indent=0)
