"""Play through a photo gate: per sheet (page) of every dev piece, image measures that need no
model call, next to the note errors that sheet had in a stored run. Also the old two-pages-per-photo
shots of I Sing You Sing (run 2026-12-12_v14) as a known bad capture.
Usage: gate_metrics.py  -> gate_metrics.json"""
import json, glob, re
from pathlib import Path
import cv2, numpy as np
from PIL import Image
from scaneval import staffwarp as sw, perspective as pv

ROOT = Path(__file__).resolve().parents[2]
OLD = Path("<SCRATCH>/old_cache")


def measures(g: np.ndarray) -> dict:
    h, w = g.shape
    out = {"width_px": w}
    try:
        staves, s0, xs, p = sw._trace(g)
    except Exception:
        return out | {"staves": 0}
    out["staves"] = len(staves); out["staff_space_px"] = round(float(s0), 1)
    if not staves:
        return out
    # line clarity: best five-line response near the trace, per strip
    clar, per_staff = [], []
    for t in staves:
        r = []
        for i, x in enumerate(xs):
            if not (t.xs[0] <= x <= t.xs[-1]): continue
            y = int(round(float(t.y(x)))); sp = float(t.s(x))
            lo, hi = max(0, y - 3), min(p.shape[1], y + 4)
            r.append(max(float(sw._comb(p[i], f * sp)[lo:hi].max()) for f in (0.94, 1.0, 1.06)) if hi > lo else 0.0)
        if r:
            per_staff.append(float(np.mean(np.array(r) >= 0.45))); clar += r
    out["clear_strips"] = round(float(np.mean(np.array(clar) >= 0.45)), 2)
    out["worst_staff_clear"] = round(min(per_staff), 2)
    out["staff_len_px"] = int(np.median([t.x1 - t.x0 for t in staves]))
    out["bend_max"] = round(max(t.bend for t in staves), 1)
    slopes = [float(np.polyfit(t.xs, t.ys, 1)[0]) for t in staves if len(t.xs) > 3]
    out["tilt_pct"] = round(100 * float(np.median(slopes)), 1) if slopes else 0.0
    out["fan_pct"] = round(100 * (max(slopes) - min(slopes)), 1) if slopes else 0.0   # spread of slopes = perspective
    # sharpness of the print itself: how fast the grey value changes across a staff line (edge width in px)
    widths = []
    for t in staves[:: max(1, len(staves) // 6)]:
        for x in np.linspace(t.x0 + 0.2 * (t.x1 - t.x0), t.x1 - 0.2 * (t.x1 - t.x0), 9).astype(int):
            y = int(round(float(t.y(x)))); sp = float(t.s(x))
            col = g[max(0, y - int(0.5 * sp)):y + int(0.5 * sp) + 1, max(0, x - 6):x + 7].astype(np.float32).mean(axis=1)
            if len(col) < 5 or col.max() - col.min() < 25: continue
            half = (col.max() + col.min()) / 2
            widths.append(float((col < half).sum()) / sp)             # dark width of the middle line / staff space
    out["line_width_rel"] = round(float(np.median(widths)), 2) if widths else None
    return out


rows = []
sets = [("2026-12-13_v16", ROOT / "benchmark/cache", None)]
for run, cache, only in sets + [("2026-12-12_v14", OLD, "i-sing-you-sing")]:
    for W in sorted(glob.glob(str(ROOT / f"runs/{run}/work/*__photo__*"))):
        pid = Path(W).name.split("__")[0]
        if only and pid != only: continue
        L = json.load(open(W + "/log.json"))
        E = [e for e in json.load(open(glob.glob(str(ROOT / f"runs/{run}/{pid}__photo__*.errors.json"))[0]))
             if e["kind"] in ("pitch", "duration", "missing", "extra", "measure_missing", "measure_extra")]
        num = lambda e: int(re.match(r"\d+", str(e["gt_measure"] or e["pred_measure"] or "0")).group())
        # sheets in photo order, then the order the run used
        sheets = []
        pages = sorted(glob.glob(str(cache / f"{pid}__photo__prep-v2/page-*.png")))
        for pi, f in enumerate(pages):
            if pi >= len(L["located"]): continue
            regs = L["located"][pi][0] if L["located"][pi] and isinstance(L["located"][pi][0], list) else L["located"][pi]
            for r in [r for r in (regs if isinstance(regs, list) else [regs]) if isinstance(r, dict)]:
                sheets.append((f, r))
        order = list(range(len(sheets)))
        for note in L.get("fixes", []):
            m = re.search(r"photo order \[([\d, ]+)\]", note)
            if m: order = [int(x) - 1 for x in m.group(1).split(",")]
            m = re.search(r"pages put in the order \[([\d, ]+)\]", note)
            if m: order = [order[int(x) - 1] for x in m.group(1).split(",")] if len(order) == len(m.group(1).split(",")) else order
        for label_page, si in enumerate(order, start=1):
            if si >= len(sheets): continue
            f, r = sheets[si]
            page = Image.open(f).convert("L"); w, h = page.size
            x0, x1 = int(r.get("left", 0) * w), int(round(r.get("right", 1) * w))
            g = np.asarray(page if (x0 <= 0 and x1 >= w) else page.crop((x0, 0, x1, h)))
            errs = n_units = 0
            for u in L["units"]:
                if not u["unit"].startswith(f"p{label_page}s"): continue
                ms = [int(x) for x in re.findall(r"^m(\d+)", u["text"], re.M)]
                n_units += 1
                errs += sum((int(re.match(r"\d+", e["gt"] or e["pred"]).group()) if e["kind"].startswith("measure_") else 1)
                            for e in E if ms and ms[0] <= num(e) <= ms[-1])
            row = {"piece": pid + (" (alte Fotos)" if only else ""), "page": label_page, "photo": Path(f).name,
                   "two_up": len([s for s in sheets if s[0] == f]) > 1, "systems": n_units, "errors": errs, **measures(g)}
            rows.append(row); print(row, flush=True)
json.dump(rows, open(Path(__file__).with_name("gate_metrics.json"), "w"), indent=1)
