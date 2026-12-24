"""Check of staffwarp v2 (wider staff-space range + guided search around hints) against the
tracer before the change. Usage: verify.py <path to the old staffwarp.py> [systems|pages]
systems: the 41 stored system images, hints = homr's note positions (as the arbiter passes them)
pages:   the cached photo pages with the stored system locations, as the harness warps them"""
import sys, json, glob, collections, importlib.util
from pathlib import Path
import cv2, numpy as np
from PIL import Image
from scaneval import staffwarp as new, homr
ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("staffwarp_old", sys.argv[1]); old = importlib.util.module_from_spec(spec)
sys.modules["staffwarp_old"] = old; spec.loader.exec_module(old)
SETS = {"bcrop": (ROOT / "runs/2026-12-11_homr/replay/butterfly_homr", 6),
        "bwarp": (Path(glob.glob(str(ROOT / "runs/2026-12-11_homr-run/work/*/homr"))[0]), 6),
        "isys": (ROOT / "runs/2026-12-11_homr/replay/i-sing-you-sing_homr", 5)}


def q(gray, st):
    return new.residual(new.rectify(gray, st, pad=0))[1]


def dev(a, b):
    xm = np.linspace(max(a.xs[0], b.xs[0]), min(a.xs[-1], b.xs[-1]), 30)
    return float(np.max(np.abs(a.y(xm) - b.y(xm)) / (a.s(xm) / 2)))


def systems():
    tot = collections.Counter(); qs = collections.defaultdict(list); devs = []
    for name, (d, n) in SETS.items():
        for img in sorted(d.glob("p?s?.jpg")):
            gray = cv2.imread(str(img), 0)
            o, _ = old.trace_staves(gray); w, _ = new.trace_staves(gray)
            hs = homr.read(img) or []
            hints = [np.array([(e.x, e.y) for m in st.measures for e in m if e.x is not None and e.y is not None], float).reshape(-1, 2) for st in hs]
            g, _ = new.trace_staves(gray, hints)
            tot["systems"] += 1; tot["old"] += len(o) == n; tot["new"] += len(w) == n; tot["new+hints"] += len(g) == n; tot["too many"] += len(g) > n or len(w) > n
            for tag, sts in (("old", o), ("new", w), ("new+hints", g)):
                qs[tag] += [q(gray, st) for st in sts]
            for a in o:
                b = min(g, key=lambda b_: abs(np.median(b_.ys) - np.median(a.ys)))
                devs.append((dev(a, b), name, img.stem))
            if not len(o) == len(w) == len(g) == n:
                print(f"{name} {img.stem}: old {len(o)}, new {len(w)}, new+hints {len(g)} of {n}; guided staves: "
                      + str([(i, round(q(gray, st), 2), f"{st.found.mean():.0%} traced") for i, st in enumerate(g) if st.guided]))
    print(dict(tot))
    for tag, v in qs.items():
        a = np.array(v); print(f"{tag:10} {len(a)} staves, strips within 1/4 step: median {np.median(a):.2f}, worst {a.min():.2f}, below 0.8: {(a < 0.8).sum()}")
    dv = np.array([v[0] for v in devs])
    print(f"old vs new on {len(dv)} staves: largest deviation per staff, median {np.median(dv):.2f} steps, p95 {np.percentile(dv, 95):.2f}; over 1 step: "
          + str([(round(a, 1), b, c) for a, b, c in devs if a > 1]))


def pages():
    """How many located systems get a straightened image (traced staves == located staves)."""
    jobs = [("butterfly", glob.glob(str(ROOT / "runs/2026-12-11_homr-run/work/*/log.json"))[0]),
            ("i-sing-you-sing", glob.glob(str(ROOT / "runs/2026-12-10_isys-v6/work/*/log.json"))[0])]
    tot = collections.Counter()
    for pid, log in jobs:
        located = json.load(open(log))["located"]
        files = sorted((ROOT / f"benchmark/cache/{pid}__photo__prep-v2").glob("page-*.png"))
        k = 0
        for f, regions in zip(files, located):
            page = Image.open(f).convert("L"); w, h = page.size
            for r in regions:
                k += 1
                x0, x1 = int(r["left"] * w), int(round(r["right"] * w))
                gray = np.asarray(page if (x0 <= 0 and x1 >= w) else page.crop((x0, 0, x1, h)))
                res = {}
                for tag, mod in (("old", old), ("new", new)):
                    staves, _ = mod.trace_staves(gray)
                    ok = []
                    for s in r["systems"]:
                        t, b = s["top"] * gray.shape[0], s["bottom"] * gray.shape[0]
                        m = 0.25 * (b - t) / max(1, (s["staves"] or 4))
                        mine = [st for st in staves if t - m <= float(np.median(st.ys)) <= b + m]
                        ok.append(bool(mine) and (not s["staves"] or len(mine) == s["staves"]))
                    res[tag] = (len(staves), ok)
                    tot[tag] += sum(ok)
                tot["systems"] += len(r["systems"])
                want = sum(s["staves"] or 0 for s in r["systems"])
                print(f"{pid} sheet {k}: {want} staves located; old traced {res['old'][0]}, warps {sum(res['old'][1])}/{len(r['systems'])}; "
                      f"new traced {res['new'][0]}, warps {sum(res['new'][1])}/{len(r['systems'])}"
                      + ("  LOST: " + str([i for i, (a, b) in enumerate(zip(*[res[t][1] for t in ('old', 'new')])) if a and not b]) if any(a and not b for a, b in zip(res['old'][1], res['new'][1])) else ""))
    print(dict(tot))


if __name__ == "__main__":
    {"systems": systems, "pages": pages}[sys.argv[2] if len(sys.argv) > 2 else "systems"]()
