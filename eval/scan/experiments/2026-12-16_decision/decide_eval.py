"""Can a decision model (Gemini Decision 2) settle the arbiter's disputes, with a probability?

Input: the labelled set from build_set.py (one JSON line per dispute: the two readings, the crop the
arbiter saw, the arbiter's verdict, the right answer from the GT). Every dispute with a crop becomes
one request: the crop, the arbiter's description of it, and a choice question with the options
"1" / "2" (the two readings, order drawn per dispute as the arbiter does) and "neither". Answers are
stored per dispute (resumable; a stored answer is not asked again).

    # free: how many questions, nothing sent
    uv run python experiments/2026-12-16_decision/decide_eval.py ask <set.jsonl> <answers dir> --dry-run
    # paid, owner only. Default via OpenRouter (OPENROUTER_API_KEY; Google Vertex only, data_collection
    # "deny"); --provider google needs GEMINI_API_KEY of a PAID project (free tier: Google may use the input)
    uv run python experiments/2026-12-16_decision/decide_eval.py ask <set.jsonl> <answers dir> [--limit N]
    # free: accuracy, calibration, comparison with the arbiter
    uv run python experiments/2026-12-16_decision/decide_eval.py score <set.jsonl> <answers dir>

API: POST https://generativelanguage.googleapis.com/v1beta/decisions (aistudio.google.com/docs/decisions-api,
read 2026-12-16). Same disputes asked in several runs are asked once (same crop and readings)."""
import argparse, base64, hashlib, json, os, random, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from scaneval import arbiter, manifest

URL = "https://generativelanguage.googleapis.com/v1beta/decisions"
MODEL = "gemini-decision-2"
OPENROUTER_URL = "https://openrouter.ai/api/v1/decisions"
OPENROUTER_MODEL = "google/gemini-decision-2"
# OpenRouter: only Google Vertex, no fallback, only providers that do not collect data
# (openrouter.ai/docs/guides/routing/provider-selection, read 2026-12-16)
OPENROUTER_ROUTING = {"order": ["google-vertex"], "allow_fallbacks": False, "data_collection": "deny"}


def question(r: dict) -> tuple[str, dict, dict]:
    """(context text, criteria, which option is which reading)."""
    d = SimpleNamespace(**r["dispute"])
    flip = random.Random(f"1-{d.unit}-{d.measure}-{d.part}").random() < 0.5
    first, second = (d.homr, d.llm) if flip else (d.llm, d.homr)
    text = arbiter.prompt(d, first, second).split("Look at each notehead")[0]
    text += "Look at each notehead: does it sit on a line or in a space, and which one?"
    criteria = {"1": "Transcription 1 matches the image: " + arbiter._fmt(first, d.durs),
                "2": "Transcription 2 matches the image: " + arbiter._fmt(second, d.durs),
                "neither": "Neither transcription matches the image"}
    return text, criteria, {"1": "homr" if flip else "llm", "2": "llm" if flip else "homr"}


def key(r: dict) -> str:
    d = r["dispute"]
    png = (manifest.ROOT / r["crop"]).read_bytes()
    return hashlib.sha256(png + json.dumps([d["llm"], d["homr"], d["durs"], MODEL]).encode()).hexdigest()[:16]


def body(r: dict, resolution: str, provider: str = "openrouter", detail: str | None = None) -> dict:
    text, criteria, _ = question(r)
    png = base64.b64encode((manifest.ROOT / r["crop"]).read_bytes()).decode()
    q = {"pick": {"type": "choice", "instructions": "Which transcription matches the image?", "criteria": criteria}}
    if provider == "openrouter":
        return {"model": OPENROUTER_MODEL, "provider": OPENROUTER_ROUTING, "questions": q,
                "state": [text, {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{png}",
                                                                     **({"detail": detail} if detail else {})}}]}
    return {"model": MODEL,
            "input": [{"type": "text", "text": text},
                      {"type": "image", "data": png, "mime_type": "image/png", "resolution": resolution}],
            "questions": {"pick": {"type": "choice", "instructions": "Which transcription matches the image?",
                                   "criteria": criteria}}}


def post(payload: dict, api_key: str, provider: str = "openrouter") -> dict:
    url, auth = ((OPENROUTER_URL, {"Authorization": f"Bearer {api_key}"}) if provider == "openrouter" else
                 (URL, {"x-goog-api-key": api_key}))
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={**auth, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read())


def labelled(path: str) -> list[dict]:
    return [r for r in map(json.loads, open(path)) if r["label"] in ("llm", "homr") and r["crop"]]


def ask(a, send=post) -> None:
    rows, out = labelled(a.set), Path(a.answers)
    todo, seen = [], set()
    for r in rows:
        k = key(r)
        if k not in seen and not (out / f"{k}.json").exists():
            seen.add(k)
            todo.append((k, r))
    todo = todo[:a.limit] if a.limit else todo
    print(f"{len(rows)} labelled disputes with a crop, {len(todo)} questions to ask")
    if a.dry_run:
        return
    var = "OPENROUTER_API_KEY" if a.provider == "openrouter" else "GEMINI_API_KEY"
    api_key = os.environ.get(var) or sys.exit(f"{var} is not set")
    out.mkdir(parents=True, exist_ok=True)

    def one(item):
        k, r = item
        try:
            res = send(body(r, a.resolution, a.provider, a.detail), api_key, a.provider)
        except Exception as e:  # noqa: BLE001 - one failed question is reported, the rest go on
            return f"{r['job'][:30]} m{r['measure']} {r['part']}: {e!r}"[:200]
        if not probs(res):  # an error, a refusal or another shape: shown, not stored (asked again next time)
            return f"{r['job'][:30]} m{r['measure']} {r['part']}: no probabilities: {json.dumps(res)[:300]}"
        (out / f"{k}.json").write_text(json.dumps({"key": k, "response": res}))
        return None

    with ThreadPoolExecutor(a.parallel) as ex:
        fails = [f for f in ex.map(one, todo) if f]
    print(f"asked {len(todo) - len(fails)}, failed {len(fails)}", *fails[:5], sep="\n  ")
    if fails and len(fails) == len(todo):
        sys.exit("every question failed: check the first message above")


def probs(resp: dict) -> dict:
    ans = (resp.get("answers") or {}).get("pick") or {}
    return ans.get("probabilities") or {}


def score(a) -> None:
    rows, out = labelled(a.set), Path(a.answers)
    seen, res = set(), []
    for r in rows:
        k = key(r)
        f = out / f"{k}.json"
        if k in seen or not f.exists():
            continue
        seen.add(k)
        resp = json.loads(f.read_text())["response"]
        p = probs(resp)
        _, _, which = question(r)
        p_right = sum(v for o, v in p.items() if which.get(o) == r["label"])
        p_wrong = sum(v for o, v in p.items() if o in which and which[o] != r["label"])
        pick = max(p, key=p.get) if p else None
        u = resp.get("usage") or {}
        res.append({"r": r, "p_right": p_right, "p_wrong": p_wrong, "pick": which.get(pick, pick),
                    "tokens": u.get("total_input_tokens") or u.get("input_tokens") or 0, "cost": u.get("cost") or 0})
    if not res:
        sys.exit("no answers stored yet")
    n = len(res)
    dm = sum(x["pick"] == x["r"]["label"] for x in res)
    decided = [x for x in res if x["r"]["verdict"] in ("llm", "homr")]
    arb = sum(x["r"]["verdict"] == x["r"]["label"] for x in decided)
    print(f"{n} questions: decision model right {dm} ({dm / n:.1%}); arbiter right {arb}/{len(decided)} "
          f"({arb / max(1, len(decided)):.1%}) of those it decided; always homr "
          f"{sum(x['r']['label'] == 'homr' for x in res) / n:.1%}")
    both = [x for x in decided]
    print(f"  on the arbiter's {len(decided) - arb} wrong verdicts the decision model is right on "
          f"{sum(x['pick'] == x['r']['label'] for x in both if x['r']['verdict'] != x['r']['label'])}; "
          f"on its {arb} right ones wrong on {sum(x['pick'] != x['r']['label'] for x in both if x['r']['verdict'] == x['r']['label'])}")
    print("  calibration (probability of the chosen option -> share right):")
    for lo, hi in ((0, .6), (.6, .8), (.8, .9), (.9, .97), (.97, 1.01)):
        b = [x for x in res if lo <= max(x["p_right"], x["p_wrong"]) < hi]
        if b:
            print(f"    {lo:.2f}-{min(hi, 1):.2f}: {len(b):4} questions, right {sum(x['pick'] == x['r']['label'] for x in b) / len(b):.1%}")
    for inp in ("pdf", "photo"):
        b = [x for x in res if x["r"]["input"] == inp]
        if b:
            print(f"  {inp}: {len(b)} questions, right {sum(x['pick'] == x['r']['label'] for x in b) / len(b):.1%}")
    tok = sum(x["tokens"] for x in res)
    cost = sum(x["cost"] for x in res)
    print(f"  input tokens {tok} ({tok / n:.0f} per question), about {tok * 0.10 / 1e6:.3f} $"
          + (f" (billed {cost:.3f} $)" if cost else ""))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("ask", "score"):
        s = sub.add_parser(name)
        s.add_argument("set")
        s.add_argument("answers")
        if name == "ask":
            s.add_argument("--limit", type=int)
            s.add_argument("--parallel", type=int, default=8)
            s.add_argument("--resolution", default="high", choices=["low", "medium", "high", "ultra_high"])
            s.add_argument("--dry-run", action="store_true")
            s.add_argument("--provider", default="openrouter", choices=["openrouter", "google"])
            s.add_argument("--detail", choices=["low", "high", "auto"],
                           help="OpenRouter: image detail hint (OpenAI-style); whether Gemini honours it shows in the tokens")
    a = ap.parse_args(argv)
    (ask if a.cmd == "ask" else score)(a)


if __name__ == "__main__":
    main()
