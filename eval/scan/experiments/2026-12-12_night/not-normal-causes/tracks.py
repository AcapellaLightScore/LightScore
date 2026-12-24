"""Why is a staff (part) lost? Re-runs the first half of trace_staves (mask -> comb candidates -> linked
tracks) and shows, per not-normal system: mask, every comb candidate, long tracks (kept) and short tracks
(discarded by MIN_TRACK). Yellow dot = candidate, green = long track, magenta = short track."""
import sys, json, pickle
from pathlib import Path
import cv2, numpy as np
from common import sw, regions, RUNS, HERE
base = json.load(open(HERE / "baseline.json"))
bad = {k: v for k, v in base.items() if not v["ok"]}
want = {(v["pid"], v["page"], v["region"]) for v in bad.values()}
only = set(sys.argv[1:])

def cand_tracks(gray):
    mask = sw._line_mask(gray)
    xs, p = sw._profiles(mask)
    s0 = sw.estimate_space(p)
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
        cand.append([(float(y), float(best_s[y]), float(best_r[y])) for y in sw._peaks(best_r, 5 * s0, 0.25)])
    tracks = []
    for i, cs in enumerate(cand):
        for y, s, r in cs:
            near = [t for t in tracks if i - t[-1][0] <= sw.LINK_GAP and abs(t[-1][1] - y) < 0.6 * s0 * max(1, (i - t[-1][0]) ** 0.5)]
            if near:
                min(near, key=lambda t: abs(t[-1][1] - y)).append((i, y, s))
            else:
                tracks.append([(i, y, s)])
    return mask, xs, p, s0, cand, tracks

if __name__ == "__main__":
    for pid in RUNS:
        for pi, ri, gray, systems, k0 in regions(pid):
            if (pid, pi, ri) not in want:
                continue
            keys = [f"{pid}_p{pi}s{k0 + j + 1}" for j in range(len(systems))]
            if only and not (only & set(keys)):
                continue
            mask, xs, p, s0, cand, tracks = cand_tracks(gray)
            H, W = gray.shape; n = len(xs); need = sw.MIN_TRACK * n
            for j, s in enumerate(systems):
                key = keys[j]
                if key not in bad or (only and key not in only):
                    continue
                t, b = s["top"] * H, s["bottom"] * H
                m = int(0.45 * (b - t) / s["staves"]) + int(3 * s0)
                c0, c1 = max(0, int(t) - m), min(H, int(b) + m)
                ov = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
                mk = cv2.cvtColor(255 - mask, cv2.COLOR_GRAY2BGR)
                print(f"{key}: s0={s0:.1f} strips={n} MIN_TRACK needs {need:.0f} strips")
                for i, cs in enumerate(cand):
                    for y, sp, r in cs:
                        cv2.circle(ov, (int(xs[i]), int(y)), 4, (0, 220, 255), -1)
                for tr in sorted(tracks, key=lambda tr: tr[0][1]):
                    ym = float(np.median([y for _, y, _ in tr]))
                    if not (t - 0.1 * (b - t) <= ym <= b + 0.1 * (b - t)) or len(tr) < 3:
                        continue
                    long = len(tr) >= need
                    pts = np.array([(xs[i], y) for i, y, _ in tr], np.int32)
                    for g in (ov, mk):
                        cv2.polylines(g, [pts], False, (0, 170, 0) if long else (255, 0, 255), 4)
                    print(f"   track y~{ym:6.0f} strips {tr[0][0]:3d}-{tr[-1][0]:3d} hits {len(tr):3d} ({len(tr) / n:.0%}) {'LONG' if long else 'short -> discarded'}")
                Wd = 1400
                f = lambda im: cv2.resize(im[c0:c1], (Wd, int((c1 - c0) * Wd / W)), interpolation=cv2.INTER_AREA)
                cv2.imwrite(str(HERE / f"tr_{key}.jpg"), np.vstack([f(ov), f(mk)]), [cv2.IMWRITE_JPEG_QUALITY, 70])
