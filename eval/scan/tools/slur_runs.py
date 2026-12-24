"""Slurs on stored runs: every reading of the given run folders written out again with and without
the slurs of the second reading (scaneval.slurs), scored against the ground truth. No model call.

    python tools/slur_runs.py 2026-12-15_v27-dev 2026-12-17_v29-newpdf

Per piece: slurs printed (in the ground truth), read, right (both ends), and whether the note, rest,
tie and lyric errors are the same with and without them (they must be). A slur the ground truth
leaves out although it is printed (dashed slurs for single verses) counts as wrong here."""
import json
import os
import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scaneval import evaluate, manifest  # noqa: E402
from scaneval.runners import harness  # noqa: E402


def one(work: Path):
    piece = work.name.split("__")[0]
    log = json.loads((work / "log.json").read_text())
    final = (work / "scoretext.txt").read_text()
    res = []
    with tempfile.TemporaryDirectory() as tmp:
        for on in "01":
            os.environ["HARNESS_SLURS"] = on
            harness.write_outputs(work, final, [(u["unit"], u["text"] or "") for u in log["units"]], [], True, [], Path(tmp))
            res.append(evaluate.evaluate_files(manifest.ROOT / "benchmark" / "gt" / f"{piece}.musicxml", Path(tmp) / "prediction.musicxml"))
    c = [(r.counts.note_errors, r.counts.rest_errors, r.counts.tie_errors, r.counts.lyric_errors) for r in res]
    return "__".join(work.name.split("__")[:2]), res[1].slurs, c[0] == c[1]


if __name__ == "__main__":
    works = [w for run in sys.argv[1:] for w in sorted((manifest.ROOT / "runs" / run / "work").iterdir()) if (w / "scoretext.txt").exists()]
    total: dict[str, Counter] = {}
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) * 2 // 3)) as ex:
        for name, s, same in ex.map(one, works):
            print(f"{name:42} printed {s['gt']:4} read {s['read']:4} right {s['right']:4}   rest unchanged: {same}")
            total.setdefault(name.split("__")[1], Counter()).update(s)
    for kind, s in total.items():
        print(f"{kind}: found {s['right']}/{s['gt']} ({100 * s['right'] / max(1, s['gt']):.1f} %), "
              f"right {s['right']}/{s['read']} ({100 * s['right'] / max(1, s['read']):.1f} %), "
              f"over several syllables {s['several_right']}/{s['several_gt']}")
