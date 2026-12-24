import sys, cv2, numpy as np
from scaneval import staffwarp as sw
name, idx = sys.argv[2], int(sys.argv[3])
img = cv2.imread(f"{sys.argv[1]}/{name}.png", 0)
st, s0 = sw.trace_staves(img)
t = st[idx]
nf = np.where(~t.found)[0]
# longest run
runs = np.split(nf, np.where(np.diff(nf) > 1)[0] + 1)
r = max(runs, key=len)
xa, xb = int(t.xs[r[0]]) - 500, int(t.xs[r[-1]]) + 500
ym = int(np.median(t.ys))
print("unfound run x", t.xs[r[0]], "-", t.xs[r[-1]], "of width", img.shape[1], "staff y", ym)
ov = sw.overlay(img, [t])
crop = ov[max(0, ym - 330):ym + 330, max(0, xa):xb]
sc = 1600 / crop.shape[1]
cv2.imwrite(f"{sys.argv[4]}/{name}_staff{idx}.jpg", cv2.resize(crop, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 80])
