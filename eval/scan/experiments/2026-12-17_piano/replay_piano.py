"""Free: homr's piano added to stored predictions (from the run's homr folder), scored again.
Usage: uv run python experiments/2026-12-17_piano/replay_piano.py <run> [piece ...]"""
import glob, json, re, sys, tempfile
from pathlib import Path

from scaneval import evaluate, manifest, piano, sung

run, only = sys.argv[1], set(sys.argv[2:])
rows = [json.loads(l) for l in open(manifest.ROOT / "runs" / "results.jsonl")]
for r in rows:
    if r["run_id"] != run or not r.get("pred_path") or (only and r["piece"] not in only):
        continue
    pred = manifest.ROOT / r["pred_path"]
    work = next(iter(glob.glob(str(manifest.ROOT / "runs" / run / "work" / f"{r['piece']}__{r['input']}__*"))), None)
    if not work or not (Path(work) / "homr").is_dir():
        continue
    log = json.loads((Path(work) / "log.json").read_text())
    systems = []
    for u in log["units"]:
        labels = [re.match(r"m(\S+)", ln).group(1) for ln in (u["text"] or "").splitlines() if re.match(r"m\d", ln)]
        x = Path(work) / "homr" / f"{u['unit']}.musicxml"
        systems.append((labels, x.read_text() if x.exists() else None))
    text, rep = piano.add_from_homr(pred.read_text(), systems)
    gt = manifest.ROOT / manifest.piece(r["piece"])["ground_truth"]["normalized"]
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "p.musicxml"; out.write_text(text)
        res = evaluate.evaluate_files(gt, out).summary()
        srep = sung.sing_file(out, Path(d) / "s.musicxml").to_json()
        if len(only) == 1:
            Path(manifest.ROOT / "runs" / run / "work").joinpath(Path(work).name, "prediction.piano.musicxml").write_text(text)
    old = r["metrics"]
    print(f"{r['piece']:20} {r['input']:5} piano added={rep['added']} systems {rep['with_piano']}/{rep['systems']} "
          f"measures read {rep['measures_read']}/{rep['measures']} mismatch {rep['count_mismatch']} | "
          f"notes {old['note_errors']} -> {res['note_errors']} | piano {res.get('piano')} | sung notes {srep.get('sung_notes')}", flush=True)
