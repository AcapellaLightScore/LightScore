"""Test: pitch re-read of marked (not normal) systems. For every part of such a system the staff is
straightened on its own (arbiter.system_geometry), shown in two overlapping halves with labelled
line pitches, and the model gets its own transcription of that part with the instruction to
correct pitches only. An answer is accepted per measure only if the rhythm is unchanged.
Usage: reread.py <run dir> <piece> <unit,unit,...>   (paid: one call per part and system)"""
import sys, json, re, glob
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import cv2, numpy as np
from scaneval import arbiter, homr, llm, scoretext, evaluate, staffwarp as sw

ROOT = Path(__file__).resolve().parents[2]
run, pid, wanted = ROOT / sys.argv[1], sys.argv[2], sys.argv[3].split(",")
W = Path(glob.glob(str(run / "work" / "*"))[0])
OUT = Path(__file__).with_name("visuals") / "reread"; OUT.mkdir(parents=True, exist_ok=True)
L = json.load(open(W / "log.json"))
text = (W / "scoretext.txt").read_text().splitlines()
head = text[0]
part_ids = [p.split("=")[0].strip() for p in head[len("PARTS:"):].split(";")]
names = dict(p.strip().split("=") for p in head[len("PARTS:"):].split(";"))
CLEFS = ["treble", "treble", "treble", "treble8", "bass"]
SYSTEM = "You correct pitches in sheet-music transcriptions against the image. Answer only in the requested format."


def halves(strip, clef):
    w = strip.shape[1]
    out = []
    for a, b in ((0, int(0.55 * w)), (int(0.45 * w), w)):
        c = cv2.cvtColor(strip[:, a:b], cv2.COLOR_GRAY2BGR)
        z = min(1.0, 2576 / c.shape[1])
        c = cv2.resize(c, None, fx=z, fy=z, interpolation=cv2.INTER_AREA)
        sp = arbiter.S * z
        mid = arbiter.ABOVE * sp
        for i, (step, octv) in enumerate(arbiter.LINES[clef]):
            y = int(mid + (i - 2) * sp)
            cv2.line(c, (0, y), (c.shape[1], y), (0, 140, 255), 1)
            for x in range(4, c.shape[1], 600):
                cv2.putText(c, f"{step}{octv}", (x, y - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 90, 220), 2)
        out.append(c)
    return out


def shape(cell):
    return None if cell is None else [(r, d, len(ps)) for _, r, d, ps in cell.events]


jobs = []
for u in L["units"]:
    if u["unit"] not in wanted:
        continue
    g = cv2.imread(str(W / f"{u['unit']}.jpg"), 0)
    S = homr.read(W / "homr" / f"{u['unit']}.jpg")
    geo = arbiter.system_geometry(g, len(part_ids), arbiter.staff_hints(S) if S else None)
    if geo is None:
        print(u["unit"], "no geometry, skipped"); continue
    lines = [ln for ln in u["text"].splitlines() if re.match(r"m\d", ln)]
    for pi, pid_ in enumerate(part_ids):
        imgs = halves(geo.strips[pi], CLEFS[pi])
        for k, im in enumerate(imgs):
            cv2.imwrite(str(OUT / f"{u['unit']}_{pid_}_{k + 1}.jpg"), im, [cv2.IMWRITE_JPEG_QUALITY, 85])
        prev = "\n".join(f"{re.match(r'm\d+', ln).group()}: {arbiter.split_line(ln)[1].get(pid_, 'R')}" for ln in lines)
        lp = arbiter.LINES[CLEFS[pi]]
        user = (f"The two images show ONE staff of a choir score, straightened: the part {names[pid_]} "
                f"({arbiter._CLEF[CLEFS[pi]]}), measures {re.match(r'm(\d+)', lines[0]).group(1)} to "
                f"{re.match(r'm(\d+)', lines[-1]).group(1)}. Image 1 is the left half, image 2 the right half; they overlap a "
                f"little in the middle. The five staff lines are traced in orange and labelled with the pitch a note ON "
                f"that line has (top to bottom: {', '.join(f'{s}{o}' for s, o in lp)}); notes between two lines lie in the "
                f"space between them. Lyrics of the staff above may be visible at the top: ignore them.\n\n"
                f"This is a transcription of the staff. Its rhythm and lyrics are correct, but some pitches may be off by a "
                f"step or two:\n{prev}\n\n"
                f"Go through it note by note, compare the vertical position of every note head with the labelled lines, "
                f"and correct the letter and octave where they are wrong. Change nothing else: keep every duration, rest, "
                f"tie (~), lyric and the order of tokens; keep accidentals (#, b, n) exactly where they are printed in the "
                f"image. Answer with the same lines in the same format, one per measure, and nothing else.")
        enc = [("image/jpeg", cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()) for im in imgs]
        jobs.append((u, pid_, lines, enc, user))


def run_job(j):
    u, pid_, lines, enc, user = j
    return llm.complete("openai", "gpt-6.1-terra", SYSTEM, enc, user, effort="medium", max_tokens=30000)


with ThreadPoolExecutor(8) as ex:
    results = list(ex.map(run_job, jobs))
cost = sum(r.cost_usd for r in results)
changed = rejected = 0
new_text = list(text)
log = []
for (u, pid_, lines, _, _), r in zip(jobs, results):
    ans = {m.group(1): m.group(2).strip() for m in re.finditer(r"^m(\d+)\s*:\s*(.+)$", r.text, re.M)}
    for ln in lines:
        num = re.match(r"m(\d+)", ln).group(1)
        idx = next(i for i, t in enumerate(new_text) if re.match(rf"m{num}\b", t))
        h, parts = arbiter.split_line(new_text[idx])
        old = parts.get(pid_)
        new = ans.get(num)
        if new is None or old is None or new == old:
            continue
        if shape(arbiter.parse_cell(new)) is None or shape(arbiter.parse_cell(new)) != shape(arbiter.parse_cell(old)):
            rejected += 1; continue
        parts[pid_] = new; changed += 1
        new_text[idx] = arbiter.join_line(h, parts, part_ids)
        log.append({"unit": u["unit"], "measure": int(num), "part": pid_, "old": old, "new": new})
out = OUT / "reread.musicxml"
scoretext.to_musicxml("\n".join(new_text), out, pitch_mode="written")
(OUT / "changes.json").write_text(json.dumps(log, indent=1, ensure_ascii=False))
gt = ROOT / f"benchmark/gt/{pid}.musicxml"
before = evaluate.evaluate_files(gt, glob.glob(str(run / "*.musicxml"))[0])
after = evaluate.evaluate_files(gt, out)
def per_unit(res):
    c = {}
    for u in L["units"]:
        a, b = u["first"], u["last"] or 10 ** 6
        c[u["unit"]] = sum(1 for e in res.errors if e.kind != "lyric" and a <= int(re.match(r"\d+", str(e.gt_measure or e.pred_measure or 0)).group()) <= b)
    return c
pb, pa = per_unit(before), per_unit(after)
print(f"calls {len(jobs)}, cost ${cost:.3f}, cells changed {changed}, rejected (rhythm changed) {rejected}")
for un in wanted:
    print(f"  {un}: {pb.get(un)} -> {pa.get(un)} errors")
print(f"piece: {before.summary()['note_accuracy']:.4f} -> {after.summary()['note_accuracy']:.4f}")
