import sys, cv2, numpy as np
from scaneval import staffwarp as sw
img = cv2.imread(sys.argv[1], 0)
st, s0 = sw.trace_staves(img)
t = st[4]
d = (t.ys - np.median(t.ys)) / 48.0
i = int(np.argmax(np.abs(d[5:-5]))) + 5
xc, yc = int(t.xs[i]), int(np.median(t.ys))
print("max dev", d[i], "at x", xc, "of", img.shape[1], "y", yc, "devs around:", np.round(d[i-6:i+7], 2))
ov = sw.overlay(img, [t])
c = ov[max(0, yc-330):yc+330, max(0, xc-900):xc+900]
cv2.line(c, (0, 330), (c.shape[1], 330), (0, 200, 255), 1)
cv2.imwrite(sys.argv[2], cv2.resize(c, None, fx=0.75, fy=0.75, interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 78])
