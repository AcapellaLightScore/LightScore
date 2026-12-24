import sys, json, glob, collections, tempfile
sys.path.insert(0, "<SCANEVAL_DATA>/experiments/2026-12-11_homr")
sys.path.insert(0, "<SCANEVAL_DATA>/experiments/2026-12-11_arbiter")
import combine as C, music21 as m21
from scaneval import scoretext, evaluate
from disputes import RUNS
ROOT = "<SCANEVAL_DATA>"; X = f"{ROOT}/experiments/2026-12-11_arbiter"
TAG = {"photos-a": "a", "photos-b": "b"}


def tag_of(run):
    return ("a" if "photos-a" in run else "b" if "photos-b" in run else "v7") + ("W" if "warp" in run else "")


def apply(run, pid, picks):
    """Terra reading with homr's pitches in cells where the arbiter picked B."""
    tt = scoretext.from_score(m21.converter.parse(run)); th, trow = C.table(tt)
    _, hrow = C.table(open(f"{ROOT}/runs/2026-12-11_homr/{pid}__homr-units_absolute.txt").read())
    out = [th]
    for n in sorted(trow):
        h0, cells = trow[n]; new = []
        for p, c in enumerate(cells):
            if picks.get((n, p)) == "B":
                a, b = C.parse_cell(c), C.parse_cell(hrow[n][1][p])
                c = " ".join(f"{y[0]}/{x[1]}{x[2]}{x[3]}" for x, y in zip(a, b))
            new.append(f"P{p+1}: {c}")
        out.append(h0 + " | " + " | ".join(new))
    path = tempfile.mktemp(suffix=".musicxml"); scoretext.to_musicxml("\n".join(out), path, pitch_mode="absolute")
    return evaluate.evaluate_files(f"{ROOT}/benchmark/gt/{pid}.musicxml", path).summary()["note_accuracy"]


models = {"terra": "gpt-6.1-terra", "luna": "gpt-6-luna", "haiku": "claude-haiku-5.5"}
R = {k: json.load(open(f"{X}/result_{v}.json")) for k, v in models.items()}
for k, res in R.items():
    c = collections.Counter((r["piece"][:4], r["truth"], r["pick"]) for r in res)
    sure = [r for r in res if r["sure"]]
    print(f"{k:6} right {sum(r['pick']==r['truth'] for r in res)}/{len(res)}; sure {len(sure)} of which right {sum(r['pick']==r['truth'] for r in sure)}; "
          f"butterfly {sum(r['pick']==r['truth'] for r in res if r['piece']=='butterfly')}/{sum(r['piece']=='butterfly' for r in res)}, "
          f"isys {sum(r['pick']==r['truth'] for r in res if r['piece']!='butterfly')}/{sum(r['piece']!='butterfly' for r in res)}; "
          f"neither {sum(r['pick']=='N' for r in res)}")
print()
for pid, runs in RUNS.items():
    for run in runs:
        t = tag_of(run)
        base = evaluate.evaluate_files(f"{ROOT}/benchmark/gt/{pid}.musicxml", run).summary()["note_accuracy"]
        row = [f"{pid[:9]:9} {t:3} Terra {base:.4f}"]
        allB = {(d["measure"], d["part"]): "B" for d in json.load(open(f"{X}/disputes.json")) if d["piece"] == pid and d["run"] == t}
        row.append(f"homr-always {apply(run, pid, allB):.4f}")
        for k, res in R.items():
            picks = {(r["measure"], r["part"]): r["pick"] for r in res if r["piece"] == pid and r["run"] == t}
            # disputes without crop: keep Terra (A)
            row.append(f"{k} {apply(run, pid, picks):.4f}")
        truth = {(d["measure"], d["part"]): d["truth"] for d in json.load(open(f"{X}/disputes.json")) if d["piece"] == pid and d["run"] == t}
        row.append(f"oracle {apply(run, pid, truth):.4f}")
        print("  ".join(row))
