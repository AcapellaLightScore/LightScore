"""Free check on stored runs: in cells where homr reads the same notes/rests and pitches as the LLM
but other DURATIONS (status "rhythm", or a dispute with differing rhythm), whose durations match
the ground truth? Usage: rhythm_who_is_right.py <run dir>"""
import sys, json, re, glob, collections
from pathlib import Path
from fractions import Fraction
import music21 as m21
from scaneval import arbiter, homr, scoretext, evaluate, events

run = Path(sys.argv[1]); ROOT = Path(__file__).resolve().parents[2]
def durs(cell): return None if cell is None else [d for _, _, d, _ in cell.events]
def total(ds):
    try: return sum(scoretext.parse_duration(d) for d in ds)
    except Exception: return None
T = collections.Counter(); per = collections.defaultdict(collections.Counter)
for W in sorted(glob.glob(str(run / "work" / "*__photo__*"))):
    W = Path(W); pid = W.name.split("__")[0]
    if not (W / "log.json").exists(): continue
    L = json.load(open(W / "log.json"))
    head = (W / "scoretext.txt").read_text().splitlines()[0]
    part_ids = [p.split("=")[0].strip() for p in head[len("PARTS:"):].split(";")]
    gtp = ROOT / f"benchmark/gt/{pid}.musicxml"
    gt_txt = scoretext.from_score(m21.converter.parse(gtp), pitch_mode="written")
    G = {int(re.match(r"m(\d+)", l).group(1)): list(arbiter.split_line(l)[1].values()) for l in gt_txt.splitlines() if re.match(r"m\d", l)}
    res = evaluate.compare(events.extract(gtp), events.extract(glob.glob(str(run / f"{pid}__photo__*.musicxml"))[0]))
    p2g = {}  # (pred part, pred measure) -> (gt part, gt measure)
    for gi, (pj, pairs) in res.alignment.items():
        for gnum, pnum in pairs:
            if gnum is not None and pnum is not None and pj is not None:
                p2g[(pj, int(re.match(r"\d+", pnum).group()))] = (gi, int(re.match(r"\d+", gnum).group()))
    for u in L["units"]:
        lines = [ln for ln in u["text"].splitlines() if re.match(r"m\d", ln)]
        S = homr.read(W / "homr" / f"{u['unit']}.jpg")
        if not S or not lines: continue
        cells = [arbiter.split_line(ln)[1] for ln in lines]
        rhythms = [[[e[2] for e in (arbiter.parse_cell(c.get(p, "")) or arbiter.Cell([], [])).events] for c in cells] for p in part_ids]
        assign = arbiter.assign_staves(S, rhythms)
        for pi, (pid_, w) in enumerate(zip(part_ids, assign)):
            if w is None or len(S[w].measures) != len(lines): continue
            for li, c in enumerate(cells):
                cell = arbiter.parse_cell(c.get(pid_, "")); meas = S[w].measures[li]
                if cell is None or not arbiter.same_shape(cell, meas) or arbiter.same_rhythm(cell, meas): continue
                num = int(re.match(r"m(\d+)", lines[li]).group(1))
                g = p2g.get((pi, num))
                if g is None or g[1] not in G or g[0] >= len(G[g[1]]): continue
                gc = arbiter.parse_cell(G[g[1]][g[0]])
                if gc is None: continue
                dl, dh, dg = durs(cell), [e.dur for e in meas], durs(gc)
                k = "llm right" if dl == dg else "homr right" if dh == dg else "both wrong"
                sums = (total(dl), total(dh))
                others = [total(durs(arbiter.parse_cell(c.get(q, "")) )) for q in part_ids if q != pid_ and arbiter.parse_cell(c.get(q, ""))]
                bar = collections.Counter(o for o in others if o).most_common(1)
                bar = bar[0][0] if bar else None
                sig = ("homr fills bar" if sums[1] == bar else "homr off") + ", " + ("llm fills bar" if sums[0] == bar else "llm off")
                T[k] += 1; per[sig][k] += 1; per[pid][k] += 1
print(dict(T))
for k, v in per.items(): print(f"  {k:36} {dict(v)}")
