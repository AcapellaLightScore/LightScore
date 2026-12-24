"""Page preprocessing for the harness: orientation, deskew, staff and system detection.

Works on phone photos and rendered PDF pages alike. Classical CV only (OpenCV + numpy),
deterministic and free; every decision is reported so failures are inspectable.

    page = prepare(image)          # upright, deskewed grayscale page + staves + systems
    crops = system_crops(page)     # one image per system (with margins for lyrics etc.)
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image, ImageOps

WORK_EDGE = 3000  # long edge (px) the page is normalised to before detection


@dataclass
class Staff:
    lines: list[float]  # y of the 5 lines, top to bottom
    x0: int
    x1: int

    @property
    def top(self) -> float:
        return self.lines[0]

    @property
    def bottom(self) -> float:
        return self.lines[-1]

    @property
    def space(self) -> float:
        return (self.lines[-1] - self.lines[0]) / 4


@dataclass
class Page:
    gray: np.ndarray  # upright, deskewed
    staves: list[Staff]
    systems: list[list[int]]  # indices into staves, top to bottom
    rotation: int = 0  # quarter turns applied (counter-clockwise, multiples of 90)
    skew_deg: float = 0.0
    notes: list[str] = field(default_factory=list)

    @property
    def space(self) -> float:
        return float(np.median([s.space for s in self.staves])) if self.staves else 0.0


# ------------------------------------------------------------------ basics

def to_gray(img: Image.Image | np.ndarray, edge: int | None = None) -> np.ndarray:
    """Grayscale, long edge scaled to `edge` (default WORK_EDGE; pass the image's own long edge to keep it)."""
    if isinstance(img, np.ndarray):
        g = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    else:
        g = np.asarray(ImageOps.exif_transpose(img).convert("L"))
    h, w = g.shape
    f = (edge or WORK_EDGE) / max(h, w)
    if abs(f - 1) > 0.02:
        g = cv2.resize(g, (round(w * f), round(h * f)), interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_CUBIC)
    return g


def binarize(gray: np.ndarray) -> np.ndarray:
    """Ink = 255. Adaptive threshold copes with shadows and uneven lighting in photos."""
    block = max(15, (min(gray.shape) // 40) | 1)
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, block, 15)


def line_mask(binary: np.ndarray, frac: float = 1 / 30) -> np.ndarray:
    """Keep only long horizontal runs (staff lines, beams are too short / too thick at this length)."""
    k = max(20, int(binary.shape[1] * frac))
    return cv2.morphologyEx(binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 1)))


def _rotate(img: np.ndarray, deg: float, border: int) -> np.ndarray:
    h, w = img.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), deg, 1.0)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=border)


def _profile_score(mask: np.ndarray) -> float:
    prof = mask.sum(axis=1).astype(np.float64)
    return float((prof ** 2).sum())


# ------------------------------------------------------------------ orientation and skew

def _quarter_turn(gray: np.ndarray, notes: list[str]) -> tuple[np.ndarray, int]:
    small = cv2.resize(gray, None, fx=0.33, fy=0.33, interpolation=cv2.INTER_AREA)
    b = binarize(small)
    horiz = line_mask(b).sum()
    vert = line_mask(np.ascontiguousarray(b.T)).sum()
    if vert > 1.5 * horiz:
        notes.append(f"rotated 90° (vertical/horizontal line ink {vert / max(horiz, 1):.1f}x)")
        return np.ascontiguousarray(np.rot90(gray, 1)), 1
    return gray, 0


def _deskew(gray: np.ndarray, notes: list[str]) -> tuple[np.ndarray, float]:
    small = cv2.resize(gray, None, fx=0.33, fy=0.33, interpolation=cv2.INTER_AREA)
    b = binarize(small)
    best, best_a = -1.0, 0.0
    for a in np.arange(-8, 8.01, 0.5):
        s = _profile_score(line_mask(_rotate(b, a, 0), 1 / 20))
        if s > best:
            best, best_a = s, a
    for a in np.arange(best_a - 0.5, best_a + 0.51, 0.1):
        s = _profile_score(line_mask(_rotate(b, a, 0), 1 / 20))
        if s > best:
            best, best_a = s, a
    best_a = round(float(best_a), 2)
    if abs(best_a) >= 0.1:
        gray = _rotate(gray, best_a, 255)
        notes.append(f"deskewed {best_a:+.1f}°")
    return gray, best_a


# ------------------------------------------------------------------ staves and systems

def find_staves(gray: np.ndarray) -> list[Staff]:
    b = binarize(gray)
    lm = line_mask(b)
    h, w = lm.shape
    # Profile over vertical strips so residual keystone / curvature does not smear the peaks.
    strips = 6
    found: list[Staff] = []
    cand_rows: list[tuple[float, int, int]] = []  # (y, x0, x1)
    for si in range(strips):
        xs, xe = si * w // strips, (si + 1) * w // strips
        prof = lm[:, xs:xe].sum(axis=1) / 255
        thr = 0.5 * (xe - xs)
        rows = np.where(prof > thr)[0]
        if len(rows) == 0:
            continue
        groups = np.split(rows, np.where(np.diff(rows) > 1)[0] + 1)
        for g in groups:
            cand_rows.append((float(g.mean()), xs, xe))
    # Group candidate line centres per strip into staves of 5, then merge strips.
    per_strip: dict[int, list[float]] = {}
    for y, xs, _ in cand_rows:
        per_strip.setdefault(xs, []).append(y)
    strip_staves: list[tuple[list[float], int, int]] = []
    for xs, ys in per_strip.items():
        ys.sort()
        if len(ys) < 5:
            continue
        gaps = np.diff(ys)
        sp = float(np.median(gaps[gaps < np.percentile(gaps, 60) * 1.5])) if len(gaps) else 0
        i = 0
        while i + 4 < len(ys):
            g = np.diff(ys[i:i + 5])
            if sp > 3 and np.all((g > 0.6 * sp) & (g < 1.45 * sp)):
                strip_staves.append((ys[i:i + 5], xs, xs + w // strips))
                i += 5
            else:
                i += 1
    # Merge staves found in neighbouring strips (same staff if centres within 2 spaces).
    strip_staves.sort(key=lambda t: np.mean(t[0]))
    for lines, xs, xe in strip_staves:
        c, sp = float(np.mean(lines)), (lines[-1] - lines[0]) / 4
        for st in found:
            if abs(float(np.mean(st.lines)) - c) < 2 * sp:
                st.x0, st.x1 = min(st.x0, xs), max(st.x1, xe)
                if xs <= w // 2 < xe or abs(xs + (xe - xs) / 2 - w / 2) < abs((st.x0 + st.x1) / 2 - w / 2):
                    st.lines = lines  # prefer the central strip's line positions
                break
        else:
            found.append(Staff(list(lines), xs, xe))
    found.sort(key=lambda s: s.top)
    # Refine horizontal extent from the line mask itself.
    for st in found:
        y0, y1 = int(st.top - st.space), int(st.bottom + st.space) + 1
        cols = lm[max(0, y0):min(h, y1), :].sum(axis=0) / 255
        on = np.where(cols >= 3)[0]
        if len(on):
            st.x0, st.x1 = int(on.min()), int(on.max())
    return found


def _connected(b: np.ndarray, a: Staff, c: Staff) -> bool:
    """True if a vertical line (system barline / bracket) joins staff a to staff c at the left."""
    sp = (a.space + c.space) / 2
    x_lo, x_hi = int(min(a.x0, c.x0) - 3 * sp), int(min(a.x0, c.x0) + 1.5 * sp)
    y_lo, y_hi = int(a.bottom), int(c.top)
    if y_hi <= y_lo:
        return True
    region = b[y_lo:y_hi, max(0, x_lo):max(1, x_hi)]
    if region.size == 0:
        return False
    # dilate horizontally a little so a slightly slanted line still counts as one column
    region = cv2.dilate(region, np.ones((1, 5), np.uint8))
    return bool((region.mean(axis=0) / 255).max() > 0.85)


def group_systems(gray: np.ndarray, staves: list[Staff]) -> list[list[int]]:
    if not staves:
        return []
    b = binarize(gray)
    systems = [[0]]
    for i in range(1, len(staves)):
        if _connected(b, staves[i - 1], staves[i]):
            systems[-1].append(i)
        else:
            systems.append([i])
    return systems


def _flip_check(gray: np.ndarray, staves: list[Staff]) -> bool:
    """Upside down? Clef + key + time signature make the start of a staff much denser than its end."""
    b = binarize(gray)
    left = right = 0.0
    for st in staves:
        y0, y1 = int(st.top - st.space), int(st.bottom + st.space)
        span = st.x1 - st.x0
        if span < 20 * st.space:
            continue
        seg = int(6 * st.space)
        left += b[y0:y1, st.x0:st.x0 + seg].mean()
        right += b[y0:y1, st.x1 - seg:st.x1].mean()
    return right > 1.25 * left


def prepare(img: Image.Image | np.ndarray) -> Page:
    notes: list[str] = []
    gray = to_gray(img)
    gray, q = _quarter_turn(gray, notes)
    gray, skew = _deskew(gray, notes)
    staves = find_staves(gray)
    if staves and _flip_check(gray, staves):
        gray = np.ascontiguousarray(np.rot90(gray, 2))
        q = (q + 2) % 4
        notes.append("rotated 180°")
        staves = find_staves(gray)
    systems = group_systems(gray, staves)
    if not staves:
        notes.append("no staves found")
    return Page(gray, staves, systems, q, skew, notes)


# ------------------------------------------------------------------ crops

def system_boxes(page: Page) -> list[tuple[int, int, int, int]]:
    """(x0, y0, x1, y1) per system: generous margins for part names, ledger lines, dynamics,
    measure numbers and lyrics, but never more than halfway into the neighbouring system."""
    h, w = page.gray.shape
    boxes = []
    for k, sys in enumerate(page.systems):
        sts = [page.staves[i] for i in sys]
        sp = float(np.median([s.space for s in sts]))
        top, bot = sts[0].top, sts[-1].bottom
        lim_top = 0 if k == 0 else (page.staves[page.systems[k - 1][-1]].bottom + top) / 2
        lim_bot = h if k == len(page.systems) - 1 else (bot + page.staves[page.systems[k + 1][0]].top) / 2
        y0 = int(max(lim_top, top - 7 * sp, 0))
        y1 = int(min(lim_bot + 2 * sp, bot + 9 * sp, h))
        x0 = int(max(0, min(s.x0 for s in sts) - 16 * sp))  # part names sit left of the system
        x1 = int(min(w, max(s.x1 for s in sts) + 2 * sp))
        boxes.append((x0, y0, x1, y1))
    return boxes


def crop(page: Page, box: tuple[int, int, int, int]) -> Image.Image:
    x0, y0, x1, y1 = box
    return Image.fromarray(page.gray[y0:y1, x0:x1])


def overlay(page: Page) -> Image.Image:
    """Debug view: staves in green, system boxes in red."""
    rgb = cv2.cvtColor(page.gray, cv2.COLOR_GRAY2RGB)
    for st in page.staves:
        for y in st.lines:
            cv2.line(rgb, (st.x0, int(y)), (st.x1, int(y)), (0, 170, 0), 2)
    for x0, y0, x1, y1 in system_boxes(page):
        cv2.rectangle(rgb, (x0, y0), (x1, y1), (220, 0, 0), 4)
    return Image.fromarray(rgb)
