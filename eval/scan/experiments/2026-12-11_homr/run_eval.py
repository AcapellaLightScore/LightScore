import sys, json, glob, re, statistics, tempfile, collections
sys.path.insert(0, "<SCANEVAL_DATA>/experiments/2026-12-11_homr")
from homr2st import *
import music21 as m21
from scaneval import scoretext, evaluate
ROOT = "<SCANEVAL_DATA>"
H = f"{ROOT}/runs/2026-12-11_homr"
CFG = {
    "butterfly": (f"{ROOT}/runs/2026-12-10_photos-b/work/butterfly__photo/log.json",
                  glob.glob(f"{ROOT}/runs/2026-12-10_photos-b/butterfly__photo__*warp.musicxml")[0]),
    "i-sing-you-sing": (glob.glob(f"{ROOT}/runs/2026-12-10_isys-v6/work/*/log.json")[0],
                        glob.glob(f"{ROOT}/runs/2026-12-10_isys-v6/*.musicxml")[0]),
}


def systems(log):
    d = json.load(open(log))
    sheets = [[s for s in r["systems"]] for ph in d["located"] for r in ph]
    firsts = []
    for u in d["units"]:
        ml = [l for l in u["text"].splitlines() if l.startswith("m")]
        firsts.append(int(re.match(r"m(\d+)", ml[0])[1]) if ml else None)
    return sheets, firsts, d["overview"]


def rhythm(ev):
    return [d for _, d, *_ in ev]


def terra_cells(path):
    """(measure, part) -> list of durations as ScoreText tokens from the Terra reading"""
    txt = scoretext.from_score(m21.converter.parse(path))
    out = {}
    for l in txt.splitlines():
        if not re.match(r"m\d", l):
            continue
        segs = l.split(" | ")
        n = int(re.match(r"m(\d+)", segs[0])[1])
        for p, sg in enumerate(segs[1:]):
            body = re.sub(r'"[^"]*"', "", sg.split(":", 1)[1])
            out[(n, p)] = re.findall(r"/(\d+\.*)", body) or ["R"]
    return out


def sim(a, b):
    """similarity of two duration sequences (LCS ratio)"""
    if not a or not b:
        return 0.0
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b):
            cur.append(prev[j] + 1 if x == y else max(prev[j + 1], cur[j]))
        prev = cur
    return 2 * prev[-1] / (len(a) + len(b))


def match(window, parts):
    """monotonic assignment of homr segments (window) to parts, segments may be skipped"""
    S = [[sum(sim(rhythm(m) if m else [], parts[p][i] if i < len(parts[p]) else []) for i, m in enumerate(seg[:len(parts[p])]))
          for p in range(len(parts))] for seg in window]
    n, P = len(window), len(parts)
    import functools

    @functools.lru_cache(None)
    def best(i, p):
        if p == P:
            return 0.0, ()
        if i == n:
            sc, rest = best(i, p + 1)
            return sc, (None,) + rest
        take = best(i + 1, p + 1); take = (take[0] + S[i][p], (i,) + take[1])
        skip_seg = best(i + 1, p)
        skip_part = best(i, p + 1); skip_part = (skip_part[0], (None,) + skip_part[1])
        return max(take, skip_seg, skip_part, key=lambda x: x[0])
    return list(best(0, 0)[1])


def build(pid, mode):
    log, terra = CFG[pid]
    sheets, firsts, ov = systems(log)
    nparts = len(ov["parts"])
    if pid == "i-sing-you-sing":  # Terra v6 units were renumbered after the fact: rebuild firsts
        firsts = [1, 9, 15, 23, 31, 38, 44, 52, 60, 67, 73, 81, 88]
    rows = collections.defaultdict(dict)  # measure -> part -> events
    T = terra_cells(terra)
    allfirst = firsts + [10**6]
    k = 0
    notes = []
    for si, sysl in enumerate(sheets, 1):
        segs = staves_of(f"{H}/{pid}_sheet{si}.log")
        segm = [measures_of(sg) for sg in segs]
        # cut the page's segments into systems by count, then match segments to parts by content
        exp = [s["staves"] or nparts for s in sysl]
        pos = 0
        for j, s in enumerate(sysl):
            first, nxt = allfirst[k], allfirst[k + 1]; k += 1
            window = segm[pos:pos + exp[j] + 2]  # allow up to two spurious segments
            nm = (nxt - first) if nxt < 10**6 else max((len(x) for x in window), default=0)
            assign = match(window, [[T.get((first + i, p), "") for i in range(nm)] for p in range(nparts)])
            used = max([w for w in assign if w is not None], default=-1)
            for p, w in enumerate(assign):
                if w is None:
                    continue
                for mi, ev in enumerate(window[w][:nm]):
                    rows[first + mi][p] = ev
            pos += used + 1
            if None in assign:
                notes.append(f"sheet{si} sys{j+1}: unmatched parts {[p for p,w in enumerate(assign) if w is None]}")
    # octave alignment per part against Terra
    tsc = m21.converter.parse(terra)
    shift = []
    for p in range(nparts):
        tm = [n.pitch.ps for n in tsc.parts[p].recurse().notes if n.isNote]
        hm = [12 * (int(e[2][-1]) + 1) + [0, 2, 4, 5, 7, 9, 11][STEP[e[2][0]]]
              for m in rows.values() for e in m.get(p, []) if e[2]]
        d = (statistics.median(tm) - statistics.median(hm)) / 12 if tm and hm else 0
        shift.append(round(d))
    head = "PARTS: " + "; ".join(f"P{i+1}=P{i+1}" for i in range(nparts))
    lines = []
    for n in sorted(rows):
        seg = " | ".join(f"P{p+1}: {to_tokens(rows[n].get(p, []), shift[p])}" for p in range(nparts))
        lines.append(f"m{n}{' key=%d time=%s' % (ov['key_fifths'], ov['time']) if n == min(rows) else ''} | {seg}")
    txt = head + "\n" + "\n".join(lines)
    out = f"{H}/{pid}__homr_{mode}.musicxml"
    rep = scoretext.to_musicxml(txt, out, pitch_mode=mode)
    open(out.replace(".musicxml", ".txt"), "w").write(txt)
    return out, shift, notes, len(rep.duration_mismatches)


if __name__ == "__main__":
  for pid in CFG:
    for mode in ("absolute", "written"):
        out, shift, notes, dm = build(pid, mode)
        r = evaluate.evaluate_files(f"{ROOT}/benchmark/gt/{pid}.musicxml", out).summary()
        print(f"{pid:16} {mode:8} notes {r['note_accuracy']:.4f} pitch {r['pitch_accuracy']:.4f} dur {r['duration_accuracy']:.4f} "
              f"octave-shift {shift} dur-mismatch {dm} {notes}")
