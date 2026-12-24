"""Finding 7: read_units keeps a stale homr/<label>.jpg and its log when the unit image changed. Free, local."""
import tempfile, glob
from pathlib import Path
from scaneval import arbiter
from scaneval.runners.harness import Unit
src = sorted(glob.glob("runs/*/work/*/homr/p1s1.homr.log"))[0]
d = Path(tempfile.mkdtemp(dir="experiments/2026-12-12_night/verify_harness")) / "homr"
d.mkdir()
(d / "p1s1.jpg").write_bytes(b"OLD-IMAGE")
(d / "p1s1.homr.log").write_text(Path(src).read_text())
x = Path(src).with_suffix("").with_suffix(".musicxml")
if x.exists(): (d / "p1s1.musicxml").write_text(x.read_text())
u = Unit(1, 0, ("image/jpeg", b"NEW-IMAGE-DIFFERENT-CROP"))
res = arbiter.read_units([u], d)
print("source log:", src)
print("jpg on disk after read_units:", (d / "p1s1.jpg").read_bytes())
print("homr result returned for the NEW unit from the OLD log:", {k: [len(s.measures) for s in v] for k, v in res.items()})
