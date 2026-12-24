"""F2b: only ONE of two staves slips by one space (abrupt) - the realistic single-staff case."""
import numpy as np, cv2
from scaneval import staffwarp as sw
def img_one(at, sp=48, w=3000, thick=8, ramp=0):
    img = np.full((16*sp*2, w), 235, np.uint8)
    x = np.arange(40, w-40)
    for j in range(2):
        off = (48.0*(x >= at) if not ramp else 48*np.clip((x-at)/ramp+0.5, 0, 1)) if j == 1 else 0*x
        for k in range(-2, 3):
            cv2.polylines(img, [np.stack([x, 7*sp+16*sp*j+k*sp+off], 1).astype(np.int32)], False, 30, thick)
    return img
for at in (300, 600, 900, 1100, 1500, 2100, 2400, 2700):
    for ramp in (0, 128):
        print(f"only lower staff slips one space at x={at} ramp {ramp}:", sw.quality(img_one(at, ramp=ramp), 2))
