import numpy as np, cv2, sys
from scaneval import staffwarp as sw

def rect_img(thick, n=2, w=3000, step=0.0, step_at=None, sp=48, ramp=0):
    """Image that looks like rectify_system output: staff space 48, n staves; optional vertical
    step (in px) of all lines right of step_at (a trace locked one line off for part of the width)."""
    h = 16*sp*n
    img = np.full((h, w), 235, np.uint8)
    x = np.arange(40, w-40)
    off = np.zeros(len(x))
    if step_at is not None:
        if ramp: off = step*np.clip((x-step_at)/ramp+0.5, 0, 1)
        else: off[x >= step_at] = step
    for j in range(n):
        for k in range(-2, 3):
            pts = np.stack([x, 7*sp + 16*sp*j + k*sp + off], 1).astype(np.int32)
            cv2.polylines(img, [pts], False, 30, thick)
    return img

for thick in (2, 3, 4, 6, 8):
    img = rect_img(thick)
    xs, p = sw._profiles(sw._line_mask(img))
    print("thick", thick, "s0", round(sw.estimate_space(p), 1), sw.quality(img, 2))
print("--- one-space step (48 px) in a rectified image, thick 6")
for at in (1500, 1000, 600):
    for ramp in (0, 100, 300):
        img = rect_img(6, step=48, step_at=at, ramp=ramp)
        print("step at", at, "ramp", ramp, sw.quality(img, 2))
print("--- half-space step (24 px = one pitch step)")
for at in (1500, 600):
    img = rect_img(6, step=24, step_at=at, ramp=100)
    print("step at", at, sw.quality(img, 2))
