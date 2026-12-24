"""Independent check of 'normal' images: per staff and 32 px strip, where is the 48-px five-line
comb, relative to the staff's median row? Reports strips more than 12 px (half a pitch step) off."""
import sys, json
from pathlib import Path
import cv2, numpy as np
from scaneval import staffwarp as sw
SCR = Path(sys.argv[1])
for f in sorted(SCR.glob("real_*.json")):
    for row in json.load(open(f)):
        if not row["q"].get("ok"): continue
        img = cv2.imread(str(SCR / (row["name"] + ".png")), 0)
        xs, p = sw._profiles(sw._line_mask(img))
        R = np.stack([np.max([sw._comb(r, s) for s in (46, 48, 50)], axis=0) for r in p])  # [strip, y]
        prof = np.sort(R, axis=0)[int(0.5 * len(R))]  # median over strips
        rows_ = sw._peaks(prof, 5 * 48, 0.15)
        msg = []
        for y0 in rows_:
            lo, hi = max(0, y0 - 72), min(R.shape[1], y0 + 73)
            win = R[:, lo:hi]
            yb = lo + win.argmax(1); rb = win.max(1)
            dev = (yb - y0).astype(float)
            seen = rb > 0.25
            off = seen & (np.abs(dev) > 12)
            # longest run of off strips
            run = best = 0
            for o in off:
                run = run + 1 if o else 0; best = max(best, run)
            msg.append(f"y{y0}: seen {seen.mean():.2f} off {off.sum()} run {best} maxdev {np.abs(dev[seen]).max() if seen.any() else 0:.0f}")
        print(row["name"], row["how"], "n", row["n"], "rows", len(rows_), "|", " ; ".join(msg))
