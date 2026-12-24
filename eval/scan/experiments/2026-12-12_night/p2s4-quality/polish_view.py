"""Before/after of the polish pass (no overlay, so the music itself can be judged) + independent local check."""
import sys, cv2, numpy as np
from pathlib import Path
from scaneval import staffwarp as sw
SCR = Path(sys.argv[1]); OUT = Path(__file__).parent
def local(img):
    """no tracker: per staff row (336 + known rows from a row-profile), share of strips whose comb peak lies within 0.25 sp"""
    xs, p = sw._profiles(sw._line_mask(img))
    resp = np.stack([np.max([sw._comb(r, f * sw.SPACE) for f in (0.96, 1.0, 1.04)], axis=0) for r in p])  # [strip, y]
    rows = sw._peaks(np.median(resp, axis=0), 5 * sw.SPACE, 0.15)  # rows where most strips see a staff
    out = []
    for y0 in rows:
        win = resp[:, y0 - sw.SPACE:y0 + sw.SPACE + 1]
        k = win.argmax(axis=1); v = win.max(axis=1)
        d = (k - sw.SPACE) / sw.SPACE
        s = v > 0.25
        out.append((y0, float(s.mean()), float(np.mean(np.abs(d[s]) <= 0.25)) if s.any() else 0.0))
    return out
for name in sys.argv[2:]:
    a = cv2.imread(str(SCR / f"{name}.png"), 0); b = cv2.imread(str(SCR / f"{name}_polish.png"), 0)
    for lab, im in (("before", a), ("polish", b)):
        print(name, lab, im.shape, " ".join("y%d seen %.0f%% in-row %.0f%%" % (y, 100 * s, 100 * g) for y, s, g in local(im)))
    W = 1600; stack = []
    for lab, im in (("straighten() now - not normal", a), ("after polish pass", b)):
        im = cv2.cvtColor(cv2.resize(im, (W, int(im.shape[0] * W / im.shape[1])), interpolation=cv2.INTER_AREA), cv2.COLOR_GRAY2BGR)
        bar = np.full((40, W, 3), 255, np.uint8); cv2.putText(bar, f"{name}: {lab}", (10, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
        stack += [bar, im]
    cv2.imwrite(str(OUT / f"polish_{name}.jpg"), np.vstack(stack), [cv2.IMWRITE_JPEG_QUALITY, 70])
