import numpy as np, cv2
from scaneval import staffwarp as sw

# E: one tilted staff pair, interrupted in the middle (stain/fold 420 px wide)
def tilted(slope, gap=(1000, 1420), n=2, w=2400, sp=20):
    h = 300 + 220 * n + int(abs(slope) * w)
    img = np.full((h, w), 235, np.uint8)
    for j in range(n):
        for k in range(-2, 3):
            y0 = 160 + 220 * j + k * sp
            cv2.line(img, (80, y0), (w - 80, int(y0 + slope * (w - 160))), 30, 3)
    if gap: img[:, gap[0]:gap[1]] = 235
    return img
for slope in (0.0, 0.04, 0.08, 0.12):
    img = tilted(slope)
    st, s0 = sw.trace_staves(img)
    print(f"E slope {slope}: staves traced {len(st)} (true 2), median y", [round(float(np.median(t.ys))) for t in st],
          "y at x=200", [round(float(t.y(200))) for t in st], "y at x=2200", [round(float(t.y(2200))) for t in st])
    h = img.shape[0]
    res = sw.straighten(img, [{"top": 100 / h, "bottom": (h - 60) / h, "staves": 2}])
    print("    straighten:", res[0][1], res[0][2])

# seam check: slice 2 locked one line off must be rejected
img = tilted(0.0, gap=None, n=1)
orig = sw.trace_staves
calls = []
def fake(gray, hints=None):
    st, s0 = orig(gray, hints)
    calls.append(1)
    if len(calls) == 2:
        for t in st: t.ys = t.ys + s0  # one line low
    return st, s0
sw.trace_staves = fake
seg = sw.rectify_segments(img, 60, 300, 1, 3)
print("seam, slice 2 one line off ->", "rejected" if seg is None else "ACCEPTED", sw.SEAM_LOG[-1:] )
calls.clear()
def fake2(gray, hints=None):
    st, s0 = orig(gray, hints); calls.append(1)
    if len(calls) == 2:
        for t in st: t.ys = t.ys + 0.5 * s0 * (t.xs - t.xs[0]) / (t.xs[-1] - t.xs[0]) * 0 + np.where((t.xs > 0.3 * t.xs[-1]) & (t.xs < 0.7 * t.xs[-1]), s0, 0)  # off only in the middle of the slice
    return st, s0
sw.trace_staves = fake2
seg = sw.rectify_segments(img, 60, 300, 1, 3)
print("slice 2 one line off only in its middle (not at the seams) ->", "rejected" if seg is None else "accepted by seam check", "quality:", None if seg is None else sw.quality.__globals__['quality'](seg, 1) if False else None)
sw.trace_staves = orig
if seg is not None: print("   quality:", sw.quality(seg, 1))
