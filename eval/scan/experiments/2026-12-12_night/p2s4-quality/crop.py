"""crop.py scratch name y0 y1 x0 x1 out [overlay=1]: crop of the straightened image with traces"""
import sys, cv2, numpy as np
from pathlib import Path
from scaneval import staffwarp as sw
scr, name, y0, y1, x0, x1, out = sys.argv[1:8]
img = cv2.imread(f"{scr}/{name}.png", 0)
ov = sw.overlay(img, sw.trace_staves(img)[0]) if (len(sys.argv) < 9 or sys.argv[8] == "1") else cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
c = ov[int(y0):int(y1), int(x0):int(x1)]
W = min(1600, c.shape[1])
c = cv2.resize(c, (W, int(c.shape[0] * W / c.shape[1])), interpolation=cv2.INTER_AREA)
cv2.imwrite(str(Path(__file__).parent / out), c, [cv2.IMWRITE_JPEG_QUALITY, 75])
