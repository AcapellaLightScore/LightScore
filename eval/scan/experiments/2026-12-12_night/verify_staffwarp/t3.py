import numpy as np, cv2
from scaneval import staffwarp as sw
exec(open(__file__.replace("t3.py", "t2.py")).read().split("# F: sign")[0])

# B3: n=None, bottom staff short (ends at 1300)
img2 = np.full((1140, 2400), 235, np.uint8)
for j in range(4):
    for k in range(-2, 3):
        y = 160 + 220 * j + k * 20
        cv2.line(img2, (80, y), (2320 if j < 3 else 1000, y), 30, 3)
try:
    seg = sw.rectify_segments(img2, 100, 940, None, 3)
    print("short bottom staff, n=None:", None if seg is None else seg.shape)
except Exception as e:
    print("short bottom staff, n=None CRASH", type(e).__name__, e)

# A: quality on rectified-like images (space 48, thick 8 lines so that estimate_space works)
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
print("A1 clean:", sw.quality(rect_img(), 2))
for at in (300, 450, 600, 900, 2400, 2700):
    for ramp in (0, 64, 128):
        f = lambda x: 48 * np.clip((x - at) / ramp + 0.5, 0, 1) if ramp else 48.0 * (x >= at)
        print(f"A2 one-space step at x={at} (of 3000) ramp {ramp}:", sw.quality(rect_img(f=f), 2))
# A3: right part of the system unreadable: lines leave steeply (slope 0.5) from x=1700 on (57 % ok)
for at in (1300, 1700, 2000):
    f = lambda x: 0.5 * np.clip(x - at, 0, None)
    print(f"A3 lines run off at slope 0.5 from x={at}:", sw.quality(rect_img(f=f), 2))
# A4: staves only on the left 45 % / 60% of the image
for xe in (1350, 1800):
    print(f"A4 staves end at x={xe}:", sw.quality(rect_img(xend=xe), 2))
# A5: sawtooth / crease: V-shaped kink, 1.5 spaces deep, 120 px wide (slope 1.2)
for depth, wid in ((72, 120), (96, 200), (144, 300)):
    f = lambda x: depth * np.clip(1 - np.abs(x - 1500) / (wid / 2), 0, None)
    print(f"A5 V kink depth {depth}px width {wid}px:", sw.quality(rect_img(f=f), 2))
