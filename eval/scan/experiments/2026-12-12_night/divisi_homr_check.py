"""Free check on a stored run: cells where the LLM wrote a chord or a second voice (divided spots).
The second channel skips them. Does homr read the same notes at the same times there, and who is
right against the ground truth? Notes are compared as sets of (onset in the measure, staff step).
Usage: divisi_homr_check.py <run dir>"""
import sys, json, re, glob, collections
from pathlib import Path
from fractions import Fraction
import music21 as m21
from scaneval import arbiter, homr, scoretext, evaluate, events

run = Path(sys.argv[1]); ROOT = Path(__file__).resolve().parents[2]


def voices(body):
    out, cur, q = [], "", False
    for ch in body:
        if ch == '"': q = not q
        if ch == "&" and not q:
            out.append(cur); cur = ""
        else:
            cur += ch
    return [v.strip() for v in out + [cur]]


def notes(body):
    """{(onset, step number)} of a cell, or None if it cannot be parsed."""
    res = set()
    for v in voices(body):
        c = arbiter.parse_cell(v)
        if c is None:
            if v.strip() in ("R", ""): continue
            return None
        t = Fraction(0)
        for _, rest, d, ps in c.events:
            try: ql = scoretext.parse_duration(d)
            except Exception: return None
            for s_, o in ps: res.add((t, arbiter._num(s_, o)))
            t += ql
    return res


def divided(body):
    return "&" in "".join(body.split('"')[0::2]) or "[" in body


T = collections.Counter(); rows = []
for W in sorted(glob.glob(str(run / "work" / "*__photo__*"))):
    W = Path(W); pid = W.name.split("__")[0]
    if not (W / "log.json").exists(): continue
    L = json.load(open(W / "log.json"))
    head = (W / "scoretext.txt").read_text().splitlines()[0]
    part_ids = [p.split("=")[0].strip() for p in head[len("PARTS:"):].split(";")]
    gtp = ROOT / f"benchmark/gt/{pid}.musicxml"
    gt_txt = scoretext.from_score(m21.converter.parse(gtp), pitch_mode="written")
    G = {int(re.match(r"m(\d+)", l).group(1)): list(arbiter.split_line(l)[1].values()) for l in gt_txt.splitlines() if re.match(r"m\d", l)}
    res = evaluate.evaluate_files(gtp, glob.glob(str(run / f"{pid}__photo__*.musicxml"))[0], split=False)
    p2g = {}
    for gi, (pj, pairs) in res.alignment.items():
        for gnum, pnum in pairs:
            if gnum is not None and pnum is not None and pj is not None:
                p2g[(pj, int(re.match(r"\d+", pnum).group()))] = (gi, int(re.match(r"\d+", gnum).group()))
    cellsU = []
    for u in L["units"]:
        lines = [ln for ln in u["text"].splitlines() if re.match(r"m\d", ln)]
        S = homr.read(W / "homr" / f"{u['unit']}.jpg")
        if not S or not lines: continue
        cells = [arbiter.split_line(ln)[1] for ln in lines]
        rhythms = [[[e[2] for e in (arbiter.parse_cell(c.get(p, "")) or arbiter.Cell([], [])).events] for c in cells] for p in part_ids]
        cellsU.append((u, lines, S, cells, arbiter.assign_staves(S, rhythms)))
    # octave relation LLM - homr per part, from all undivided cells
    diff = collections.defaultdict(collections.Counter)
    def hom_notes(meas):
        r = set(); t = Fraction(0)
        for e in meas:
            try: ql = scoretext.parse_duration(e.dur)
            except Exception: return None
            for n in e.steps(): r.add((t, n))
            t += ql
        return r
    for u, lines, S, cells, assign in cellsU:
        for pi, (p, w) in enumerate(zip(part_ids, assign)):
            if w is None or len(S[w].measures) != len(lines): continue
            for li, c in enumerate(cells):
                a, b = notes(c.get(p, "")), hom_notes(S[w].measures[li])
                if a and b and len(a) == len(b):
                    for (t1, n1), (t2, n2) in zip(sorted(a), sorted(b)): diff[p][(n1 - n2) // 7 if (n1 - n2) % 7 == 0 else None] += 1
    shift = {p: (max((k for k in c if k is not None), key=lambda k: c[k]) if any(k is not None for k in c) else 0) for p, c in diff.items()}
    for u, lines, S, cells, assign in cellsU:
        for pi, (p, w) in enumerate(zip(part_ids, assign)):
            for li, c in enumerate(cells):
                body = c.get(p, "")
                num = int(re.match(r"m(\d+)", lines[li]).group(1))
                g = p2g.get((pi, num))
                gbody = G[g[1]][g[0]] if g and g[1] in G and g[0] < len(G[g[1]]) else None
                if not (divided(body) or (gbody and divided(gbody))): continue
                a = notes(body); gt = notes(gbody) if gbody else None
                h = None
                if w is not None and len(S[w].measures) == len(lines):
                    h = hom_notes(S[w].measures[li])
                    if h is not None: h = {(t, n + 7 * shift.get(p, 0)) for t, n in h}
                llm_ok = None if gt is None or a is None else a == gt
                hk = "homr: no reading" if h is None else "homr agrees" if h == a else "homr same pitches, other times" if a and {n for _, n in h} == {n for _, n in a} and len(h) == len(a) else "homr differs"
                key = (hk, "LLM right" if llm_ok else "LLM wrong" if llm_ok is False else "LLM ?")
                T[key] += 1
                if h is not None and gt is not None and h != a:
                    T[("  when they differ:", "homr right" if h == gt else "LLM right" if a == gt else "both wrong")] += 1
                rows.append((pid, u["unit"], num, p, key))
for k, v in sorted(T.items()): print(f"{k[0]:34} {k[1]:12} {v}")
print("per piece:", dict(collections.Counter(r[0] for r in rows)))
json.dump(rows, open(ROOT / "experiments/2026-12-12_night/divisi_cells.json", "w"))
