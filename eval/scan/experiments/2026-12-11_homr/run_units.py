"""homr on our system crops: one image per system, staves -> parts by order (by rhythm match if
the count is off), measures numbered from the located first measure."""
import sys, re, glob, collections, statistics
sys.path.insert(0, "<SCANEVAL_DATA>/experiments/2026-12-11_homr")
from homr2st import staves_of, measures_of, to_tokens, STEP
from run_eval import terra_cells, match, rhythm, CFG
import music21 as m21
from scaneval import scoretext, evaluate
ROOT = "<SCANEVAL_DATA>"; U = f"{ROOT}/runs/2026-12-11_homr/units"
UNITS = {
 "butterfly": (["p1s1","p1s2","p1s3","p2s1","p2s2","p2s3","p3s1","p3s2","p3s3","p4s1","p4s2","p4s3","p5s1","p5s2"],
               [1,7,13,19,25,31,39,46,53,59,66,74,82,89], 92, 6, 0, "6/8"),
 "i-sing-you-sing": (["p1s1","p1s2","p1s3","p2s1","p2s2","p2s3","p2s4","p3s1","p3s2","p3s3","p3s4","p4s1","p4s2"],
               [1,9,15,23,31,38,44,52,60,67,73,81,88], 96, 5, 2, "4/4"),
}


def assemble(pid, mode="absolute"):
    labels, firsts, last, n, key, time = UNITS[pid]
    T = terra_cells(CFG[pid][1])
    rows = collections.defaultdict(dict); notes = []
    for lab, f, nx in zip(labels, firsts, firsts[1:] + [last + 1]):
        segs = [measures_of(s) for s in staves_of(f"{U}/{pid}_{lab}.log")]
        nm = nx - f
        if len(segs) == n:
            assign = list(range(n))
        else:
            assign = match(segs, [[T.get((f + i, p), "") for i in range(nm)] for p in range(n)])
            notes.append(f"{lab}: {len(segs)} staves, assigned {assign}")
        for p, w in enumerate(assign):
            if w is None:
                continue
            ms = segs[w]
            if len(ms) != nm:
                notes.append(f"{lab} part{p+1}: {len(ms)} measures, expected {nm}")
            for i, ev in enumerate(ms[:nm]):
                rows[f + i][p] = ev
    tsc = m21.converter.parse(CFG[pid][1]); shift = []
    for p in range(n):
        tm = [x.pitch.ps for x in tsc.parts[p].recurse().notes if x.isNote]
        hm = [12 * (int(e[2][-1]) + 1) + [0, 2, 4, 5, 7, 9, 11][STEP[e[2][0]]] for m in rows.values() for e in m.get(p, []) if e[2]]
        shift.append(round((statistics.median(tm) - statistics.median(hm)) / 12) if tm and hm else 0)
    lines = [f"m{m}{f' key={key} time={time}' if m == 1 else ''} | " +
             " | ".join(f"P{p+1}: {to_tokens(rows[m].get(p, []), shift[p])}" for p in range(n)) for m in range(1, last + 1)]
    txt = "PARTS: " + "; ".join(f"P{i+1}=P{i+1}" for i in range(n)) + "\n" + "\n".join(lines)
    out = f"{U}/../{pid}__homr-units_{mode}.musicxml"
    scoretext.to_musicxml(txt, out, pitch_mode=mode); open(out[:-9] + ".txt", "w").write(txt)
    return out, shift, notes


if __name__ == "__main__":
    for pid in UNITS:
        for mode in ("absolute", "written"):
            out, shift, notes = assemble(pid, mode)
            r = evaluate.evaluate_files(f"{ROOT}/benchmark/gt/{pid}.musicxml", out)
            s = r.summary(); c = collections.Counter(e.kind for e in r.errors)
            print(f"{pid:16} {mode:8} notes {s['note_accuracy']:.4f} {dict((k,c[k]) for k in ('pitch','duration','missing','extra'))} shift {shift}")
        print("   ", notes[:8])
