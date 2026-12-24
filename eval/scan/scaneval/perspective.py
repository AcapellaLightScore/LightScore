"""Undo the perspective of a photographed page before the staves are traced.

A sheet of music is a rectangle: its staff lines are parallel and its barlines are parallel and at
right angles to them. In a photo taken at an angle both families converge to a vanishing point.
The two points are estimated from the page itself (long near-horizontal segments of the line mask,
long near-vertical segments = barlines and system brackets), the page is mapped so that both
families are parallel again, horizontal and vertical. No page outline is needed.

    rectify(gray) -> (image, H, info)        H maps original (x, y, 1) to rectified pixels
"""
from __future__ import annotations

import cv2
import numpy as np

from . import staffwarp as sw


def _segments(mask: np.ndarray, horizontal: bool, min_len: float):
    segs = cv2.HoughLinesP(mask, 1, np.pi / 720, 60, minLineLength=int(min_len), maxLineGap=12)
    out = []
    for x1, y1, x2, y2 in ([] if segs is None else segs.reshape(-1, 4).astype(float)):
        dx, dy = x2 - x1, y2 - y1
        if horizontal and abs(dx) > 1 and abs(dy / dx) < 0.35:
            out.append((x1, y1, x2, y2))
        elif not horizontal and abs(dy) > 1 and abs(dx / dy) < 0.35:
            out.append((x1, y1, x2, y2))
    return np.array(out).reshape(-1, 4)


def _fan(pos: np.ndarray, slope: np.ndarray, weight: np.ndarray, tol: float = 0.015, min_n: int = 8):
    """Robust fit slope = c + d * pos (pos = where the line crosses the centre axis). Parallel lines:
    d = 0. Returns (c, d, share of the weight within tol)."""
    keep = np.ones(len(pos), bool)
    c = d = 0.0
    for _ in range(8):
        if keep.sum() < min_n:
            return None
        A = np.stack([np.ones(keep.sum()), pos[keep]], axis=1) * weight[keep, None]
        c, d = np.linalg.lstsq(A, slope[keep] * weight[keep], rcond=None)[0]
        res = np.abs(slope - (c + d * pos))
        new = res < max(tol, 1.5 * float(np.median(res[keep])))
        if (new == keep).all():
            break
        keep = new
    return float(c), float(d), float(weight[keep].sum() / weight.sum())


def vanishing(gray: np.ndarray) -> dict:
    h, w = gray.shape
    lm = sw._line_mask(gray)
    lm = ((lm > 0) * 255).astype(np.uint8)
    hs = _segments(lm, True, 0.08 * w)
    info = {"h_segments": len(hs), "v_segments": 0, "h": None, "v": None}
    if len(hs) >= 12:
        m = (hs[:, 3] - hs[:, 1]) / (hs[:, 2] - hs[:, 0])
        y0 = hs[:, 1] + m * (w / 2 - hs[:, 0]) - h / 2          # crossing of x = centre, relative to the centre
        info["h"] = _fan(y0, m, np.hypot(hs[:, 2] - hs[:, 0], hs[:, 3] - hs[:, 1]))
    # Verticals: barlines and system brackets only. What must not count (Everybody Wants to Be a
    # Cat p2: the page came out as a trapezoid): the dark border of the photo, the edge of the
    # paper, and one bracket found as twenty segments. So: only lines inside the area the staff
    # lines cover, one line per position, and at least four of them spread over the width.
    if len(hs) == 0:
        return info
    try:
        s0 = float(sw.trace_staves(gray)[1])
    except Exception:
        return info
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    vert = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(3, int(3 * s0)))))
    vs = _segments(vert, False, 5 * s0)
    lo, hi = np.percentile(np.concatenate([hs[:, 0], hs[:, 2]]), [3, 97])
    ylo, yhi = np.percentile(np.concatenate([hs[:, 1], hs[:, 3]]), [1, 99])
    lines = []
    if len(vs):
        n = (vs[:, 2] - vs[:, 0]) / (vs[:, 3] - vs[:, 1])
        xm = (vs[:, 0] + vs[:, 2]) / 2
        ym = (vs[:, 1] + vs[:, 3]) / 2
        length = np.hypot(vs[:, 2] - vs[:, 0], vs[:, 3] - vs[:, 1])
        ok = (xm > lo - s0) & (xm < hi + s0) & (ym > ylo) & (ym < yhi) & (xm > 0.015 * w) & (xm < 0.985 * w)
        x0 = vs[:, 0] + n * (h / 2 - vs[:, 1]) - w / 2
        order = np.argsort(x0)
        group: list[int] = []
        for i in list(order) + [None]:
            if i is not None and not ok[i]:
                continue
            if i is not None and (not group or x0[i] - x0[group[-1]] < 0.75 * s0):
                group.append(i); continue
            if group:
                wt = length[group]
                lines.append((float(np.average(x0[group], weights=wt)), float(np.average(n[group], weights=wt)), float(wt.max())))
            group = [i] if i is not None else []
    info["v_segments"] = len(lines)
    if len(lines) >= 4:
        L_ = np.array(lines)
        if L_[:, 0].max() - L_[:, 0].min() >= 0.35 * w:
            info["v"] = _fan(L_[:, 0], L_[:, 1], L_[:, 2], tol=0.03, min_n=4)
    return info


def rectify(gray: np.ndarray, min_share: float = 0.5):
    """Returns (image, H, info). Without a clear fan of staff lines the page is returned unchanged."""
    h, w = gray.shape
    info = vanishing(gray)
    H = np.eye(3)
    fh = info["h"]
    if fh is None or fh[2] < min_share:
        info["applied"] = "none (no clear set of staff lines)"
        return gray, H, info
    c, d, _ = fh
    # centred coordinates (u = x - w/2, v = y - h/2). Horizontal family: v = y0 * (1 + d u) + c u.
    # vanishing point of the horizontals: u = -1/d, v = -c/d  (homogeneous (-1, -c, d) -> works for d = 0)
    Vh = np.array([-1.0, -c, d])
    fv = info["v"] if info["v"] is not None and info["v"][2] >= min_share else None
    e, f = (fv[0], fv[1]) if fv else (0.0, 0.0)
    Vv = np.array([-e, -1.0, f])                      # verticals: u = x0 * (1 + f v) + e v
    l = np.cross(Vh, Vv)                              # image of the line at infinity
    if abs(l[2]) < 1e-12:
        info["applied"] = "none (degenerate)"
        return gray, H, info
    l = l / l[2]
    P = np.array([[1, 0, 0], [0, 1, 0], [l[0], l[1], 1.0]])
    dh, dv = P @ Vh, P @ Vv                           # now directions (third coordinate 0)
    dh, dv = dh[:2] / np.linalg.norm(dh[:2]), dv[:2] / np.linalg.norm(dv[:2])
    if dh[0] < 0: dh = -dh
    if dv[1] < 0: dv = -dv
    A = np.eye(3); A[:2, :2] = np.linalg.inv(np.stack([dh, dv], axis=1))   # dh -> x axis, dv -> y axis
    T = np.array([[1, 0, -w / 2], [0, 1, -h / 2], [0, 0, 1.0]])
    M = A @ P @ T
    corners = np.array([[0, 0, 1], [w, 0, 1], [w, h, 1], [0, h, 1]], float).T
    q = M @ corners
    if (q[2] <= 0.2).any():                           # a corner beyond the horizon: not a usable estimate
        info["applied"] = "none (estimate too extreme)"
        return gray, H, info
    q = q[:2] / q[2]
    x0, y0, x1, y1 = q[0].min(), q[1].min(), q[0].max(), q[1].max()
    ow, oh = int(np.ceil(x1 - x0)), int(np.ceil(y1 - y0))
    if ow > 2.2 * w or oh > 2.2 * h or ow < 0.4 * w or oh < 0.4 * h:
        info["applied"] = "none (estimate too extreme)"
        return gray, H, info
    H = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1.0]]) @ M
    out = cv2.warpPerspective(gray, H, (ow, oh), flags=cv2.INTER_CUBIC, borderValue=255)
    info["applied"] = "both families" if fv else "staff lines only"
    return out, H, info


def layout_hints(staves: list, counts: list[int], width: int) -> list[np.ndarray] | None:
    """Where the staves of the page should be, from the ones already found: all systems of a page
    have the same staves at the same distances. counts = staves per system, top to bottom (all
    equal). One system found completely gives the pattern of distances; it is laid onto the other
    systems so that it fits the staves found there. Returns one array of (x, y) points per
    expected staff, or None if no system is complete."""
    ys = sorted(float(np.median(t.ys)) for t in staves)
    if not ys or len(set(counts)) != 1 or len(ys) < counts[0]:
        return None
    n = counts[0]
    windows = [ys[i:i + n] for i in range(len(ys) - n + 1)]
    full = min(windows, key=lambda w_: max(np.diff(w_)) if n > 1 else 0)   # the most regular run of n staves
    pattern = np.array(full) - full[0]
    span, tol = pattern[-1], 0.25 * float(np.median(np.diff(full))) if n > 1 else 20.0
    systems = [np.array(full)]
    for side in (-1, 1):
        rest = sorted([y for y in ys if (y < full[0] if side < 0 else y > full[-1])], reverse=side < 0)
        while rest:
            anchor, best = rest[0], None
            for k in range(n):                       # the nearest found staff is the k-th staff of its system
                pred = pattern + (anchor - pattern[k])
                if (side < 0 and pred[-1] > systems[0][0] - tol) or (side > 0 and pred[0] < systems[-1][-1] + tol):
                    continue
                hit = [y for y in rest if min(abs(pred - y)) < tol]
                err = sum(min(abs(pred - y)) for y in hit)
                key = (len(hit), -err)
                if best is None or key > best[0]:
                    best = (key, pred, hit)
            if best is None:
                break
            systems.insert(0, best[1]) if side < 0 else systems.append(best[1])
            rest = [y for y in rest if y not in best[2]]
    if len(systems) != len(counts):
        return None
    return [np.array([[x, c] for x in np.linspace(0.15 * width, 0.85 * width, 12)]) for sy in systems for c in sy]



def sharpen(gray: np.ndarray, sigma: float = 6.0, amount: float = 3.0) -> np.ndarray:
    """Unsharp mask with a wide radius. The far end of a page photographed at an angle is out of
    focus; on Crucifixus page 2 the five lines were clearly seen in 36 % of the strips of the upper
    staves, with this in 65-70 % (a narrow radius, sigma 2, does nothing). Sharp staves are not harmed."""
    blur = cv2.GaussianBlur(gray, (0, 0), sigma)
    return cv2.addWeighted(gray, 1 + amount, blur, -amount, 0)
