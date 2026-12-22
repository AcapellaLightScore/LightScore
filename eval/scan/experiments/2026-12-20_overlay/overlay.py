"""Our reading drawn over the page: every note of a stored run is placed on the system image it was
read from and compared with the ink there. No model is called, no GT is needed.

    black  our note lies on a printed notehead
    red    our note, but the print has its notehead on another line or space (or none at all)
    blue   a printed notehead we have no note for
    amber  position not certain enough to judge

Idea: https://overlay.johnhboyer.com (text over a book scan). Placement: x from homr's note positions
(all staves of a system share their onsets), y from our own pitch, the clef and the traced staff lines.

    python overlay.py <work dir of a run> <out dir> p5s1 p5s2 ...    draw systems (measure.py: the numbers)
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from scaneval import arbiter, homr
from scaneval import staffwarp as sw
from scaneval.scoretext import parse_duration

S = 24  # px per staff space in the straightened staff the check works on
UP = 7.0  # staff spaces kept above and below the middle line
BOTTOM = {"treble": 4 * 7 + 2, "treble8": 3 * 7 + 2, "bass": 2 * 7 + 4}  # sounding E4, E3, G2
_VOICES = re.compile(r'&(?=(?:[^"]*"[^"]*")*[^"]*$)')


@dataclass
class Note:
    part: int
    staff: int
    measure: str
    onset: float
    ql: float
    step: int  # diatonic number, C4 = 28
    clef: str
    x: float | None = None  # system image px
    sure: bool = False  # homr gave this very note its x
    verdict: str = ""  # ok, red, amber
    best: int | None = None  # where the ink has the head instead (steps from ours)
    score: float = 0.0
    hx: float | None = None  # x of the head found

    @property
    def pos(self) -> int:  # steps above the bottom line
        return self.step - BOTTOM[self.clef]


@dataclass
class System:
    unit: str
    gray: np.ndarray
    staves: list
    notes: list[Note]
    strips: list[np.ndarray] = field(default_factory=list)
    x0: int = 0
    scale: float = 1.0
    blue: list[tuple[int, float, int]] = field(default_factory=list)  # staff, x, pos


def _ql(dur: str) -> float:
    try:
        return float(parse_duration(dur))
    except ValueError:  # homr writes a dotted triplet note as "4t."
        return float(parse_duration(dur.replace("t", ""))) * (2 / 3 if "t" in dur else 1)


def voices(body: str) -> list[arbiter.Cell]:
    return [c for c in (arbiter.parse_cell(v.strip()) for v in _VOICES.split(body)) if c]


def clefs_of(header: str) -> dict[str, list[tuple[int, str]]]:
    out: dict[str, list[tuple[int, str]]] = {}
    for item in header.partition(":")[2].split(";"):
        k, _, v = item.strip().partition("=")
        pid, _, at = k.partition("@")
        if v in BOTTOM:
            out.setdefault(pid, []).append((int(at or 0), v))
    return {k: sorted(v) for k, v in out.items()}


def _align(a: list, b: list) -> list[tuple[int, int]]:
    """our events and homr's in one measure: cheapest monotone pairing; (rest, quarter length, step)"""
    n, m = len(a), len(b)
    c = np.zeros((n + 1, m + 1))
    c[:, 0], c[0] = np.arange(n + 1), np.arange(m + 1)

    def cost(p, q):
        if p[0] != q[0]:
            return 1.9
        return 0.5 * (p[1] != q[1]) + (0 if p[0] else 0.15 * min(4, abs(p[2] - q[2])))
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            c[i, j] = min(c[i - 1, j] + 1, c[i, j - 1] + 1, c[i - 1, j - 1] + cost(a[i - 1], b[j - 1]))
    out, i, j = [], n, m
    while i and j:
        if abs(c[i, j] - c[i - 1, j - 1] - cost(a[i - 1], b[j - 1])) < 1e-9:
            if a[i - 1][0] == b[j - 1][0]:
                out.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif abs(c[i, j] - c[i - 1, j] - 1) < 1e-9:
            i -= 1
        else:
            j -= 1
    return out[::-1]


def load(work: Path, unit: str, header: list[str], final: dict[str, str]) -> System | None:
    img = work / "homr" / f"{unit}.jpg"
    gray = cv2.imread(str(img), cv2.IMREAD_GRAYSCALE)
    if gray is None or not img.with_suffix(".homr.log").exists():
        return None
    parts = [p.strip().partition("=")[0] for p in header[0].partition(":")[2].split(";")]
    clefs = clefs_of(header[1])
    log = {u["unit"]: u for u in json.loads((work / "log.json").read_text())["units"]}
    nums = re.findall(r"(?m)^\s*m(\d+)", log[unit]["text"] or "")
    cells = [arbiter.split_line(final[n])[1] for n in nums if n in final]
    nums = [n for n in nums if n in final]
    hs = homr.read(img) or []
    if not cells or not hs:
        return None
    if len(hs) * 2 == len(parts):
        two, owner = True, [i // 2 for i in range(len(parts))]
    else:
        two = False
        rhythm = [[[e[2] for v in voices(c.get(p, ""))[:1] for e in v.events] for c in cells] for p in parts]
        owner = arbiter.assign_staves(hs, rhythm)
    traces, _ = sw.trace_staves(gray, arbiter.staff_hints(hs))
    if len(traces) != len(hs):
        geo = arbiter.system_geometry(gray, len(hs), arbiter.staff_hints(hs))
        if geo is None:
            return None
        traces = geo.staves
    notes: list[Note] = []
    per_measure: list[list[tuple[float, float]]] = [[] for _ in cells]  # (onset, x) over all staves
    rows = []
    for pi, pid in enumerate(parts):
        w = owner[pi]
        if w is None:
            continue
        st = hs[w]
        if len(st.measures) != len(cells) and not two:
            st = arbiter.resegment(st, [(voices(c.get(pid, "")) or [None])[0] for c in cells])
        for li, c in enumerate(cells):
            cl = "treble"
            for at, name in clefs.get(pid, []):
                if at <= int(nums[li]):
                    cl = name
            meas = st.measures[li] if li < len(st.measures) and (len(st.measures) == len(cells)) else []
            theirs = [(e.rest, _ql(e.dur), max(e.steps()) if e.pitches else 0) for e in meas]
            for v in voices(c.get(pid, "")):
                t, mine = 0.0, []
                for _, rest, d, ps in v.events:
                    q = float(parse_duration(d))
                    mine.append((rest, q, max((arbiter._num(s, o) for s, o in ps), default=0), t, ps))
                    t += q
                # homr writes tenor staves an octave up: compare shapes after a whole-octave shift
                d = [a[2] - b[2] for a, b in zip([m for m in mine if not m[0]], [x for x in theirs if not x[0]])]
                off = 7 * round(float(np.median(d)) / 7) if d else 0
                at = dict(_align([(r, q, s - off) for r, q, s, _, _ in mine], theirs))
                for i, (rest, q, _, on, ps) in enumerate(mine):
                    x = meas[at[i]].x if i in at else None
                    if x is not None and not rest:
                        per_measure[li].append((on, x))
                    for s_, o in ps:
                        rows.append((li, Note(pi, w, nums[li], on, q, arbiter._num(s_, o), cl, x, x is not None)))
    for li, nt in rows:
        if nt.x is None:
            same = [x for on, x in per_measure[li] if abs(on - nt.onset) < 1e-6]
            if same:
                nt.x, nt.sure = float(np.median(same)), True
            elif per_measure[li]:
                by: dict[float, list[float]] = {}
                for on, x in per_measure[li]:
                    by.setdefault(on, []).append(x)
                on = sorted(by)
                xs = [float(np.median(by[o])) for o in on]
                if on[0] <= nt.onset <= on[-1]:
                    nt.x = float(np.interp(nt.onset, on, xs))
        if nt.x is not None:
            notes.append(nt)
    sy = System(unit, gray, traces, notes)
    sy.x0 = max(0, min(t.x0 for t in traces) - sw.STRIP)
    x1 = min(gray.shape[1], max(t.x1 for t in traces) + sw.STRIP)
    sy.scale = S / float(np.median([np.median(t.ss) for t in traces]))
    g = gray.astype(np.float32)
    bg = cv2.GaussianBlur(cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8)), (0, 0), 12)
    ink = np.clip((bg.astype(np.float32) - g) / np.maximum(40, bg - np.percentile(g, 1)), 0, 1)
    for t in traces:
        sy.strips.append(_strip(ink, t, sy.x0, x1, sy.scale))
    return sy


def _strip(ink, t, x0, x1, scale):
    w, h = int((x1 - x0) * scale), int(2 * UP * S) + 1
    sx = x0 + np.arange(w, dtype=np.float32) / scale
    xc = np.clip(sx, t.xs[0], t.xs[-1])
    v = (np.arange(h, dtype=np.float32) - UP * S) / S
    my = t.y(xc)[None, :] + v[:, None] * t.s(xc)[None, :]
    return cv2.remap(ink, np.repeat(sx[None], h, 0).astype(np.float32), my.astype(np.float32), cv2.INTER_LINEAR)


# ---------------------------------------------------------------- how much a spot looks like a notehead

def _kernel(hollow: bool) -> np.ndarray:
    """+1 where a head has ink, -1 around it; tilted ellipse, staff-line rows through the middle and
    half-way are left out of the surround so that a line does not count against a head"""
    r = int(0.95 * S)
    y, x = np.mgrid[-r:r + 1, -r:r + 1] / S
    a = np.deg2rad(-22)
    u, v = x * np.cos(a) + y * np.sin(a), -x * np.sin(a) + y * np.cos(a)
    e = (u / 0.64) ** 2 + (v / 0.44) ** 2
    k = np.zeros_like(e)
    inside = e <= 1
    if hollow:
        hole = (u / 0.46) ** 2 + (v / 0.2) ** 2 <= 1
        k[inside & ~hole] = 1 / (inside & ~hole).sum()
        k[hole] = -0.45 / hole.sum()
    else:
        k[inside] = 1 / inside.sum()
    ring = (e > 1.5) & (np.abs(x) < 0.8) & (np.abs(y) < 0.85)
    k[ring] = -(0.55 if hollow else 1.0) / ring.sum()
    return k.astype(np.float32)


def responses(strip: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """per pixel: filled head, hollow head (staff lines taken out first)"""
    lines = cv2.morphologyEx(strip, cv2.MORPH_OPEN, np.ones((1, int(3.2 * S)), np.uint8))
    thick = cv2.morphologyEx(strip, cv2.MORPH_OPEN, np.ones((max(3, int(0.3 * S)), 1), np.uint8))
    clean = np.where(lines > 0.25, np.minimum(strip, thick), strip)
    beams = cv2.morphologyEx(clean, cv2.MORPH_OPEN, np.ones((max(2, int(0.12 * S)), int(2.1 * S)), np.uint8))
    beams = cv2.dilate(beams, np.ones((int(0.3 * S), 3), np.uint8))
    clean = clean * (beams < 0.35)
    clean = np.minimum(1, clean * 1.15)
    return cv2.filter2D(clean, -1, _kernel(False)), cv2.filter2D(clean, -1, _kernel(True))


def _row(pos: float) -> float:
    return UP * S - (pos - 4) * S / 2


@dataclass
class Head:
    x: float  # system image px
    pos: int
    score: float
    hollow: bool
    exact: float = 0.0  # position before rounding to a line or space


def heads(sy: System) -> list[list[Head]]:
    """Per staff: the spots that look like a printed notehead, left to right."""
    out = []
    for strip in sy.strips:
        F, H = responses(strip)
        H = H * 1.25  # the hollow pattern answers more weakly
        R = np.maximum(F, H)
        near = np.ones((int(0.7 * S) | 1, int(0.9 * S) | 1), np.uint8)
        found = []
        for y, x in zip(*np.nonzero((R == cv2.dilate(R, near)) & (R >= 0.34))):
            exact = 4 - (y - UP * S) / (S / 2)
            found.append(Head(sy.x0 + x / sy.scale, int(round(exact)), float(R[y, x]), bool(H[y, x] > F[y, x]),
                              float(exact)))
        out.append(sorted(found, key=lambda h: h.x))
    return out


def check(sy: System, found: list[list[Head]] | None = None) -> None:
    """Pairs our notes with the printed heads, staff by staff, keeping the order. A note paired with
    a head on its own line or space is "ok", with a head elsewhere "red", with none "amber"; a clear
    head nobody took is blue."""
    found = found or heads(sy)
    sy.blue = []
    start = min((n.x for n in sy.notes), default=0)
    for w, hs in enumerate(found):
        sp = float(np.median(sy.staves[w].ss))
        events: dict[tuple, list[Note]] = {}
        for n in sy.notes:
            if n.staff == w:
                events.setdefault((int(n.measure), n.onset), []).append(n)
        ev = [events[k] for k in sorted(events)]
        if not ev:
            continue
        last = max(n.x for e in ev for n in e)
        cols: list[list[Head]] = []
        for h in hs:
            if h.x < start - 2.5 * sp:
                continue
            if cols and h.x - cols[-1][0].x < 0.7 * sp:
                cols[-1].append(h)
            else:
                cols.append([h])
        for e, c in _pair(ev, cols, sp):
            for n in e:
                _judge(n, c, {m.pos for m in e})
            if c:
                for h in c:
                    h.score = -1 if any(n.verdict != "amber" and abs(n.pos + (n.best or 0) - h.pos) <= 1 for n in e) else h.score
        lo, hi = min(n.pos for e in ev for n in e) - 2, max(n.pos for e in ev for n in e) + 2
        for h in hs:
            if h.score >= (0.72 if h.hollow else 0.6) and abs(h.exact - h.pos) < 0.33 and start - sp < h.x < last + 4 * sp and lo <= h.pos <= hi:
                sy.blue.append((w, h.x, h.pos))


def _judge(n: Note, col: list[Head] | None, claimed: set[int]) -> None:
    n.verdict, n.best, n.score = "amber", None, 0.0
    if not col:
        return
    own = sorted((h for h in col if abs(h.exact - n.pos) < 0.7), key=lambda h: abs(h.exact - n.pos))
    if own:
        n.verdict, n.hx, n.score = "ok", own[0].x, own[0].score
        return
    free = [h for h in col if h.pos not in claimed and h.score >= 0.53]
    if free:
        h = min(free, key=lambda h: abs(h.pos - n.pos) - 2 * h.score)
        n.verdict, n.best, n.hx, n.score = "red", h.pos - n.pos, h.x, h.score


def _pair(ev: list[list[Note]], cols: list[list[Head]], sp: float) -> list[tuple[list[Note], list[Head] | None]]:
    ex = [float(np.median([n.x for n in e])) for e in ev]
    for i in range(1, len(ex)):  # a note cannot stand left of the one before it: homr's x is off there
        if ex[i] < ex[i - 1]:
            after = [x for x in ex[i + 1:i + 4] if x >= ex[i]]
            before = ex[i - 2] if i > 1 else -1e9
            if ex[i] > before and after:
                ex[i - 1] = (max(before, ex[i] - 4 * sp) + ex[i]) / 2
            else:
                ex[i] = ex[i - 1]
    ep = [sorted({n.pos for n in e}) for e in ev]
    cx = [c[0].x for c in cols]
    top = [max(h.score for h in c) for c in cols]
    N, M = len(ev), len(cols)

    def cost(i, c, x):
        d = abs(x - ex[i]) / sp
        if d > 8:
            return 9.0
        miss = 0.0
        for p in ep[i]:
            k = min((max(0.0, abs(h.exact - p) - 0.3) + (0.6 - min(0.6, h.score)) * 3 for h in c), default=9)
            miss += 0 if k < 0.2 else min(0.75, 0.28 + 0.1 * k) if k >= 0.6 else 0.45 * k
        return min(0.16 * d, 0.6 + 0.02 * d) + miss / len(ep[i])
    skip = [0.1 + 1.2 * max(0.0, t - 0.34) for t in top]
    C = np.full((N + 1, M + 1), 1e9)
    back = np.zeros((N + 1, M + 1), int)
    C[0, 0] = 0
    for j in range(1, M + 1):
        C[0, j], back[0, j] = C[0, j - 1] + skip[j - 1], 2
    for i in range(1, N + 1):
        C[i, 0], back[i, 0] = C[i - 1, 0] + 1.05, 1
        for j in range(1, M + 1):
            opt = [(C[i - 1, j] + 1.05, 1), (C[i, j - 1] + skip[j - 1], 2),
                   (C[i - 1, j - 1] + cost(i - 1, cols[j - 1], cx[j - 1]), 3)]
            if j > 1 and len(ep[i - 1]) > 1 and cx[j - 1] - cx[j - 2] < 1.5 * sp:  # a second: heads side by side
                opt.append((C[i - 1, j - 2] + cost(i - 1, cols[j - 1] + cols[j - 2], (cx[j - 1] + cx[j - 2]) / 2), 4))
            C[i, j], back[i, j] = min(opt)
    out, i, j = [], N, M
    while i or j:
        b = back[i, j]
        if b == 2:
            j -= 1
        elif b == 1:
            out.append((ev[i - 1], None))
            i -= 1
        else:
            out.append((ev[i - 1], cols[j - 1] if b == 3 else cols[j - 2] + cols[j - 1]))
            i, j = i - 1, j - (1 if b == 3 else 2)
    return out[::-1]


# ---------------------------------------------------------------- picture

RED, BLUE, AMBER = (208, 16, 16), (26, 90, 224), (225, 150, 0)


def draw(sy: System, zoom: float = 2.0) -> np.ndarray:
    z = zoom
    g = cv2.resize(sy.gray, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC).astype(np.float32)
    g = np.clip((g - np.percentile(g, 1)) / max(1, np.percentile(g, 70) - np.percentile(g, 1)), 0, 1)
    page = 255 - (1 - g)[..., None] * (255 - np.array([120, 150, 215], np.float32))  # ink in pale blue
    ink = (1 - g)[..., None]

    def head(w, x, pos, rgb, hollow=False, solid=True, grow=1.0):
        t = sy.staves[w]
        s = float(t.s(x)) * z
        c = (int(x * z * 8), int((float(t.y(x)) * z - (pos - 4) * s / 2) * 8))
        ax = (int(0.66 * s * 8 * grow), int(0.46 * s * 8 * grow))
        m = np.zeros(page.shape[:2], np.float32)
        cv2.ellipse(m, c, ax, -20, 0, 360, 1, -1 if solid else max(2, int(0.13 * s)), cv2.LINE_AA, 3)
        return m[..., None]
    for n in sy.notes:
        if n.verdict == "ok":
            m = head(n.staff, n.hx, n.pos, None)
            page = page * (1 - m) + m * (255 * (1 - ink) + ink * 15)
    for n in sy.notes:
        if n.verdict == "red":
            m = head(n.staff, n.hx, n.pos, None)
            col = np.array(RED, np.float32) * (1 - 0.8 * ink)
            page = page * (1 - m) + m * col
            b = head(n.staff, n.hx, n.pos + n.best, None)
            page = page * (1 - b * ink) + b * ink * np.array(BLUE, np.float32)
        elif n.verdict == "amber":
            m = head(n.staff, n.x, n.pos, None, solid=False, grow=1.15)
            page = page * (1 - m) + m * np.array(AMBER, np.float32)
    for w, x, pos in sy.blue:
        b = head(w, x, pos, None)
        page = page * (1 - b * ink) + b * ink * np.array(BLUE, np.float32)
        r = head(w, x, pos, None, solid=False, grow=1.7)
        page = page * (1 - r) + r * np.array(BLUE, np.float32)
    return np.clip(page, 0, 255).astype(np.uint8)[..., ::-1]


def systems(work: Path, only: list[str] | None = None):
    text = (work / "scoretext.txt").read_text().splitlines()
    final = {m.group(1): ln for ln in text if (m := re.match(r"\s*m(\d+)", ln))}
    for u in json.loads((work / "log.json").read_text())["units"]:
        if only and u["unit"] not in only:
            continue
        sy = load(work, u["unit"], text[:2], final)
        if sy is None:
            print(u["unit"], "not placed")
            continue
        yield sy


if __name__ == "__main__":
    work, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for sy in systems(work, sys.argv[3:]):
        check(sy)
        cv2.imwrite(str(out / f"{work.name.split('__harness')[0]}_{sy.unit}.png"), draw(sy))
        v = [n.verdict for n in sy.notes]
        print(sy.unit, {k: v.count(k) for k in ("ok", "red", "amber")}, "blue", len(sy.blue))
        for n in sy.notes:
            if n.verdict != "ok":
                print("   ", n.verdict, f"m{n.measure} part {n.part} onset {n.onset:g} {arbiter._name(n.step)}"
                      f" score {n.score:.2f}", f"-> {arbiter._name(n.step + n.best)}" if n.best else "")
