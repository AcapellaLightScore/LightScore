"""Why is cover low on a staff whose lines are visible? Comb response along the trace per strip."""
import sys, cv2, numpy as np
from scaneval import staffwarp as sw
scr, name, idx = sys.argv[1], sys.argv[2], int(sys.argv[3])
img = cv2.imread(f"{scr}/{name}.png", 0)
st, s0 = sw.trace_staves(img)
t = st[idx]
xs, p = sw._profiles(sw._line_mask(img))
print(name, "staff", idx, "s0", round(s0, 1), "cover", round(float(t.found.mean()), 2))
line = ""
for x, y, f in zip(t.xs, t.ys, t.found):
    i = int(x // sw.STRIP)
    best = max((float(sw._comb(p[i], s)[max(0, int(y) - 6):int(y) + 7].max()), s) for s in (44, 45, 46, 47, 48, 49, 50))
    line += ("#" if f else ".") if best[0] >= 0.25 else ("+" if f else ("o" if best[0] >= 0.08 else "_"))
print(" found&strong '#', found&weak '+', NOT found but comb>=0.25 '.', not found comb 0.08-0.25 'o', nothing '_'")
print(line)
# raw tracks: per-strip candidates near the staff (threshold 0.25 as in trace_staves)
