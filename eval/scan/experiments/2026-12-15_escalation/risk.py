"""Per system: GT-free risk signals from the harness log vs. the real note errors (v27 dev run)."""
import json, re, glob, os, sys
from collections import Counter, defaultdict
RUN = sys.argv[1]
NOTE = ("pitch", "duration", "missing", "extra")
out = []
for wd in sorted(glob.glob(f"{RUN}/work/*")):
    name = os.path.basename(wd); piece, inp = name.split("__")[:2]
    if piece == "in-the-bleak": continue
    L = json.load(open(f"{wd}/log.json"))
    ef = glob.glob(f"{RUN}/{piece}__{inp}__*.errors.json")
    E = json.load(open(ef[0])) if ef else []
    units = L["units"]
    m2u = {}
    for u in units:
        ms = [int(x) for x in re.findall(r"^m(\d+)", u["text"] or "", re.M)]
        u["ms"] = ms
        for m in ms: m2u.setdefault(m, u["unit"])
    errs = Counter(); lyr = Counter()
    for e in E:
        m = e.get("pred_measure") or e.get("gt_measure")
        mm = re.match(r"\d+", str(m)) if m is not None else None
        uu = m2u.get(int(mm.group())) if mm else None
        if e["kind"] in NOTE: errs[uu] += 1
        elif e["kind"] == "measure_missing": errs[uu] += int(re.match(r"\d+", e["gt"]).group())
        elif e["kind"] == "measure_extra": errs[uu] += int(re.match(r"\d+", e["pred"]).group())
        elif e["kind"] == "lyric": lyr[uu] += 1
    st = defaultdict(Counter)
    for k, v in L["cell_status"].items():
        lab, li, pi = k.split("|"); st[lab][v] += 1
    for u in units:
        lab = u["unit"]; c = st[lab]; cells = sum(c.values()) or 1
        notes = len(re.findall(r"[A-G][#bn-]*\d/", u["text"] or ""))
        nrm = u.get("normal") or {}
        out.append(dict(piece=piece, input=inp, unit=lab, measures=len(u["ms"]), notes=notes, cells=cells,
                        status=dict(c), repaired=bool(u["repaired"]), problems_left=len(u["problems_left"] or []),
                        normal_ok=bool(nrm.get("ok", True)), bend=nrm.get("bend"), changed=u["text"] != u.get("first_text"),
                        errors=errs[lab], lyric_errors=lyr[lab]))
    if errs.get(None): print("unmapped", piece, inp, errs[None], file=sys.stderr)
json.dump(out, open(sys.argv[2], "w"), indent=0)
print(len(out), "systems,", sum(o["errors"] for o in out), "note errors")
