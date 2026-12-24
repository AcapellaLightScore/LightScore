"""Run staffwarp.straighten on every located system of the three pieces; store the straightened
image (scratch) and, per trace that quality() sees on it, bend / tilt / cover / position."""
import sys, glob, json, pickle
from pathlib import Path
import cv2, numpy as np
from PIL import Image
from scaneval import staffwarp as sw
ROOT = Path(__file__).resolve().parents[3]
SCR = Path(sys.argv[1])
RUNS = {"chilly": "2026-12-11_chilly", "butterfly": "2026-12-11_homr-run", "i-sing-you-sing": "2026-12-10_isys-v6"}
def traces(img):
    st, s0 = sw.trace_staves(img)
    w = img.shape[1]
    return [dict(y=float(np.median(t.ys)), bend=t.bend, tilt=abs(float(np.polyfit(t.xs, t.ys, 1)[0])) * w / s0,
                 slope=float(np.polyfit(t.xs, t.ys, 1)[0]), cover=float(t.found.mean()), n=len(t.xs), x0=t.x0, x1=t.x1,
                 space=float(np.median(t.ss)), guided=t.guided) for t in st], s0, st
if __name__ == "__main__":
    rows = []
    for pid, run in RUNS.items():
        located = json.load(open(glob.glob(str(ROOT / f"runs/{run}/work/*/log.json"))[0]))["located"]
        files = sorted((ROOT / f"benchmark/cache/{pid}__photo__prep-v2").glob("page-*.png"))
        for pi, (f, regions) in enumerate(zip(files, located), start=1):
            page = Image.open(f).convert("L"); w, h = page.size
            k = 0
            for ri, r in enumerate(regions):
                x0, x1 = int(r["left"] * w), int(round(r["right"] * w))
                gray = np.asarray(page if (x0 <= 0 and x1 >= w) else page.crop((x0, 0, x1, h)))
                res = sw.straighten(gray, r["systems"])
                for s, (img, how, q) in zip(r["systems"], res):
                    k += 1
                    name = f"{pid}_p{pi}s{k}"
                    row = dict(name=name, pid=pid, how=how, q=q, n=s["staves"], shape=None)
                    if img is not None:
                        cv2.imwrite(str(SCR / f"{name}.png"), img)
                        tr, s0, _ = traces(img)
                        row.update(shape=img.shape, traces=tr, s0=s0)
                    rows.append(row)
                    print(name, how, s["staves"], q, flush=True)
                    for t in row.get("traces", []):
                        print("    y %6.0f bend %.2f tilt %.2f cover %.2f n %d x %d-%d space %.1f" % (t["y"], t["bend"], t["tilt"], t["cover"], t["n"], t["x0"], t["x1"], t["space"]))
    json.dump(rows, open(SCR / "survey.json", "w"), indent=1)
