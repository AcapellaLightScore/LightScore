"""Run straighten() with a prototype configuration over all 51 systems and judge every returned image
three ways: ref = unpatched staffwarp-v5 quality() (the current 'normal'), ref16 = the same unpatched tracer
on the image scaled to 16 px staff space, indep = comb-only check without any tracking (see indep()).
Usage: evalproto.py <name> <imgdir> [p1] [chain] [fraghints] [iterate]"""
import sys, json, importlib.util, time
from multiprocessing import Pool
from pathlib import Path
import cv2, numpy as np
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / "staffwarp_snapshot.py")
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m

def indep(ref, img, n):
    import prototypes
    return prototypes.comb_scatter(ref, img, n)

def work(job):
    name, imgdir, flags, pid, pi, ri = job
    from common import regions
    import prototypes
    ref = load("sw_ref"); mod = prototypes.apply(load("sw_mod"), **flags)
    out = {}
    for p_, r_, gray, systems, k0 in regions(pid):
        if (p_, r_) != (pi, ri):
            continue
        t0 = time.time()
        res = mod.straighten(gray, systems)
        for j, (s, (img, how, q)) in enumerate(zip(systems, res)):
            key = f"{pid}_p{pi}s{k0 + j + 1}"; n = s["staves"]
            row = dict(how=how, q=q, n=n)
            if img is not None:
                row["ref"] = ref.quality(img, n)
                f = 16.0 / ref.SPACE
                row["ref16"] = ref.quality(cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA), n)
                row["indep"] = indep(ref, img, n)
                small = cv2.resize(img, (1400, int(img.shape[0] * 1400 / img.shape[1])), interpolation=cv2.INTER_AREA)
                cv2.imwrite(str(Path(imgdir) / f"{name}__{key}.jpg"), small, [cv2.IMWRITE_JPEG_QUALITY, 75])
            else:
                row["ref"] = row["ref16"] = {"ok": False}; row["indep"] = dict(rows=0, off=1.0, seen=0.0)
            out[key] = row
        print(f"  {pid} p{pi} r{ri} {time.time() - t0:.0f}s " + " ".join(f"{k.split('_')[-1]}:{v['how'][:9]}:{'N' if v['ref']['ok'] else '-'}{'N' if v['ref16']['ok'] else '-'}" for k, v in out.items()), flush=True)
    return out

if __name__ == "__main__":
    name, imgdir = sys.argv[1], sys.argv[2]
    flags = {k: True for k in sys.argv[3:]}
    Path(imgdir).mkdir(parents=True, exist_ok=True)
    from common import regions, RUNS
    jobs = [(name, imgdir, flags, pid, pi, ri) for pid in RUNS for pi, ri, *_ in regions(pid)]
    out = {}
    with Pool(5) as pool:
        for r in pool.imap_unordered(work, jobs):
            out.update(r)
    out = dict(sorted(out.items()))
    json.dump(dict(flags=flags, systems=out), open(HERE / f"result_{name}.json", "w"), indent=1)
    for crit in ("q", "ref", "ref16"):
        print(name, crit, sum(v[crit]["ok"] for v in out.values()), "/", len(out))
