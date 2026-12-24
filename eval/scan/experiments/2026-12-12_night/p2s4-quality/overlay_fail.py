"""For every not-normal straightened system: overlay of the traces quality() uses, plus an
independent local check (comb peak within +-1 space of each staff's median row, no linking)."""
import sys, json
from pathlib import Path
import cv2, numpy as np
from scaneval import staffwarp as sw
SCR = Path(sys.argv[1]); OUT = Path(__file__).parent
names = sys.argv[2:]
def local_dev(img, yexp):
    """per strip: offset (staff spaces) of the strongest 5-line comb within +-1 space of yexp; nan if weak"""
    xs, p = sw._profiles(sw._line_mask(img))
    out = []
    for row in p:
        r = np.max([sw._comb(row, f * sw.SPACE) for f in (0.96, 1.0, 1.04)], axis=0)
        lo, hi = int(yexp - sw.SPACE), int(yexp + sw.SPACE)
        y = lo + int(np.argmax(r[lo:hi]))
        out.append((y - yexp) / sw.SPACE if r[y] > 0.25 else np.nan)
    return xs, np.array(out)
for name in names:
    img = cv2.imread(str(SCR / f"{name}.png"), 0)
    st, s0 = sw.trace_staves(img)
    ov = sw.overlay(img, st)
    print(name, img.shape, "s0 %.1f" % s0)
    for t in st:
        ym = float(np.median(t.ys))
        xs, d = local_dev(img, ym)
        good = np.isfinite(d)
        dev = (t.ys - ym) / sw.SPACE
        q = np.linspace(0, len(t.xs) - 1, 13).astype(int)
        print("  y %5.0f bend %.2f tilt %.2f cover %.2f | trace offset along x (spaces): %s" % (ym, t.bend, abs(np.polyfit(t.xs, t.ys, 1)[0]) * img.shape[1] / s0, t.found.mean(), " ".join("%+.1f" % v for v in dev[q])))
        print("      local comb at median row: seen in %.0f%% of strips, |offset| median %.2f, p95 %.2f, share within 0.25 sp %.0f%%" % (100 * good.mean(), np.nanmedian(np.abs(d)), np.nanpercentile(np.abs(d), 95), 100 * np.mean(np.abs(d[good]) <= 0.25)))
        nf = t.xs[~t.found]
        if len(nf): print("      not found x: %d..%d (%d strips)" % (nf.min(), nf.max(), len(nf)))
    W = 1600
    small = cv2.resize(ov, (W, int(ov.shape[0] * W / ov.shape[1])), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(OUT / f"trace_{name}.jpg"), small, [cv2.IMWRITE_JPEG_QUALITY, 72])
