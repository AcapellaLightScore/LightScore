"""Smaller units: one question per note on which the two readings differ, not per measure.

The measure crops the arbiter saw carry a blue tick above every note and rest (located "positions").
For each note where the readings differ, a narrow window around its tick is cut out (with the
pitch labels of the staff lines from the left edge, enlarged, the note framed in red), and the
question is about that note alone: two positions, described by name and place on the staff ("C4,
on the first ledger line below the staff" or "B3, below the first ledger line below the staff").
A dispute's answer combines its notes (product of the probabilities of each side).

    uv run python experiments/2026-12-16_decision/decide_notes.py crops <set.jsonl> <dir> [--limit N]   # free: write crops to look at
    uv run python experiments/2026-12-16_decision/decide_notes.py ask <set.jsonl> <answers dir> [--limit N] [--dry-run]   # paid, owner
    uv run python experiments/2026-12-16_decision/decide_notes.py score <set.jsonl> <answers dir>   # free

Same OpenRouter route as decide_eval.py (google/gemini-decision-2, Google Vertex only, no data
collection)."""
import argparse, base64, hashlib, json, math, os, random, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import decide_eval as de  # noqa: E402
from scaneval import arbiter, manifest  # noqa: E402

ORD = ["first", "second", "third", "fourth", "fifth", "sixth"]


def ticks(img: np.ndarray) -> list[float]:
    """x of the blue ticks at the top edge (arbiter.crop_png draws them in BGR (200, 0, 0))."""
    top = img[:18]
    cols = np.where(((top[:, :, 0] > 150) & (top[:, :, 1] < 80) & (top[:, :, 2] < 80)).any(axis=0))[0]
    runs = []
    for c in cols:
        if runs and c - runs[-1][-1] <= 2:
            runs[-1].append(c)
        else:
            runs.append([c])
    return [sum(r) / len(r) for r in runs]


def place(n: int, bottom: int) -> str:
    """Where diatonic number n sits on a five-line staff whose bottom line is `bottom`."""
    o = n - bottom
    if 0 <= o <= 8:
        return f"on the {ORD[o // 2]} line from the bottom" if o % 2 == 0 else f"in the {ORD[o // 2]} space from the bottom"
    if o == -1:
        return "in the space just below the bottom line"
    if o == 9:
        return "in the space just above the top line"
    if o < 0:
        k = -o
        return f"on the {ORD[k // 2 - 1]} ledger line below the staff" if k % 2 == 0 else f"just below the {ORD[k // 2 - 1]} ledger line below the staff"
    k = o - 8
    return f"on the {ORD[k // 2 - 1]} ledger line above the staff" if k % 2 == 0 else f"just above the {ORD[k // 2 - 1]} ledger line above the staff"


def describe(ns: list[int], bottom: int) -> str:
    if not ns:
        return "a rest"
    return " and ".join(f"{arbiter._name(n)}, {place(n, bottom)}" for n in ns)


def bottom_line(d: dict) -> int:
    return min(arbiter._num(s, o) for s, o in arbiter.line_pitches(d["clef"], d["octave"]))


def orange_lines(img: np.ndarray) -> list[int]:
    """y of the orange guide lines (arbiter.crop_png draws them in BGR (0, 140, 255))."""
    m = (img[:, :, 2] > 200) & (np.abs(img[:, :, 1].astype(int) - 140) < 50) & (img[:, :, 0] < 90)
    rows = np.where(m.sum(axis=1) > 0.3 * img.shape[1])[0]
    out = []
    for r in rows:
        if out and r - out[-1][-1] <= 2:
            out[-1].append(r)
        else:
            out.append([r])
    return [int(sum(r) / len(r)) for r in out]


def head_x(img: np.ndarray, x: float, reach: float) -> float | None:
    """The centre of the filled notehead nearest to homr's x (within reach): staff lines, stems and
    text thinned away by an opening about half a staff space wide; None if none is found (homr's x
    lies at times on the stem, a notehead width off, so the tick alone does not frame the note)."""
    ys = orange_lines(img)
    sp = (ys[-1] - ys[0]) / 4 if len(ys) == 5 else None
    if not sp:
        return None
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    _, bw = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    k = max(3, int(0.55 * sp))
    bw = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    n, _, stats, cents = cv2.connectedComponentsWithStats(bw)
    best = None
    for j in range(1, n):
        w, h = stats[j, 2], stats[j, 3]
        cx, cy = cents[j]
        if 0.7 * sp <= w <= 2.2 * sp and 0.5 * sp <= h <= 1.6 * sp and abs(cx - x) <= reach \
                and ys[0] - 5 * sp <= cy <= ys[-1] + 5 * sp:
            if best is None or abs(cx - x) < abs(best - x):
                best = cx
    return best


def note_crop(img: np.ndarray, xs: list[float], i: int) -> bytes:
    gaps0 = [abs(xs[i] - xs[j]) for j in (i - 1, i + 1) if 0 <= j < len(xs)]
    x = head_x(img, xs[i], 0.5 * min(gaps0) if gaps0 else 60)
    if x is None:  # no filled notehead found near homr's x (half notes, crowded spots): not asked
        return None
    gaps = [abs(x - xs[j]) for j in (i - 1, i + 1) if 0 <= j < len(xs)]
    hw = int(max(70, 0.9 * min(gaps))) if gaps else 90
    a, b = max(0, int(x - hw)), min(img.shape[1], int(x + hw))
    win = img[:, a:b].copy()
    cx = int(x - a)
    fw = int(max(22, 0.35 * min(gaps))) if gaps else 30  # the frame: around the notehead found
    cv2.rectangle(win, (max(0, cx - fw), 20), (min(win.shape[1] - 1, cx + fw), win.shape[0] - 2), (0, 0, 230), 2)
    labels = img[:, :48]
    gap = np.full((img.shape[0], 12, 3), 255, np.uint8)
    out = np.hstack([labels, gap, win])
    z = 700 / out.shape[0]  # crops come at different zooms: the same height for every question
    out = cv2.resize(out, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC)
    ok, buf = cv2.imencode(".png", out)
    return buf.tobytes()


SINCE = "2026-12-13_v20"  # older runs labelled treble8 staves an octave too low in their crops


def items(path: str, since: str = SINCE) -> list[dict]:
    """One item per differing note of every labelled dispute whose crop has one tick per event."""
    out = []
    for r in de.labelled(path):
        if r["run"] < since:
            continue
        d = r["dispute"]
        if d["extra"].get("located") != "positions" or not d["extra"].get("guides", True):
            continue
        img = cv2.imread(str(manifest.ROOT / r["crop"]))
        xs = ticks(img)
        if len(xs) != len(d["durs"]):
            continue
        flip = random.Random(f"1-{d['unit']}-{d['measure']}-{d['part']}").random() < 0.5
        bottom = bottom_line(d)
        far = [n for row in r["diff"] for n in row["llm"] + row["homr"] if not -8 <= n - bottom <= 16]
        if far:  # more than four ledger lines off: the staff frame does not fit (octave), not asked
            continue
        for row in r["diff"]:
            i = row["i"]
            first, second = (row["homr"], row["llm"]) if flip else (row["llm"], row["homr"])
            png = note_crop(img, xs, i)
            if png is None:
                continue
            k = hashlib.sha256(png + json.dumps([first, second]).encode()).hexdigest()[:16]
            out.append({"key": k, "r": r, "i": i, "png": png, "which": {"1": "homr" if flip else "llm", "2": "llm" if flip else "homr"},
                        "criteria": {"1": describe(first, bottom), "2": describe(second, bottom),
                                     "neither": "Neither: the note sits somewhere else"}})
    return out


TEXT = ("The image shows a short piece of one staff ({clef}) from a choir score, enlarged. At the left, the "
        "pitch of each of the five staff lines is written next to it (as sung); thin orange lines lie on the "
        "staff lines. The note in question is framed in red. Look at its notehead: does it sit on a line or in "
        "a space, and which one? Count ledger lines carefully.")


def body(it: dict) -> dict:
    clef = arbiter._CLEF[it["r"]["dispute"]["clef"]]
    png = base64.b64encode(it["png"]).decode()
    return {"model": de.OPENROUTER_MODEL, "provider": de.OPENROUTER_ROUTING,
            "state": [TEXT.format(clef=clef), {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{png}"}}],
            "questions": {"pick": {"type": "choice", "instructions": "Where is the framed notehead?",
                                   "criteria": it["criteria"]}}}


def cmd_crops(a) -> None:
    out = Path(a.answers)
    out.mkdir(parents=True, exist_ok=True)
    its = items(a.set)
    print(f"{len(its)} note questions from {len({id(x['r']) for x in its})} disputes")
    for it in its[:a.limit or 20]:
        r = it["r"]
        (out / f"{r['piece']}_{r['input']}_{r['unit']}_m{r['measure']}_{r['part']}_n{it['i']}.png").write_bytes(it["png"])
        print(f"  m{r['measure']} {r['part']} note {it['i']}: 1 = {it['criteria']['1']} | 2 = {it['criteria']['2']} | right: {r['label']} = {[k for k, v in it['which'].items() if v == r['label']][0]}")


def cmd_ask(a) -> None:
    out = Path(a.answers)
    its, seen = [], set()
    for it in items(a.set):
        if it["key"] not in seen and not (out / f"{it['key']}.json").exists():
            seen.add(it["key"])
            its.append(it)
    its = its[:a.limit] if a.limit else its
    print(f"{len(its)} note questions to ask")
    if a.dry_run:
        return
    api_key = os.environ.get("OPENROUTER_API_KEY") or sys.exit("OPENROUTER_API_KEY is not set")
    out.mkdir(parents=True, exist_ok=True)

    def one(it):
        try:
            res = de.post(body(it), api_key, "openrouter")
        except Exception as e:  # noqa: BLE001
            return f"m{it['r']['measure']} {it['r']['part']}: {e!r}"[:200]
        if not de.probs(res):
            return f"no probabilities: {json.dumps(res)[:300]}"
        (out / f"{it['key']}.json").write_text(json.dumps({"key": it["key"], "response": res}))
        return None

    with ThreadPoolExecutor(a.parallel) as ex:
        fails = [f for f in ex.map(one, its) if f]
    print(f"asked {len(its) - len(fails)}, failed {len(fails)}", *fails[:5], sep="\n  ")


def cmd_score(a) -> None:
    out = Path(a.answers)
    by = {}
    tok = cost = 0
    notes_right = notes = 0
    for it in items(a.set):
        f = out / f"{it['key']}.json"
        if not f.exists():
            continue
        resp = json.loads(f.read_text())["response"]
        p = de.probs(resp)
        u = resp.get("usage") or {}
        tok += u.get("input_tokens") or 0
        cost += u.get("cost") or 0
        side = {v: p.get(k, 0) for k, v in it["which"].items()}
        notes += 1
        notes_right += side[it["r"]["label"]] > side["homr" if it["r"]["label"] == "llm" else "llm"]
        d = by.setdefault(id(it["r"]), {"r": it["r"], "llm": 0.0, "homr": 0.0, "n": 0, "conf": 1.0})
        for s in ("llm", "homr"):
            d[s] += math.log(max(side[s], 1e-6))
        d["n"] += 1
    full = [d for d in by.values() if d["n"] == len(d["r"]["diff"])]
    if not full:
        sys.exit("no complete dispute answered yet")
    right = sum((d["llm"] > d["homr"]) == (d["r"]["label"] == "llm") for d in full)
    dec = [d for d in full if d["r"]["verdict"] in ("llm", "homr")]
    arb = sum(d["r"]["verdict"] == d["r"]["label"] for d in dec)
    print(f"notes: {notes} asked, decision model right {notes_right} ({notes_right / notes:.1%})")
    print(f"disputes complete: {len(full)}, decision model right {right} ({right / len(full):.1%}); "
          f"arbiter {arb}/{len(dec)} ({arb / max(1, len(dec)):.1%}); always homr {sum(d['r']['label'] == 'homr' for d in full) / len(full):.1%}")
    print("  calibration (probability of the chosen side, per dispute -> share right):")
    for d in full:
        a_, b_ = math.exp(d["llm"]), math.exp(d["homr"])
        d["p"] = max(a_, b_) / (a_ + b_)
        d["ok"] = (d["llm"] > d["homr"]) == (d["r"]["label"] == "llm")
    for lo, hi in ((0, .6), (.6, .8), (.8, .9), (.9, .97), (.97, .995), (.995, 1.01)):
        b = [d for d in full if lo <= d["p"] < hi]
        if b:
            print(f"    {lo:.3f}-{min(hi, 1):.3f}: {len(b):4} disputes, right {sum(d['ok'] for d in b) / len(b):.1%}")
    wrong_arb = [d for d in dec if d["r"]["verdict"] != d["r"]["label"]]
    print(f"  on the arbiter's {len(wrong_arb)} wrong verdicts the decision model is right on {sum(d['ok'] for d in wrong_arb)}")
    print(f"  input tokens {tok} ({tok / max(1, notes):.0f} per note), billed {cost:.3f} $")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("crops", "ask", "score"):
        s = sub.add_parser(name)
        s.add_argument("set")
        s.add_argument("answers")
        s.add_argument("--limit", type=int)
        if name == "ask":
            s.add_argument("--parallel", type=int, default=8)
            s.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    {"crops": cmd_crops, "ask": cmd_ask, "score": cmd_score}[a.cmd](a)


if __name__ == "__main__":
    main()
