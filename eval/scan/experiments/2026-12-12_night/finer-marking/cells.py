"""Per-cell table (measure x part) of free signals + true error counts for a stored harness run.
Usage: uv run python experiments/2026-12-12_night/finer-marking/cells.py <run dir> <gt piece> <out.json>
No paid calls: reads log.json, disputes.json, cached homr logs, unit images."""
import sys, json, re, glob, collections, statistics
from pathlib import Path
import cv2, numpy as np
from scaneval import staffwarp as sw, arbiter as ab, homr, events, evaluate, marking

ROOT = Path(__file__).resolve().parents[3]


def staff_signals(gray, n, hints):
    """per staff (top to bottom): trace + per-strip deviation of trace from strongest comb"""
    try:
        staves, s0 = sw.trace_staves(gray)
    except Exception:
        return None
    staves = sorted(staves, key=lambda st: float(np.median(st.ys)))
    src = "trace"
    if len(staves) != n:
        g = ab.system_geometry(gray, n, hints)
        if g is None:
            return None
        staves, src = g.staves, "geometry"
    xs, p = sw._profiles(sw._line_mask(gray))
    lo_s, hi_s, step = sw.SPACE_RANGE
    spaces = np.arange(lo_s * s0, hi_s * s0, step * s0)
    out = []
    for t in staves:
        dev = []  # (x, deviation in spaces or nan if comb weak)
        for i, x in enumerate(xs):
            if not (t.xs[0] <= x <= t.xs[-1]):
                continue
            yt = float(t.y(x)); lo, hi = max(0, int(yt - 1.5 * s0)), min(p.shape[1], int(yt + 1.5 * s0) + 1)
            if hi - lo < 3:
                continue
            best = max(((float(r[lo:hi].max()), lo + int(r[lo:hi].argmax())) for r in (sw._comb(p[i], s) for s in spaces)))
            dev.append((float(x), abs(best[1] - yt) / s0 if best[0] >= 0.5 else float("nan"), best[0]))
        w = gray.shape[1]
        fit = np.polyfit(t.xs, t.ys, 1)
        out.append({"t": t, "dev": np.array(dev).reshape(-1, 3), "s0": s0, "src": src,
                    "bend": t.bend, "tilt": abs(float(fit[0])) * w / s0, "cover": float(t.found.mean()), "fit": fit})
    return out


def local(sig, a, b):
    t = sig["t"]; d = sig["dev"]
    m = (t.xs >= a) & (t.xs <= b)
    r = {}
    if m.sum() >= 2:
        res = t.ys[m] - np.polyval(sig["fit"], t.xs[m])
        sp = float(np.median(t.ss))
        r["l_cover"] = float(t.found[m].mean())
        r["l_bend"] = float(np.ptp(res) / sp)               # waviness inside the measure
        r["l_off"] = float(np.abs(res).max() / sp)          # distance from the staff's straight line
        r["l_slope"] = float(np.abs(np.diff(t.ys[m]) / np.diff(t.xs[m])).max())
    dm = d[(d[:, 0] >= a) & (d[:, 0] <= b)] if len(d) else d
    if len(dm):
        ok = ~np.isnan(dm[:, 1])
        r["l_comb"] = float(dm[:, 2].mean())               # mean strongest comb response (line visibility)
        r["l_strong"] = float(ok.mean())
        r["l_trace_off"] = float((dm[ok, 1] > 0.5).mean()) if ok.any() else None
    return r


def main(run, piece, outp):
    work = Path(glob.glob(f"{run}/work/*")[0])
    log = json.loads((work / "log.json").read_text())
    part_ids = [p["id"] for p in log["overview"]["parts"]]
    disputes = {(d["unit"], d["measure"], d["part"]): d for d in json.loads((work / "homr" / "disputes.json").read_text())}
    nstaves = {}
    for pi_, page in enumerate(log["located"]):
        k = 0
        for sheet in page:
            for s in sheet["systems"]:
                k += 1
                nstaves[f"p{pi_ + 1}s{k}"] = s.get("staves")
    gt = events.extract(ROOT / "benchmark" / "gt" / f"{piece}.musicxml")
    predf = [f for f in glob.glob(f"{run}/*.musicxml")][0]
    pred = events.extract(predf)
    res = evaluate.compare(gt, pred)
    idx = lambda tag: int(str(tag).split(":", 1)[0]) - 1
    to_gt = {idx(p): idx(g) for g, p in res.part_mapping if p is not None}
    gt_idx = {p.name: i for i, p in enumerate(gt.parts)}
    notes = collections.Counter(); errs = collections.Counter(); kinds = collections.defaultdict(collections.Counter)
    for pi, p in enumerate(gt.parts):
        for m in p.measures:
            notes[(pi, marking._mnum(m.number))] += len(m.pitched())
    for e in res.errors:
        if e.kind in marking.NOTE_KINDS:
            m = marking._mnum(e.gt_measure) if e.gt_measure is not None else marking._mnum(e.pred_measure)
            errs[(gt_idx.get(e.part, -1), m)] += 1
            kinds[(gt_idx.get(e.part, -1), m)][e.kind] += 1
    print("errors total", sum(errs.values()), "notes", sum(notes.values()), "pred parts", [p.name for p in pred.parts], "map", to_gt)

    # ---- homr channel, as arbiter.second_channel (on the final text; disputes.json overrides)
    H = {}
    for u in log["units"]:
        img = work / "homr" / f"{u['unit']}.jpg"
        H[u["unit"]] = homr.read(img) if img.with_suffix(".homr.log").exists() else None
    found = {}; status = {}; pairs = {p: [] for p in part_ids}; regrouped = set(); xr = {}
    for u in log["units"]:
        lab = u["unit"]
        lines = [ln for ln in u["text"].splitlines() if re.match(r"m\d", ln)]
        mnums = [int(re.match(r"m(\d+)", ln).group(1)) for ln in lines]
        cells = [ab.split_line(ln)[1] for ln in lines]
        staves = H.get(lab)
        assign = [None] * len(part_ids)
        if staves and lines:
            rhythms = [[[e[2] for e in (ab.parse_cell(c.get(p, "")) or ab.Cell([], [])).events] for c in cells] for p in part_ids]
            assign = ab.assign_staves(staves, rhythms)
            # x range of each measure line from homr positions of staves whose measure count fits
            for li in range(len(lines)):
                xs = [e.x for st in staves if len(st.measures) == len(lines) for e in st.measures[li] if e.x is not None]
                if xs:
                    xr[(lab, li)] = (min(xs), max(xs))
        for pi, pid in enumerate(part_ids):
            w = assign[pi]
            if w is not None and len(staves[w].measures) != len(lines):
                staves[w] = ab.resegment(staves[w], [ab.parse_cell(c.get(pid, "")) for c in cells])
                regrouped.add((lab, w))
            for li, c in enumerate(cells):
                key = (lab, li, pi)
                body = c.get(pid, "")
                cell = ab.parse_cell(body)
                if cell is None:
                    status[key] = "divisi" if "&" in "".join(body.split('"')[0::2]) else "barrest"
                    continue
                if not any(not r for _, r, _, _ in cell.events):
                    status[key] = "restonly"; continue
                if not staves:
                    status[key] = "nohomr"; continue
                if w is None:
                    status[key] = "nostaff"; continue
                meas = staves[w].measures[li] if li < len(staves[w].measures) else []
                if not ab.same_shape(cell, meas):
                    status[key] = "noread" if not meas else "shape"; continue
                for (_, rest, _, ps), e in zip(cell.events, meas):
                    if not rest:
                        pairs[pid].append(min(ab._num(s_, o) for s_, o in ps) - e.steps()[0])
                found[key] = (cell, meas, w, mnums[li])
    shift = ab.octave_shifts(pairs)
    fl = [(type("U", (), {"label": k[0]}), k[1], k[2], v[2], v[0], v[1]) for k, v in found.items()]
    loc = ab.clef_offsets(fl, part_ids, shift)
    extra = {}
    for key, (cell, meas, w, mn) in found.items():
        lab, li, pi = key; pid = part_ids[pi]
        fix = loc.get((lab, pid), 0)
        llm_ = [sorted(ab._num(s_, o) for s_, o in ps) for _, _, _, ps in cell.events]
        hom = [[n + 7 * shift[pid] + fix for n in e.steps()] for e in meas]
        d = disputes.get((lab, mn, pid))
        rs = ab.same_rhythm(cell, meas)
        npit = sum(len(a) for a in llm_)
        extra[key] = {"rhythm_same": rs, "regrouped": (lab, w) in regrouped, "clef_fix": fix, "n_pitches": npit}
        try:
            from scaneval import scoretext
            tl = sum(scoretext.parse_duration(dd) for _, _, dd, _ in cell.events); th = sum(scoretext.parse_duration(e.dur) for e in meas)
            extra[key]["homr_sum_equal"] = bool(tl == th)
            extra[key]["n_dur_diff"] = sum(dd != e.dur for (_, _, dd, _), e in zip(cell.events, meas))
        except Exception as ex:
            extra[key]["homr_sum_equal"] = None
        if d is not None:
            status[key] = "d_" + d["verdict"]
            extra[key]["ndiff"] = sum(x != y for a_, b_ in zip(d["llm"], d["homr"]) for x, y in zip(a_, b_))
        elif llm_ == hom:
            status[key] = "agree"
        else:
            status[key] = "skipped"  # disagreement the arbiter never saw (regrouped / other staff)
    missing = [k for k in disputes if not any(status.get((k[0], li, part_ids.index(k[2])), "").startswith("d_") for li in range(8))]
    print("disputes in json", len(disputes), "not re-found", len(missing), missing[:5])
    for (lab, mn, pid), d in disputes.items():  # make sure every stored dispute carries its verdict
        u = next(x for x in log["units"] if x["unit"] == lab)
        key = (lab, d["line"], d["part_index"])
        if not status.get(key, "").startswith("d_"):
            status[key] = "d_" + d["verdict"]
            extra.setdefault(key, {})["rhythm_same"] = d["extra"].get("rhythm") == "same"

    # ---- image signals
    rows = []
    for u in log["units"]:
        lab = u["unit"]
        gray = cv2.imread(str(work / f"{lab}.jpg"), 0)
        n = nstaves.get(lab) or len(part_ids)
        q_now = sw.quality(gray, n)
        q = u.get("normal") or q_now
        hints = ab.staff_hints(H[lab]) if H.get(lab) else None
        sig = staff_signals(gray, n, hints)
        lines = [ln for ln in u["text"].splitlines() if re.match(r"m\d", ln)]
        mnums = [int(re.match(r"m(\d+)", ln).group(1)) for ln in lines]
        # barline fallback for x ranges
        g = ab.system_geometry(gray, n, hints)
        bb = ab.measure_bounds(g.bars, g.strips[0].shape[1], len(lines)) if g is not None else None
        for li, mn in enumerate(mnums):
            if (lab, li) in xr:
                a, b = xr[(lab, li)]; s0 = sig[0]["s0"] if sig else 14
                a, b, xsrc = a - 2 * s0, b + 2 * s0, "homr"
            elif bb is not None:
                a, b, xsrc = bb[li] / g.scale + g.x0, bb[li + 1] / g.scale + g.x0, "bars"
            else:
                W = gray.shape[1]; a, b, xsrc = W * (0.06 + 0.94 * li / len(lines)), W * (0.06 + 0.94 * (li + 1) / len(lines)), "split"
            for pi, pid in enumerate(part_ids):
                gi = to_gt.get(pi)
                row = {"unit": lab, "measure": mn, "part": pid, "pi": pi, "gt_pi": gi,
                       "notes": notes.get((gi, mn), 0), "errors": errs.get((gi, mn), 0), "kinds": dict(kinds.get((gi, mn), {})),
                       "sys_ok": bool(q.get("ok")), "sys_ok_now": bool(q_now.get("ok")),
                       "sys_bend": q.get("bend"), "sys_tilt": q.get("tilt"), "sys_cover": q.get("cover"),
                       "status": status.get((lab, li, pi), "nocell"), "xsrc": xsrc, **extra.get((lab, li, pi), {})}
                if sig is not None and len(sig) == len(part_ids):
                    s = sig[pi]
                    dv = s["dev"]; ok = ~np.isnan(dv[:, 1]) if len(dv) else np.array([], bool)
                    row.update({"st_bend": round(s["bend"], 3), "st_tilt": round(s["tilt"], 3), "st_cover": round(s["cover"], 3),
                                "st_trace_off": round(float((dv[ok, 1] > 0.5).mean()), 3) if ok.any() else None,
                                "st_strong": round(float(ok.mean()), 3) if len(ok) else None, "st_src": s["src"]})
                    row["st_ok"] = bool(s["bend"] < 1.0 and s["tilt"] < 1.0 and s["cover"] > 0.6)
                    row.update({k: (round(v, 3) if v is not None else None) for k, v in local(s, a, b).items()})
                rows.append(row)
        print(lab, "ok" if q.get("ok") else "NOT", "now", q_now.get("ok"), "staff sig", None if sig is None else len(sig), flush=True)
    tot_n = sum(notes.values()); tot_e = sum(errs.values())
    cov_n = sum(r["notes"] for r in rows); cov_e = sum(r["errors"] for r in rows)
    print(f"table covers notes {cov_n}/{tot_n} errors {cov_e}/{tot_e}")
    Path(outp).write_text(json.dumps({"rows": rows, "total_notes": tot_n, "total_errors": tot_e,
                                      "accuracy": res.summary().get("accuracy")}, indent=0))


if __name__ == "__main__":
    main(*sys.argv[1:4])
