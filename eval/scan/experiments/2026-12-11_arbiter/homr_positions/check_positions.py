"""Cross-check: homr note positions (imgpos) vs. barline-based measure bounds, on stored disputes."""
import sys, json, glob, re, collections
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, str(Path(__file__).parent))
from imgpos import notes
from scaneval import arbiter, homr, staffwarp as sw
ROOT = Path("<SCANEVAL_DATA>")
R = ROOT / "runs/2026-12-11_homr/replay"
HR = glob.glob(str(ROOT / "runs/2026-12-11_homr-run/work/*/homr"))[0]
SETS = [("butt a crop", R/"butterfly_photos-a/homr", R/"butterfly_homr"), ("butt a warp*", R/"butterfly_photos-aW/homr", R/"butterfly_homr"),
        ("butt b crop", R/"butterfly_photos-b/homr", R/"butterfly_homr"), ("butt b warp*", R/"butterfly_photos-bW/homr", R/"butterfly_homr"),
        ("isys", R/"i-sing-you-sing_ratchpad/homr", R/"i-sing-you-sing_homr"), ("butt real warp", Path(HR), Path(HR))]
MID = {"treble": 34, "treble8": 27, "bass": 22}  # diatonic number of the middle line (B4, B3, D3)
_geo = {}
def geo(img):
    if img in _geo: return _geo[img]
    gray = cv2.imread(str(img), cv2.IMREAD_GRAYSCALE)
    staves, _ = sw.trace_staves(gray)
    staves = sorted(staves, key=lambda st: float(np.median(st.ys)))
    _geo[img] = (gray, staves)
    return _geo[img]
_ev = {}
import difflib
def events(base):
    """(staff idx, measure idx of the token log) -> [(x, y, rest, pitches)] by aligning the log's events of each staff
    with the notes of the MusicXML part of the same index (sequence alignment on rest/pitch names)."""
    if base in _ev: return _ev[base]
    ns = notes(str(base) + ".musicxml")
    parts = sorted({n[0] for n in ns}, key=lambda p: int(p[1:]))
    st = homr.parse_log(open(str(base) + ".homr.log").read())
    out = {}; ok = len(st) == len(parts)
    for pi, s in enumerate(st if ok else []):
        xs = []
        for n in ns:
            if n[0] != parts[pi] or n[5] or n[4]: continue
            xs.append(n)
        le = [(k, e) for k, meas in enumerate(s.measures) for e in meas]
        ka = ["r" if e.rest else e.pitches[0][0] for _, e in le]
        kb = ["r" if n[3] == "rest" else n[3][0] for n in xs]
        sm = difflib.SequenceMatcher(None, ka, kb, autojunk=False)
        for k in range(len(s.measures)): out[(pi, k)] = []
        pos = [None] * len(le)
        for i, j, n_ in sm.get_matching_blocks():
            for q in range(n_): pos[i + q] = xs[j + q][6]
        for (k, e), p_ in zip(le, pos):
            out[(pi, k)].append([p_[0] if p_ else None, p_[1] if p_ else None, e.rest, None])
    _ev[base] = (out, ok, st)
    return _ev[base]

SHEET = []
tot = collections.Counter(); ydiff = []; rows = []
for name, ddir, hdir in SETS:
    c = collections.Counter()
    for d in json.load(open(ddir / "disputes.json")):
        c["disputes"] += 1
        base = hdir / d["unit"]
        ev, ok, st = events(base)
        e = ev.get((d["staff_index"], d["line"]))
        c["nocrop_old"] += d["verdict"] == "nocrop"
        if not ok: c["staffcount!"] += 1
        if e is None or len(e) != len(d["durs"]) or any(x[0] is None for x in e):
            c["no_pos"] += 1; rows.append((name, d["unit"], d["measure"], d["part"], "no positions")); continue
        xs = [x[0] for x in e]; ys = [x[1] for x in e]
        mono = all(b > a for a, b in zip(xs, xs[1:]))
        prev = ev.get((d["staff_index"], d["line"] - 1)); nxt = ev.get((d["staff_index"], d["line"] + 1))
        pv = [x[0] for x in (prev or []) if x[0] is not None]; nx = [x[0] for x in (nxt or []) if x[0] is not None]
        order = (not pv or max(pv) < min(xs)) and (not nx or min(nx) > max(xs))
        gray, staves = geo(str(base) + ".jpg")
        # staff nearest in y, y -> staff step
        stf = staves[d["staff_index"]] if len(staves) == d["extra"]["staves"] else None
        c["trace_ok"] += stf is not None
        ystep_ok = None
        if stf is not None:
            dev = []
            for (x, y, rest, _), hs in zip(e, d["homr"]):
                if rest or not hs: continue
                step = (stf.y(x) - y) / (stf.s(x) / 2)  # steps above the middle line
                want = hs[0] - 7 * d["octave"] - MID[d["clef"]]
                dev.append(step - want)
            ydiff += dev
            ystep_ok = None if not dev else bool(abs(np.median(dev)) < 3.0)
        c["pos_mono"] += mono; c["pos_order"] += order; c["pos_y_ok"] += bool(ystep_ok); c["pos_y_bad"] += ystep_ok is False
        good = mono and order and ystep_ok is not False
        if ystep_ok is False: rows.append((name, d["unit"], d["measure"], d["part"], "ydev " + " ".join(f"{v:+.1f}" for v in dev)))
        c["pos_usable"] += good
        c["rescued"] += good and d["verdict"] == "nocrop"
        if good and d["verdict"] == "nocrop": SHEET.append((name, d, str(base), xs, ys))
        # compare with barline bounds
        g = arbiter.system_geometry(gray, d["extra"]["staves"])
        b = None if g is None else arbiter.measure_bounds(g[1], g[0][0].shape[1], d["measures_in_unit"])
        if b is not None and good:
            sp = float(np.median([np.median(s_.ss) for s_ in staves])); scale = sw.SPACE / sp
            x0 = max(0, min(s_.x0 for s_ in staves) - sw.STRIP)
            xr = [(x - x0) * scale for x in xs]
            a0, b0 = b[d["line"]], b[d["line"] + 1]
            inside = min(xr) > a0 - 1.5 * sw.SPACE and max(xr) < b0 + 1.5 * sw.SPACE
            c["both"] += 1; c["agree"] += inside
            if not inside: SHEET.append((name, d, str(base), xs, ys))
            if not inside: rows.append((name, d["unit"], d["measure"], d["part"], f"DISAGREE notes {min(xr):.0f}-{max(xr):.0f} bars {a0}-{b0} verdict {d['verdict']}"))
        if not (mono and order): rows.append((name, d["unit"], d["measure"], d["part"], f"pos fail mono={mono} order={order} y={ystep_ok} old={d['verdict']}"))
    print(f"{name:15}", dict(c)); tot.update(c)
print("TOTAL", dict(tot))
yd = np.array(ydiff); print("y deviation (staff steps): n", len(yd), "median", np.median(yd).round(2), "mean abs", np.abs(yd).mean().round(2), "p90 abs", np.percentile(np.abs(yd), 90).round(2), "max", np.abs(yd).max().round(2))
for r in rows: print(r)

NAMES = "CDEFGAB"
tiles = []
seen = set()
for name, d, base, xs, ys in SHEET:
    key = (base, d["measure"], d["part_index"])
    if key in seen: continue
    seen.add(key)
    img = cv2.imread(base + ".jpg")
    w = max(xs) - min(xs); m = 90
    a, b = max(0, int(min(xs) - m)), min(img.shape[1], int(max(xs) + m))
    yc = int(np.mean(ys)); y0, y1 = max(0, yc - 85), min(img.shape[0], yc + 85)
    for x, y in zip(xs, ys):
        cv2.line(img, (int(x), y0), (int(x), y0 + 14), (0, 0, 255), 3)
    tile = img[y0:y1, a:b]
    tile = cv2.resize(tile, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    cap = np.full((34, tile.shape[1], 3), 255, np.uint8)
    rd = " ".join("r" if not n else "+".join(NAMES[v % 7] + str(v // 7) for v in n) for n in d["homr"])
    cv2.putText(cap, f"{name} {d['unit']} m{d['measure']} {d['part']}  homr: {rd}", (4, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 1)
    tiles.append(np.vstack([cap, tile]))
W = max(t_.shape[1] for t_ in tiles)
tiles = [cv2.copyMakeBorder(t_, 0, 6, 0, W - t_.shape[1], cv2.BORDER_CONSTANT, value=(255, 255, 255)) for t_ in tiles]
for i in range(0, len(tiles), 6):
    cv2.imwrite(str(Path(__file__).parent / f"sheet{i//6}.png"), np.vstack(tiles[i:i+6]))
print("tiles", len(tiles))
