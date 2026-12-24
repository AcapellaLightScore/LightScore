"""Free replay of harness-v25's second reading on two-voice staves (arbiter.split_voice_staves).
Takes a run's stored system texts (In the Bleak had no second reading at all, so the stored text is
the first reading) and homr's stored readings, runs arbiter.second_channel without any model call,
and reports how many cells homr now confirms and what the disputes would give: VERDICT=neither keeps
the reading as it is, VERDICT=homr takes homr in every dispute (what a perfect arbiter could reach at
most where homr is right). SPLIT=0 switches the split off (must give no second reading).
Usage (from eval/scan, SCANEVAL_DATA set): uv run python experiments/2026-12-14_bleak/replay_voices.py <run> [piece ...]"""
import collections, glob, json, os, re, sys, tempfile
from pathlib import Path
from types import SimpleNamespace
from scaneval import arbiter, evaluate, scoretext

ROOT = Path(os.environ["SCANEVAL_DATA"])
run = ROOT / "runs" / sys.argv[1]
want = os.environ.get("VERDICT", "neither")
if os.environ.get("SPLIT") == "0":
    arbiter.split_voice_staves = lambda staves, n: staves
tmp = Path(tempfile.mkdtemp(prefix="replay_voices_"))
for W in sorted(glob.glob(str(run / "work" / "*__*"))):
    W = Path(W); pid, kind = W.name.split("__")[:2]
    if len(sys.argv) > 2 and pid not in sys.argv[2:]:
        continue
    L = json.load(open(W / "log.json"))
    asked = []

    def decide(d, png, call, seed="1"):
        asked.append(d); d.verdict = want
    arbiter.decide = decide
    lines = (W / "scoretext.txt").read_text().splitlines()
    head = lines[0]
    part_ids = [p.split("=")[0].strip() for p in head[len("PARTS:"):].split(";")]
    located = [s["staves"] for page in L.get("located") or [] for sheet in page for s in sheet.get("systems", [])]
    units = [SimpleNamespace(label=u["unit"], index=0, staves=located[i] if i < len(located) else None,
                             text=u["text"], first=u["first"],
                             last=u["last"], normal=u.get("normal") or {},
                             image=("image/jpeg", (W / f"{u['unit']}.jpg").read_bytes())) for i, u in enumerate(L["units"])]
    out = tmp / pid / kind
    out.mkdir(parents=True, exist_ok=True)

    def no_call(*a):
        raise RuntimeError("free replay: no model call")
    status = {}
    disputes, _ = arbiter.second_channel(units, part_ids, out, (L.get("overview") or {}).get("key_fifths"), no_call,
                                         workers=1, homr_results=arbiter.read_units(units, W / "homr"),
                                         status=status, check_divided=False)
    body = [ln for u in units for ln in u.text.splitlines() if re.match(r"m\d", ln)]
    m = re.search(r"time=\S+", lines[1].split("|")[0])
    if m and "time=" not in body[0].split("|")[0]:
        h, rest = body[0].split("|", 1); body[0] = f"{h.rstrip()} {m.group()} |{rest}"
    x = out / "replay.musicxml"
    scoretext.to_musicxml(head + "\n" + "\n".join(body) + "\n", x, pitch_mode="written")
    r = evaluate.evaluate_files(ROOT / f"benchmark/gt/{pid}.musicxml", x)
    st = collections.Counter(status.values())
    print(f"{pid:14} {kind:5} cells {sum(st.values()):3}: {dict(st)} | disputes {len(disputes)}, cropped {len(asked)}, "
          f"verdicts {dict(collections.Counter(d.verdict for d in disputes))} | notes {1 - r.counts.note_errors / r.counts.gt_notes:.2%} "
          f"({r.counts.note_errors} errors)", flush=True)
