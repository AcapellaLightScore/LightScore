"""E6b check (free): the output files rebuilt from the work folder alone against those the run wrote.
Usage (SCANEVAL_DATA set): PYTHONPATH=. python <this file> <run id> ..."""
import re, sys, tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from scaneval import manifest
from scaneval.runners import harness

FILES = ("prediction.musicxml", "prediction.split.musicxml", "prediction.sung.musicxml")


def norm(p):
    if not p.exists():
        return None
    t = re.sub(r"<encoding-date>.*?</encoding-date>", "", p.read_text())
    ids = {}
    return re.sub(r'(id|number)="([PI][0-9a-f]{20,})"', lambda m: f'{m[1]}="{ids.setdefault(m[2], len(ids))}"', t)


def one(w):
    w = Path(w)
    with tempfile.TemporaryDirectory() as t:
        notes = []
        try:
            harness.rewrite_outputs(w, (w / "scoretext.txt").read_text(), Path(t), notes)
        except Exception as e:
            return w, {"error": repr(e)[:200]}, notes
        return w, {f: norm(w / f) == norm(Path(t) / f) for f in FILES}, notes


if __name__ == "__main__":
    works = [str(w) for r in sys.argv[1:] for w in sorted((manifest.ROOT / "runs" / r / "work").iterdir()) if (w / "log.json").exists()]
    with ProcessPoolExecutor(6) as ex:
        for w, same, notes in ex.map(one, works):
            print("ok  " if all(v is True for v in same.values()) else "DIFF", w.parts[-3], w.name.split("__harness")[0], "" if all(v is True for v in same.values()) else same)
