"""Free what-if simulations on the stored isys-v6 unit texts (no model call, nothing under scaneval/ changed).
 H1  harness: m19 read as the printed 2/4 bar (values halved, time=2/4; time=4/4 back in m20), pitches as read
 E1  evaluation: a leftover GT note and a leftover predicted note in the same measure x part count as ONE
     substitution instead of missing+extra (two)
 E2  evaluation: notes tied inside a measure are merged to one sounding note on both sides before comparing
"""
import json, re, glob, collections, sys
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import replay_v7 as R
from scaneval import events, evaluate
from scaneval.events import MeasureEv, PartEv, ScoreEv
from scaneval.runners import harness as H
OUT = Path(__file__).parent
NOTE = ("pitch", "duration", "missing", "extra")

def paired(errors):
    """E1: number of missing/extra pairs inside one measure x part cell."""
    c = collections.defaultdict(collections.Counter)
    for e in errors:
        k = e["kind"] if isinstance(e, dict) else e.kind
        if k in ("missing", "extra"):
            key = (e["part"], e["gt_measure"], e["pred_measure"]) if isinstance(e, dict) else (e.part, e.gt_measure, e.pred_measure)
            c[key][k] += 1
    return sum(min(v["missing"], v["extra"]) for v in c.values())

def merge_ties(s: ScoreEv) -> ScoreEv:
    parts = []
    for p in s.parts:
        ms = []
        for m in p.measures:
            out = []
            for n in m.notes:  # sorted by onset
                prev = next((x for x in reversed(out) if not x.is_rest and x.midi == n.midi
                             and x.offset + x.duration == n.offset and x.tie in ("start", "continue")), None)
                if prev is not None and not n.is_rest and n.tie in ("stop", "continue"):
                    i = out.index(prev)
                    out[i] = replace(prev, duration=prev.duration + n.duration,
                                     tie="start" if n.tie == "continue" else "", lyric=prev.lyric or n.lyric)
                else:
                    out.append(n)
            ms.append(MeasureEv(m.number, m.time_sig, m.key_sig, out, m.dynamics))
        parts.append(PartEv(p.name, ms))
    return ScoreEv(s.title, s.software, parts)

def line(name, res):
    c = res.counts
    p = paired(res.errors)
    print(f"{name:34s} errors {c.note_errors:4d} acc {100*(1-c.note_errors/c.gt_notes):6.2f} %  "
          f"(pitch {c.pitch} dur {c.duration} miss {c.missing} extra {c.extra}; gt_notes {c.gt_notes}) | "
          f"with E1 pairing: {c.note_errors-p:4d} = {100*(1-(c.note_errors-p)/c.gt_notes):.2f} %")
    return c.note_errors

def h1(unit, text):
    if unit != "p1s3": return text
    out = []
    for ln in text.splitlines():
        n = H._num(ln) if re.match(r"m\d+", ln) else None
        if n == 19:
            ln = H._scale_durations(ln, Fraction(1, 2))
            h, rest = ln.split("|", 1); ln = f"{h.rstrip()} time=2/4 |{rest}"
        if n == 20:
            h, rest = ln.split("|", 1); ln = f"{h.rstrip()} time=4/4 |{rest}"
        out.append(ln)
    return "\n".join(out)

GT = events.extract(R.GT)
def run(name, patch=None, scale=True):
    us = R.units(patch)
    R.build(us, name, scale)
    pred = events.extract(OUT / f"{name}.musicxml")
    a = line(name, evaluate.compare(GT, pred))
    b = line(name + " +E2 tie-merge", evaluate.compare(merge_ties(GT), merge_ties(pred)))
    return a, b

print("normalize_pickup changes anything:", any(evaluate.normalize_pickup(g.measures, g.measures)[0][0].notes != g.measures[0].notes for g in GT.parts))
run("v6_stored", scale=False)
run("v7_replay")
run("v7+H1_m19_2-4", patch=h1)

print("\nE1 pairing on other stored runs (from their errors.json):")
for f in sorted(glob.glob("runs/2026-12-1[012]_*/*harness*.errors.json")):
    d = json.load(open(f)); n = sum(1 for e in d if e["kind"] in NOTE)
    print(f"  {f.split('/')[1]:28s} {f.split('/')[2][:28]:28s} note errors {n:4d}, missing/extra pairs {paired(d):3d}")
