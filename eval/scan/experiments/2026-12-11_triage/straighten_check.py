"""Normal systems per piece: current one-stage vs staffwarp.straighten (one-stage, then two-stage,
then 2/3 slices only where needed). Writes comparison images for every system that changes."""
import sys, glob, json, collections
from pathlib import Path
import cv2, numpy as np
from PIL import Image
from scaneval import staffwarp as sw
ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name("visuals") / "straighten"; OUT.mkdir(parents=True, exist_ok=True)
RUNS = {"chilly": "2026-12-11_chilly", "butterfly": "2026-12-11_homr-run", "i-sing-you-sing": "2026-12-10_isys-v6"}
for pid in sys.argv[1:] or list(RUNS):
    located = json.load(open(glob.glob(str(ROOT / f"runs/{RUNS[pid]}/work/*/log.json"))[0]))["located"]
    files = sorted((ROOT / f"benchmark/cache/{pid}__photo__prep-v2").glob("page-*.png"))
    a = b = n = 0; hows = collections.Counter(); rows = []
    for pi, (f, regions) in enumerate(zip(files, located), start=1):
        page = Image.open(f).convert("L"); w, h = page.size
        k = 0
        for r in regions:
            x0, x1 = int(r["left"] * w), int(round(r["right"] * w))
            gray = np.asarray(page if (x0 <= 0 and x1 >= w) else page.crop((x0, 0, x1, h)))
            st, _ = sw.trace_staves(gray)
            res = sw.straighten(gray, r["systems"], st)
            row = ""
            for s, (img, how, q) in zip(r["systems"], res):
                k += 1; n += 1
                mine = sw._mine(st, s["top"] * gray.shape[0], s["bottom"] * gray.shape[0], s["staves"])
                old = bool(mine) and sw.quality(sw.rectify_system(gray, mine), s["staves"])["ok"]
                a += old; b += q["ok"]; hows[how if q["ok"] else "not normal"] += 1
                row += "=" if old == q["ok"] else ("+" if q["ok"] else "-")
                if old != q["ok"] or how != "one-stage":
                    H = gray.shape[0]; t, bb = int(max(0, s["top"] * H - 60)), int(min(H, s["bottom"] * H + 60))
                    W = 1500
                    ims = [("Original", gray[t:bb])] + ([(f"Neu: {how} - {'normal' if q['ok'] else 'nicht normal'}", img)] if img is not None else [])
                    stack = []
                    for lab, im in ims:
                        im = cv2.cvtColor(cv2.resize(im, (W, int(im.shape[0] * W / im.shape[1]))), cv2.COLOR_GRAY2BGR)
                        bar = np.full((60, W, 3), 255, np.uint8)
                        cv2.putText(bar, lab, (15, 45), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 120, 0) if "Neu" in lab and q["ok"] else (0, 0, 0), 3)
                        stack += [bar, im]
                    cv2.imwrite(str(OUT / f"{pid}_p{pi}s{k}.jpg"), np.vstack(stack), [cv2.IMWRITE_JPEG_QUALITY, 80])
            rows.append(row)
    print(f"{pid:16} vorher normal {a}/{n}, neu {b}/{n}  {' '.join(rows)}  {dict(hows)}", flush=True)
