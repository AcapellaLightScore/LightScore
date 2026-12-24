"""Experiment: an extra check by the LLM for divided cells the second reading does not confirm.
For every cell with two voices or a chord whose pitches homr does not confirm (or where the voices
cross), the model gets only that measure of that staff (straightened, lines labelled) and reads it
afresh, without seeing the first reading. Then: does the fresh reading agree with the first
reading, with homr, or with neither, and which of them matches the ground truth (bags of pitches)?
Usage: divisi_checker.py <run dir>   (paid: one small call per cell)"""
import sys, json, re, glob, collections
from pathlib import Path
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
import cv2, numpy as np
import music21 as m21
from scaneval import arbiter, homr, llm, scoretext, evaluate

run = Path(sys.argv[1]); ROOT = Path(__file__).resolve().parents[2]
VIS = Path(__file__).with_name("divisi_checker_crops"); VIS.mkdir(exist_ok=True)
SYSTEM = "You read one measure of sheet music exactly as printed. Answer only in the requested format."


def bag(body):
    if body is None: return None
    if "&" in "".join(body.split('"')[0::2]):
        return arbiter.voices_pitches(body)
    c = arbiter.parse_cell(body)
    return None if c is None else sorted(arbiter._num(s_, o) for *_, ps in c.events for s_, o in ps)


jobs = []
for W in sorted(glob.glob(str(run / "work" / "*__photo__*"))):
    W = Path(W); pid = W.name.split("__")[0]
    if not (W / "log.json").exists(): continue
    L = json.load(open(W / "log.json"))
    head = (W / "scoretext.txt").read_text().splitlines()[0]
    part_ids = [p.split("=")[0].strip() for p in head[len("PARTS:"):].split(";")]
    clefs = {p["id"]: p.get("clef", "treble") for p in L["overview"]["parts"]}
    gtp = ROOT / f"benchmark/gt/{pid}.musicxml"
    gt_txt = scoretext.from_score(m21.converter.parse(gtp), pitch_mode="written")
    G = {int(re.match(r"m(\d+)", l).group(1)): list(arbiter.split_line(l)[1].values()) for l in gt_txt.splitlines() if re.match(r"m\d", l)}
    res = evaluate.evaluate_files(gtp, glob.glob(str(run / f"{pid}__photo__*.musicxml"))[0], split=False)
    p2g = {}
    for gi, (pj, pairs) in res.alignment.items():
        for gnum, pnum in pairs:
            if gnum is not None and pnum is not None and pj is not None:
                p2g[(pj, int(re.match(r"\d+", pnum).group()))] = (gi, int(re.match(r"\d+", gnum).group()))
    units = [SimpleNamespace(label=u["unit"], index=0, staves=len(part_ids), text=u["text"], normal=u.get("normal") or {},
                             image=("image/jpeg", (W / f"{u['unit']}.jpg").read_bytes())) for u in L["units"]]
    hr = arbiter.read_units(units, W / "homr")
    status = {}
    def nocall(*a): raise RuntimeError("free")
    out = Path("<SCRATCH>/divchk") / pid
    out.mkdir(parents=True, exist_ok=True)
    arbiter.second_channel(units, part_ids, out, (L.get("overview") or {}).get("key_fifths"), nocall, homr_results=hr, status=status)
    key = (L.get("overview") or {}).get("key_fifths") or 0
    for u in units:
        lines = [ln for ln in u.text.splitlines() if re.match(r"m\d", ln)]
        S = hr.get(u.label)
        geo = None
        for li, ln in enumerate(lines):
            m = re.search(r"key=(-?\d+)", ln.split("|")[0])
            key = int(m.group(1)) if m else key
            cells = arbiter.split_line(ln)[1]
            for pi, p in enumerate(part_ids):
                body = cells.get(p, "")
                plain = "".join(body.split('"')[0::2])
                if not ("&" in plain or "[" in plain) or status.get((u.label, li, pi)) == "confirmed":
                    continue
                if geo is None:
                    g = cv2.imdecode(np.frombuffer(u.image[1], np.uint8), cv2.IMREAD_GRAYSCALE)
                    geo = arbiter.system_geometry(g, len(part_ids), arbiter.staff_hints(S) if S else None) or False
                num = int(re.match(r"m(\d+)", ln).group(1))
                if not geo: continue
                b = arbiter.measure_bounds(geo.bars, geo.strips[0].shape[1], len(lines))
                if b is None: continue
                clef = clefs.get(p, "treble")
                png = arbiter.crop_png(geo.strips[pi], b, li, clef, -1 if clef == "treble8" else 0)
                (VIS / f"{pid}_{u.label}_m{num}_{p}.png").write_bytes(png)
                assign = arbiter.assign_staves(S, [[[e[2] for e in (arbiter.parse_cell(arbiter.split_line(x)[1].get(q, "")) or arbiter.Cell([], [])).events] for x in lines] for q in part_ids]) if S else []
                w = assign[pi] if S and pi < len(assign) else None
                hb = sorted(n for e in S[w].measures[li] for n in e.steps()) if (w is not None and len(S[w].measures) == len(lines)) else None
                gg = p2g.get((pi, num))
                gt_body = G[gg[1]][gg[0]] if gg and gg[1] in G and gg[0] < len(G[gg[1]]) else None
                lp = arbiter.line_pitches(clef, -1 if clef == "treble8" else 0)
                user = (f"The image shows one staff ({arbiter._CLEF.get(clef, clef)}) of a choir score, straightened and enlarged. "
                        f"The measure in question lies between the two small blue marks at the top edge. The orange lines lie on "
                        f"the five staff lines and are labelled with the pitch of a note ON that line (top to bottom: "
                        f"{', '.join(f'{s}{o}' for s, o in lp)}); a note between two lines has the letter in between. "
                        f"Key signature: {abs(key)} {'flats' if key < 0 else 'sharps'}.\n"
                        f"In this measure the staff carries more than one note at a time (a chord, or two voices with their own "
                        f"stems). Read the measure afresh. Write all notes with stems UP as voice 1 and all notes with stems DOWN "
                        f"as voice 2; notes sharing one stem are a chord [..]. Format per event: <letter><octave>/<duration> "
                        f"(1 2 4 8 16, '.' for a dot), rests r/<duration>, chord [C4 E4]/4. Letters as on the labelled lines, "
                        f"no accidentals. Reply exactly:\nvoice1: ...\nvoice2: ...   (write 'voice2: -' if there is only one)")
                jobs.append(dict(pid=pid, unit=u.label, m=num, part=p, body=body, png=png, user=user, llm=bag(body),
                                 hom=hb, gt=bag(gt_body), status=status.get((u.label, li, pi))))
print("cells to check:", len(jobs), dict(collections.Counter(j["pid"] for j in jobs)))
def ask(j):
    try:
        r = llm.complete("openai", "gpt-6.1-terra", SYSTEM, [("image/png", j["png"])], j["user"], effort="low", max_tokens=4000)
    except Exception as e:
        return None, 0.0
    return r.text, r.cost_usd
with ThreadPoolExecutor(8) as ex:
    answers = list(ex.map(ask, jobs))
cost = sum(c for _, c in answers)
T = collections.Counter(); rows = []
for j, (txt, _) in zip(jobs, answers):
    chk = None
    if txt:
        v1 = re.search(r"voice1:\s*(.*)", txt); v2 = re.search(r"voice2:\s*(.*)", txt)
        body = (v1.group(1).strip() if v1 else "") + ((" & " + v2.group(1).strip()) if v2 and v2.group(1).strip() not in ("-", "") else "")
        chk = bag(body)
    # octave-free comparison (the fresh reading may sit an octave off for tenor staves): compare modulo 7 with the same count
    norm = lambda b: None if b is None else sorted(n % 7 for n in b)
    a, h, g, c = norm(j["llm"]), norm(j["hom"]), norm(j["gt"]), norm(chk)
    agree = "check = first reading" if c is not None and c == a else "check = homr" if c is not None and h is not None and c == h else "check differs from both" if c is not None else "no usable answer"
    first = "first right" if g is not None and a == g else "first wrong" if g is not None else "?"
    chkr = "check right" if g is not None and c == g else "check wrong" if g is not None else "?"
    homr_ = "homr right" if g is not None and h == g else "homr wrong/none"
    T[(agree, first, chkr, homr_)] += 1
    rows.append({k: v for k, v in j.items() if k not in ("png", "user")} | {"answer": txt, "agree": agree, "first": first, "check": chkr})
print(f"cost ${cost:.3f}")
for k, v in sorted(T.items()): print(f"  {k[0]:26} {k[1]:12} {k[2]:12} {k[3]:16} {v}")
json.dump(rows, open(Path(__file__).with_name("divisi_checker_result.json"), "w"), indent=1, default=str)
