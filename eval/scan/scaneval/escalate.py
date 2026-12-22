"""Escalation: a stronger model re-reads only the cells (measure x part) a run marks as uncertain.

Measured in experiments/2026-12-15_escalation. It works on the work folder of a harness run: the
system images (<unit>.jpg), log.json (units, marks, cell status) and scoretext.txt are all there,
so testing a stronger model needs no new full run.

Per marked system, the model gets the system image, the run's reading of that system and the list
of uncertain cells, and answers with the whole system. Only the marked cells are taken from the
answer; every other cell stays as it was. A new cell is taken only if each of its voices still
fills the measure (or it is a bar rest); otherwise the old one stays ("rejected").

Answers are stored per system under the output folder, keyed by model and prompt, so a second run
of the same command pays nothing for systems already answered.

Two ways in: `scaneval escalate` on stored runs (escalate_job, scored against the GT), and the
harness step behind the option +escalate (harness-v35, `run_step`), which escalates a reading as
it is made, before the output files are written. Both take the same cells by the same rules."""
from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from . import arbiter, scoretext

ESCALATE_VERSION = "escalate-v3"  # v3: notes both readings agreed on keep their pitch (Chilly photo B m94); v2: measure length from the other parts (not the old cell: Radio m11, m55), syllables kept where the model drops them (Scarborough T m45-48)
PROMPT_VERSION = "escalate-v1"  # part of the key of stored answers: change it only when the request changes

USER = """{what} Parts (use exactly these ids, top to bottom): {parts}.
It starts at measure {first} and ends at measure {last}.

Below is a transcription of this image. Two independent readings of it disagree in these places,
so they may be wrong:
{cells}

Look at the image again and re-read these places note by note: the line or space of every note
against the five staff lines and the ledger lines, accidentals printed in front of the note, rhythm
and ties. Everything else was confirmed by two readings: copy it unchanged. Output the COMPLETE
ScoreText for this image in one ```scoretext block.

Transcription:
```scoretext
{text}
```"""

_NOTE_KINDS = ("pitch", "duration", "missing", "extra")


def measure_lines(text: str) -> list[str]:
    return [ln.strip() for ln in scoretext._extract_body(text).splitlines() if re.match(r"^\s*m\d+", ln)]


def mnum(line: str) -> int:
    return int(re.match(r"^m(\d+)", line).group(1))


def voice_len(voice: str) -> Fraction | None:
    """Duration of one voice in quarter notes; None for a bar rest, an empty or unreadable voice."""
    from .runners.harness import _voice_len

    return _voice_len(voice)


def _voices(body: str) -> list[str]:
    """The voices of a cell (" & " outside lyrics separates them)."""
    out, cur, quoted = [], "", False
    i = 0
    while i < len(body):
        c = body[i]
        if c == '"':
            quoted = not quoted
        if not quoted and body.startswith(" & ", i):
            out.append(cur)
            cur, i = "", i + 3
            continue
        cur += c
        i += 1
    return out + [cur]


def cell_ok(new: str, others: dict[str, str], old: str = "", bar: Fraction | None = None) -> str | None:
    """None if the new cell may replace the old one, else the reason. Every voice must last as long
    as the measure: the most common voice length of the other parts in that line, else the time
    signature, else the old cell. The old cell is not the measure: a cell read too long (Radio PDF
    m11 T, m55 A2: 17/4 in 4/4) would turn away the right one."""
    new = new.strip()
    if not new:
        return "empty"
    if new == "R":
        return None
    lens = Counter(x for body in others.values() for v in _voices(body) if (x := voice_len(v)))
    if lens:
        top = max(lens.values())
        want = max(x for x, n in lens.items() if n == top)
    else:
        olds = [x for v in _voices(old) if (x := voice_len(v))]
        want = bar or (max(olds) if olds else None)
    for v in _voices(new):
        got = voice_len(v)
        if got is None:
            return "unreadable voice"
        if want is not None and got != want:
            return f"lasts {got} instead of {want} quarters"
    return None


def _notes(body: str) -> list:
    return [m for m in scoretext._TOKEN.finditer(body)
            if m.group("body") and not m.group("body").startswith(("r", "g"))]


def _with_lyrics(voice: str, lyrics: list[str]) -> str:
    out, pos = [], 0
    for m, lyr in zip(_notes(voice), lyrics):
        out += [voice[pos:m.end()], lyr or ""]
        pos = m.end()
    return "".join(out) + voice[pos:]


def keep_lyrics(old: str, new: str) -> str:
    """The model at times leaves the syllables off a voice of a cell it re-reads: off the whole cell,
    or off one voice when it divides the part (Scarborough photo T m45-48, Hymn PDF T m26-29; the
    lower voice is the main line, the upper one doubles it, see divisi.py). A voice of the new cell
    without any syllable gets them note by note from a voice with the same number of notes: another
    voice of the new cell, else a voice of the old cell."""
    voices = _voices(new)
    if all('"' in v for v in voices):
        return new
    sources = [v for v in voices if '"' in v] + [v for v in _voices(old) if '"' in v]
    out = []
    for v in voices:
        if '"' not in v:
            src = next((s for s in sources if len(_notes(s)) == len(_notes(v)) > 0), None)
            if src is not None:
                v = _with_lyrics(v, [m.group("lyric") for m in _notes(src)])
        out.append(v)
    return " & ".join(x.strip() for x in out)


@dataclass
class Job:
    piece: str
    kind: str
    workdir: Path
    final: str  # scoretext.txt: header line(s) and one line per measure
    log: dict
    part_ids: list[str]

    @property
    def head(self) -> list[str]:
        return [ln for ln in self.final.splitlines() if ln.startswith(("PARTS:", "CLEFS:"))]


def load_job(workdir: Path) -> Job:
    piece, _, rest = workdir.name.partition("__")  # <piece>__<input>__<method> in runs; any name in the app
    kind = rest.split("__")[0]
    final = (workdir / "scoretext.txt").read_text()
    head = final.splitlines()[0]
    part_ids = [p.split("=")[0].strip() for p in head[len("PARTS:"):].split(";")]
    return Job(piece, kind, workdir, final, json.loads((workdir / "log.json").read_text()), part_ids)


def agreed_notes(job: Job) -> dict[tuple[int, str], set[int]]:
    """(measure, part) -> indices of the events (notes and rests, in order) where the first reading
    and the second reading (homr) gave the same pitches, from the run's disputes with the same
    rhythm. Those notes are not in doubt even if their cell is marked."""
    f = job.workdir / "homr" / "disputes.json"
    out = {}
    if not f.exists():
        return out
    for d in json.loads(f.read_text()):
        if (d.get("extra") or {}).get("rhythm") not in (None, "same"):
            continue
        same = {i for i, (a, b) in enumerate(zip(d.get("llm") or [], d.get("homr") or [])) if a and a == b}
        if same:
            out[(d["measure"], d["part"])] = same
    return out


def _events(body: str) -> list:
    return [m for m in scoretext._TOKEN.finditer(body) if m.group("body") and not m.group("body").startswith("g")]


def lock_agreed(old: str, new: str, agreed: set[int]) -> tuple[str, int]:
    """Put back the old pitch of every agreed note the new cell changed, where old and new have the
    same events (same durations, one voice). Chilly photo B m94: both readings had G2 for the first
    note, the stronger model wrote F2 on a staff the photo bent. Returns the cell and the number of
    notes put back."""
    eo, en = _events(old), _events(new)
    if not agreed or len(_voices(old)) != 1 or len(_voices(new)) != 1 or len(eo) != len(en) or \
            [m.group("dur") for m in eo] != [m.group("dur") for m in en]:
        return new, 0
    out, pos, n = [], 0, 0
    for i, (a, b) in enumerate(zip(eo, en)):
        if i in agreed and a.group("body") != b.group("body") and not b.group("body").startswith("r"):
            out += [new[pos:b.start("body")], a.group("body")]
            pos, n = b.end("body"), n + 1
    return "".join(out) + new[pos:], n


def marked_cells(job: Job, with_homr: bool = False) -> set[tuple[int, str]]:
    """(measure number, part id) of every cell the run marks as uncertain; with_homr adds the cells
    where the arbiter took the second reading on a normal image (vouched for in the marks)."""
    out = set()
    for s in job.log.get("uncertain_spots") or []:
        pids = job.part_ids if s.get("part") is None else [job.part_ids[s["part"]]] if s["part"] < len(job.part_ids) else []
        for m in range(int(s["first"]), int(s["last"]) + 1):
            out.update((m, p) for p in pids)
    if with_homr:
        ms = {u["unit"]: [mnum(ln) for ln in measure_lines(u["text"] or "")] for u in job.log.get("units", [])}
        for k, v in (job.log.get("cell_status") or {}).items():
            lab, li, pi = k.split("|")
            if v == "homr" and lab in ms and int(li) < len(ms[lab]) and int(pi) < len(job.part_ids):
                out.add((ms[lab][int(li)], job.part_ids[int(pi)]))
    return out


@dataclass
class System:
    unit: dict
    cells: list[tuple[int, str]]
    prompt: str = ""
    answer: str | None = None
    cost_usd: float = 0.0
    seconds: float = 0.0
    cached: bool = False
    error: str | None = None
    changed: list[dict] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)


def systems(job: Job, cells: set[tuple[int, str]]) -> list[System]:
    """The marked cells grouped by the system that holds their measure (the first one, as the
    harness merges overlapping systems), only systems with an image."""
    owner, out = {}, {}
    for u in job.log.get("units", []):
        for ln in measure_lines(u["text"] or ""):
            owner.setdefault(mnum(ln), u["unit"])
    units = {u["unit"]: u for u in job.log.get("units", [])}
    for m, p in sorted(cells):
        lab = owner.get(m)
        if lab is not None and (job.workdir / f"{lab}.jpg").exists():
            out.setdefault(lab, System(units[lab], []))
            out[lab].cells.append((m, p))
    return list(out.values())


def _ranges(cells: list[tuple[int, str]], part_ids: list[str]) -> str:
    by = {}
    for m, p in cells:
        by.setdefault(p, []).append(m)
    out = []
    for p in part_ids:
        ms = sorted(by.get(p, []))
        runs = []
        for m in ms:
            if runs and m == runs[-1][1] + 1:
                runs[-1][1] = m
            else:
                runs.append([m, m])
        out += [f"- {p}: " + ", ".join(f"m{a}" if a == b else f"m{a}-m{b}" for a, b in runs)] if runs else []
    return "\n".join(out)


def _clef_changes(job: Job, lines: list[str]) -> str:
    """Where a part has another clef in this image than the one named for the whole piece (CLEFS: V@23=treble):
    said to the stronger model, which would else write those measures in the wrong octave. Empty
    without such a change, so the prompt (and the key of stored answers) of all other readings stays."""
    from .runners.harness import _CLEF_HINT

    base, at = {}, {}
    for ln in job.head:
        if ln.startswith("CLEFS:"):
            for item in ln[6:].split(";"):
                pid, _, clef = item.strip().partition("=")
                name, _, m = pid.partition("@")
                if m:
                    at.setdefault(name, []).append((mnum("m" + m), clef.strip()))
                else:
                    base[name] = clef.strip()
    out = []
    for pid, changes in at.items():
        now = {m: next((c for n, c in reversed(changes) if n <= m), base.get(pid)) for m in map(mnum, lines)}
        for clef in dict.fromkeys(now.values()):
            ms = [m for m, c in now.items() if c == clef]
            if clef != base.get(pid) and clef in _CLEF_HINT:
                hint = _CLEF_HINT[clef].strip(" ()").removesuffix(", in every system")
                out.append(f"{pid} has another clef in m{ms[0]}-m{ms[-1]}: {hint}")
    return "".join(f". {x}" for x in out)


def build_prompt(job: Job, s: System) -> str:
    from .runners.harness import _clef_hint

    lab = s.unit["unit"]
    m = re.match(r"p(\d+)s(\d+)$", lab)
    n_pages = len(job.log.get("located") or []) or 1
    if m:
        what = (f"This image is system {m.group(2)} of page {m.group(1)}/{n_pages}, cropped and enlarged."
                " Edges of the neighbouring systems may be visible at the top or bottom: ignore them.")
        if s.unit.get("warped"):
            what += (" The photo has been straightened staff by staff: all staff lines are horizontal"
                     " and evenly spaced; the staves are stacked without gaps.")
    else:
        what = "This image is one page of the score."
    parts = (job.log.get("overview") or {}).get("parts") or [{"id": p} for p in job.part_ids]
    parts_txt = "; ".join(f"{p['id']}={p.get('name', p['id'])}{_clef_hint(p)}" for p in parts)
    lines = measure_lines(s.unit["text"] or "")
    parts_txt += _clef_changes(job, lines)
    return USER.format(what=what, parts=parts_txt, first=mnum(lines[0]), last=mnum(lines[-1]),
                       cells=_ranges(s.cells, job.part_ids), text="\n".join(lines))


def apply(final: str, answer: str, cells: list[tuple[int, str]], part_ids: list[str],
          agreed: dict | None = None) -> tuple[str, list[dict], list[dict]]:
    """Take the marked cells from the answer into the final text. Returns the new text, the cells
    changed and the cells rejected (with the reason)."""
    new_lines = {mnum(ln): ln for ln in measure_lines(answer)}
    out, changed, rejected = [], [], []
    want = {}
    for m, p in cells:
        want.setdefault(m, []).append(p)
    bar = None
    for ln in final.splitlines():
        t = re.search(r"time=(\d+)/(\d+)", ln.split("|")[0]) if re.match(r"^m\d+", ln) else None
        if t:
            bar = Fraction(4 * int(t.group(1)), int(t.group(2)))
        if not re.match(r"^m\d+", ln) or mnum(ln) not in want:
            out.append(ln)
            continue
        m = mnum(ln)
        head, parts = arbiter.split_line(ln)
        theirs = arbiter.split_line(new_lines[m])[1] if m in new_lines else {}
        for p in want[m]:
            if p not in theirs:
                rejected.append({"measure": m, "part": p, "why": "not in the answer"})
                continue
            new = keep_lyrics(parts.get(p, ""), theirs[p].strip())
            new, kept = lock_agreed(parts.get(p, ""), new, (agreed or {}).get((m, p), set()))
            if new == parts.get(p, "").strip():
                continue
            why = (cell_ok(new, {q: b for q, b in parts.items() if q != p}, parts[p], bar) if p in parts
                   else "part not in the line")

            if why:
                rejected.append({"measure": m, "part": p, "why": why, "new": new})
                continue
            changed.append({"measure": m, "part": p, "old": parts[p], "new": new, **({"agreed_kept": kept} if kept else {})})
            parts[p] = new
        out.append(arbiter.join_line(head, parts, part_ids))
    return "\n".join(out) + ("\n" if final.endswith("\n") else ""), changed, rejected


def _key(provider: str, model: str, effort: str, prompt: str, image: bytes) -> str:
    h = hashlib.sha256()
    for x in (PROMPT_VERSION, provider, model, effort, prompt):
        h.update(x.encode() + b"\0")
    h.update(image)
    return h.hexdigest()[:16]


def ask(job: Job, s: System, outdir: Path, provider: str, model: str, effort: str, call) -> None:
    """One model call per system, stored under outdir; a stored answer is used again (free)."""
    import time

    from .runners.harness import SYSTEM_STRUCTURE

    image = (job.workdir / f"{s.unit['unit']}.jpg").read_bytes()
    s.prompt = build_prompt(job, s)
    f = outdir / f"{s.unit['unit']}.{_key(provider, model, effort, s.prompt, image)}.json"
    if f.exists():
        d = json.loads(f.read_text())
        s.answer, s.cost_usd, s.seconds, s.cached = d["answer"], d["cost_usd"], d["seconds"], True
        return
    t0 = time.perf_counter()
    try:
        res = call(provider, model, SYSTEM_STRUCTURE, [("image/jpeg", image)], s.prompt, effort=effort)
    except Exception as e:  # noqa: BLE001 - one failed system keeps the old reading
        s.error = f"{type(e).__name__}: {e}"[:300]
        return
    s.answer, s.cost_usd, s.seconds = res.text, res.cost_usd, time.perf_counter() - t0
    f.write_text(json.dumps({"unit": s.unit["unit"], "model": model, "effort": effort, "prompt": s.prompt,
                             "answer": s.answer, "cost_usd": s.cost_usd, "seconds": s.seconds,
                             "tokens": [res.input_tokens, res.output_tokens]}, ensure_ascii=False, indent=1))


def _errors(gt: Path, xml: Path):
    from . import evaluate

    r = evaluate.evaluate_files(gt, xml)
    note = Counter((e.part_index, e.gt_measure, e.kind, e.gt) for e in r.errors if e.kind in _NOTE_KINDS)
    lyric = sum(1 for e in r.errors if e.kind == "lyric")
    return r, note, lyric


def escalated_text(job: Job, sys_: list[System], outdir: Path, provider: str, model: str, effort: str, call,
                   parallel: int = 4) -> str:
    """Ask the model about every system in sys_ (stored answers are used again) and take the marked
    cells from the answers by the rules of apply(). Fills each System's answer, changed, rejected."""
    with ThreadPoolExecutor(max(1, parallel)) as ex:
        list(ex.map(lambda s: ask(job, s, outdir, provider, model, effort, call), sys_))
    text = job.final
    agreed = agreed_notes(job) if os.environ.get("ESCALATE_LOCK", "1") != "0" else {}
    for s in sys_:
        if s.answer is None:
            continue
        text, s.changed, s.rejected = apply(text, s.answer, s.cells, job.part_ids, agreed)
    return text


def summary(sys_: list[System]) -> dict:
    return {"cost_usd": round(sum(s.cost_usd for s in sys_), 4),
            "cost_paid_usd": round(sum(s.cost_usd for s in sys_ if not s.cached), 4),
            "seconds_max": round(max((s.seconds for s in sys_), default=0.0), 1),
            "seconds_sum": round(sum(s.seconds for s in sys_), 1),
            "failed": [f"{s.unit['unit']}: {s.error}" for s in sys_ if s.error],
            "cells_changed": sum(len(s.changed) for s in sys_),
            "cells_rejected": sum(len(s.rejected) for s in sys_)}


def changes(sys_: list[System]) -> list[dict]:
    return [{"unit": s.unit["unit"], "cells": s.cells, "changed": s.changed, "rejected": s.rejected,
             "error": s.error, "cached": s.cached} for s in sys_]


def estimate_usd(model: str, prompt: str) -> float:
    """Expected cost of one escalation call before it is made, from the length of its prompt. Fitted
    on 194 stored gpt-6.2-sol (effort high) answers (experiments/2026-12-21_escalation-marks-budget):
    input tokens 5419 + 0.227 per prompt character (mostly the image), output 0.841 per character
    - 604 (at least 300); cost 0.48 + 0.000886 ct per character, off by 0.6 ct (sd) per system.
    Other models: the same tokens at their price; a model without a price counts as gpt-6.2-sol."""
    from . import llm

    n = len(prompt)
    inp, out = int(5419 + 0.227 * n), int(max(300, 0.841 * n - 604))
    name = model.split("/")[-1].split(":")[0]
    return llm._cost(name if name in llm.PRICES else "gpt-6.2-sol", inp, out, 0, 0)


def within_cap(job: Job, sys_: list[System], model: str, cap_usd: float | None) -> list[System]:
    """The systems in the order given (most marked cells first) as long as their estimated cost
    stays within cap_usd; the first that would pass it ends the list (as measured for E3)."""
    if cap_usd is None:
        return sys_
    out, total = [], 0.0
    for s in sys_:
        s.prompt = s.prompt or build_prompt(job, s)
        est = estimate_usd(model, s.prompt)
        if total + est > cap_usd:
            break
        out.append(s)
        total += est
    return out


CHANGED_WHY = "re-read by a second model, its reading taken"


def remark(spots: list[dict], sys_: list[System], part_ids: list[str]) -> list[dict]:
    """The marks after the escalation (E2, experiments/2026-12-21_escalation-marks-budget): a cell
    the stronger model read the same way loses its mark (1 error in 413 such cells, as safe as an
    unmarked cell); a changed cell keeps it with CHANGED_WHY (5.6 % wrong); a rejected cell, and every
    cell of a system not asked or not answered, keeps its mark as it was."""
    same, changed = set(), set()
    for s in sys_:
        if s.answer is None:
            continue
        ch = {(int(c["measure"]), c["part"]) for c in s.changed}
        rj = {(int(c["measure"]), c["part"]) for c in s.rejected}
        changed |= ch
        same |= {c for c in s.cells if c not in ch and c not in rj}
    out = []
    for sp in spots:
        parts = range(len(part_ids)) if sp.get("part") is None else [sp["part"]]
        cells = [(m, pi) for m in range(int(sp["first"]), int(sp["last"]) + 1) for pi in parts if pi < len(part_ids)]
        if not any((m, part_ids[pi]) in same or (m, part_ids[pi]) in changed for m, pi in cells):
            out.append(sp)  # nothing of it was asked about
            continue
        for m, pi in cells:
            c = (m, part_ids[pi])
            if c in same:
                continue
            new = {**sp, "first": m, "last": m, "part": pi}
            if c in changed:
                new.update(why=CHANGED_WHY, code="escalated", was=sp.get("code", ""))
            out.append(new)
    merged = []  # neighbouring measures of one part with the same reason become one spot again
    for sp in sorted(out, key=lambda x: (x["part"] is None, x["part"] if x["part"] is not None else -1,
                                          x.get("code", ""), x.get("why", ""), x["first"])):
        last = merged[-1] if merged else None
        if (last and last["part"] == sp["part"] and last.get("code") == sp.get("code") and last.get("why") == sp.get("why")
                and last.get("was") == sp.get("was") and sp["first"] <= last["last"] + 1):
            last["last"] = max(last["last"], sp["last"])
        else:
            merged.append(dict(sp))
    return merged


SUGGEST_SHARE = 0.035  # owner, 2026-12-22 (experiments/2026-12-22_escalation-by-input; docs/PLAN.md, E6)


def suggestion(workdir: Path, kind: str, model: str, cap_usd: float | None) -> dict:
    """Is escalating this finished reading worth asking for, and what would it cost? No model call.
    suggested: a photo job whose second reading ran and in which at least SUGGEST_SHARE of the cells
    (measure x part) are marked; for a PDF never (the owner's decision: most are at 99 % without it, and
    those that are not hardly gain). reason says why not: pdf, no_second_reading, few_marks, done (it
    was already part of the reading). systems and estimate_usd: what would be asked within cap_usd."""
    job = load_job(workdir)
    total = len({mnum(ln) for ln in measure_lines(job.final)}) * len(job.part_ids)
    marked = marked_cells(job)
    every = systems(job, marked)
    every.sort(key=lambda s: -len(s.cells))
    sys_ = within_cap(job, every, model, cap_usd)
    for s in sys_:
        s.prompt = s.prompt or build_prompt(job, s)
    share = len(marked) / total if total else 0.0
    reason = ("done" if job.log.get("escalation") else "pdf" if kind != "photo"
              else "no_second_reading" if job.log.get("second_reading") != "ok"
              else "few_marks" if share < SUGGEST_SHARE or not sys_ else "")
    return {"suggested": not reason, "reason": reason, "share": round(share, 4), "cells_marked": len(marked),
            "cells": total, "systems": len(sys_), "systems_marked": len(every),
            "estimate_usd": round(sum(estimate_usd(model, s.prompt) for s in sys_), 4)}


def run_step(workdir: Path, provider: str, model: str, effort: str, call, parallel: int = 8,
             cap_usd: float | None = None) -> tuple[str, dict, list[dict]]:
    """The harness step (+escalate): escalate the reading the harness has just written to workdir
    (scoretext.txt, log.json with its marks, the system images, homr/disputes.json). Systems are
    asked in the order of their marked cells, as long as the estimated cost stays within cap_usd
    (None: all). Answers are kept under workdir/escalate, so the same job run again into the same
    folder pays nothing for them. Returns the escalated text, a report for the log and the marks
    after the escalation (remark); text and marks are those of the reading when nothing is marked
    or the escalated text would not parse. call(provider, model, system, images, user, effort=...)
    -> LLMResult; a call that raises leaves its system as it was."""
    job = load_job(workdir)
    spots = job.log.get("uncertain_spots") or []
    every = systems(job, marked_cells(job))
    every.sort(key=lambda s: -len(s.cells))
    sys_ = within_cap(job, every, model, cap_usd)
    rep = {"version": ESCALATE_VERSION, "model": f"{provider}:{model}", "effort": effort,
           "systems": len(sys_), "cells": sum(len(s.cells) for s in sys_),
           "systems_marked": len(every), "cells_marked": sum(len(s.cells) for s in every),
           "systems_total": len(job.log.get("units", [])),
           **({"cap_usd": cap_usd, "estimate_usd": round(sum(estimate_usd(model, s.prompt) for s in sys_), 4)}
              if cap_usd is not None else {})}
    if not sys_:
        return job.final, {**rep, **summary(sys_)}, spots
    outdir = workdir / "escalate"
    outdir.mkdir(exist_ok=True)
    text = escalated_text(job, sys_, outdir, provider, model, effort, call, parallel)
    try:
        scoretext.parse(text, "written")
    except Exception as e:  # noqa: BLE001 - the escalation broke the text: keep the reading as it was
        rep["parse_error"] = repr(e)[:300]
        text = job.final
    new_spots = spots if "parse_error" in rep else remark(spots, sys_, job.part_ids)
    (outdir / "changes.json").write_text(json.dumps(changes(sys_), ensure_ascii=False, indent=1))
    rep.update(marks_before=len(marked_cells(job)), marks_after=_count_cells(new_spots, job.part_ids))
    return text, {**rep, **summary(sys_)}, new_spots


def _count_cells(spots: list[dict], part_ids: list[str]) -> int:
    return len({(m, p) for sp in spots for m in range(int(sp["first"]), int(sp["last"]) + 1)
                for p in (range(len(part_ids)) if sp.get("part") is None else [sp["part"]])})


def escalate_job(job: Job, outdir: Path, provider: str, model: str, effort: str = "high", call=None,
                 with_homr: bool = False, max_systems: int | None = None, parallel: int = 4,
                 gt: Path | None = None, dry_run: bool = False) -> dict:
    """Escalate one job; with gt, score the run's text and the escalated one against it."""
    if call is None:
        from . import llm

        call = llm.complete
    outdir.mkdir(parents=True, exist_ok=True)
    sys_ = systems(job, marked_cells(job, with_homr))
    sys_.sort(key=lambda s: -len(s.cells))
    sys_ = sys_[:max_systems] if max_systems is not None else sys_
    row = {"piece": job.piece, "input": job.kind, "model": model, "effort": effort, "version": ESCALATE_VERSION,
           "systems": len(sys_), "cells": sum(len(s.cells) for s in sys_),
           "systems_total": len(job.log.get("units", []))}
    if dry_run:
        for s in sys_:
            s.prompt = build_prompt(job, s)
        row["prompt_chars"] = sum(len(s.prompt) for s in sys_)
        return row
    text = escalated_text(job, sys_, outdir, provider, model, effort, call, parallel)
    xml = outdir / "escalated.musicxml"
    (outdir / "escalated.scoretext.txt").write_text(text)
    try:
        scoretext.to_musicxml(text, xml, pitch_mode="written")
    except Exception as e:  # noqa: BLE001 - keep the run's text: the escalation broke the parse
        row["parse_error"] = repr(e)[:300]
        text = job.final
        scoretext.to_musicxml(text, xml, pitch_mode="written")
    row.update(summary(sys_))
    (outdir / "changes.json").write_text(json.dumps(changes(sys_), ensure_ascii=False, indent=1))
    if gt is not None:
        before_xml = outdir / "run.musicxml"
        scoretext.to_musicxml(job.final, before_xml, pitch_mode="written")
        rb, nb, lb = _errors(gt, before_xml)
        ra, na, la = _errors(gt, xml)
        row.update({"errors_before": rb.counts.note_errors, "errors_after": ra.counts.note_errors,
                    "fixed": sum((nb - na).values()), "introduced": sum((na - nb).values()),
                    "lyric_errors_before": lb, "lyric_errors_after": la,
                    "accuracy_before": rb.summary()["note_accuracy"], "accuracy_after": ra.summary()["note_accuracy"]})
    return row
