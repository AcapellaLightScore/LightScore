import numpy as np, cv2
from scaneval import staffwarp as sw
# source-scale page (space 20 px), 4 staves, a local crease: all content pushed down in a V
def page_kink(depth, wid, xc=1200, n=4, w=2400, sp=20, pitch=220, top=160):
    h = top + pitch * n + 100
    img = np.full((h, w), 235, np.uint8)
    x = np.arange(80, w - 80)
    off = depth * np.clip(1 - np.abs(x - xc) / (wid / 2), 0, None)
    for j in range(n):
        for k in range(-2, 3):
            pts = np.stack([x, top + pitch * j + k * sp + off], 1).astype(np.int32)
            cv2.polylines(img, [pts], False, 30, 3)
    return img
for depth, wid in ((20, 200), (30, 120), (40, 160), (40, 100), (60, 160), (60, 300)):
    img = page_kink(depth, wid)
    h = img.shape[0]
    st, s0 = sw.trace_staves(img)
    err = max(abs(float(t.y(1200)) - (160 + 220 * j + depth)) for j, t in enumerate(st)) / 20 if len(st) == 4 else None
    (out, how, q), = sw.straighten(img, [{"top": 100 / h, "bottom": 940 / h, "staves": 4}], st)
    # residual kink in the output: top staff, row of the 5-line comb in the strip(s) at the kink centre vs elsewhere
    xs, p = sw._profiles(sw._line_mask(out))
    R = np.stack([sw._comb(r, 48.0) for r in p])[:, :700]
    yb = R.argmax(1); rb = R.max(1)
    base = np.median(yb[rb > 0.3])
    dev = np.abs(yb - base); dev[rb <= 0.3] = -1
    unseen = (rb <= 0.3) & (xs > 0.1 * out.shape[1]) & (xs < 0.9 * out.shape[1])
    print(f"kink depth {depth/20:.1f} sp, width {wid}px: staves {len(st)}, trace error at kink {err and round(err,2)} sp | {how} {q} | output: max line-row deviation {dev.max()/48:.2f} sp, strips without 5 lines {int(unseen.sum())} ({unseen.sum()*32} px)")
    if (depth, wid) == (40, 100):
        c = out[:1100, out.shape[1] // 2 - 800: out.shape[1] // 2 + 800]
        cv2.imwrite(__file__.replace("t6.py", "kink_2sp_accepted_as_normal.jpg"), cv2.resize(c, None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 75])
