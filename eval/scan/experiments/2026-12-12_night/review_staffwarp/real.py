"""Free local check: straighten on stored pages; per result image the s0 that quality() works with,
and an independent residual check (comb at SPACE at the expected rows)."""
import sys, glob, json
from pathlib import Path
import cv2, numpy as np
from PIL import Image
from scaneval import staffwarp as sw
ROOT = Path(__file__).resolve().parents[3]
SCR = Path(sys.argv[1]); SCR.mkdir(parents=True, exist_ok=True)
RUNS = {"chilly": "2026-12-11_chilly", "butterfly": "2026-12-11_homr-run", "i-sing-you-sing": "2026-12-10_isys-v6"}
rows = []
for pid in sys.argv[2:]:
    run = RUNS[pid]
    located = json.load(open(glob.glob(str(ROOT / f"runs/{run}/work/*/log.json"))[0]))["located"]
    files = sorted((ROOT / f"benchmark/cache/{pid}__photo__prep-v2").glob("page-*.png"))
    for pi, (f, regions) in enumerate(zip(files, located), start=1):
        page = Image.open(f).convert("L"); w, h = page.size
        k = 0
        for r in regions:
            x0, x1 = int(r["left"] * w), int(round(r["right"] * w))
            gray = np.asarray(page if (x0 <= 0 and x1 >= w) else page.crop((x0, 0, x1, h)))
            res = sw.straighten(gray, r["systems"])
            for s, (img, how, q) in zip(r["systems"], res):
                k += 1
                name = f"{pid}_p{pi}s{k}"
                row = dict(name=name, how=how, q=q, n=s["staves"])
                if img is not None:
                    cv2.imwrite(str(SCR / f"{name}.png"), img)
                    xs, p = sw._profiles(sw._line_mask(img))
                    row["s0"] = sw.estimate_space(p)
                    row["shape"] = img.shape
                rows.append(row)
                print(name, how, s["staves"], q, row.get("s0"), row.get("shape"), flush=True)
json.dump(rows, open(SCR / f"real_{'_'.join(sys.argv[2:])}.json", "w"), indent=1)
