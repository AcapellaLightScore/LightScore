import numpy as np, cv2
from scaneval import staffwarp as sw

def page(n=4, w=2400, sp=20, pitch=220, top=160, thick=3, x0=80, x1=None, extra=None):
    h = top + pitch * n + 100
    img = np.full((h, w), 235, np.uint8)
    for j in range(n):
        for k in range(-2, 3):
            y = top + pitch * j + k * sp
            cv2.line(img, (x0, y), ((x1 or w - 80), y), 30, thick)
    return img

def warp(img, f):
    """f(x, y) -> displacement d: output(y, x) = img(y - d, x), i.e. content moves down by d."""
    h, w = img.shape
    mx, my = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return cv2.remap(img, mx, (my - f(mx, my)).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

def check(img, n, label):
    """Independent: per strip the 48-comb near each staff's median row."""
    if img is None: print(label, "None"); return
    xs, p = sw._profiles(sw._line_mask(img))
    R = np.stack([np.max([sw._comb(r, s) for s in (46, 48, 50)], axis=0) for r in p])
    prof = np.median(R, axis=0)
    rows = sw._peaks(prof, 5 * 48, 0.15)
    out = []
    for y0 in rows:
        lo, hi = max(0, y0 - 72), min(R.shape[1], y0 + 73)
        yb = lo + R[:, lo:hi].argmax(1); rb = R[:, lo:hi].max(1)
        seen = rb > 0.25
        dev = np.abs(yb - y0)[seen]
        out.append(f"y{y0} seen {seen.mean():.2f} max|dev| {dev.max() if len(dev) else -1}px")
    print(label, "rows", len(rows), "/", n, out)

# F: sign of flatten
img = page()
bow = lambda x, y: 60 * np.sin(np.pi * x / 2400)       # page bows down by 3 spaces in the middle
wimg = warp(img, bow)
st, s0 = sw.trace_staves(wimg)
print("warped: staves", len(st), "bend", [round(t.bend, 2) for t in st])
fl = sw.flatten(wimg, st)
st2, _ = sw.trace_staves(fl)
print("flattened: staves", len(st2), "bend", [round(t.bend, 2) for t in st2], "median y", [round(float(np.median(t.ys))) for t in st2])
h = wimg.shape[0]
sysd = [{"top": 100 / h, "bottom": (160 + 220 * 3 + 120) / h, "staves": 4}]
res = sw.straighten(wimg, sysd)
print("straighten:", res[0][1], res[0][2]); check(res[0][0], 4, "  indep")

# B: n = None in rectify_segments
try:
    r = sw.straighten(wimg, [{"top": 100 / h, "bottom": (160 + 220 * 3 + 120) / h}])
    print("n=None straighten:", r[0][1], r[0][2])
    seg = sw.rectify_segments(wimg, 100, 940, None, 3)
    print("n=None segments:", None if seg is None else seg.shape)
except Exception as e:
    print("n=None CRASH", type(e).__name__, e)

# B2: n=None, one staff ends before the last slice (short staff / ossia)
img2 = page()
img2[:, :] = 235
for j in range(4):
    for k in range(-2, 3):
        y = 160 + 220 * j + k * 20
        cv2.line(img2, (80, y), (2320 if j else 1300, y), 30, 3)
try:
    seg = sw.rectify_segments(img2, 100, 940, None, 3)
    print("short top staff, n=None:", None if seg is None else seg.shape)
except Exception as e:
    print("short top staff, n=None CRASH", type(e).__name__, e)
img3 = img2[:, ::-1].copy()
try:
    seg = sw.rectify_segments(img3, 100, 940, None, 3)
    print("short top staff (left missing), n=None:", None if seg is None else seg.shape)
    if seg is not None: print("   quality(None):", sw.quality(seg, None)); check(seg, 4, "  indep")
except Exception as e:
    print("mirror, n=None CRASH", type(e).__name__, e)
