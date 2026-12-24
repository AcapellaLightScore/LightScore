"""Cell maps (measure x part): which cells each rule marks and where the true errors are."""
import json, sys, cv2, numpy as np
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from rules import RULES, metrics
H = Path(__file__).parent
def draw(table, title, out, names):
    d = json.load(open(H / table)); R, TN, TE = d["rows"], d["total_notes"], d["total_errors"]
    ms = sorted({r["measure"] for r in R}); parts = []
    for r in R:
        if r["part"] not in parts: parts.append(r["part"])
    cw = max(8, min(16, 1500 // len(ms))); ch = 16; left = 60; band = len(parts) * ch + 46
    img = np.full((40 + band * len(names) + 30, left + cw * len(ms) + 10, 3), 255, np.uint8)
    cv2.putText(img, title, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 1, cv2.LINE_AA)
    for bi, nm in enumerate(names):
        rule = next(v for k, v in RULES.items() if k.startswith(nm + " ")); m = metrics(R, TN, TE, rule)
        y0 = 40 + bi * band
        cv2.putText(img, f"{nm}: marked {m['marked_share']:.1%} of notes, {m['errors_in']:.1%} of errors inside, {m['errors_out']} errors outside (accuracy outside {m['acc_out']:.2%})",
                    (8, y0 + 14), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
        for pi, p in enumerate(parts):
            cv2.putText(img, p, (8, y0 + 34 + pi * ch), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 0), 1, cv2.LINE_AA)
        for r in R:
            x = left + ms.index(r["measure"]) * cw; y = y0 + 22 + parts.index(r["part"]) * ch
            mk, er = rule(r), r["errors"] > 0
            col = (0, 150, 255) if mk and er else (200, 200, 200) if mk else (60, 60, 230) if er else (255, 255, 255)
            cv2.rectangle(img, (x, y), (x + cw - 1, y + ch - 1), col, -1)
            cv2.rectangle(img, (x, y), (x + cw - 1, y + ch - 1), (225, 225, 225), 1)
        for i, mm in enumerate(ms):
            if mm % 10 == 0:
                cv2.putText(img, str(mm), (left + i * cw - 4, y0 + 22 + len(parts) * ch + 12), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (90, 90, 90), 1, cv2.LINE_AA)
    cv2.putText(img, "orange: marked, has errors   grey: marked, no error   red: error NOT marked   white: unmarked, correct", (8, img.shape[0] - 10),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
    cv2.imwrite(str(H / out), img, [cv2.IMWRITE_JPEG_QUALITY, 88]); print(out, img.shape)
draw("cells_chilly.json", "Chilly v10 (4434 notes, 296 errors): cells marked per rule", "marks_chilly.jpg", ["R0", "R3", "R8"])
draw("cells_butterfly.json", "Butterfly homr-run2 (2005 notes, 45 errors): cells marked per rule", "marks_butterfly.jpg", ["R0", "R3", "R8"])
