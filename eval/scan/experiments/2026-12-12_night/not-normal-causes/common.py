"""Shared loading for the not-normal-causes experiment. Uses a frozen copy of scaneval/staffwarp.py
(staffwarp_snapshot.py, md5 e76ed6ae..., VERSION staffwarp-v5, taken 2026-12-11 22:3x) because
scaneval/ is being edited by another process during the night."""
import sys, glob, json
from pathlib import Path
import numpy as np
from PIL import Image
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import staffwarp_snapshot as sw  # noqa
RUNS = {"chilly": "2026-12-11_chilly", "butterfly": "2026-12-11_homr-run", "i-sing-you-sing": "2026-12-10_isys-v6"}

def regions(pid):
    """Yields (page no, region index, gray, systems, first system number k on that page)."""
    located = json.load(open(glob.glob(str(ROOT / f"runs/{RUNS[pid]}/work/*/log.json"))[0]))["located"]
    files = sorted((ROOT / f"benchmark/cache/{pid}__photo__prep-v2").glob("page-*.png"))
    for pi, (f, regs) in enumerate(zip(files, located), start=1):
        page = Image.open(f).convert("L"); w, h = page.size
        k = 0
        for ri, r in enumerate(regs):
            x0, x1 = int(r["left"] * w), int(round(r["right"] * w))
            gray = np.asarray(page if (x0 <= 0 and x1 >= w) else page.crop((x0, 0, x1, h)))
            yield pi, ri, gray, r["systems"], k
            k += len(r["systems"])
