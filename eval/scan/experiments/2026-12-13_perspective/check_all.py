"""Free check on all cached photo pages of the dev pieces: staves traced (and expected, from the
located systems of a stored run) before and after the perspective step with layout hints.
Usage: check_all.py"""
import sys, json, glob, re
from pathlib import Path
import numpy as np
from PIL import Image
sys.path.insert(0, str(Path(__file__).parent))
import persp
from scaneval import staffwarp as sw

ROOT = Path(__file__).resolve().parents[2]
tot = {"pages": 0, "expected": 0, "before": 0, "after": 0, "changed": 0}
for W in sorted(glob.glob(str(ROOT / "runs/2026-12-12_v14/work/*__photo__*"))):
    pid = Path(W).name.split("__")[0]
    if pid == "i-sing-you-sing":
        W = glob.glob(str(ROOT / "runs/2026-12-12_isys-new/work/i-sing*"))[0]
    L = json.load(open(W + "/log.json"))
    pages = sorted(glob.glob(str(ROOT / f"benchmark/cache/{pid}__photo__prep-v2/page-*.png")))
    for pi, f in enumerate(pages):
        if pi >= len(L["located"]): continue
        regions = L["located"][pi]
        regions = regions if isinstance(regions, list) and regions and isinstance(regions[0], dict) else (regions[0] if regions else [])
        if isinstance(regions, dict): regions = [regions]
        if len(regions) != 1:      # two pages on one photo: left to the existing path in this check
            continue
        counts = [s.get("staves") for s in regions[0]["systems"]]
        if not counts or any(c is None for c in counts): continue
        g = np.asarray(Image.open(f).convert("L"))
        st0, _ = sw.trace_staves(g)
        img, H, info = persp.rectify(g)
        st1, _ = sw.trace_staves(img)
        hints = persp.layout_hints(st1, counts, img.shape[1]) if len(st1) != sum(counts) else None
        if hints is not None:
            st1, _ = sw.trace_staves(img, hints)
        exp = sum(counts)
        tot["pages"] += 1; tot["expected"] += exp; tot["before"] += len(st0) == exp; tot["after"] += len(st1) == exp
        flag = "" if (len(st0) == exp) == (len(st1) == exp) else ("  <-- GAINED" if len(st1) == exp else "  <-- LOST")
        c, d = (info["h"] or (0, 0, 0))[:2]
        print(f"{pid:28} p{pi + 1}: expected {exp:2} | before {len(st0):2} | after {len(st1):2} ({info['applied']}; tilt {c:+.3f}, fan {d * 1000:+.3f}/1000px{', hints' if hints is not None else ''}){flag}", flush=True)
print(tot)
