"""Pitch re-read of the cells the second reading does not confirm (experiment before building it
into the harness). On a stored run: replay the second channel (cell status), then for every
(system, part) with at least one unconfirmed cell show the model that one staff, straightened,
in two halves with labelled lines, plus its own transcription of the part, and ask it to correct
pitches only. Changes are applied to unconfirmed cells only and only if the rhythm is unchanged.
Reports accuracy and, per unconfirmed cell, whether the re-read kept or changed it and whether
it is right afterwards (is "re-read agrees" a usable confirmation?).
Usage: reread2.py <run dir> <piece> [effort]"""
import sys, json, re, glob, collections
from pathlib import Path
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
import cv2, numpy as np
from scaneval import arbiter, llm, scoretext, evaluate, events, marking
from scaneval.runners.harness import _uncertain_spots

ROOT = Path(__file__).resolve().parents[2]
run, pid = ROOT / sys.argv[1], sys.argv[2]
effort = sys.argv[3] if len(sys.argv) > 3 else "medium"
W = Path(glob.glob(str(run / "work" / "*"))[0])
L = json.load(open(W / "log.json"))
head = (W / "scoretext.txt").read_text().splitlines()[0]
part_ids = [p.split("=")[0].strip() for p in head[len("PARTS:"):].split(";")]
names = dict(p.strip().split("=", 1) for p in head[len("PARTS:"):].split(";"))
units = [SimpleNamespace(label=u["unit"], index=0, staves=len(part_ids), text=u["text"], first=u["first"], last=u["last"],
                         normal=u.get("normal") or {}, image=("image/jpeg", (W / f"{u['unit']}.jpg").read_bytes()))
         for u in L["units"]]
out = Path("<SCRATCH>") / f"reread2_{pid}_{run.name}"
VIS = Path(__file__).with_name("reread2_strips"); VIS.mkdir(exist_ok=True)
hr = arbiter.read_units(units, W / "homr")
status = {}
cheap = lambda s, i, u: llm.complete("openai", "gpt-6.1-terra", s, i, u, effort="low", max_tokens=4000)
disputes, res = arbiter.second_channel(units, part_ids, out, (L.get("overview") or {}).get("key_fifths"), cheap, homr_results=hr, status=status)
cost_arb = sum(c.cost_usd for c in res)
# clef per part: what homr mostly read for that staff position
clefs = [collections.Counter(s[pi].clef for s in hr.values() if len(s) == len(part_ids)).most_common(1) for pi in range(len(part_ids))]
clefs = [c[0][0] if c else "treble" for c in clefs]
SYSTEM = "You correct pitches in sheet-music transcriptions against the image. Answer only in the requested format."


def halves(strip, clef):
    w = strip.shape[1]; outp = []
    for a, b in ((0, int(0.55 * w)), (int(0.45 * w), w)):
        c = cv2.cvtColor(strip[:, a:b], cv2.COLOR_GRAY2BGR)
        z = min(1.0, 2576 / c.shape[1])
        c = cv2.resize(c, None, fx=z, fy=z, interpolation=cv2.INTER_AREA)
        sp = arbiter.S * z; mid = arbiter.ABOVE * sp
        for i, (step, octv) in enumerate(arbiter.LINES[clef]):
            y = int(mid + (i - 2) * sp)
            cv2.line(c, (0, y), (c.shape[1], y), (0, 140, 255), 1)
            for x in range(4, c.shape[1], 600):
                cv2.putText(c, f"{step}{octv}", (x, y - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 90, 220), 2)
        outp.append(c)
    return outp


def shape(cell):
    return None if cell is None else [(r, d, len(ps)) for _, r, d, ps in cell.events]


def steps(body):
    c = arbiter.parse_cell(body)
    return None if c is None else [sorted(arbiter._num(s, o) for s, o in ps) for *_, ps in c.events]


jobs = []
for u in units:
    lines = [ln for ln in u.text.splitlines() if re.match(r"m\d", ln)]
    open_cells = {(li, pi) for (lab, li, pi), st in status.items() if lab == u.label and st != "confirmed"
                  and not (st == "homr" and (not u.normal or u.normal.get("ok")))}
    if not open_cells:
        continue
    g = cv2.imdecode(np.frombuffer(u.image[1], np.uint8), cv2.IMREAD_GRAYSCALE)
    S = hr.get(u.label)
    geo = arbiter.system_geometry(g, len(part_ids), arbiter.staff_hints(S) if S else None)
    if geo is None:
        print(u.label, "no geometry: its", len(open_cells), "open cells are not re-read"); continue
    for pi, pid_ in enumerate(part_ids):
        mine = sorted(li for li, p2 in open_cells if p2 == pi)
        if not mine:
            continue
        imgs = halves(geo.strips[pi], clefs[pi])
        cv2.imwrite(str(VIS / f"{pid}_{u.label}_{pid_}.jpg"), np.vstack([cv2.copyMakeBorder(im, 0, 0, 0, max(0, max(i.shape[1] for i in imgs) - im.shape[1]), cv2.BORDER_CONSTANT, value=(255, 255, 255)) for im in imgs]), [cv2.IMWRITE_JPEG_QUALITY, 70])
        prev = "\n".join(f"{re.match(r'm\d+', ln).group()}: {arbiter.split_line(ln)[1].get(pid_, 'R')}" for ln in lines)
        lp = arbiter.LINES[clefs[pi]]
        user = (f"The two images show ONE staff of a choir score, straightened: the part {names[pid_]} "
                f"({arbiter._CLEF[clefs[pi]]}), measures {re.match(r'm(\d+)', lines[0]).group(1)} to "
                f"{re.match(r'm(\d+)', lines[-1]).group(1)}. Image 1 is the left half, image 2 the right half; they overlap a "
                f"little in the middle. The five staff lines are traced in orange and labelled with the pitch a note ON "
                f"that line has (top to bottom: {', '.join(f'{s}{o}' for s, o in lp)}); notes between two lines lie in the "
                f"space between them. Where the printed lines and the orange lines do not coincide, go by the PRINTED lines. "
                f"Lyrics of the staff above may be visible at the top: ignore them.\n\n"
                f"This is a transcription of the staff. Its rhythm and lyrics are correct, but some pitches may be off by a "
                f"step or two:\n{prev}\n\n"
                f"Go through it note by note, compare the vertical position of every note head with the staff lines, "
                f"and correct the letter and octave where they are wrong. Change nothing else: keep every duration, rest, "
                f"tie (~), lyric and the order of tokens; keep accidentals (#, b, n) exactly where they are printed in the "
                f"image. Answer with the same lines in the same format, one per measure, and nothing else.")
        enc = [("image/jpeg", cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()) for im in imgs]
        jobs.append((u, pi, pid_, lines, mine, enc, user))

with ThreadPoolExecutor(8) as ex:
    results = list(ex.map(lambda j: llm.complete("openai", "gpt-6.1-terra", SYSTEM, j[5], j[6], effort=effort, max_tokens=30000), jobs))
cost = sum(r.cost_usd for r in results)

gt_txt = scoretext.from_score(__import__("music21").converter.parse(ROOT / f"benchmark/gt/{pid}.musicxml"), pitch_mode="written")
G = {int(re.match(r"m(\d+)", l).group(1)): list(arbiter.split_line(l)[1].values()) for l in gt_txt.splitlines() if re.match(r"m\d", l)}
tab = collections.Counter(); reread_status = {}
for (u, pi, pid_, lines, mine, _, _), r in zip(jobs, results):
    ans = {m.group(1): m.group(2).strip() for m in re.finditer(r"^m(\d+)\s*:\s*(.+)$", r.text, re.M)}
    ul = u.text.splitlines()
    for li in mine:
        ln = lines[li]; num = re.match(r"m(\d+)", ln).group(1)
        idx = next(i for i, t in enumerate(ul) if re.match(rf"m{num}\b", t))
        h, parts = arbiter.split_line(ul[idx])
        old, new = parts.get(pid_), ans.get(num)
        g = steps(G.get(int(num), [""] * len(part_ids))[pi]) if int(num) in G else None
        if new is None or shape(arbiter.parse_cell(new)) is None or shape(arbiter.parse_cell(new)) != shape(arbiter.parse_cell(old)):
            kind = "no usable answer"
        elif steps(new) == steps(old):
            kind = "kept"
        else:
            kind = "changed"; parts[pid_] = new; ul[idx] = arbiter.join_line(h, parts, part_ids)
        reread_status[(u.label, li, pi)] = kind
        right = "?" if g is None or steps(parts[pid_]) is None or len(g) != len(steps(parts[pid_])) else ("right" if g == steps(parts[pid_]) else "wrong")
        was = "?" if g is None or steps(old) is None or len(g) != len(steps(old)) else ("right" if g == steps(old) else "wrong")
        tab[(kind, was, right)] += 1
    u.text = "\n".join(ul)

text = head + "\n" + "\n".join(u.text for u in units)
x = out / "reread.musicxml"
scoretext.to_musicxml(text, x, pitch_mode="written")
gt = events.extract(ROOT / f"benchmark/gt/{pid}.musicxml")
before = evaluate.evaluate_files(ROOT / f"benchmark/gt/{pid}.musicxml", glob.glob(str(run / "*.musicxml"))[0]).summary()["note_accuracy"]
pr = events.extract(x); r = evaluate.compare(gt, pr)
print(f"{pid} {run.name}: stored {before:.4f} -> after second channel + re-read {r.summary()['note_accuracy']:.4f} | re-read calls {len(jobs)}, ${cost:.3f} (effort {effort}); arbiter ${cost_arb:.3f}")
print("cell table (re-read outcome, before, after):")
for k, v in sorted(tab.items()):
    print("  ", k, v)
spots = _uncertain_spots(units, disputes, status)
m = marking.marked_metrics(gt, pr, r, spots)
print(f"marks as before re-read: marked {m['marked_share']:.1%} | outside {m['accuracy_unmarked']:.2%} ({m['errors_unmarked']}) | inside {m['accuracy_marked']:.1%} ({m['errors_marked']})")
status2 = {k: ("confirmed" if reread_status.get(k) == "kept" else v) for k, v in status.items()}
m = marking.marked_metrics(gt, pr, r, _uncertain_spots(units, disputes, status2))
print(f"marks if 're-read kept it' counts as confirmed: marked {m['marked_share']:.1%} | outside {m['accuracy_unmarked']:.2%} ({m['errors_unmarked']}) | inside {m['accuracy_marked']:.1%} ({m['errors_marked']})")
