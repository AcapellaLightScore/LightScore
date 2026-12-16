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

# the crop helpers live in scaneval.arbiter since arbiter-v2 (the harness asks per note too)
ticks, place, describe, orange_lines, head_x, note_crop = (arbiter.crop_ticks, arbiter.place, arbiter.describe,
                                                           arbiter.guide_lines, arbiter.head_x, arbiter.note_crop)


def bottom_line(d: dict) -> int:
    return arbiter.bottom_line(d["clef"], d["octave"])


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
