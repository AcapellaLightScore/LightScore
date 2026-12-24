"""page_diag.py scratch pid page sysno [left,right]: where do the stage-1 and stage-2 traces of one system run on the page?
Writes overlay crops of the system on the original page and on the flattened page; caches flat."""
import sys, glob, json
from pathlib import Path
import cv2, numpy as np
from PIL import Image
from scaneval import staffwarp as sw
ROOT = Path(__file__).resolve().parents[3]; OUT = Path(__file__).parent
RUNS = {"chilly": "2026-12-11_chilly", "butterfly": "2026-12-11_homr-run", "i-sing-you-sing": "2026-12-10_isys-v6"}
scr, pid, pi, k = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
located = json.load(open(glob.glob(str(ROOT / f"runs/{RUNS[pid]}/work/*/log.json"))[0]))["located"]
f = sorted((ROOT / f"benchmark/cache/{pid}__photo__prep-v2").glob("page-*.png"))[pi - 1]
page = Image.open(f).convert("L"); w, h = page.size
allsys = [(r, s) for r in located[pi - 1] for s in r["systems"]]
r, s = allsys[k - 1]
x0, x1 = int(r["left"] * w), int(round(r["right"] * w))
gray = np.asarray(page if (x0 <= 0 and x1 >= w) else page.crop((x0, 0, x1, h)))
H = gray.shape[0]; t, b, n = s["top"] * H, s["bottom"] * H, s["staves"]
st, s0 = sw.trace_staves(gray)
fp = Path(scr) / f"flat_{pid}_p{pi}_{x0}.png"
if fp.exists(): flat = cv2.imread(str(fp), 0)
else:
    flat = sw.flatten(gray, st); cv2.imwrite(str(fp), flat)
fst, _ = sw.trace_staves(flat)
print("page", gray.shape, "s0 %.1f" % s0, "system rows %.0f-%.0f staves %s" % (t, b, n))
for lab, im, tr in (("orig", gray, st), ("flat", flat, fst)):
    mine = sw._mine(tr, t, b, n)
    m = 0.25 * (b - t) / max(1, n or 4)
    inr = [x for x in tr if t - m <= float(np.median(x.ys)) <= b + m]
    print(lab, "traces on page", len(tr), "in system", len(inr), "-> _mine", "ok" if mine else "None")
    for x in inr:
        q = np.linspace(0, len(x.xs) - 1, 13).astype(int)
        res = (x.ys - np.polyval(np.polyfit(x.xs, x.ys, 1), x.xs)) / np.median(x.ss)
        print("   y %5.0f bend %.2f cover %.2f space %.1f x %d-%d  dev from line: %s" % (np.median(x.ys), x.bend, x.found.mean(), np.median(x.ss), x.x0, x.x1, " ".join("%+.1f" % v for v in res[q])))
    ov = sw.overlay(im, tr)[int(max(0, t - 3 * s0)):int(min(H, b + 3 * s0))]
    W = 1600
    cv2.imwrite(str(OUT / f"page_{pid}_p{pi}s{k}_{lab}.jpg"), cv2.resize(ov, (W, int(ov.shape[0] * W / ov.shape[1])), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 72])
