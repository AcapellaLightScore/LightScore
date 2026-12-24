"""Collect pitch disputes between a Terra reading and homr (same rhythm, different pitches) and
label them against the ground truth: A = Terra right, B = homr right, N = neither."""
import sys, json, glob, re
sys.path.insert(0, "<SCANEVAL_DATA>/experiments/2026-12-11_homr")
import combine as C
import music21 as m21
from scaneval import scoretext
ROOT = "<SCANEVAL_DATA>"
H = f"{ROOT}/runs/2026-12-11_homr"
RUNS = {"butterfly": sorted(glob.glob(f"{ROOT}/runs/2026-12-10_photos-*/butterfly__photo__*.musicxml")),
        "i-sing-you-sing": ["<SCRATCH>/isys_v7.musicxml"]}


def cells(xml=None, txt=None):
    return C.table(txt if txt is not None else scoretext.from_score(m21.converter.parse(xml)))[1]


def collect():
    out = []
    for pid, runs in RUNS.items():
        G = cells(f"{ROOT}/benchmark/gt/{pid}.musicxml")
        Hh = cells(txt=open(f"{H}/{pid}__homr-units_absolute.txt").read())
        for run in runs:
            tag = ("a" if "photos-a" in run else "b" if "photos-b" in run else "v7") + ("W" if "warp" in run else "")
            T = cells(run)
            for n in sorted(T):
                for p, c in enumerate(T[n][1]):
                    hc = Hh.get(n, (0, []))[1]
                    if p >= len(hc) or " & " in c:
                        continue
                    a, b = C.parse_cell(c), C.parse_cell(hc[p])
                    if not (a and len(a) == len(b) and all(x[1] == y[1] and (x[0] == "r") == (y[0] == "r") for x, y in zip(a, b))):
                        continue
                    if all(x[0] == y[0] for x, y in zip(a, b)):
                        continue
                    g = C.parse_cell(G[n][1][p]) if n in G and p < len(G[n][1]) else []
                    ta, tb = [x[0] for x in a], [y[0] for y in b]
                    tg = [z[0] for z in g] if len(g) == len(a) else None
                    truth = "A" if tg == ta else "B" if tg == tb else "N"
                    out.append({"piece": pid, "run": tag, "measure": n, "part": p, "durs": [x[1] for x in a],
                                "A": ta, "B": tb, "gt": tg, "truth": truth})
    return out


if __name__ == "__main__":
    d = collect()
    json.dump(d, open(f"{ROOT}/experiments/2026-12-11_arbiter/disputes.json", "w"), indent=0)
    import collections
    print(len(d), collections.Counter((x["piece"], x["run"], x["truth"]) for x in d))
