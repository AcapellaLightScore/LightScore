"""Free replay of the sign disputes (arbiter.sign_differences) on stored runs: per piece the note errors with
sign disputes off and with every sign dispute decided for homr (ORACLE=homr, the most homr could give).
Usage (from eval/scan, SCANEVAL_DATA set): uv run python experiments/2026-12-17_accidentals/replay_signs.py <run> ..."""
import collections, json, os, re, sys, tempfile
from pathlib import Path
from types import SimpleNamespace
from scaneval import arbiter, evaluate, scoretext
ROOT = Path(os.environ["SCANEVAL_DATA"])
arbiter.take_unchecked = lambda ds: None
info = []
def decide(d, png, call, seed="1", notes=None):
    if d.extra.get("signs"):
        qs = arbiter.sign_questions(d, png)
        info.append((d, qs))
        d.verdict = os.environ.get("ORACLE", "homr")
        if os.environ.get("NEED_Q") and not qs: d.verdict = "neither"
    else:
        d.verdict = "llm"
    return []
arbiter.decide = decide
tmp = Path(tempfile.mkdtemp(prefix="replay_signs_"))
def score(W, units, head, lines, pid):
    body = [ln for u in units for ln in u.text.splitlines() if re.match(r"m\d", ln)]
    m = re.search(r"time=\S+", lines[1].split("|")[0])
    if m and "time=" not in body[0].split("|")[0]:
        h, rest = body[0].split("|", 1); body[0] = f"{h.rstrip()} {m.group()} |{rest}"
    x = tmp / f"{W.name}.musicxml"
    scoretext.to_musicxml(head + "\n" + "\n".join(body) + "\n", x, pitch_mode="written")
    return evaluate.evaluate_files(ROOT / f"benchmark/gt/{pid}.musicxml", x).counts.note_errors
tot = collections.Counter()
for run in sys.argv[1:]:
    for W in sorted((ROOT / "runs" / run / "work").glob("*__*__*")):
        pid, kind = W.name.split("__")[:2]
        if pid == "in-the-bleak": continue
        L = json.load(open(W / "log.json"))
        lines = (W / "scoretext.txt").read_text().splitlines()
        head = lines[0]
        part_ids = [p.split("=")[0].strip() for p in head[len("PARTS:"):].split(";")]
        located = [s["staves"] for page in L.get("located") or [] for sheet in page for s in sheet.get("systems", [])]
        res = {}
        for mode in ("0", "1"):
            os.environ["ARBITER_SIGNS"] = mode
            units = [SimpleNamespace(label=u["unit"], index=0, staves=located[i] if i < len(located) else None,
                                     text=u["text"], first=u["first"], last=u["last"], normal=u.get("normal") or {},
                                     image=("image/jpeg", (W / f"{u['unit']}.jpg").read_bytes())) for i, u in enumerate(L["units"])]
            out = tmp / pid / kind / mode; out.mkdir(parents=True, exist_ok=True)
            n0 = len(info)
            try:
                ds, _ = arbiter.second_channel(units, part_ids, out, (L.get("overview") or {}).get("key_fifths"), lambda *a: None,
                                               workers=1, homr_results=arbiter.read_units(units, W / "homr"), status={}, check_divided=False)
            except Exception as e:
                print("fail", pid, kind, repr(e)[:120]); break
            res[mode] = score(W, units, head, lines, pid)
            sd = [d for d in ds if d.extra.get("signs")]
            if mode == "1":
                asked = sum(1 for d, q in info[n0:] if q)
                tot["disputes"] += len(sd); tot["askable"] += asked; tot["questions"] += sum(len(q) for d, q in info[n0:] if q)
                tot["nocrop"] += sum(1 for d in sd if d.verdict == "nocrop")
        if len(res) == 2:
            tot["delta"] += res["1"] - res["0"]
            if sd or res["1"] != res["0"]:
                print(f"{run[:16]} {pid:20} {kind:5} sign disputes {len(sd):2} (askable {asked}) errors {res['0']} -> {res['1']} ({res['1']-res['0']:+d})"
                      f"  {[ (d.measure, d.part) for d in sd][:6]}", flush=True)
print(dict(tot))
