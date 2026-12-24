"""Replay the harness's +homr step (scaneval.arbiter.second_channel) on stored readings: unit texts are
cut from the stored MusicXML by the located measure ranges, unit images are the stored crops.
Output goes to the scratchpad (the project folder is synced and must not fill up)."""
import sys, re, glob, json
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, "<SCANEVAL_DATA>/experiments/2026-12-11_homr")
import music21 as m21
from scaneval import scoretext, evaluate, arbiter, llm
from run_units import UNITS
ROOT = Path("<SCANEVAL_DATA>")
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "<SCRATCH>/replay")
WORK = {"butterfly": ROOT / "runs/2026-12-10_photos-b/work/butterfly__photo",
        "i-sing-you-sing": Path(glob.glob(str(ROOT / "runs/2026-12-10_isys-v6/work/*"))[0])}
RUNS = {"butterfly": sorted(glob.glob(str(ROOT / "runs/2026-12-10_photos-*/butterfly__photo__*.musicxml"))),
        "i-sing-you-sing": ["<SCRATCH>/isys_v7.musicxml"]}


def call(system, images, user):
    return llm.complete("openai", "gpt-6.1-terra", system, images, user, effort="low", max_tokens=4000)


import os
if os.environ.get("REPLAY_RUN"):  # replay one harness run on its own crops and homr readings
    w = Path(glob.glob(os.environ["REPLAY_RUN"] + "/work/*")[0])
    _pid = os.environ.get("REPLAY_PIECE", "butterfly")
    WORK = {_pid: w}
    RUNS = {_pid: glob.glob(os.environ["REPLAY_RUN"] + "/*.musicxml")}
    HOMR = w / "homr"
    if _pid not in UNITS:  # unit table from the run's own log
        _log = json.load(open(w / "log.json"))
        _f = [int(re.match(r"m(\d+)", [l for l in x["text"].splitlines() if re.match(r"m\d", l)][0]).group(1))
              for x in _log["units"]]
        _last = max(int(m_) for x in _log["units"] for m_ in re.findall(r"^m(\d+)", x["text"], re.M))
        UNITS[_pid] = ([x["unit"] for x in _log["units"]], _f, _last, 5, 0, None)
else:
    HOMR = None
tot = 0.0
for pid, runs in RUNS.items():
    labels, firsts, last, n, key, _ = UNITS[pid]
    for run in runs:
        txt = scoretext.from_score(m21.converter.parse(run), pitch_mode="written")
        head = txt.splitlines()[0]
        lines = [l for l in txt.splitlines() if re.match(r"m\d", l)]
        part_ids = [p.split("=")[0].strip() for p in head[len("PARTS:"):].split(";")]
        units = []
        for lab, f, nx in zip(labels, firsts, firsts[1:] + [last + 1]):
            sel = [l for l in lines if f <= int(re.match(r"m(\d+)", l).group(1)) < nx]
            units.append(SimpleNamespace(label=lab, index=0, staves=n, text="\n".join(sel),
                                         image=("image/jpeg", (WORK[pid] / f"{lab}.jpg").read_bytes())))
        tag = (Path(run).parent.name[-8:] + ("W" if "warp" in run else "")).replace("/", "_")
        wd = OUT / f"{pid}_{tag}"
        hr = arbiter.read_units(units, HOMR or ROOT / f"runs/2026-12-11_homr/replay/{pid}_homr")
        disputes, res = arbiter.second_channel(units, part_ids, wd, key, call, homr_results=hr)
        lines2 = [l for u in units for l in u.text.splitlines()]
        rest = [l for l in lines if int(re.match(r"m(\d+)", l).group(1)) > last]
        out = wd / "replay.musicxml"
        scoretext.to_musicxml(head + "\n" + "\n".join(lines2 + rest), out, pitch_mode="written")
        gt = ROOT / f"benchmark/gt/{pid}.musicxml"
        b = evaluate.evaluate_files(gt, run).summary()["note_accuracy"]
        a = evaluate.evaluate_files(gt, out).summary()["note_accuracy"]
        s = arbiter.summary(disputes); tot += s["cost_usd"]
        print(f"{pid[:9]:9} {tag:10} {b:.4f} -> {a:.4f}  disputes {s['disputes']} homr {s.get('homr',0)} llm {s.get('llm',0)} "
              f"neither {s.get('neither',0)} nocrop {s.get('nocrop',0)}  ${s['cost_usd']:.3f}")
print(f"total ${tot:.3f}")
