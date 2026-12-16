"""The arbiter itself on the stored disputes: another model, and/or one question per note.

Two ways to ask, both on the disputes of runs since v20 (older crops labelled treble8 staves an
octave too low):
  measure  the harness's own arbiter question (arbiter.prompt, arbiter.decide, same option order)
           on the stored measure crop: what the harness would get with this model.
  note     one question per differing note on the narrow crop of decide_notes.py (notehead framed,
           staff-line labels at the left), the same JSON answer {"choice": "1" | "2" | "neither"}.
           A dispute is decided when its notes agree (every note answered for the same side); a
           split or a "neither" leaves it undecided, as the harness leaves a "neither" verdict.

    uv run python experiments/2026-12-16_decision/arbiter_eval.py ask <set.jsonl> <answers dir> --mode measure|note \\
        --model openai:gpt-6.1-terra [--effort low] [--limit N] [--dry-run]     # paid, owner
    uv run python experiments/2026-12-16_decision/arbiter_eval.py score <set.jsonl> <answers dir>   # free, every model and mode found

The harness calls the arbiter with effort low and 4000 output tokens; the same here by default.
Answers are stored per question under <answers dir>/<model>-<effort>/<mode>/<hash>.json, so a second
ask only asks what is missing. OpenAI calls go with store=False (llm.py)."""
import argparse, hashlib, json, random, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import fields
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import decide_eval as de  # noqa: E402
import decide_notes as dn  # noqa: E402
from scaneval import arbiter, llm, manifest  # noqa: E402

SINCE = dn.SINCE
NOTE_TEXT = ("The image shows a short piece of one staff ({clef}) from a choir score, enlarged. At the left, the "
             "pitch of each of the five staff lines is written next to it (as sung); thin orange lines lie on the "
             "staff lines. One note is framed in red. Two transcriptions differ on this note:\n"
             "1: {one}\n2: {two}\n"
             "Look at the framed notehead: does it sit on a line or in a space, and which one? Count ledger lines "
             "carefully. Then decide which transcription matches the image. "
             'Reply with JSON only: {{"choice": "1" | "2" | "neither"}}')


def dispute(r: dict) -> arbiter.Dispute:
    names = {f.name for f in fields(arbiter.Dispute)}
    d = arbiter.Dispute(**{k: v for k, v in r["dispute"].items() if k in names})
    d.verdict, d.raw, d.cost = "", "", 0.0
    return d


def measure_questions(path: str) -> list[dict]:
    """One per labelled dispute since v20 with a crop: (system, png, user, which)."""
    out = []
    for r in de.labelled(path):
        if r["run"] < SINCE:
            continue
        d = dispute(r)
        # the same option order as arbiter.decide (seed "1")
        flip = random.Random(f"1-{d.unit}-{d.measure}-{d.part}").random() < 0.5
        first, second = (d.homr, d.llm) if flip else (d.llm, d.homr)
        out.append({"r": r, "system": arbiter.SYSTEM, "user": arbiter.prompt(d, first, second),
                    "png": (manifest.ROOT / r["crop"]).read_bytes(),
                    "which": {"1": "homr" if flip else "llm", "2": "llm" if flip else "homr"}})
    return out


def note_questions(path: str) -> list[dict]:
    out = []
    for it in dn.items(path):
        clef = arbiter._CLEF[it["r"]["dispute"]["clef"]]
        out.append({"r": it["r"], "i": it["i"], "system": arbiter.SYSTEM, "png": it["png"], "which": it["which"],
                    "user": NOTE_TEXT.format(clef=clef, one=it["criteria"]["1"], two=it["criteria"]["2"])})
    return out


def rid(r: dict) -> tuple:
    """A dispute's identity across separate loads of the set."""
    return (r["run"], r["job"], r["unit"], r["measure"], r["part"])


def qkey(q: dict, model: str, effort: str) -> str:
    return hashlib.sha256(q["png"] + json.dumps([q["system"], q["user"], model, effort]).encode()).hexdigest()[:16]


def choice(text: str) -> str:
    m = re.search(r'"choice"\s*:\s*"?(1|2|neither)', text or "")
    return m.group(1) if m else "neither"


def cmd_ask(a, complete=llm.complete) -> None:
    provider, model = a.model.split(":", 1)
    out = Path(a.answers) / f"{model}-{a.effort}" / a.mode
    qs = (measure_questions if a.mode == "measure" else note_questions)(a.set)
    todo, seen = [], set()
    for q in qs:
        k = qkey(q, model, a.effort)
        if k not in seen and not (out / f"{k}.json").exists():
            seen.add(k)
            todo.append((k, q))
    todo = todo[:a.limit] if a.limit else todo
    print(f"{len(qs)} {a.mode} questions, {len(todo)} to ask ({provider}:{model}, effort {a.effort})")
    if a.dry_run or not todo:
        return
    out.mkdir(parents=True, exist_ok=True)

    def one(job):
        k, q = job
        t = time.time()
        try:
            res = complete(provider, model, q["system"], [("image/png", q["png"])], q["user"], effort=a.effort,
                           max_tokens=a.max_tokens)
        except Exception as e:  # noqa: BLE001
            return f"{q['r']['piece']} m{q['r']['measure']} {q['r']['part']}: {e!r}"[:200], 0.0
        (out / f"{k}.json").write_text(json.dumps({
            "key": k, "text": res.text, "model": res.model, "input_tokens": res.input_tokens,
            "output_tokens": res.output_tokens, "reasoning_tokens": res.meta.get("reasoning_tokens"),
            "cost_usd": res.cost_usd, "seconds": round(time.time() - t, 1)}))
        return None, res.cost_usd

    with ThreadPoolExecutor(a.parallel) as ex:
        done = list(ex.map(one, todo))
    fails = [f for f, _ in done if f]
    print(f"asked {len(todo) - len(fails)}, failed {len(fails)}, cost {sum(c for _, c in done):.3f} $",
          *fails[:5], sep="\n  ")


def verdicts(a, model_dir: Path, mode: str) -> tuple[dict, dict]:
    """rid(row) -> verdict ("llm"/"homr"/"neither") for every dispute fully answered; plus totals."""
    model, effort = model_dir.name.rsplit("-", 1)
    qs = (measure_questions if mode == "measure" else note_questions)(a.set)
    by, tot = {}, {"cost": 0.0, "in": 0, "out": 0, "sec": 0.0, "n": 0}
    counted = set()
    for q in qs:
        k = qkey(q, model, effort)
        f = model_dir / mode / f"{k}.json"
        if not f.exists():
            continue
        ans = json.loads(f.read_text())
        if k not in counted:
            counted.add(k)
            tot["cost"] += ans.get("cost_usd") or 0
            tot["in"] += ans.get("input_tokens") or 0
            tot["out"] += ans.get("output_tokens") or 0
            tot["sec"] += ans.get("seconds") or 0
            tot["n"] += 1
        v = q["which"].get(choice(ans["text"]), "neither")
        by.setdefault(rid(q["r"]), {"r": q["r"], "v": []})["v"].append(v)
    out = {}
    for i, d in by.items():
        need = 1 if mode == "measure" else len(d["r"]["diff"])
        if len(d["v"]) == need:
            s = set(d["v"])
            out[i] = (d["r"], s.pop() if len(s) == 1 else "neither")
    return out, tot


def cmd_score(a) -> None:
    root = Path(a.answers)
    rows = [r for r in de.labelled(a.set) if r["run"] >= SINCE]
    stored = {rid(r): r for r in rows}
    found = {}
    for model_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        for mode in ("measure", "note"):
            if (model_dir / mode).is_dir():
                found[f"{model_dir.name} {mode}"] = verdicts(a, model_dir, mode)
    if not found:
        sys.exit("no answers found")
    # the comparison set: disputes every model/mode found has answered
    common = set(stored)
    for v, _ in found.values():
        common &= set(v)

    def line(name, get):
        right = wrong = und = 0
        for i in common:
            v, lab = get(i), stored[i]["label"]
            if v not in ("llm", "homr"):
                und += 1
            elif v == lab:
                right += 1
            else:
                wrong += 1
        dec = right + wrong
        print(f"  {name:34} right {right:4}  wrong {wrong:3}  undecided {und:3}  "
              f"right where decided {right / max(1, dec):6.1%}  right overall {right / max(1, len(common)):6.1%}")

    print(f"{len(common)} disputes answered by every model/mode found (runs since v20; repeated spots across runs count each time)")
    line("stored harness verdict (Terra low)", lambda i: stored[i]["verdict"])
    line("always homr", lambda i: "homr")
    for name, (v, tot) in found.items():
        line(name, lambda i, v=v: v[i][1])
    for name, (v, _) in found.items():  # each on everything it answered, not only the common set
        dec = [i for i in v if v[i][1] in ("llm", "homr")]
        print(f"  ({name} alone: {len(v)} disputes, right {sum(v[i][1] == stored[i]['label'] for i in v)}, "
              f"decided {len(dec)})")
    print("cost and time per question asked:")
    for name, (_, tot) in found.items():
        n = max(1, tot["n"])
        print(f"  {name:34} {tot['n']:4} questions, {tot['cost']:.3f} $ ({100 * tot['cost'] / n:.3f} ct each), "
              f"{tot['in'] / n:.0f} in / {tot['out'] / n:.0f} out tokens, {tot['sec'] / n:.1f} s")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("ask")
    s.add_argument("set")
    s.add_argument("answers")
    s.add_argument("--mode", choices=["measure", "note"], required=True)
    s.add_argument("--model", required=True, help="provider:model, e.g. openai:gpt-6.2-sol")
    s.add_argument("--effort", default="low")
    s.add_argument("--max-tokens", type=int, default=4000)
    s.add_argument("--limit", type=int)
    s.add_argument("--parallel", type=int, default=8)
    s.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("score")
    s.add_argument("set")
    s.add_argument("answers")
    a = ap.parse_args(argv)
    {"ask": cmd_ask, "score": cmd_score}[a.cmd](a)


if __name__ == "__main__":
    main()
