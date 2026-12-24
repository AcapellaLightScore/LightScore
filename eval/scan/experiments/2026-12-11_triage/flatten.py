"""Two-stage straightening prototype: (1) coarse: every staff line seen anywhere on the page gives
samples of how far the paper is displaced at (x, y); a smooth displacement surface D(x, y) is
interpolated between staves (and held at the edges), the page is flattened with it; (2) fine: the
normal staff tracer runs on the flattened page and each system is rectified as before.
Compares against the current one-stage straightening on the stored photo pages.
Usage: flatten.py [piece ...]   (default chilly butterfly i-sing-you-sing)"""
import sys, glob, json
from pathlib import Path
import cv2, numpy as np
from PIL import Image
from scaneval import staffwarp as sw

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name("visuals") / "flatten"
RUNS = {"chilly": "2026-12-11_chilly", "butterfly": "2026-12-11_homr-run", "i-sing-you-sing": "2026-12-10_isys-v6"}


def surface(gray, staves):
    """Displacement map D (same size as gray): input y = output y + D. Per column, displacements
    of the staves seen there are interpolated over their flat (mean) height, held at the ends."""
    h, w = gray.shape
    ref = [float(np.median(st.ys)) for st in staves]
    cols = np.arange(0, w, 16)
    D = np.zeros((h, len(cols)), np.float32)
    yy = np.arange(h)
    for j, x in enumerate(cols):
        pts = []
        for st, r in zip(staves, ref):
            if st.xs[0] - 16 <= x <= st.xs[-1] + 16:
                i = int(np.argmin(np.abs(st.xs - x)))
                if st.found[max(0, i - 1):i + 2].any():
                    pts.append((r, float(st.y(x)) - r))
        if pts:
            pts.sort()
            D[:, j] = np.interp(yy, [p[0] for p in pts], [p[1] for p in pts])
        else:
            D[:, j] = np.nan
    for i in range(h):  # columns without any seen staff: take neighbouring columns
        row = D[i]; ok = ~np.isnan(row)
        D[i] = np.interp(np.arange(len(cols)), np.where(ok)[0], row[ok]) if ok.any() else 0
    D = cv2.GaussianBlur(D, (0, 0), sigmaX=2, sigmaY=8)
    return cv2.resize(D, (w, h), interpolation=cv2.INTER_LINEAR)


def flatten(gray):
    staves, _ = sw.trace_staves(gray)
    D = surface(gray, staves)
    h, w = gray.shape
    mx, my = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    flat = cv2.remap(gray, mx, my + D, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return flat, staves


def per_system(gray, staves, systems):
    H = gray.shape[0]; res = []
    for s in systems:
        t, b = s["top"] * H, s["bottom"] * H
        m = 0.25 * (b - t) / max(1, (s["staves"] or 4))
        mine = [st for st in staves if t - m <= float(np.median(st.ys)) <= b + m]
        if mine and len(mine) == s["staves"]:
            img = sw.rectify_system(gray, mine)
            res.append((sw.quality(img, s["staves"])["ok"], img, len(mine)))
        else:
            res.append((False, None, len(mine)))
    return res


pids = sys.argv[1:] or list(RUNS)
OUT.mkdir(parents=True, exist_ok=True)
for pid in pids:
    located = json.load(open(glob.glob(str(ROOT / f"runs/{RUNS[pid]}/work/*/log.json"))[0]))["located"]
    files = sorted((ROOT / f"benchmark/cache/{pid}__photo__prep-v2").glob("page-*.png"))
    a = b = n = 0; rows = []
    for pi, (f, regions) in enumerate(zip(files, located), start=1):
        page = Image.open(f).convert("L"); w, h = page.size
        for r in regions:
            x0, x1 = int(r["left"] * w), int(round(r["right"] * w))
            gray = np.asarray(page if (x0 <= 0 and x1 >= w) else page.crop((x0, 0, x1, h)))
            old = per_system(gray, sw.trace_staves(gray)[0], r["systems"])
            flat, st0 = flatten(gray)
            new = per_system(flat, sw.trace_staves(flat)[0], r["systems"])
            row = ""
            for k, (o, nw, s) in enumerate(zip(old, new, r["systems"])):
                n += 1; a += o[0]; b += nw[0]
                row += "=" if o[0] == nw[0] else ("+" if nw[0] else "-")
                if o[0] != nw[0] or not nw[0]:
                    H = gray.shape[0]; t, bb = int(max(0, s["top"] * H - 60)), int(min(H, s["bottom"] * H + 60))
                    tag = f"{pid}_p{pi}s{k + 1}"
                    cv2.imwrite(str(OUT / f"{tag}_1_original.jpg"), cv2.resize(sw.overlay(gray[t:bb], [x for x in st0 if t <= np.median(x.ys) <= bb] and []), None, fx=.5, fy=.5))
                    cv2.imwrite(str(OUT / f"{tag}_2_grob.jpg"), cv2.resize(flat[t:bb], None, fx=.5, fy=.5))
                    if nw[1] is not None:
                        cv2.imwrite(str(OUT / f"{tag}_3_fein.jpg"), cv2.resize(nw[1], None, fx=.5, fy=.5))
            rows.append(row)
    print(f"{pid:16} vorher normal {a}/{n}, zweistufig normal {b}/{n}   {' '.join(rows)}", flush=True)
