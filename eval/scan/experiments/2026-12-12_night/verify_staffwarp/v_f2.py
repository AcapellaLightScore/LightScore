"""F2: one-space step at various x (incl. mid-width), what do the traces span? mechanism check."""
import numpy as np, cv2
from scaneval import staffwarp as sw
def rect_img(n=2, w=3000, sp=48, thick=8, f=None, xend=None):
    h = 16 * sp * n
    img = np.full((h, w), 235, np.uint8)
    x = np.arange(40, (xend or w) - 40)
    off = np.zeros(len(x)) if f is None else f(x)
    for j in range(n):
        for k in range(-2, 3):
            pts = np.stack([x, 7 * sp + 16 * sp * j + k * sp + off], 1).astype(np.int32)
            cv2.polylines(img, [pts], False, 30, thick)
    return img
W = 3000
for at in (300, 900, 1200, 1500, 1800, 2700):
    img = rect_img(f=lambda x: 48.0 * (x >= at))
    st, s0 = sw.trace_staves(img)
    print(f"abrupt step at {at}: quality {sw.quality(img, 2)} | traces: n={len(st)}",
          [f"x {t.x0}-{t.x1} ({(t.x1-t.x0)/W:.0%} of width) y@x0 {t.ys[0]:.0f} y@x1 {t.ys[-1]:.0f} found {t.found.mean():.2f}" for t in st])
for xe in (1350, 1800, 1200):
    img = rect_img(xend=xe)
    st, s0 = sw.trace_staves(img)
    print(f"staves end at {xe}: quality {sw.quality(img, 2)} | extents", [f"{(t.x1-t.x0)/W:.0%}" for t in st])
# only ONE of two staves is short: does _fill_from_neighbours make cover drop?
img = rect_img()
img[16*48:, 1400:] = 235
st, s0 = sw.trace_staves(img)
print("lower staff ends at 1400, upper full:", sw.quality(img, 2), [f"{(t.x1-t.x0)/W:.0%} found {t.found.mean():.2f}" for t in st])
