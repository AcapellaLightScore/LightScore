"""Prototypes that wrap / monkeypatch a staffwarp module object (nothing under scaneval/ is edited).

    import prototypes; prototypes.apply(sw, p1=True, chain=True, fraghints=True, iterate=True)

P1 p1       : quality() = v5 check, plus a second opinion at page-like scale (16 px staff space) guarded
              by a comb-only scatter measure, for images the v5 check rejects on `cover` alone.
P2 chain    : trace_staves() joins the track fragments of one staff across folds before the MIN_TRACK test.
P3 fraghints: leftover fragments (a staff seen on part of the width only) are used as hints for the
              existing guided search (_trace_near).
P4 iterate  : straighten() tries a third stage (flatten the flattened page again with its better traces).
"""
import cv2, numpy as np

Q_SPACE = 16.0      # staff space at which quality() looks at the rectified image (page photos: 10-16 px)
CHAIN_GAP = 12      # strips a chain may bridge between two fragments
CHAIN_DY = 3.0      # max offset (staff spaces) between the end of one fragment and the start of the next
FRAG_MIN = 0.06     # fragments shorter than this share of the strips are ignored
HINT_MIN = 0.12     # leftover fragments at least this long become hints


def apply(sw, chain=False, fraghints=False, iterate=False, p1=False):
    """The check (quality) always traces with the ORIGINAL tracer, so 'normal' keeps its meaning; chain and
    fraghints only change how the page (and the flattened page, and slices) are traced."""
    orig_trace = sw.trace_staves

    def quality_v5(gray, n, scale=1.0):
        if scale != 1.0:
            gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        try:
            staves, s0 = orig_trace(gray)
        except Exception:
            return {"ok": False, "traced": 0}
        staves = [t for t in staves if t.found.mean() > 0.3 and len(t.xs) > 3]
        if not staves:
            return {"ok": False, "traced": 0}
        w = gray.shape[1]
        bend = max(t.bend for t in staves)
        tilt = max(abs(float(np.polyfit(t.xs, t.ys, 1)[0])) * w / s0 for t in staves)
        cover = min(float(t.found.mean()) for t in staves)
        ok = len(staves) >= (n or 1) and bend < 1.0 and tilt < 1.0 and cover > 0.6
        return {"ok": bool(ok), "traced": len(staves), "bend": round(bend, 2), "tilt": round(tilt, 2), "cover": round(cover, 2)}

    def quality_p1(gray, n):
        """P1: the v5 check, plus a second opinion ONLY where it fails on `cover` alone (all staves traced,
        bend < 1, tilt < 1): the same check at page-like scale (staff space 16 px) must pass and the
        comb-only scatter must agree. First version (second opinion for every rejected image) also passed
        images with a short kink (p4s3 slices, p1s4 one-stage, p6s1 right edge): at 16 px the kink is lost."""
        q = quality_v5(gray, n)
        if q["ok"] or q.get("traced", 0) < (n or 1) or q["bend"] >= 1.0 or q["tilt"] >= 1.0:
            return q
        q16 = quality_v5(gray, n, Q_SPACE / sw.SPACE)
        if q16["ok"]:
            sc = comb_scatter(sw, gray, n or q16["traced"])
            if sc["rows"] >= (n or 1) and sc["off"] < P1_OFF and sc["seen"] > P1_SEEN:
                return dict(q16, via="16px", off=sc["off"], seen=sc["seen"])
        return q

    sw.quality = quality_p1 if p1 else quality_v5
    if chain or fraghints:
        sw.trace_staves = make_trace(sw, chain, fraghints)
    if fraghints:
        # a guided staff is only roughly placed (a parabola through its fragment): good enough to cut and
        # rectify the system, too rough to bend the whole page with it (Chilly p5s4 got worse)
        orig_flatten = sw.flatten
        def flatten(gray, staves):
            sure = [st for st in staves if not st.guided]
            return orig_flatten(gray, sure if len(sure) >= 2 else staves)
        sw.flatten = flatten
    if iterate:
        sw.straighten = make_straighten(sw)
    return sw


P1_OFF, P1_SEEN = 0.04, 0.6


def comb_scatter(sw, img, n, sp=16.0):
    """No tracking, no smoothing: per 32 px strip of the image at 16 px staff space, all five-line comb peaks
    (>= 0.3). The n rows with most peaks are the staves. off = share of peaks lying 0.5..2.5 staff spaces
    beside their row (half a space = one pitch step); seen = worst staff's share of strips with a peak on
    its row. A straight, complete system has off ~ 0 and seen near 1."""
    f = sp / sw.SPACE
    g = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    xs, p = sw._profiles(sw._line_mask(g))
    ys = []
    for i, row in enumerate(p):
        r = np.max([sw._comb(row, s) for s in (0.94 * sp, sp, 1.06 * sp)], axis=0)
        ys += [(i, y) for y in sw._peaks(r, 5 * sp, 0.3)]
    if not ys:
        return dict(rows=0, off=1.0, seen=0.0)
    yy = np.array([y for _, y in ys], float)
    hist = np.bincount((yy / 4).astype(int), minlength=g.shape[0] // 4 + 2).astype(float)
    hist = np.convolve(hist, np.ones(3), mode="same")
    rows = [c * 4 + 2 for c in sw._peaks(hist, 5 * sp / 4, max(2.0, 0.15 * len(p)))]
    rows = sorted(sorted(rows, key=lambda c: -hist[int(c // 4)])[: n])
    if not rows:
        return dict(rows=0, off=1.0, seen=0.0)
    d = np.min(np.abs(yy[:, None] - np.array(rows)[None, :]), axis=1)
    near = d <= 2.5 * sp
    off = float(((d > 0.5 * sp) & near).sum() / max(1, near.sum()))
    seen = [len({i for (i, y) in ys if abs(y - c) <= 0.5 * sp}) / len(p) for c in rows]
    return dict(rows=len(rows), off=round(off, 3), seen=round(min(seen), 2))


def link(sw, p, s0):
    """Candidates and linked tracks exactly as in staffwarp-v5 trace_staves."""
    lo_s, hi_s, step = sw.SPACE_RANGE
    cand = []
    for row in p:
        best_r = best_s = None
        for s in np.arange(lo_s * s0, hi_s * s0, step * s0):
            r = sw._comb(row, s)
            if best_r is None:
                best_r, best_s = r, np.full(len(r), s)
            else:
                better = r > best_r
                best_r = np.where(better, r, best_r); best_s = np.where(better, s, best_s)
        cand.append([(float(y), float(best_s[y])) for y in sw._peaks(best_r, 5 * s0, 0.25)])
    tracks = []
    for i, cs in enumerate(cand):
        for y, s in cs:
            near = [t for t in tracks if i - t[-1][0] <= sw.LINK_GAP and abs(t[-1][1] - y) < 0.6 * s0 * max(1, (i - t[-1][0]) ** 0.5)]
            if near:
                min(near, key=lambda t: abs(t[-1][1] - y)).append((i, y, s))
            else:
                tracks.append([(i, y, s)])
    return tracks


def chain_tracks(tracks, n, s0):
    """Join fragments of one staff: B may follow A if it starts after A ends (<= CHAIN_GAP strips later)
    and within CHAIN_DY staff spaces of where A ends or of where A's last slope points. Staves are >= ~8
    staff spaces apart, so a fragment of the neighbouring staff cannot qualify. Nearest pairs first."""
    frag = [t for t in tracks if len(t) >= max(4, FRAG_MIN * n)]
    pairs = []
    for ia, a in enumerate(frag):
        tail = a[-5:]
        slope = np.polyfit([h[0] for h in tail], [h[1] for h in tail], 1)[0] if len(tail) > 2 else 0.0
        for ib, b in enumerate(frag):
            gap = b[0][0] - a[-1][0]
            if ia == ib or not (1 <= gap <= CHAIN_GAP):
                continue
            d = min(abs(b[0][1] - a[-1][1]), abs(b[0][1] - (a[-1][1] + slope * gap)))
            if d < CHAIN_DY * s0:
                pairs.append((d, ia, ib))
    succ, pred = {}, {}
    for d, ia, ib in sorted(pairs):
        if ia not in succ and ib not in pred:
            succ[ia] = ib; pred[ib] = ia
    chains = []
    for i in range(len(frag)):
        if i in pred:
            continue
        c, j = list(frag[i]), i
        while j in succ:
            j = succ[j]; c += frag[j]
        chains.append(c)
    return chains


def make_trace(sw, chain, fraghints):
    def trace_staves(gray, hints=None):
        xs, p = sw._profiles(sw._line_mask(gray))
        s0 = sw.estimate_space(p)
        tracks = link(sw, p, s0)
        n = len(xs)
        cands = chain_tracks(tracks, n, s0) if chain else tracks
        long = [t for t in cands if len(t) >= sw.MIN_TRACK * n]
        staves = []
        for t in long:
            got = {i: (y, s) for i, y, s in t}
            for step in (1, -1):
                i, misses = (max(got) if step > 0 else min(got)) + step, 0
                while 0 <= i < n and misses < 8:
                    last = sorted(got)[-6:] if step > 0 else sorted(got)[:6]
                    ly = np.array([got[j][0] for j in last])
                    slope = np.polyfit(last, ly, 1)[0] if len(last) > 2 else 0.0
                    near = last[-1] if step > 0 else last[0]
                    pr, s = got[near][0] + slope * (i - near), float(np.median([got[j][1] for j in last]))
                    r = sw._comb(p[i], s)
                    lo, hi = max(0, int(pr - 0.4 * s)), min(len(r), int(pr + 0.4 * s) + 1)
                    y = lo + int(np.argmax(r[lo:hi])) if hi > lo else 0
                    if hi > lo and r[y] > 0.08:
                        got[i], misses = (float(y), s), 0
                    else:
                        misses += 1
                    i += step
            got = sw._refine(got, p, s0)
            staves.append(sw._finish(xs, got, s0, p=p))
        staves.sort(key=lambda st: -int(st.found.sum()))
        kept = []
        for st in staves:
            if not any(abs(float(np.median(st.y(k.xs))) - float(np.median(k.ys))) < 3 * s0 for k in kept):
                kept.append(st)
        staves = sorted(kept, key=lambda st: float(np.median(st.ys)))
        hints = list(hints or [])
        if fraghints:
            rest = [t for t in (chain_tracks(tracks, n, s0) if chain else tracks) if HINT_MIN * n <= len(t) < sw.MIN_TRACK * n]
            hints += [np.array([(xs[i], y) for i, y, _ in t]) for t in sorted(rest, key=len, reverse=True)]
        for pts in hints:
            pts = np.asarray(pts, float).reshape(-1, 2)
            pts = pts[np.isfinite(pts).all(axis=1)]
            if len(pts) == 0:
                continue
            xm, ym = float(np.median(pts[:, 0])), float(np.median(pts[:, 1]))
            if any(abs(float(st.y(xm)) - ym) < 4 * s0 for st in staves):
                continue
            st = sw._trace_near(xs, p, s0, pts)
            if st is not None and not any(abs(float(o.y(xm)) - float(st.y(xm))) < 3 * s0 for o in staves):
                staves.append(st)
        staves.sort(key=lambda st: float(np.median(st.ys)))
        return sw._fill_from_neighbours(staves, xs), s0
    return trace_staves


def make_straighten(sw):
    def straighten(gray, systems, staves=None):
        h = gray.shape[0]
        if staves is None:
            staves, _ = sw.trace_staves(gray)
        flat = flat_st = flat2 = flat2_st = None
        out = []
        for s in systems:
            t, b, n = s["top"] * h, s["bottom"] * h, s.get("staves")
            cands = []
            mine = sw._mine(staves, t, b, n)
            if mine:
                img = sw.rectify_system(gray, mine)
                cands.append((img, "one-stage", sw.quality(img, n)))
            if not (cands and cands[0][2]["ok"]):
                if flat is None:
                    flat = sw.flatten(gray, staves)
                    flat_st, _ = sw.trace_staves(flat)
                mine = sw._mine(flat_st, t, b, n)
                if mine:
                    img = sw.rectify_system(flat, mine)
                    cands.append((img, "two-stage", sw.quality(img, n)))
                if not any(c[2]["ok"] for c in cands):
                    if flat2 is None:
                        flat2 = sw.flatten(flat, flat_st)
                        flat2_st, _ = sw.trace_staves(flat2)
                    mine = sw._mine(flat2_st, t, b, n)
                    if mine:
                        img = sw.rectify_system(flat2, mine)
                        cands.append((img, "three-stage", sw.quality(img, n)))
                for k in (2, 3):
                    if any(c[2]["ok"] for c in cands):
                        break
                    img = sw.rectify_segments(flat, t, b, n, k)
                    if img is not None:
                        cands.append((img, f"two-stage, {k} slices", sw.quality(img, n)))
            best = next((c for c in cands if c[2]["ok"]), cands[0] if cands else (None, "none", {"ok": False}))
            out.append(best)
        return out
    return straighten
