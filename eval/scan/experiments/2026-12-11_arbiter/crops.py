"""Per-dispute zoom crop: one staff, one measure (plus a bit of the neighbours), rectified so that
the five lines are horizontal, enlarged, with the lines drawn thin in colour and labelled by pitch."""
import sys, glob, json
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, "<SCANEVAL_DATA>/experiments/2026-12-11_homr")
from scaneval import staffwarp as sw
from run_units import UNITS
ROOT = "<SCANEVAL_DATA>"
WORK = {"butterfly": f"{ROOT}/runs/2026-12-10_photos-b/work/butterfly__photo",
        "i-sing-you-sing": glob.glob(f"{ROOT}/runs/2026-12-10_isys-v6/work/*")[0]}
OUT = Path(f"{ROOT}/experiments/2026-12-11_arbiter/crops"); OUT.mkdir(exist_ok=True)
S = sw.SPACE; A = 6.0  # staff spaces kept above/below the middle line
_cache = {}


def system_of(pid, m):
    labels, firsts, last, n, *_ = UNITS[pid]
    for lab, f, nx in zip(labels, firsts, firsts[1:] + [last + 1]):
        if f <= m < nx:
            return lab, f, nx - f, n


def rectified(pid, lab, n):
    key = (pid, lab)
    if key in _cache:
        return _cache[key]
    gray = cv2.imread(f"{WORK[pid]}/{lab}.jpg", cv2.IMREAD_GRAYSCALE)
    staves, _ = sw.trace_staves(gray)
    staves = sorted(staves, key=lambda st: float(np.median(st.ys)))
    if len(staves) == n - 1 and len(staves) >= 2:  # one staff missed (crop edge, shadow): extrapolate it
        import dataclasses
        gap = float(np.median(staves[-1].ys - staves[-2].ys)) if False else float(np.median(np.diff([np.median(st.ys) for st in staves])))
        top, bot = float(np.median(staves[0].ys)), float(np.median(staves[-1].ys))
        if top - gap > 2 * np.median(staves[0].ss):
            staves = [dataclasses.replace(staves[0], ys=staves[0].ys - gap)] + staves
        elif bot + gap < gray.shape[0] - 2 * np.median(staves[-1].ss):
            staves = staves + [dataclasses.replace(staves[-1], ys=staves[-1].ys + gap)]
    if len(staves) != n:
        _cache[key] = None
        return None
    x0 = max(0, min(st.x0 for st in staves) - sw.STRIP); x1 = min(gray.shape[1], max(st.x1 for st in staves) + sw.STRIP)
    scale = S / float(np.median([np.median(st.ss) for st in staves]))
    strips = [sw.rectify(gray, st, above=A, below=A, x0=x0, x1=x1, scale=scale) for st in staves]
    # barlines: long near-vertical segments in the photo crop (Hough); x where they cross each staff
    sp = float(np.median([np.median(st.ss) for st in staves]))
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    vert = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, int(1.5 * sp))))
    segs = cv2.HoughLinesP(vert, 1, np.pi / 360, 40, minLineLength=int(3.6 * sp), maxLineGap=int(0.6 * sp))
    segs = [] if segs is None else [q for q in np.asarray(segs).reshape(-1, 4).astype(int) if abs(q[0] - q[2]) < 0.25 * abs(q[1] - q[3])]
    per = []
    for st in staves:
        xs_ = []
        for x1_, y1_, x2_, y2_ in segs:
            if y1_ > y2_:
                x1_, y1_, x2_, y2_ = x2_, y2_, x1_, y1_
            xm = (x1_ + x2_) / 2
            ym, sm = st.y(xm), st.s(xm)
            if y1_ <= ym - 1.8 * sm and y2_ >= ym + 1.8 * sm:  # spans the whole staff
                xs_.append((x1_ + (x2_ - x1_) * (ym - y1_) / max(1, y2_ - y1_) - x0) * scale)
        per.append(sorted(xs_))
    # keep x positions confirmed by at least half the staves (stems span one staff at most rarely)
    allx = sorted(x for xs_ in per for x in xs_)
    groups = []
    for x in allx:
        if groups and x - groups[-1][-1] < 1.2 * S:
            groups[-1].append(x)
        else:
            groups.append([x])
    need = max(1, (n + 1) // 2)
    merged = []
    for g in groups:
        votes = sum(any(abs(x - np.median(g)) < 1.5 * S for x in xs_) for xs_ in per)
        if votes >= need:
            x = float(np.median(g))
            if merged and x - merged[-1] < 3.5 * S:  # double/final barline, repeat
                merged[-1] = x
            else:
                merged.append(x)
    merged = [int(x) for x in merged]
    if len(merged) >= 3:
        gaps = np.diff(merged); med = float(np.median(gaps))
        if gaps[0] < 0.5 * med:  # brace/bracket + start barline at the system's left edge
            merged = merged[1:]
    _cache[key] = (strips, merged)
    return _cache[key]


LABELS = {"treble": ["F5", "D5", "B4", "G4", "E4"], "treble8": ["F4", "D4", "B3", "G3", "E3"], "bass": ["A3", "F3", "D3", "B2", "G2"]}


def crop(pid, m, part, clef, name):
    lab, first, nm, n = system_of(pid, m)
    r = rectified(pid, lab, n)
    if r is None:
        return None, "staff count"
    strips, bars = r
    im = strips[part]
    if len(bars) == nm + 1:
        xs = bars
    elif len(bars) == nm:  # one barline missed: at the end if there is room, else the system start
        med = float(np.median(np.diff(bars))) if len(bars) > 1 else im.shape[1] / nm
        xs = bars + [im.shape[1] - 1] if im.shape[1] - bars[-1] > 0.5 * med else [max(0, bars[0] - int(med))] + bars
    else:
        return None, f"{len(bars)} barlines for {nm} measures"
    k = m - first
    w = xs[k + 1] - xs[k]
    a, b = max(0, xs[k] - int(0.25 * w)), min(im.shape[1], xs[k + 1] + int(0.25 * w))
    c = cv2.cvtColor(im[:, a:b], cv2.COLOR_GRAY2BGR)
    z = 60 / S
    c = cv2.resize(c, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC)
    mid = A * 60
    for i, lbl in enumerate(LABELS[clef]):
        y = int(mid + (i - 2) * 60)
        cv2.line(c, (0, y), (c.shape[1], y), (0, 140, 255), 1)
        cv2.putText(c, lbl, (4, y - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 90, 220), 2)
    for x in (xs[k], xs[k + 1]):  # mark the measure's barlines
        cv2.line(c, (int((x - a) * z), 0), (int((x - a) * z), 18), (200, 0, 0), 3)
    p = OUT / f"{name}.png"; cv2.imwrite(str(p), c)
    return str(p), "ok"
