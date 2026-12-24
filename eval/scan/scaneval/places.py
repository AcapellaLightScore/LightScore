"""Where every measure lies on the pictures the caller gave, and which measures as sung are uncertain.

For people who check a result: the app moves the original along with the notes and marks the same places on both
sides. Worked out after the reading from the work folder alone (no model call); nothing here changes the notes.

    find(workdir, sung_file, printed_file, spots)
    -> {"printed": [{"number", "page", "shape": [[x, y] x 6] | None, "staves": [the same | None per part]}],
        "lines": [index into staves | None per part of the sung file],
        "sung": [index into printed | None per measure of the sung file],
        "uncertain": [{"measure": 1.., "parts": [indices into the sung file's parts], "code"}]}

page counts the caller's pictures from 1; a shape goes round the measure (top left, top middle, top right, bottom
right, bottom middle, bottom left) in fractions of that picture (turns and the small deskewing of a photo are undone):
its sides lean with the barlines, top and bottom bend with the staves. A measure that was not found has page None.

How: the staves are traced on the prepared page (staffwarp), a lost one on the flattened page (_traces). The second reader's note positions say roughly where a
measure ends and the next begins; between the two stands the barline, dark in all staves at once (leaning on a photo).
Which of the dark columns are barlines and which are stems is settled by the notes that were read (barlines.find).
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np

from . import arbiter, barlines, compare, homr
from . import staffwarp as sw

_LINE = re.compile(r"m(\S+)")


def _back(notes: list[str], w: int, h: int):
    """Point on the prepared page (w x h) -> fraction of the caller's picture: its notes undone, last first."""
    steps = []
    for n in notes:
        if n.startswith("rotated 90"):
            steps.append(("quarter", 0.0))
        elif n.startswith("rotated 180"):
            steps.append(("half", 0.0))
        elif (m := re.match(r"deskewed ([+-][\d.]+)", n)):
            steps.append(("skew", float(m.group(1))))

    def f(x: float, y: float) -> tuple[float, float]:
        W, H = w, h
        for kind, deg in reversed(steps):
            if kind == "half":
                x, y = W - x, H - y
            elif kind == "skew":  # preprocess._rotate: about the centre, same canvas
                inv = cv2.invertAffineTransform(cv2.getRotationMatrix2D((W / 2, H / 2), deg, 1.0))
                x, y = inv @ np.array([x, y, 1.0])
            else:  # np.rot90(gray, 1): the picture's right edge came to the top
                x, y, W, H = H - y, x, H, W
        return min(1.0, max(0.0, x / W)), min(1.0, max(0.0, y / H))
    return f


SHEARS = np.arange(-0.16, 0.161, 0.01)  # how far a barline may lean on a photo: columns per row


def _bars(ink: np.ndarray, staves: list) -> tuple[np.ndarray, np.ndarray, float, list, list]:
    """Barline candidates of a system: their columns at the system's middle height, how dark each is (0..1, the mean
    over the staves), the common lean, and per staff its height and columns. A stem is as dark in one staff, only a barline is so in all of them."""
    h, w = ink.shape
    xs = np.arange(w)
    v = np.linspace(-1.9, 1.9, 39)
    near = cv2.dilate(ink, np.ones((1, 7), np.uint8))
    rows, prof = [], []
    for st in staves:
        y, s = st.y(xs), st.s(xs)
        r = np.clip((y[None, :] + v[:, None] * s[None, :]).round().astype(int), 0, h - 1)
        # a column with ink over the full height of the staff; a black smear is dark above and below it, too
        dark = near[r, xs[None, :]].mean(axis=0)
        out = np.clip((y[None, :] + np.array([-3.4, -2.9, 2.9, 3.4])[:, None] * s[None, :]).round().astype(int), 0, h - 1)
        # a stem has a note head or a flag at its side, a barline has white there (between the staff lines)
        gaps = np.array([-1.65, -1.5, -1.35, -0.65, -0.5, -0.35, 0.35, 0.5, 0.65, 1.35, 1.5, 1.65])
        rg = np.clip((y[None, :] + gaps[:, None] * s[None, :]).round().astype(int), 0, h - 1)
        side = np.zeros(w)
        for d in (-0.75, -0.5, 0.5, 0.75):
            at = np.clip((xs + d * s).round().astype(int), 0, w - 1)
            side = np.maximum(side, ink[rg, at[None, :]].reshape(4, 3, w).mean(axis=1).max(axis=0))
        prof.append(np.clip((dark - 0.5) * 2, 0, 1) * (1 - 0.25 * near[out, xs[None, :]].mean(axis=0)) * (1 - 0.5 * side))
        rows.append(float(np.median(st.ys)))
    mid = (rows[0] + rows[-1]) / 2
    leans = list(SHEARS) if len(staves) > 1 else [0.0]
    all_c = [np.mean([np.interp(xs + k * (y - mid), xs, p, left=0, right=0) for y, p in zip(rows, prof)], axis=0) for k in leans]
    i = int(np.argmax([float((c ** 6).sum()) for c in all_c]))  # few full columns count more than many half ones
    lean = leans[i]
    c = np.max(all_c[max(0, i - 6):i + 7], axis=0)  # on a curved page the lean changes from left to right
    sp = float(np.median([np.median(q.ss) for q in staves]))
    found: list[int] = []
    for x in np.argsort(-c):  # the darkest first; nothing else within one staff space
        if c[x] < 0.45 or len(found) > 400:
            break
        if all(abs(x - q) > sp for q in found):
            found.append(int(x))
    found.sort()
    return np.array(found, float), c[found] if found else np.array([]), float(lean), rows, prof


def _borders(ink, staves, n: int, windows: list[list[tuple[float, float]]], notes: tuple | None) -> list[tuple[float, float]]:
    """The n + 1 borders of a system's measures: page column at the system's middle height, and lean.
    windows: per inner border the stretches (last note before it, first note after it) seen by the second reader,
    one per staff; notes: (first note, last note) of the system."""
    sp = float(np.median([np.median(s.ss) for s in staves]))
    left, right = float(np.median([s.x0 for s in staves])), float(np.median([s.x1 for s in staves]))
    if notes:
        left, right = max(left, notes[0] - 16 * sp), min(right, notes[1] + 30 * sp)
        left, right = min(left, notes[0] - sp), max(right, notes[1] + sp)
    xs, dark, lean, rows, prof = _bars(ink, staves)
    mid, cols = (rows[0] + rows[-1]) / 2, np.arange(ink.shape[1])

    def own(x: float) -> tuple[float, float]:  # this barline's own place and lean, near what the system says
        tries = [(np.mean([np.interp(x + d + k * (y - mid), cols, p, left=0, right=0) for y, p in zip(rows, prof)])
                  - 0.02 * abs(d) / sp - 0.3 * abs(k - lean), x + d, k)
                 for k in (np.arange(lean - 0.07, lean + 0.071, 0.01) if len(staves) > 1 else [lean])
                 for d in np.arange(-0.5, 0.51, 0.125) * sp]
        q = max(tries, key=lambda t: t[0])
        return (float(q[1]), float(q[2])) if q[0] > 0.4 else (x, lean)

    def done(inner: list[float]) -> list[tuple[float, float]]:
        return [(left, lean), *map(own, inner), (right, lean)]
    keep = (xs > left + 3 * sp) & (xs < right - 1.5 * sp)
    xs, dark = xs[keep], dark[keep]
    if n == 1:
        return done([])
    even = [left + (right - left) * i / n for i in range(1, n)]
    guess = [float(np.median([(a + 2 * b) / 3 for a, b in w])) if w else None for w in windows] if windows else [None] * (n - 1)
    # Which candidate is which border: in order, as dark as possible, and between the notes the reader saw around it.
    cand = [(float(x), float(d), False) for x, d in zip(xs, dark)] + [(g, 0.0, True) for g in (g if g is not None else e
                                                                      for g, e in zip(guess, even))]
    cand.sort()
    best = {-1: (0.0, [])}
    for i in range(n - 1):
        w = windows[i] if windows else []
        now = {}
        for j, (x, d, made) in enumerate(cand):
            before = [best[k] for k in best if k < j and (k < 0 or x - cand[k][0] > 4 * sp)]  # no measure is narrower
            if not before:
                continue
            fits = np.mean([a - 0.6 * sp <= x <= b + 0.6 * sp for a, b in w]) if w else 0.5
            far = min(1.0, abs(x - (guess[i] if guess[i] is not None else even[i])) / (12 * sp if w else (right - left) / n))
            score, path = max(before, key=lambda q: q[0])
            now[j] = (score + (0.0 if made else 0.4 + d) + 2.0 * fits - 0.8 * far, path + [x])
        if not now:
            return done(even)
        best = now
    return done(max(best.values(), key=lambda q: q[0])[1])


def _windows(read: list, n: int, to_page) -> tuple[list[list[tuple[float, float]]], tuple | None]:
    out: list[list[tuple[float, float]]] = [[] for _ in range(n - 1)]
    first, last = [], []
    for st in read:
        at = [[to_page(e.x) for e in m if e.x is not None] for m in st.measures]
        if any(at):
            first.append(min(x for m in at for x in m))
            last.append(max(x for m in at for x in m))
        if len(at) != n:
            continue
        for i, (a, b) in enumerate(zip(at, at[1:])):
            if a and b and max(a) < min(b):
                out[i].append((max(a), min(b)))
    return out, (float(np.median(first)), float(np.median(last))) if first else None


_MIDDLE = {"treble": 34, "treble8": 27, "bass": 22}  # the middle line as a diatonic step (C4 = 28)


def _onto(q: sw.StaffTrace, back) -> sw.StaffTrace:
    """A trace of a straightened page put on the page it came from. back: (xs, ys) there -> (xs, ys) here."""
    (x, y), (_, up), (_, low) = (back(q.xs, q.ys + k * q.ss) for k in (0, -2, 2))
    keep = np.concatenate([[True], np.diff(np.maximum.accumulate(x)) > 0])
    s = (low - up) / 4
    return replace(q, xs=x[keep], ys=y[keep], ss=s[keep], found=q.found[keep], x0=int(x[0] + q.x0 - q.xs[0]),
                   x1=int(x[-1] + q.x1 - q.xs[-1]))


def _traces(part: np.ndarray, systems: list[dict]) -> tuple[list, list]:
    """All staves traced on the page, and per system its own or None. A staff the tracer loses on a wavy or slanted
    page is found the way the reading found it (sw.straighten): on the flattened page, then on the one with the
    perspective undone, and brought back."""
    traced, _ = sw.trace_staves(part)
    h, w = part.shape

    def mine(found: list) -> list:
        order = sw._by_order(found, systems)
        return [sw._mine(found, s["top"] * h, s["bottom"] * h, s.get("staves")) or (order[i] if order else None)
                for i, s in enumerate(systems)]

    out = mine(traced)
    flat, found, moved = part, traced, None
    for _ in range(2):
        if all(out) or not found:
            break
        D = sw.surface(flat, found)
        flat = sw.flatten(flat, found)
        found, _ = sw.trace_staves(flat)
        at = lambda D, x, y: D[np.clip(np.round(y).astype(int), 0, h - 1), np.clip(np.round(x).astype(int), 0, w - 1)]
        before = moved
        moved = (lambda x, y, D=D: (x, y + at(D, x, y))) if before is None else \
                (lambda x, y, D=D, before=before: before(x, y + at(D, x, y)))
        out = [a or (b and [_onto(q, moved) for q in b]) for a, b in zip(out, mine(found))]
    if not all(out):
        from . import perspective
        page, groups = sw._perspective_page(part, systems)
        if groups:
            H = np.linalg.inv(perspective.rectify(part)[1])

            def undone(x, y):
                q = cv2.perspectiveTransform(np.stack([x, y], 1).astype(np.float64)[None], H)[0]
                return q[:, 0], q[:, 1]
            out = [a or [_onto(q, undone) for q in b] for a, b in zip(out, groups)]
    return traced, out


def _as_read(cells: list[dict], part_ids: list[str], clefs: dict[str, str], of: list, n_staves: int) -> list:
    """Per staff the notes of every measure as barlines.find takes them; a staff nobody could be matched to: None."""
    out: list = [None] * n_staves
    for p, i in zip(part_ids, of):
        middle = _MIDDLE.get(clefs.get(p, ""))
        if i is None or i >= n_staves or out[i] is not None or middle is None:
            continue
        out[i] = []
        for c in cells:
            first = re.split(r'&(?=(?:[^"]*"[^"]*")*[^"]*$)', c.get(p, ""))[0]  # of two voices the upper one
            cell = arbiter.parse_cell(first) if first else None
            out[i].append(cell and [(rest, [(middle - homr.STEPS.index(s) - 7 * o) / 2 for s, o in ps],
                                     dur.rstrip(".~") in ("1", "2")) for _, rest, dur, ps in cell.events])
    return out


def _system(page: np.ndarray, ink, traced: list, own: list | None, s: dict, lines: list[str], part_ids: list[str],
            read: list, crop_w: int, warped: bool, clefs: dict[str, str] | None = None,
            keep: dict | None = None) -> list[tuple]:
    """Per measure line: (shape, [shape | None per part]) on the prepared page. keep: takes what was found on the way
    (staves, borders, of, to_page) for compare.system, nothing if there are no staves."""
    h, w = page.shape
    t, b, k = s["top"] * h, s["bottom"] * h, s.get("staves")
    staves = sorted(own or [q for q in traced if t <= float(np.median(q.ys)) <= b], key=lambda q: float(np.median(q.ys)))
    # the located box cut a staff off that the second reader saw: take the neighbour at the same distance
    while staves and 2 <= len(staves) < min(len(read), 40):
        at = [float(np.median(q.ys)) for q in staves]
        gap = float(np.median(np.diff(at)))
        more = [(abs(d), q) for q in traced if not any(q is o for o in staves)
                for d in (at[0] - float(np.median(q.ys)), float(np.median(q.ys)) - at[-1]) if 0.5 * gap < d < 1.5 * gap]
        if not more:
            break
        staves = sorted([*staves, min(more, key=lambda m: m[0])[1]], key=lambda q: float(np.median(q.ys)))
    if not staves:
        gap = (b - t) / max(1, k or 4)
        y0, y1 = t - 0.3 * gap, b + 0.5 * gap
        at = [w * i / (2 * len(lines)) for i in range(2 * len(lines) + 1)]
        return [([(at[2 * i], y0), (at[2 * i + 1], y0), (at[2 * i + 2], y0),
                  (at[2 * i + 2], y1), (at[2 * i + 1], y1), (at[2 * i], y1)], [None] * len(part_ids))
                for i in range(len(lines))]
    if warped:  # staffwarp.rectify_system: columns stay columns, on the staves' extent and a margin
        x0 = max(0, min(q.x0 for q in staves) - 3 * sw.STRIP)
        x1 = min(w, max(q.x1 for q in staves) + 3 * sw.STRIP)
    else:
        from PIL import Image

        from .runners.harness import _crop_rows, _tight_columns
        y0, y1 = _crop_rows(s, h)
        x0, x1 = _tight_columns(Image.fromarray(page[y0:y1]))
    n = len(lines)
    to_page = lambda x: x0 + x * (x1 - x0) / max(1, crop_w)  # noqa: E731
    windows, notes = _windows(read, n, to_page)
    cells = [arbiter.split_line(ln)[1] for ln in lines]
    of: list[int | None] = [None] * len(part_ids)
    lines_of = arbiter.split_voice_staves(read, len(part_ids)) if len(read) < len(part_ids) else read
    if lines_of:
        rhythms = [[[e[2] for e in (arbiter.parse_cell(c.get(p, "")) or arbiter.Cell([], [])).events] for c in cells]
                   for p in part_ids]
        for p, i in enumerate(arbiter.assign_staves(lines_of, rhythms)):
            if i is not None:
                of[p] = lines_of[i].phys if lines_of[i].phys is not None else i
        if len(staves) != (lines_of[0].phys_n or len(lines_of)):
            of = [None] * len(part_ids)
    if not any(i is not None for i in of) and len(staves) == len(part_ids):  # one staff each: the order says it
        of = list(range(len(part_ids)))
    borders = barlines.find(page, staves, n, windows, _as_read(cells, part_ids, clefs or {}, of, len(staves)),
                            _bars(ink, staves)[3:]) or _borders(ink, staves, n, windows, notes)
    if keep is not None:
        keep.update(staves=staves, borders=borders, of=of, to_page=to_page)
    mid = (float(np.median(staves[0].ys)) + float(np.median(staves[-1].ys))) / 2
    others = [q for q in traced if not any(q is o for o in staves)]

    def edge(q, x: float, above: bool) -> float:
        """Upper or lower end of a staff's own strip at column x: room for ledger lines, slurs and the words."""
        y, sp = float(q.y(x)), float(q.s(x))
        near = [float(o.y(x)) for o in [*staves, *others] if o is not q and o.x0 - 3 * sp < x < o.x1 + 3 * sp]
        if above:
            up = [y - v for v in near if v < y - 2 * sp]
            return y - min(5.5 * sp, max(3 * sp, min(up) - 6 * sp) if up else 5.5 * sp)
        down = [v - y for v in near if v > y + 2 * sp]
        return y + min(7.5 * sp, max(3 * sp, min(down) - 3.2 * sp) if down else 7.5 * sp)

    def shape(top, low, a: tuple, c: tuple) -> list[tuple[float, float]]:
        def corner(q, line, above):
            x = line[0]
            for _ in range(3):  # where the leaning side meets the bending edge
                y = edge(q, x, above)
                x = line[0] + line[1] * (y - mid)
            return x, y
        m = ((a[0] + c[0]) / 2, (a[1] + c[1]) / 2)
        return [corner(top, a, True), corner(top, m, True), corner(top, c, True),
                corner(low, c, False), corner(low, m, False), corner(low, a, False)]

    return [(shape(staves[0], staves[-1], a, c),
             [shape(staves[i], staves[i], a, c) if i is not None and i < len(staves) else None for i in of])
            for a, c in zip(borders, borders[1:])]


def printed_measures(workdir: Path) -> list[dict]:
    """Every measure in the order of the result, see the module docstring."""
    return located(workdir)[0]


def located(workdir: Path, musicxml: Path | None = None) -> tuple[list[dict], list[dict]]:
    """(printed_measures, compare's systems). musicxml: the result as printed; without it, or if its measures are not
    the ones that were read, there are no systems."""
    from .runners.harness import _measure_lines, _order_sheets

    workdir = Path(workdir)
    log = json.loads((workdir / "log.json").read_text())
    files = [workdir / "pages" / p["file"] for p in json.loads((workdir / "pages" / "pages.json").read_text())]
    part_ids = []
    for p in log["overview"].get("parts", []):
        if isinstance(p, dict) and p.get("id") and str(p["id"]).strip() not in part_ids:
            part_ids.append(str(p["id"]).strip())
    clefs = {str(p["id"]).strip(): str(p.get("clef")) for p in log["overview"].get("parts", [])
             if isinstance(p, dict) and p.get("id")}
    sheets = []
    for i, regions in enumerate(log["located"]):
        for r in regions or [{"left": 0.0, "right": 1.0, "systems": []}]:
            sheets.append(((i, r["left"], r["right"]), r["systems"]))
    sheets = _order_sheets(sheets)[0]
    ready: dict[int, tuple] = {}
    out: list[dict] = []
    systems_out: list[dict] = []
    part_of, beats, length = compare.lines_of(musicxml) if musicxml else ([], [], [])
    if not beats or any(len(b) != sum(len(_measure_lines(u["text"] or "")) for u in log["units"]) for b in beats):
        beats = []
    for u in log["units"]:
        lines = _measure_lines(u["text"] or "")
        kept: dict = {}
        laid: dict = {"page": None}
        numbers = [_LINE.match(ln).group(1) for ln in lines]
        m = re.fullmatch(r"p(\d+)s(\d+)", u["unit"])
        found: list[tuple] | None = None
        try:
            if m and lines:
                si, k = int(m.group(1)) - 1, int(m.group(2)) - 1
                (pi, left, right), systems = sheets[si]
                if si not in ready:
                    page = cv2.imread(str(files[pi]), cv2.IMREAD_GRAYSCALE)
                    H, W = page.shape
                    x0, x1 = int(left * W), int(round(right * W))
                    part = np.ascontiguousarray(page[:, x0:x1])
                    traced, own = _traces(part, systems)
                    ink = cv2.adaptiveThreshold(part, 1, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 51, 15)
                    ready[si] = (part, ink, traced, own, x0, _back(log["prep_notes"][pi], W, H))
                part, ink, traced, own, x0, back = ready[si]
                logf = workdir / "homr" / f"{u['unit']}.homr.log"
                read = homr.read(logf.with_name(f"{u['unit']}.jpg")) or [] if logf.exists() else []
                crop = cv2.imread(str(workdir / f"{u['unit']}.jpg"), cv2.IMREAD_GRAYSCALE)
                found = []
                for whole, bands in _system(part, ink, traced, own[k], systems[k], lines, part_ids, read,
                                            crop.shape[1], u["warped"], clefs, kept):
                    of_page = [[[round(v, 4) for v in back(x0 + x, y)] for x, y in q] if q else None for q in (whole, *bands)]
                    found.append((of_page[0], of_page[1:], pi + 1))
        except Exception:  # noqa: BLE001 - a system without places is still a system that was read
            found = None
        try:
            if found and beats and kept:
                laid = {"page": pi + 1, **compare.system(
                    part, kept["staves"], kept["borders"], kept["of"], read, kept["to_page"], part_of,
                    [b[len(out):len(out) + len(lines)] for b in beats], length[len(out):len(out) + len(lines)],
                    lambda x, y: back(x0 + x, y))}
        except Exception:  # noqa: BLE001 - shown without its picture
            laid = {"page": None}
        if beats and lines:
            systems_out.append({**laid, "numbers": numbers})
        for i, number in enumerate(numbers):
            if found and i < len(found):
                whole, bands, page_no = found[i]
                out.append({"number": number, "page": page_no, "shape": whole, "staves": bands})
            else:
                out.append({"number": number, "page": None, "shape": None, "staves": []})
    return out, systems_out


def find(workdir: Path, sung_file: Path, printed_file: Path, order: list[str], spots: list[dict],
         lines: list[int], printed: list[dict] | None = None) -> dict:
    """order: the printed measure numbers in sung order (unfold), empty if nothing repeats. spots: Result.uncertain.
    lines: the part (index as in "staves") of every line of the sung file, empty if they are the same.
    printed: printed_measures(workdir), if they are known already."""
    import xml.etree.ElementTree as ET

    printed = printed_measures(workdir) if printed is None else printed
    first = {}
    for i, p in enumerate(printed):
        first.setdefault(p["number"], i)
    numbers = order or [m.get("number") for m in ET.parse(printed_file).getroot().find("part").findall("measure")]
    sung = ET.parse(sung_file).getroot().findall("part")
    n_sung = len(sung[0].findall("measure"))
    if n_sung != len(numbers):
        raise ValueError(f"{n_sung} measures as sung, {len(numbers)} expected")
    marks: dict[tuple[int, str], set[int]] = {}
    for s in spots:
        for i, number in enumerate(numbers, start=1):
            if re.match(r"-?\d+", str(number)) and s["first"] <= int(re.match(r"-?\d+", str(number)).group()) <= s["last"]:
                marks.setdefault((i, s["code"]), set()).update(s["split_parts"])
    known = max((len(p["staves"]) for p in printed), default=0)
    lines = lines or list(range(known))
    return {"printed": printed, "lines": [lines[i] if i < len(lines) else None for i in range(len(sung))],
            "sung": [first.get(n) for n in numbers],
            "uncertain": [{"measure": m, "parts": sorted(p), "code": c} for (m, c), p in sorted(marks.items())]}
