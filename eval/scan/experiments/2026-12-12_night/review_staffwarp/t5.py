import numpy as np, cv2
from scaneval import staffwarp as sw
exec(open(__file__.replace("t5.py", "t4.py")).read().split("for slope in")[0])
for slope, gap in ((0.08, (1000, 1420)), (0.08, (1100, 1320)), (0.05, (1000, 1420)), (0.08, (700, 1120))):
    img = tilted(slope, gap)
    h = img.shape[0]
    (out, how, q), = sw.straighten(img, [{"top": 100 / h, "bottom": (h - 60) / h, "staves": 2}])
    # independent: row of the top staff's middle line (48-px comb) left and right of the gap
    xs, p = sw._profiles(sw._line_mask(out))
    R = np.stack([sw._comb(r, 48.0) for r in p])
    half = R.shape[1] // 2
    yb = R[:, :half].argmax(1); rb = R[:, :half].max(1)
    seen = rb > 0.3
    L = seen & (xs < 0.35 * out.shape[1]); Rr = seen & (xs > 0.65 * out.shape[1])
    print(f"slope {slope} gap {gap}: {how} {q} | top staff middle line row: left {np.median(yb[L]) if L.any() else None}, right {np.median(yb[Rr]) if Rr.any() else None}  (48 px = one staff space)")
    if slope == 0.08 and gap == (1000, 1420):
        sc = 1400 / out.shape[1]
        cv2.imwrite(__file__.replace("t5.py", "split_tilted_staff_accepted_as_normal.jpg"), cv2.resize(out, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 75])
