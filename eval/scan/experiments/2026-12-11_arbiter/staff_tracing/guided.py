"""Two fixes for lost staves, tested on the 41 system images:
B  same tracer, staff-space search range widened (0.6..1.3 x global instead of 0.88..1.13)
A  guided search: homr's note positions give a rough centre line per staff; the comb is only
   searched near it, with a free local staff space."""
import sys, inspect, glob, collections
from pathlib import Path
import cv2, numpy as np
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, "<SCANEVAL_DATA>/experiments/2026-12-11_arbiter/homr_positions")
from imgpos import notes
from scaneval import staffwarp as sw
from diag import SETS

# --- B: widened range, by patching the one line
src = inspect.getsource(sw.trace_staves).replace("np.arange(0.88 * s0, 1.13 * s0, 0.04 * s0)", "np.arange(0.60 * s0, 1.30 * s0, 0.03 * s0)")
assert "0.60 * s0" in src
ns_ = dict(vars(sw)); exec(src, ns_); trace_wide = ns_["trace_staves"]


def robust_poly(x, y, deg, w=None, it=3):
    x, y = np.asarray(x, float), np.asarray(y, float)
    keep = np.ones(len(x), bool)
    for _ in range(it):
        c = np.polyfit(x[keep], y[keep], min(deg, max(0, keep.sum() - 1)), w=None if w is None else np.asarray(w)[keep])
        r = np.abs(y - np.polyval(c, x)); mad = np.median(r[keep]) + 1e-6
        keep = r < max(3 * mad, 1.0)
    return c


def guided(gray, parts_xy):
    """parts_xy: per staff, top to bottom, array of homr note positions (x, y)"""
    xs, p = sw._profiles(sw._line_mask(gray))
    s0 = sw.estimate_space(p)
    SS = np.arange(0.60 * s0, 1.30 * s0, 0.03 * s0)
    R = np.stack([[sw._comb(row, s) for s in SS] for row in p])  # [strip, s, y]
    H = R.shape[2]
    out = []
    for xy in parts_xy:
        c0 = robust_poly(xy[:, 0], xy[:, 1], 2 if len(xy) >= 8 else 1 if len(xy) >= 3 else 0)
        # pass 1: wide window around the note cloud, any staff space
        got = []
        for i, x in enumerate(xs):
            y0 = np.polyval(c0, x)
            lo, hi = max(0, int(y0 - 2.5 * s0)), min(H, int(y0 + 2.5 * s0) + 1)
            if hi - lo < 3: continue
            win = R[i, :, lo:hi]; k = np.unravel_index(np.argmax(win), win.shape)
            if win[k] > 0.12: got.append((i, lo + k[1], SS[k[0]], win[k]))
        if len(got) < 6:
            out.append(None); continue
        g = np.array(got)
        cy = robust_poly(xs[g[:, 0].astype(int)], g[:, 1], 2); cs = robust_poly(xs[g[:, 0].astype(int)], g[:, 2], 1)
        # pass 2: narrow window around the fitted line, staff space near the fitted one, weaker lines accepted
        fin = {}
        for i, x in enumerate(xs):
            y0, sf = np.polyval(cy, x), np.polyval(cs, x)
            sel = np.where(np.abs(SS - sf) <= 0.08 * sf)[0]
            lo, hi = max(0, int(y0 - 0.7 * sf)), min(H, int(y0 + 0.7 * sf) + 1)
            if hi - lo < 3 or len(sel) == 0: continue
            win = R[i, sel, lo:hi]; k = np.unravel_index(np.argmax(win), win.shape)
            if win[k] > 0.06: fin[i] = (float(lo + k[1]), float(SS[sel[k[0]]]))
        if len(fin) < 6:
            out.append(None); continue
        idx = np.array(sorted(fin)); full = np.arange(idx.min(), idx.max() + 1)
        ty = np.interp(full, idx, [fin[i][0] for i in idx]); ts = np.interp(full, idx, [fin[i][1] for i in idx])
        sm = sw._smooth(ty, 9); ok = np.abs(ty - sm) < 0.3 * s0
        if ok.sum() > 5: ty = np.interp(full, full[ok], ty[ok])
        out.append(sw.StaffTrace(xs[full], sw._smooth(ty), sw._smooth(ts, 9), np.isin(full, idx), int(xs[full[0]] - sw.STRIP / 2), int(xs[full[-1]] + sw.STRIP / 2)))
    return out, s0


def quality(gray, st):
    med, good = sw.residual(sw.rectify(gray, st, pad=0))
    return med, good


if __name__ == "__main__":
    tot = collections.Counter(); qs = collections.defaultdict(list)
    for name, (d, n) in SETS.items():
        for img in sorted(d.glob("p?s?.jpg")):
            gray = cv2.imread(str(img), 0)
            old, _ = sw.trace_staves(gray)
            wide, _ = trace_wide(gray)
            ns = notes(str(img.with_suffix(".musicxml")))
            parts = sorted({q[0] for q in ns}, key=lambda q: int(q[1:]))
            pri = [np.array([q[6] for q in ns if q[0] == pp and q[6]], float) for pp in parts]
            gd, s0 = guided(gray, pri) if len(parts) == n else ([], 0)
            ng = sum(g is not None for g in gd)
            tot["systems"] += 1; tot["old_ok"] += len(old) == n; tot["wide_ok"] += len(wide) == n; tot["homr_parts_ok"] += len(parts) == n; tot["guided_ok"] += ng == n
            line = f"{name} {img.stem}: old {len(old)} wide {len(wide)} homr-parts {len(parts)} guided {ng} of {n}"
            # quality on the staves each method returns
            for tag, sts in (("old", old), ("wide", wide), ("guided", [g for g in gd if g is not None])):
                for st in sts:
                    m, g = quality(gray, st); qs[tag].append((m, g))
            # agreement old vs guided where both found the staff
            dev = []
            for g in gd:
                if g is None: continue
                o = min(old, key=lambda o_: abs(np.median(o_.ys) - np.median(g.ys))) if old else None
                if o is not None and abs(np.median(o.ys) - np.median(g.ys)) < 3 * s0:
                    xm = np.linspace(max(o.xs[0], g.xs[0]), min(o.xs[-1], g.xs[-1]), 30)
                    dev.append(float(np.max(np.abs(o.y(xm) - g.y(xm)) / (o.s(xm) / 2))))
            if dev: line += f"  max dev old/guided {max(dev):.2f} steps"
            mark = len(old) != n or len(wide) != n or ng != n or (dev and max(dev) > 1.0)
            print(line + ("  <--" if mark else ""))
            if len(old) != n or ng != n:
                cv2.imwrite(str(HERE / f"guided_{name}_{img.stem}.jpg"), cv2.resize(sw.overlay(gray, [g for g in gd if g is not None]), None, fx=0.6, fy=0.6))
                cv2.imwrite(str(HERE / f"wide_{name}_{img.stem}.jpg"), cv2.resize(sw.overlay(gray, wide), None, fx=0.6, fy=0.6))
    print(dict(tot))
    for tag, v in qs.items():
        a = np.array(v); a = a[~np.isnan(a[:, 0])]
        print(f"{tag:7} staves {len(v)}  residual median {np.median(a[:,0]):.3f} steps, share of strips within 1/4 step: median {np.median(a[:,1]):.2f}, worst {a[:,1].min():.2f}, staves below 0.8: {(a[:,1] < 0.8).sum()}")
