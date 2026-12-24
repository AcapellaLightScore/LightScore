"""Free check of staffwarp.straighten on all cached photo pages: per system how it was straightened
and whether the result is normal, against the status the stored run (2026-12-12_v14, I Sing:
isys-new) had for that system. Writes images of systems whose status changed or that used the
perspective step or got lines drawn. Usage: check_straighten.py"""
import sys, json, glob, collections
from pathlib import Path
import cv2, numpy as np
from PIL import Image
from scaneval import staffwarp as sw

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name("changed"); OUT.mkdir(exist_ok=True)
T = collections.Counter(); hows = collections.Counter()
for W in sorted(glob.glob(str(ROOT / "runs/2026-12-12_v14/work/*__photo__*"))):
    pid = Path(W).name.split("__")[0]
    if pid == "i-sing-you-sing":
        W = glob.glob(str(ROOT / "runs/2026-12-12_isys-new/work/i-sing*"))[0]
    L = json.load(open(W + "/log.json"))
    was = [bool(u["normal"].get("ok")) for u in L["units"]]
    pages = sorted(glob.glob(str(ROOT / f"benchmark/cache/{pid}__photo__prep-v2/page-*.png")))
    k = 0; line = []
    for pi, f in enumerate(pages):
        if pi >= len(L["located"]): continue
        regions = L["located"][pi][0] if L["located"][pi] and isinstance(L["located"][pi][0], list) else L["located"][pi]
        regions = [r for r in (regions if isinstance(regions, list) else [regions]) if isinstance(r, dict)]
        page = Image.open(f).convert("L"); w, h = page.size
        for r in regions:
            x0, x1 = int(r.get("left", 0) * w), int(round(r.get("right", 1) * w))
            g = np.asarray(page if (x0 <= 0 and x1 >= w) else page.crop((x0, 0, x1, h)))
            for si, (img, how, q) in enumerate(sw.straighten(g, r["systems"])):
                ok = bool(q.get("ok")); old = was[k] if k < len(was) else None; k += 1
                T[(old, ok)] += 1; hows[how] += 1
                mark = "=" if old == ok else "+" if ok else "-"
                line.append(mark)
                if mark != "=" or "perspective" in how or "lines" in how:
                    print(f"   {pid} page {pi + 1} system {si + 1}: was {'normal' if old else 'not normal'} -> {how} {q}", flush=True)
                    if img is not None:
                        cv2.imwrite(str(OUT / f"{pid}_p{pi + 1}s{si + 1}.jpg"), cv2.resize(img, None, fx=0.4, fy=0.4), [cv2.IMWRITE_JPEG_QUALITY, 82])
    print(f"{pid:28} {''.join(line)}", flush=True)
print({f"{'normal' if a else 'not normal'} -> {'normal' if b else 'not normal'}": v for (a, b), v in T.items()})
print(dict(hows))
