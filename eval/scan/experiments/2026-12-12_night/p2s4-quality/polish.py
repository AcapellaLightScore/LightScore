"""Polish pass, full width kept: rectify the straightened image once more along the traces found on it.
Judged with the ORIGINAL quality() and with the proposed cover rule (found > 0.6 or seen >= 0.85)."""
import sys, json, cv2, numpy as np
from pathlib import Path
from scaneval import staffwarp as sw
sys.path.insert(0, str(Path(__file__).parent))
from variants import quality_a
SCR = Path(sys.argv[1])
def ok_new(q):  # proposed rule
    return q.get("traced", 0) >= q["n"] and q["bend"] < 1 and q["tilt"] < 1 and (q["cover_old"] > 0.6 or q["cover"] >= 0.85)
for name in sys.argv[2:]:
    n = 6 if name.startswith("butterfly") else 5
    img = cv2.imread(str(SCR / f"{name}.png"), 0)
    q, tr = quality_a(img, n, True); q["n"] = n
    if len(tr) != n:
        print(name, "traced", len(tr), "!= n, no polish"); continue
    img2 = sw.rectify_system(img, tr, pad=10**6)
    cv2.imwrite(str(SCR / f"{name}_polish.png"), img2)
    q2 = quality_a(img2, n); q2["n"] = n
    print(name, img.shape, "->", img2.shape, "| before", q, "| after", q2, "| original quality():", sw.quality(img2, n)["ok"], "| proposed rule:", ok_new(q2), flush=True)
