"""LLM harness: preprocessing + system-wise transcription of enlarged crops + validation +
one targeted repair round.

Pipeline per piece:
  1. Prepare pages at full resolution. Photos: EXIF, quarter-turn and deskew by classical CV,
     upright/upside-down by a tiny LLM call on a thumbnail, contrast normalisation (CLAHE).
     PDFs: rendered at high resolution.
  2. Overview call (all pages, reduced resolution): part list, key and time at the start.
  3. Locate call per image: the pages on it (a photo may show two pages side by side) and, per
     page, vertical extent, first measure number and staff count of every system.
     (Classical staff detection proved unreliable on curved, perspective-distorted photos.)
  4. One transcription call per system on an enlarged crop (vision encoders work on ~32 px
     patches; a 15 px staff space puts two line positions into one patch). Pitches are WRITTEN
     (only printed accidentals); key signature, measure accidentals and ties are applied in code
     (scoretext.WrittenAccidentals).
  5. Merge, then check the whole piece with the correct running time signature: parse errors,
     measure durations, missing parts, missing / duplicate measure numbers. Every system with
     problems gets one repair call (crop + previous answer + concrete problem list); the repair
     is kept only if it has fewer problems. A page whose systems cannot be located is
     transcribed as a whole page instead.
  6. Option +homr: homr (open-source OMR, AGPL-3.0, separate install) reads every system crop in
     parallel to step 4. Cells where both readings have the same rhythm but different staff
     positions go to one small arbiter call each (scaneval.arbiter); "neither" stays as read
     and is reported as uncertain. A cell that cannot be cropped for the arbiter takes homr's
     pitches unchecked and stays marked (v23).
  7. Photos: every system image the LLM reads is checked for being "normal" (all staves traced,
     straight, level; staffwarp.quality). Systems that are not normal read far worse, almost
     only in pitch; their measures are reported as uncertain (log.json / extra "uncertain").

Method name: "harness:<provider>:<model>[:<effort>]", e.g. "harness:openai:gpt-6.1-terra:high".
"""

from __future__ import annotations

import collections
import io
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import cv2
from PIL import Image

from .. import arbiter, inputs, llm, scoretext
from .. import escalate as escalate_mod
from .. import homr as homr_mod
from .base import RunOutput, Runner
from .llm_solo import SYSTEM as SOLO_SYSTEM

HARNESS_VERSION = "harness-v38"  # v38: slurs, read by homr and laid on the notes of the reading by code (scaneval.slurs; no prompt changed, HARNESS_SLURS=0 off); v37: a plain treble clef inside a treble8 part (Human Heart, lead m23-m30) from homr, only with the model's answer on the opening clef and the printed changes found in the staff before and in the last staff (_plain_clefs_from_second_reading); v36: +escalate asks only as many systems as an estimated 15 ct per piece allow (+esccap=<ct>, 0 = all), and cells the stronger model read the same way lose their mark; v35: option +escalate: the systems with marked cells go to a stronger model (default gpt-6.2-sol, effort high), which may change only the marked cells (scaneval.escalate, escalate-v3 rules), before the output files are written; off unless asked for; v34: plain-treble measures after homr's treble8 in the same system move down with the change when the part wrote them an octave high too (Daft Punk p9s1 m71-m72, run 2026-12-18_v33-daft); an octave shift moves a grace note too, to the octave nearer its main note (arbiter.shift_octave); v33: a change to a treble clef with an 8 below inside a part, read from homr system by system (overview treble, homr treble8, the notes an octave above homr's): moved down, clef written; where homr's 8 begins the arbiter is asked on a crop of the clef; HARNESS_SYSTEM_CLEFS=0 off; arbiter and clef questions given up after 120 s per attempt and asked again (HARNESS_ARBITER_TIME_LIMIT); v32: percussion staves listed by the overview and read in a job of their own (one call per system, PercText), written in the standard (scaneval.percussion: Vocal Percussion / Body Percussion), HARNESS_PERC=0 off; v31: homr's piano (a braced two-staff part under the voices) added to the output as part "Piano", HARNESS_PIANO=0 off; v30: PDF pages never reordered, a pickup in the first system numbered from m0; every system's key checked against homr's key signatures (clear majority, ARBITER_SYSTEM_KEYS=0 off); v29: a grace note the second reading lacks marks its cell "grace" (escalation looks at it; ARBITER_GRACE=0 switches it off); sign disputes built but off (ARBITER_SIGNS=1); v28: arbiter-v2, one question per differing note where the notehead is found (measure question when the notes disagree; ARBITER_NOTES=0 switches it off); v27: a natural the LLM wrote on a letter the key leaves natural is kept when homr moves the note (Sandman m29); the log keeps the reading before the second channel; v26: on two-staff systems the repair is told homr's length of every measure (a 1-beat piece is a measure of its own), and two staves count also when read as 2 parts; v25: systems with fewer staves than parts (two voices per staff): measure count from both staves, homr staves split into upper/lower voice for the second reading, pickup and split measures not reported as duration problems; v24: implausible printed accidentals rewritten (flat on a sharp note -> natural, double sign -> single; scoretext.implausible_accidentals); v23: a dispute that cannot be cropped takes homr's pitches (same rhythm only), cell stays marked "unchecked"; v22: a divided measure is rewritten where the fresh reading and the second reading agree against the first (arbiter.check_overrules); v21: a misread key change inside a system no longer overrules the two systems after it; v20: integration surface, content-bound cache; v19: photo gate (resolution, blur) logged for every photo, +gate stops before model calls; v18: measures per system checked against the second reading's barline count; v17: opening key checked against the second reading; v16: staffwarp-v7 (perspective as last resort, sharpening, faint lines drawn in); v15: divided cells confirmed by homr pitches or by a fresh reading of the measure; v14: divided voices also written as lines of their own (prediction.split.musicxml), evaluation compares that way; v13: clef per part in every prompt; a system off by a constant is decided by an arbiter vote; v12: a part written an octave off in one system is corrected from the second reading; v11: marks per cell by second-reading confirmation, robustness fixes; v10: two-stage straightening + slices; v3: divisi; retries; v5: pages per photo; v6: renumber, key check; v7: rhythm scale; v8: +homr; v9: normal check
PREP_VERSION = "prep-v2"

_ABS_ACC = scoretext.SPEC[scoretext.SPEC.index("            accidentals:"):scoretext.SPEC.index("  rest ")]
SPEC_WRITTEN = scoretext.SPEC.replace(_ABS_ACC, """\
            accidentals: # b ## bb n. Write ONLY accidentals that are PRINTED in front of the
            note. Do NOT apply the key signature or earlier accidentals yourself; that is done
            automatically (in key=-4 a note on the E line is written E4, a printed natural En4).
""").replace("Eb4/8\"Die\"", "E4/8\"Die\"")

# option +structure: the reading also gives repeat signs, endings, jump marks and every verse
# (ScoreText v2, scoretext.SPEC_STRUCTURE)
SPEC_WRITTEN_STRUCTURE = SPEC_WRITTEN.replace(
    'right after duration/tie, first verse only;',
    'right after duration/tie, verse 1 (more verses: see "Verses" below);') + scoretext.SPEC_STRUCTURE

SYSTEM = f"""You are an expert music engraver transcribing choral (a cappella) sheet music into a
machine-readable notation with complete accuracy. Every pitch, rhythm, tie and lyric syllable
matters: singers will rehearse from your transcription.

{SPEC_WRITTEN}
Rules:
- You get one system (or one page) of a longer score as an enlarged image. Transcribe every
  measure in it, in order, for every sung voice. Never summarize, abbreviate or skip; never stop
  early. If something is hard to read, write your best reading and continue.
- Use the part ids given in the request, top to bottom. If a staff carries two of the given
  parts, split it; if they sing in unison, give both parts the notes. If a single voice divides
  on its own staff (divisi), write a chord [C4 E4]/4 or, with different rhythms, a second voice
  with " & ". A part without a staff in this system gets R.
- Use the measure numbers given in the request / printed in the score; count on from there.
- Give key= on the first measure (key signatures are reprinted on every system) and key=/time=
  wherever they change. Give time= on the first measure only if a time signature is printed there.
- Read every note's line or space carefully against the five staff lines and ledger lines.
- Ignore piano reductions, chord symbols, rehearsal marks and fingerings.
- Check that every measure's durations add up to the time signature in every part.
- Output only the ScoreText inside one ```scoretext code block (no PARTS line)."""

SYSTEM_STRUCTURE = SYSTEM.replace(SPEC_WRITTEN, SPEC_WRITTEN_STRUCTURE).replace(
    "- Ignore piano reductions,",
    "- Repeat signs, ending brackets and jump marks (D.C., D.S., Fine, To Coda, segno, coda): write them\n"
    "  as words in the head of the measure where they are printed, as described above. Text stacked in\n"
    "  several lines under a staff, sung on the same notes: every line is a verse, one quoted syllable\n"
    "  per verse. Two lines that belong to two different voices on that staff are not verses: each\n"
    "  voice gets its own line as its verse 1.\n"
    "- Ignore piano reductions,")
assert SYSTEM_STRUCTURE != SYSTEM and "ending=" in SYSTEM_STRUCTURE

OVERVIEW_SYSTEM = """You look at all pages of a choral score and describe it as JSON. Return only JSON:
{"parts": [{"id": "S", "name": "Soprano", "clef": "treble"}, ...],
 "key_fifths": -4, "time": "3/8", "percussion": []}
parts: one part per staff label, top to bottom, short ids (e.g. S1, S2, A, T, B1, B2). Split a staff
into two parts ONLY if its label names two different voices (e.g. "S A" or "T B" on one staff).
A voice that temporarily divides (divisi, two notes on its own staff) stays ONE part.
clef: the clef that part's staff has through the piece: "treble", "bass", or "treble8" for a treble clef
that sounds an octave lower (a small 8 under the clef, or a male voice such as tenor, lead or
baritone written in treble clef).
Ignore piano reductions. key_fifths/time: at the very beginning.
percussion: staves that are not sung notes but percussion (a percussion clef of two thick vertical
bars, a one-line staff, cross noteheads; labels such as VP, Vocal Percussion, Beatbox, Drums, Perc.,
Hand Clap, Clap, Stomp, Snap) are NOT parts. List them here, top to bottom, with short ids and their
label: [{"id": "VP", "name": "Vocal Percussion"}, {"id": "CL", "name": "Hand Clap"}]; [] if none."""

LOCATE_USER = """This image shows one or more pages of sheet music (e.g. two pages side by side).
Locate every page and every system on it (a system = the group of staves sung together, joined by a
bracket or barline at the left). Return only JSON, pages in reading order (left page first):
{"pages": [{"left": 0.0, "right": 0.5, "systems": [{"top": 0.12, "bottom": 0.34, "first_measure": 19, "staves": 4}, ...]}, ...]}
left/right: the horizontal extent of that page, as a fraction of the image width (0 = left edge,
1 = right edge), including its margins. One page filling the image: left 0, right 1.
top/bottom: from the top line of the highest staff to the bottom line of the lowest staff of the
system, as a fraction of the image height (0 = top edge, 1 = bottom edge), not including lyrics.
first_measure: the measure number printed at (or implied for) the start of the system.
Ignore systems and pages of which less than half is visible."""

UNIT_USER = """{what} Parts (use exactly these ids, top to bottom): {parts}.
{expect}{context}Transcribe all measures in this image."""

REPAIR_USER = """Your previous transcription of this image (below) has these problems:
{problems}

Look at the image again, fix these problems (and anything else you find wrong), and output the
COMPLETE corrected ScoreText for this image in one ```scoretext block.

Previous answer:
```scoretext
{previous}
```"""

ORIENT_USER = ("This is a photo of a page of sheet music. Is the music upright (readable normally) "
               "or upside down? Answer with exactly one word: upright or upside_down.")


Stopped = llm.Stopped


class GateRejected(Exception):
    """A photo failed the photo gate before any model call (option +gate)."""

    def __init__(self, log: list[dict]):
        super().__init__("photo gate")
        self.log = log


def _fingerprint(src, kind: str) -> dict:
    """What a page cache was made from: content hashes of the input files in their order, the kind
    of input and the preparation's version. The cache belongs to that, whatever the piece is called."""
    import hashlib
    return {"prep": PREP_VERSION, "kind": kind,
            "files": [hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in (src if isinstance(src, list) else [src])]}


def _same_source(stamp: Path, prints: dict) -> bool:
    try:
        old = json.loads(stamp.read_text())
    except (OSError, ValueError):
        return False  # unreadable stamp: prepare afresh
    return old == prints or old == prints["files"]  # a list alone: stamp of the first version


def _write(path: Path, text: str) -> None:
    """Whole or not at all: a run that dies while writing must not leave half a file behind."""
    import os
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def _gate_error(gate_log: list[dict]) -> tuple[str, list[int]]:
    bad = [(i + 1, g) for i, g in enumerate(gate_log) if not g["ok"]]
    return "photo gate: " + "; ".join(f"photo {i}: {'+'.join(g['reasons'])}" for i, g in bad), [i for i, _ in bad]


@dataclass
class Unit:
    """One system crop (or a whole page as fallback)."""
    page: int
    index: int  # system index on the page, -1 = whole page
    image: tuple[str, bytes]
    first: int | None = None
    last: int | None = None
    staves: int | None = None
    text: str = ""
    problems: list[str] = field(default_factory=list)
    repaired: bool = False
    warped: bool = False
    normal: dict = field(default_factory=dict)  # staffwarp.quality of the image the LLM reads (photos)
    start: int | None = None  # renumbered start when first is unknown
    calls: list[llm.LLMResult] = field(default_factory=list)
    failed: str = ""  # the transcription call failed for good (the piece goes on without this system)

    @property
    def label(self) -> str:
        return f"p{self.page}" + (f"s{self.index + 1}" if self.index >= 0 else "")


def _encode(im: Image.Image, long_edge: int, q: int = 90, upscale: bool = False) -> bytes:
    im = im.copy()
    f = long_edge / max(im.size)
    if f < 1 or upscale:
        im = im.resize((round(im.width * f), round(im.height * f)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=q)
    return buf.getvalue()


def _crop_rows(s: dict, h: int) -> tuple[int, int]:
    """The rows of a page h px high that are cut out for the located system s."""
    t, b = s["top"] * h, s["bottom"] * h
    gap = (b - t) / max(1, (s["staves"] or 4))  # roughly one staff + its lyrics
    return int(max(0, t - 0.75 * gap)), int(min(h, b + 0.9 * gap))  # lyrics and lower ledger lines


def _tight_columns(c: Image.Image) -> tuple[int, int]:
    """The columns of the widest run of inked columns (the music), with a small margin: without page
    margins, background and slivers of a neighbouring page."""
    import numpy as np

    a = np.asarray(c.convert("L"))
    frac = (a < 128).mean(axis=0)
    music = (frac > 0.01) & (frac < 0.5)  # mostly-dark columns are background (or a stain), not music
    ink = frac > 0.01  # runs are built over all inked columns, so a stain inside the music cannot split it
    w = len(ink)
    gap = max(8, w // 40)  # bridge white gaps inside the music (e.g. between part names and staves)
    best, start, last = (0, w), None, None
    runs = []
    for x in np.flatnonzero(ink):
        if start is None:
            start = last = x
        elif x - last > gap:
            runs.append((start, last))
            start = last = x
        else:
            last = x
    if start is not None:
        runs.append((start, last))
    if not runs:
        return 0, w
    best = max(runs, key=lambda r: int(music[r[0]:r[1] + 1].sum()))
    mus = np.flatnonzero(music[best[0]:best[1] + 1])  # trim dark background at the ends only
    if len(mus) == 0:
        return 0, w
    best = (best[0] + int(mus[0]), best[0] + int(mus[-1]))
    if best[1] - best[0] < 0.4 * w:  # implausible: keep the full width
        return 0, w
    m = w // 60
    return max(0, best[0] - m), min(w, best[1] + m)


def _tight(c: Image.Image) -> Image.Image:
    x0, x1 = _tight_columns(c)
    return c if (x0, x1) == (0, c.width) else c.crop((x0, 0, x1, c.height))


def _json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        return {}


def _measure_lines(text: str) -> list[str]:
    body = scoretext._extract_body(text)
    return [ln.strip() for ln in body.splitlines() if re.match(r"^\s*m\d+", ln)]


def _num(line: str) -> int:
    return int(re.match(r"^m(\d+)", line).group(1))


SINGLE_SYSTEM = SOLO_SYSTEM.replace(scoretext.SPEC, SPEC_WRITTEN)

# Options, given in the method name after "+": e.g. "harness:openai:gpt-6.1-terra:medium+aux=low+tight"
OPTIONS = {
    "gate": "photo gate: stop before any model call if a photo is too small or blurred (always logged, see scaneval.gate)",
    "aux": "effort for overview/locate calls (default medium)",
    "crop": "long edge of system crops in px (default 4096 openai / 2576 others)",
    "tight": "crop systems horizontally to the music (drops page margins and background)",
    "pdf": "'single' = PDFs in one call over all pages; 'pages' = one call per page, no locate/crops",
    "norepair": "skip the repair round",
    "warp": "photos: straighten every staff along its own lines (staffwarp) instead of a plain crop",
    "homr": "second pitch channel: homr reads every system; disagreements go to a zoomed arbiter call",
    "structure": "the reading also gives repeat signs, endings, jump marks and every verse (ScoreText v2)",
    "escalate": "systems with marked cells re-read by a stronger model, only marked cells may change "
                "(scaneval.escalate); +escalate = gpt-6.2-sol, effort high, or +escalate=<provider>:<model>:<effort>",
    "esccap": "with +escalate: estimated cost cap in US cents per piece (default 15; 0 = every marked system)",
}
ESCALATE_CAP_CT = 15.0  # owner, 2026-12-21 (experiments/2026-12-21_escalation-marks-budget)
# the stronger model of +escalate per provider (measured: experiments/2026-12-15_escalation)
ESCALATE_MODELS = {"openai": "gpt-6.2-sol", "openrouter": "openai/gpt-6.2-sol"}
ESCALATE_TIME_LIMIT = float(os.environ.get("HARNESS_ESCALATE_TIME_LIMIT", "300"))  # s per attempt (slowest seen: 74 s)


def escalate_setting(value: str | None, provider: str) -> tuple[str, str, str] | None:
    """+escalate (value "1") -> the reading's provider with ESCALATE_MODELS, effort high;
    +escalate=<provider>:<model>:<effort> -> as given (effort optional)."""
    if not value:
        return None
    if value == "1":
        if provider not in ESCALATE_MODELS:
            raise ValueError(f"+escalate: no default model for provider {provider!r}; give +escalate=<provider>:<model>")
        return provider, ESCALATE_MODELS[provider], "high"
    bits = value.split(":")
    effort = bits.pop() if len(bits) >= 3 and bits[-1] in EFFORTS else "high"
    prov, model = bits[0], ":".join(bits[1:])
    if not prov or not model:
        raise ValueError(f"+escalate={value!r}: expected <provider>:<model>[:<effort>]")
    return prov, model, effort


EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh")


def _parse_systems(raw) -> list[dict]:
    systems = []
    for s in raw if isinstance(raw, list) else []:
        try:
            t, b = float(s["top"]), float(s["bottom"])
            fm = int(s["first_measure"]) if s.get("first_measure") is not None else None
            st = int(s["staves"]) if s.get("staves") is not None else None
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= t < b <= 1.02:
            systems.append({"top": t, "bottom": min(b, 1.0), "first": fm, "staves": st})
    systems.sort(key=lambda s: s["top"])
    return systems


def _parse_locate(data: dict) -> list[dict]:
    """Normalise the locate answer to a list of page regions sorted left to right. Accepts the
    old single-page form {"systems": [...]} too. Overlapping regions are clipped at the midpoint."""
    raw = data.get("pages")
    if not isinstance(raw, list):
        raw = [{"left": 0, "right": 1, "systems": data.get("systems", [])}]
    regions = []
    for r in raw:
        if not isinstance(r, dict):
            continue
        try:
            l, rt = float(r.get("left", 0)), float(r.get("right", 1))
        except (TypeError, ValueError):
            l, rt = 0.0, 1.0
        l, rt = max(0.0, l), min(1.0, rt)
        if rt - l < 0.15:
            continue
        regions.append({"left": l, "right": rt, "systems": _parse_systems(r.get("systems"))})
    regions.sort(key=lambda r: r["left"])
    for a, b in zip(regions, regions[1:]):
        if a["right"] > b["left"]:
            a["right"] = b["left"] = (a["right"] + b["left"]) / 2
    return regions or [{"left": 0.0, "right": 1.0, "systems": []}]


def _shift_to(text: str, start: int) -> str:
    """Renumber a unit's measure lines so that the first one is `start` (relative numbering kept)."""
    ml = _measure_lines(text)
    if not ml:
        return text
    off = start - _num(ml[0])
    return "\n".join(re.sub(r"^m(\d+)", lambda m: f"m{int(m.group(1)) + off}", ln) for ln in ml)


def _renumber(units: list) -> list[str]:
    """Units whose first measure could not be located were numbered from 1 by the model: continue
    the numbering from the previous unit instead (otherwise the merge drops them as duplicates)."""
    notes, last = [], None
    for u in units:
        ml = _measure_lines(u.text)
        if not ml:
            continue
        if u.first is None and last is not None:
            u.start = last + 1
            if _num(ml[0]) != u.start:
                notes.append(f"{u.label}: renumbered m{_num(ml[0])} -> m{u.start}")
                u.text = _shift_to(u.text, u.start)
                ml = _measure_lines(u.text)
        last = max(_num(ln) for ln in ml)
    return notes


def _order_sheets(sheets: list) -> tuple[list, list[str]]:
    """Photos are not always given in page order (Radio and Crucifixus: pages 2 and 3 resp. 3 and 4
    swapped; half of all notes then count as wrong). The measure number printed at the start of
    each system tells: if every sheet has one, they rise within every sheet and differ between
    sheets, the sheets are put in the order of their first measure."""
    firsts = []
    for _, systems in sheets:
        f = [s.get("first") for s in systems]
        if not f or any(x is None for x in f) or any(b <= a for a, b in zip(f, f[1:])):
            return sheets, []
        firsts.append(f[0])
    if len(set(firsts)) != len(firsts) or firsts == sorted(firsts):
        return sheets, []
    order = sorted(range(len(sheets)), key=lambda i: firsts[i])
    return [sheets[i] for i in order], [f"pages reordered by their first measure number: photo order {[i + 1 for i in order]}"]


def _reorder_units(units: list, fixed: bool = False) -> tuple[list, list[str]]:
    """Page order checked against what was transcribed. The located first-measure numbers alone
    are not safe (Crucifixus: one page's numbers were read as 34 and 39 instead of 14 and 19, and
    sorting by them put the pages in a wrong order again). With the transcriptions there is a
    second witness: the number of measures in every system. Among all orders of the sheets the
    one is taken in which most systems start where the previous one ends, and where the counted
    position agrees with the located number. Located numbers that contradict the chosen order are
    dropped (the unit is then numbered on from its predecessor); expected last measures are set.

    fixed (harness-v30): the pages of a PDF are in the file's order; they are never reordered (Lot
    Like Christmas: a pickup made page 1 fit worse than pages 4 and 5, read as [4, 5, 2, 3, 1],
    500 of 515 notes wrong). A first system with one measure more than the next located number
    allows starts with a pickup: it begins one measure earlier (measure 0)."""
    import itertools
    pages = sorted({u.page for u in units})
    count = {id(u): len(_measure_lines(u.text)) for u in units}
    notes = []
    if not fixed and 1 < len(pages) <= 7 and all(u.index >= 0 for u in units):
        by_page = {p: [u for u in units if u.page == p] for p in pages}
        anchor = min([u.first for u in units if u.first is not None], default=1)

        def score(order):
            seq = [u for p in order for u in by_page[p]]
            adj = sum(1 for a, b in zip(seq, seq[1:]) if a.first is not None and b.first is not None
                      and b.first == a.first + count[id(a)])
            pos, cum = anchor, 0  # counted from the piece's lowest located number, not from this order's first
            for u in seq:
                cum += u.first == pos
                pos += count[id(u)]
            return adj + cum

        best = max(itertools.permutations(pages), key=lambda o: (score(o), o == tuple(pages)))
        if best != tuple(pages) and score(best) >= score(tuple(pages)) + 2:
            notes.append(f"pages put in the order {list(best)} (measure counts and located numbers agree best)")
            units = [u for p in best for u in by_page[p]]
    # a pickup: the first system holds one measure more than the next system's number allows
    if len(units) > 1 and units[0].first is not None and units[1].first is not None \
            and units[0].first + count[id(units[0])] == units[1].first + 1 and units[0].first >= 1:
        notes.append(f"{units[0].label}: one measure more than located before {units[1].label}: "
                     f"a pickup, numbered from m{units[0].first - 1}")
        units[0].first -= 1
        ml = _measure_lines(units[0].text)
        if ml and _num(ml[0]) != units[0].first:  # read from the located number: the pickup became m1
            units[0].text = _shift_to(units[0].text, units[0].first)
    # located numbers that contradict the order: going back, or jumping ahead of numbers that follow
    pos = None
    for i, u in enumerate(units):
        if pos is not None and u.first is not None and u.first != pos:
            later = [x.first for x in units[i + 1:] if x.first is not None]
            if u.first < pos or any(f <= u.first for f in later):
                notes.append(f"{u.label}: located first measure {u.first} contradicts the order (expected {pos}), numbered on instead")
                u.first = None
        start = u.first if u.first is not None else pos
        pos = start + count[id(u)] if start is not None else None
    for u in units:
        u.last = None
    for a, b in zip(units, units[1:]):
        if a.first is not None and b.first is not None and b.first > a.first:
            a.last = b.first - 1
    return units, notes


def _few_staves(u, n_parts: int | None) -> bool:
    """harness-v25: a system with two voices on a staff (fewer staves than parts), or with only two
    staves at all (In the Bleak, read as 4 parts or as 2 parts of two voices each)."""
    return u.staves is not None and n_parts is not None and 2 <= u.staves and (u.staves < n_parts or u.staves == 2)


def _counts_from_second_reading(units: list, homr_results: dict, min_staves: int = 3,
                                n_parts: int | None = None,
                                lengths: dict | None = None) -> tuple[list[str], dict[str, int]]:
    """Measures per system from the second reader, where all its staves of a system agree.

    The first measure numbers come from the locate call and are sometimes off by one. The system
    before is then told to end one measure early or late, and it complies: it invents a measure or
    drops one, and the next system loses or doubles one (Butterfly p3s3/p4s1 and Hymn p1s4/p2s1,
    64 errors in the run of 2026-12-13; in every stored case where homr's staves agreed on another
    count than the LLM wrote, homr was right). So an unanimous count of at least three staves
    corrects the expected last measure of a system and the first measure of the next one, and is
    returned as the number of measures the transcription must have ({unit label: count}).

    harness-v25 (2026-12-14, experiments/2026-12-14_bleak): a system with fewer staves than parts
    (two voices per staff, In the Bleak: 4 parts on 2 staves) can never reach three staves. There
    both staves agreeing is enough. In the Bleak was told 4 measures per system where 5 are printed
    (a pickup, and a measure split over two lines) and dropped one per system, 17 errors; homr
    counted 5 on both staves of every system, PDF and photo. Open scores (staves = parts) as before.
    Told only the count, the model folded the 1-beat piece into its neighbour and repeated a measure
    to reach 5, or filled it up with rests (run 2026-12-14_v25-bleak, PDF 91.9 -> 73.5 %). So on
    such systems `lengths` (if given) gets homr's length of every measure in quarter notes, None
    where the staves disagree ({unit label: [Fraction | None, ...]}), for the repair message."""
    notes, want = [], {}
    for i, u in enumerate(units):
        staves = homr_results.get(u.label) or []
        counts = {len(st.measures) for st in staves}
        closed = _few_staves(u, n_parts) and u.staves == len(staves)
        need = min(min_staves, 2) if closed else min_staves  # fewer staves on the page, not missed by homr
        if len(staves) < need or len(counts) != 1:
            continue
        h = counts.pop()
        if h <= 0:
            continue
        want[u.label] = h
        if closed and lengths is not None:
            per = [[sum((scoretext.parse_duration(e.dur) for e in m), Fraction(0)) for m in st.measures] for st in staves]
            lengths[u.label] = [col[0] if len(set(col)) == 1 else None for col in zip(*per)]
        if u.first is None:
            continue
        last = u.first + h - 1
        if u.last is not None and u.last != last:
            notes.append(f"{u.label}: expected to end at m{u.last}, but the second reading counts {h} measures: ends at m{last}")
        u.last = last
        nxt = units[i + 1] if i + 1 < len(units) else None
        if nxt is not None and nxt.first is not None and nxt.first != last + 1:
            notes.append(f"{nxt.label}: located first measure {nxt.first} corrected to {last + 1}")
            nxt.first = last + 1
            if _measure_lines(nxt.text):
                nxt.text = _shift_to(nxt.text, nxt.first)
    return notes, want


def _lengths_hint(lens: list | None) -> str:
    """harness-v25: homr's measure lengths for the repair message, only where some measure is short
    (a pickup, or a measure split over two lines)."""
    if not lens or not any(x is not None for x in lens):
        return ""
    known = [x for x in lens if x is not None]
    full = max(known)
    if all(x == full for x in known):
        return ""
    txt = ", ".join("?" if x is None else str(x) for x in lens)
    return (f". The measures of this system are, in quarter notes: {txt}. A measure shorter than the others is "
            "a measure on its own (a pickup, or the end of a measure split over two lines): write it as its "
            "own measure with exactly that length, do not fill it up with rests and do not merge it with its neighbour")


def _short_measures_allowed(mismatches: list[str], part_ids: list[str], numbers: list[int]) -> set[int]:
    """harness-v25: measures that are short on purpose, not reported as a duration problem. Only
    used where systems have fewer staves than parts (In the Bleak, experiments/2026-12-14_bleak):
    there the repair was pushing a pickup and a measure split over two lines (three beats at a line
    end, the fourth before the next line's first numbered measure) back into full measures, which
    loses a measure per system. A measure counts as short on purpose if every part has the same
    length in it and it is the first measure (pickup), or it and a neighbour together fill exactly
    one bar. Mismatches look like "m5 S: 3 vs 4" (scoretext)."""
    fill: dict[int, dict[str, tuple]] = {}
    for d in mismatches:
        m = re.match(r"m(\d+) ([^:/]+)(/\d+)?: (\S+) vs (\S+)", d)
        if m:
            fill.setdefault(int(m.group(1)), {})[m.group(2)] = (Fraction(m.group(4)), Fraction(m.group(5)))
    whole = {}
    for n, by_part in fill.items():
        vals = set(by_part.values())
        if set(by_part) >= set(part_ids) and len(vals) == 1:
            whole[n] = vals.pop()
    out = set()
    for n, (f, bar) in whole.items():
        if not 0 < f < bar:
            continue
        if numbers and n == numbers[0]:
            out.add(n)
        for k in (n - 1, n + 1):
            if k in whole and whole[k][1] == bar and f + whole[k][0] == bar:
                out.add(n)
    return out


def _key_from_second_reading(units: list, hdir: Path, start_key: int | None, share: float = 0.7,
                             min_n: int = 10) -> tuple[list[str], int | None]:
    """The opening key signature checked against the second reader. The overview call reads the key
    once for the whole piece; when it is wrong, every note on the affected letter is wrong and
    nothing notices (Love of my Life: 5 flats instead of 4, 20 notes, all "confirmed" because the
    second reading only confirms staff positions). homr prints the key signature of every staff:
    over 28 stored runs of 14 pieces its majority was the right opening key every time. So where a
    clear majority of homr's key signatures, in the systems the LLM has in the opening key,
    disagrees with that key, homr's key is taken. Pitches are written as printed (accidentals
    only where printed), so correcting the key corrects the notes."""
    if start_key is None:
        return [], start_key
    seen: collections.Counter = collections.Counter()
    mine = []
    for u in units:
        ml = _measure_lines(u.text)
        if not ml:
            continue
        m = _KEY.search(ml[0].split("|")[0])
        if m and int(m.group(1)) != start_key:
            break  # the piece has moved to another key: later systems say nothing about the opening
        log = hdir / f"{u.label}.homr.log"
        if log.exists():
            seen.update(int(x) for x in re.findall(r"keySignature_(-?\d+)", log.read_text()))
        mine.append(u)
    if sum(seen.values()) < min_n:
        return [], start_key
    key, n = seen.most_common(1)[0]
    if key == start_key or n < share * sum(seen.values()):
        return [], start_key
    for u in mine:
        lines = u.text.splitlines()
        for i, ln in enumerate(lines):
            head, sep, rest = ln.partition("|")
            if re.match(r"m\d", ln) and _KEY.search(head):
                lines[i] = _KEY.sub(f"key={key}", head, count=1) + sep + rest
        u.text = "\n".join(lines)
    return [f"opening key {start_key} replaced by {key}: the second reading has it on {n} of {sum(seen.values())} staves"], key


def _system_keys_from_second_reading(units: list, hdir: Path, start_key: int | None, share: float = 0.7,
                                     min_staves: int = 2) -> list[str]:
    """harness-v30: the key signature at the start of every system checked against the second reader.
    homr reads the key signature of every staff; where a clear majority of a system's staves (at
    least `share` of at least `min_staves`) has another key than the LLM's reading has in effect at
    the system's first measure, homr's key is written there. Measured on 954 systems of four runs
    (experiments/2026-12-17_newpdf/system_keys.py): a clear majority differed 3 times, homr right
    every time (Feeling Good m1, m39, m45: 6 sharps for 1, 338 wrong notes); weaker majorities
    differed twice, the LLM right both times (not touched). Pitches are written as printed, so the
    key corrects the notes. ARBITER_SYSTEM_KEYS=0 switches it off."""
    if os.environ.get("ARBITER_SYSTEM_KEYS", "1") == "0":
        return []
    notes, cur = [], start_key
    for u in units:
        ml = _measure_lines(u.text)
        if not ml:
            continue
        m = _KEY.search(ml[0].split("|")[0])
        mine = int(m.group(1)) if m else cur
        log = hdir / f"{u.label}.homr.log"
        seen: collections.Counter = collections.Counter()
        if log.exists():
            t = log.read_text()
            i = t.find("Writing XML [[")
            for staff in (t[i:].split("newline") if i >= 0 else []):
                k = re.search(r"keySignature_(-?\d+)", staff)
                if k:
                    seen[int(k.group(1))] += 1
        if seen and mine is not None:
            key, n = seen.most_common(1)[0]
            total = sum(seen.values())
            if key != mine and total >= min_staves and n >= share * total:
                head, sep, rest = ml[0].partition("|")
                head = _KEY.sub(f"key={key}", head, count=1) if m else f"{head.rstrip()} key={key} "
                ml[0] = head + sep + rest
                u.text = "\n".join(ml)
                notes.append(f"{u.label}: key={mine} read, the second reading has key={key} on {n} of {total} staves: taken")
        for ln in _measure_lines(u.text):  # the key in effect after this unit
            k2 = _KEY.search(ln.split("|")[0])
            if k2:
                cur = int(k2.group(1))
    return notes


def _homr_clefs(path: Path) -> list[tuple[list, list]] | None:
    """Per homr staff: the clef in effect in each measure ("G", "G-1", "F", ...) and each measure's
    notes as staff steps (7 * octave + letter; homr writes them as they sound under its clef; a chord
    by its first note, grace notes left out). Steps, not semitones: the ScoreText is written with the
    printed accidentals only."""
    import xml.etree.ElementTree as ET
    try:
        root = ET.parse(path).getroot()
    except Exception:
        return None
    out = []
    for p in root.findall("part"):
        cur, clefs, pitches = None, [], []
        for m in p.findall("measure"):
            for c in m.iter("clef"):
                cur = (c.findtext("sign") or "") + (c.findtext("clef-octave-change") or "")
            clefs.append(cur)
            ps = []
            for n in m.findall("note"):
                pt = n.find("pitch")
                if pt is None or n.find("chord") is not None or n.find("grace") is not None:
                    continue
                ps.append(7 * int(pt.findtext("octave")) + "CDEFGAB".index(pt.findtext("step") or "C"))
            pitches.append(ps)
        out.append((clefs, pitches))
    return out


_PITCH_TOK = re.compile(r"([A-G])(##|bb|#|b|n)?(-?\d)")


def _cell_steps(cell: str) -> list[int]:
    """The first pitch of every note of a ScoreText cell as a staff step (7 * octave + letter);
    lyrics skipped, rests and grace notes left out, chords by their first pitch."""
    out = []
    for seg in cell.split('"')[::2]:
        for chunk in seg.split():
            chunk = chunk.lstrip("!(~[")
            if chunk.startswith("g"):
                continue
            m = _PITCH_TOK.match(chunk)
            if m:
                out.append(7 * int(m.group(3)) + "CDEFGAB".index(m.group(1)))
    return out


def _homr_measure_positions(path: Path) -> list[list[list[tuple[float, float]]]] | None:
    """Per homr staff (part), per measure: the image positions (x, y) of its notes and rests, from the
    <!-- imgpos: x, y --> comments homr writes. None if the file cannot be read."""
    try:
        text = path.read_text()
    except OSError:
        return None
    out = []
    for pm in re.finditer(r'<part id="[^"]+">(.*?)</part>', text, re.S):
        out.append([[(float(a), float(b)) for a, b in re.findall(r"imgpos:\s*([\d.]+),\s*([\d.]+)", mm)]
                    for mm in re.findall(r"<measure[^>]*>(.*?)</measure>", pm.group(1), re.S)])
    return out


def _staff_band(img, positions: list, staff: int) -> tuple[int, int]:
    """Top and bottom of the strip that holds staff `staff` of a system image, see clef_crop."""
    import numpy as np
    from ..preprocess import find_staves
    centers = [float(np.median([y for m in st for _, y in m])) if any(st) else None for st in positions]
    c = centers[staff]
    try:
        found = find_staves(img)
    except Exception:
        found = []
    k = None
    if len(found) == len(positions):  # one staff per homr staff: take it by its place
        k = staff
    elif found:  # else the staff nearest to the notes, if no other is as near
        dist = sorted((abs((f.top + f.bottom) / 2 - c), i) for i, f in enumerate(found))
        if len(dist) == 1 or dist[1][0] > 2 * dist[0][0] + 2 * found[dist[0][1]].space:
            k = dist[0][1]
    if k is not None:
        st = found[k]
        mids = [(a.bottom + b.top) / 2 for a, b in zip(found, found[1:])]
        lo = mids[k - 1] if k > 0 else 0
        hi = mids[k] if k < len(mids) else img.shape[0]
        y0 = int(max(0, lo, st.top - 3.5 * st.space))
        y1 = int(min(img.shape[0], hi, st.bottom + 3.5 * st.space))
    else:
        gaps = [abs(c - o) for i, o in enumerate(centers) if o is not None and i != staff]
        gap = min(gaps) if gaps else img.shape[0] / 4
        up = next((c - o for o in reversed(centers[:staff]) if o is not None), gap)
        down = next((o - c for o in centers[staff + 1:] if o is not None), gap)
        y0, y1 = int(max(0, c - 0.5 * up)), int(min(img.shape[0], c + 0.5 * down))
    return y0, y1


def clef_crop(image: Path, positions: list, staff: int, li: int) -> bytes | None:
    """The place where a clef of staff `staff` stands before measure `li`: the start of the staff
    (brace, clef, key signature) for li == 0, else the gap between the last note of measure li-1 and
    the first of measure li. Height: the staff's lines found in the image and 3.5 spaces above and
    below (room for a small 8), at most halfway to the neighbouring staves; without lines, halfway to
    the neighbouring staves by the notes' heights. Enlarged, as a PNG.
    The notes alone do not place the staff: in Daft Punk p5s1-p6s2 the alto sings high above its lines
    and the crop cut off the 8 below the clef (2026-12-17)."""
    img = cv2.imread(str(image), cv2.IMREAD_GRAYSCALE)
    if img is None or staff >= len(positions) or li >= len(positions[staff]) or not positions[staff][li]:
        return None
    y0, y1 = _staff_band(img, positions, staff)
    first = min(x for x, _ in positions[staff][li])
    if li == 0:
        x0, x1 = 0, first
    else:
        prev = positions[staff][li - 1]
        if not prev:
            return None
        x0, x1 = max(x for x, _ in prev), first
    pad = int(0.15 * (y1 - y0))
    x0, x1 = int(max(0, x0 - pad)), int(min(img.shape[1], x1 + pad))
    if x1 - x0 < 10 or y1 - y0 < 10:
        return None
    crop = img[y0:y1, x0:x1]
    z = 360 / crop.shape[0]
    crop = cv2.resize(crop, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC if z >= 1 else cv2.INTER_AREA)
    ok, buf = cv2.imencode(".png", crop)
    return buf.tobytes() if ok else None


# harness-v33: seconds per attempt of an arbiter or clef question (2026-12-17: some hung 10-25 min)
ARBITER_TIME_LIMIT = float(os.environ.get("HARNESS_ARBITER_TIME_LIMIT", "120"))

CLEF_SYSTEM = "You read music notation from images precisely. Reply with JSON only."
CLEF_PROMPT = ("The image is a small piece of one staff of a choir score, enlarged: {where}. Look at the clef in it. "
               "Is it a treble clef with a small 8 below it (the part sounds an octave lower), a treble clef "
               "without an 8, a treble clef with a small 8 above it, another clef, or is there no clef in the "
               "image? A small 8 belongs to the clef only if it touches or stands right under or over the clef's "
               'tail. Reply with JSON only: {{"clef": "treble8" | "treble" | "treble8va" | "other" | "none"}}')
_WHERE = {True: "the start of the staff (bracket, clef, key signature)",
          False: "the space between two measures, where a clef change may stand"}


def _ask_clef(call, png: bytes, start: bool) -> tuple[str | None, object]:
    """The clef the model sees on the crop ("treble8", "treble", ...); None if unreadable or if the
    question failed (then res is None too: homr's reading stays, the rest of the step goes on)."""
    try:
        res = call(CLEF_SYSTEM, [("image/png", png)], CLEF_PROMPT.format(where=_WHERE[start]))
    except (llm.FatalLLMError, llm.Stopped):
        raise
    except Exception:
        return None, None
    m = re.search(r'"clef"\s*:\s*"([a-z0-9]+)"', getattr(res, "text", "") or "")
    return (m.group(1) if m else None), res


def _confirm_clefs(call, calls, hdir: Path, label: str, staff: int, clefs: list, notes: list) -> list:
    """homr's treble8 measures of one staff, each run kept only if the model sees the 8 where it
    begins (a crop of that place). A crop that cannot be made or an answer that cannot be read keeps
    homr's reading."""
    positions = _homr_measure_positions(hdir / f"{label}.musicxml")
    out = list(clefs)
    for li, c in enumerate(clefs):
        if c != "G-1" or (li > 0 and clefs[li - 1] == "G-1"):
            continue
        png = clef_crop(hdir / f"{label}.jpg", positions or [], staff, li)
        if png is None:
            continue
        seen, res = _ask_clef(call, png, li == 0)
        if calls is not None and res is not None:
            calls.append(res)
        if res is None:
            notes.append(f"{label}: the clef question for staff {staff + 1} failed: homr's treble8 kept")
        if seen in ("treble", "other", "treble8va", "none"):
            j = li
            while j < len(out) and clefs[j] == "G-1":
                out[j] = "G"
                j += 1
            notes.append(f"{label}: second reading has a treble8 clef from its measure {li + 1} in staff {staff + 1}, "
                         f"the crop shows {seen}: not taken")
    return out


def _system_clefs_from_second_reading(units: list, hdir: Path, parts: list[dict], n_perc: int = 0,
                                      share: float = 0.8, min_notes: int = 4, call=None,
                                      calls: list | None = None) -> tuple[list[str], dict]:
    """harness-v33: a clef change in a part, read from homr system by system. The overview gives one
    clef per part for the whole piece; Daft Punk's alto changes to a treble clef with an 8 below at
    m25 (back at m71), and those measures came out an octave high (555 octave errors). homr reads the
    clef of every staff, also inside a system. Where the overview says treble and homr reads treble8,
    and the part's notes there are homr's an octave higher (read as if under a plain treble clef),
    the measures are moved an octave down and get a treble8 clef. This direction only: a plain treble
    where the overview says treble8 is mostly a male voice whose 8 homr missed (photos); moving those
    broke 7 of 61 stored readings, this direction changed none of them (experiments/2026-12-17_clefs);
    since v37 _plain_clefs_from_second_reading does it with more proof.
    With `call` (the arbiter's model call), every place where homr's treble8 begins (a system start or
    a change inside it) is shown to the model as a crop (clef_crop) and taken only if the model sees
    the 8 too: homr took Daft Punk's courtesy clef at the end of system p3s2 for its opening clef
    (m21-m24 an octave low without the question). Asked calls go into `calls`.
    Returns notes and the clef changes per part as [(measure label, clef)]. HARNESS_SYSTEM_CLEFS=0 off."""
    changes: dict[str, list[tuple[str, str]]] = {}
    if os.environ.get("HARNESS_SYSTEM_CLEFS", "1") == "0":
        return [], changes
    ids = [p["id"] for p in parts]
    base = {p["id"]: str(p.get("clef", "")).strip().lower() for p in parts}
    notes: list[str] = []
    eff = dict(base)  # the clef in effect in the output so far
    for u in units:
        ml = _measure_lines(u.text)
        if not ml:
            continue
        hc = _homr_clefs(hdir / f"{u.label}.musicxml")
        cand: dict[str, list] = {}
        follow: dict[str, set] = {}  # plain-treble measures of the system the part also wrote an octave high
        if hc and len(hc) in (len(ids), len(ids) + n_perc):
            for pi, pid in enumerate(ids):
                if base[pid] != "treble":
                    continue
                # the part's staff: percussion staves may stand above or below the voices; the staff
                # is the one whose notes are the part's (the same, or an octave lower under homr's 8)
                for off in sorted({0, len(hc) - len(ids)}):
                    clefs, pitches = hc[pi + off]
                    if len(clefs) != len(ml):
                        continue
                    same, octave, up, other, ups = 0, 0, 0, 0, set()
                    for li, ln in enumerate(ml):
                        mine = _cell_steps(arbiter.split_line(ln)[1].get(pid, ""))
                        if len(mine) == len(pitches[li]):
                            d = [a - b for a, b in zip(mine, pitches[li])]
                            if clefs[li] == "G-1":
                                octave += sum(x == 7 for x in d)
                                same -= sum(x != 7 for x in d)
                            else:
                                same += sum(x == 0 for x in d)
                                up += sum(x == 7 for x in d)
                                other += sum(x not in (0, 7) for x in d)
                                if d and sum(x == 7 for x in d) >= share * len(d):
                                    ups.add(li)
                    # 2026-12-18 run, p9s1: the part wrote the whole system an octave high, also the two
                    # measures after homr's clef goes back to a plain treble (m71-m72). Those count for
                    # the change when most of the system's plain-treble notes are an octave high too,
                    # and are moved down with it (no clef written there).
                    with_up = "G-1" in clefs and up > 0 and up >= share * (same + up + other)
                    same += (up if with_up else -up) - other
                    if "G-1" in clefs and octave >= min_notes and same >= 0 or same > 0:
                        n8 = sum(len(pitches[li]) for li in range(len(ml)) if clefs[li] == "G-1")
                        if "G-1" in clefs and octave >= min_notes and octave >= share * n8:
                            cand[pid] = list(clefs)
                            if call is not None:
                                cand[pid] = _confirm_clefs(call, calls, hdir, u.label, pi + off, cand[pid], notes)
                            if with_up and "G-1" in cand[pid]:
                                follow[pid] = ups
                        break
            cand = {pid: c for pid, c in cand.items() if "G-1" in c}
        new_ml = []
        for li, ln in enumerate(ml):
            label = re.match(r"m(\S+)", ln).group(1)
            if cand:
                h, cells = arbiter.split_line(ln)
                for pid in cand:
                    if (cand[pid][li] == "G-1" or li in follow.get(pid, ())) and pid in cells:
                        cells[pid] = arbiter.shift_octave(cells[pid], -1)
                ln = arbiter.join_line(h, cells, ids)
            new_ml.append(ln)
            for pid in ids:
                want = "treble8" if pid in cand and cand[pid][li] == "G-1" else base[pid]
                if want != eff[pid]:
                    changes.setdefault(pid, []).append((label, want))
                    eff[pid] = want
        if cand:
            u.text = "\n".join(new_ml)
            for pid in cand:
                ms = [re.match(r"m(\S+)", ml[li]).group(1) for li, c in enumerate(cand[pid]) if c == "G-1"]
                notes.append(f"{u.label} {pid}: treble clef with an 8 below (second reading) in m{ms[0]}-m{ms[-1]}, "
                             f"written an octave lower")
                if follow.get(pid):
                    fm = [re.match(r"m(\S+)", ml[li]).group(1) for li in sorted(follow[pid])]
                    notes.append(f"{u.label} {pid}: also an octave high after the clef change in m{fm[0]}-m{fm[-1]} "
                                 f"(plain treble, second reading an octave lower), written an octave lower")
    return notes, changes


def _homr_items(path: Path, staff: int) -> list[tuple[float, int, bool]] | None:
    """homr's notes and rests of one staff in reading order as (x, measure index, is a note); a chord
    once, grace notes left out. None if the file cannot be read or a position is missing."""
    try:
        parts = re.findall(r'<part id="[^"]+">(.*?)</part>', path.read_text(), re.S)
    except OSError:
        return None
    if staff >= len(parts):
        return None
    out = []
    for li, mm in enumerate(re.findall(r"<measure[^>]*>(.*?)</measure>", parts[staff], re.S)):
        for n in re.findall(r"<note\b.*?</note>", mm, re.S):
            if "<chord" in n or "<grace" in n:
                continue
            pos = re.search(r"imgpos:\s*([\d.]+)", n)
            if pos is None:
                return None
            out.append((float(pos.group(1)), li, "<rest" not in n))
    return out


def _items_left_of(items: list, x: float) -> int:
    """How many of the items stand left of x. homr's positions are rough and single ones far off
    (Human Heart p2s1: a note at 1123 between 1382 and 1551), so: the split with the fewest items on
    the wrong side; among equal ones the split whose neighbours lie most evenly around x."""
    def cost(i: int) -> tuple:
        wrong = sum(it[0] >= x for it in items[:i]) + sum(it[0] < x for it in items[i:])
        near = [it[0] for it in items[max(0, i - 1):i + 1]]
        return wrong, abs(sum(near) / len(near) - x)
    return min(range(len(items) + 1), key=cost)


RULER = 40  # image px between two numbers of the ruler


def clef_strip(image: Path, positions: list, staff: int) -> list[bytes] | None:
    """One whole staff in a few overlapping pieces, enlarged, with a numbered ruler above it: the model
    names the place of a clef by the number over it."""
    import numpy as np
    img = cv2.imread(str(image), cv2.IMREAD_GRAYSCALE)
    if img is None or staff >= len(positions) or not any(positions[staff]):
        return None
    y0, y1 = _staff_band(img, positions, staff)
    if y1 - y0 < 10:
        return None
    z = 330 / (y1 - y0)
    strip = cv2.resize(img[y0:y1], None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC if z >= 1 else cv2.INTER_AREA)
    ruler = np.full((56, strip.shape[1]), 255, np.uint8)
    for i in range(1, img.shape[1] // RULER + 1):
        x, s = int(i * RULER * z), str(i)
        w = cv2.getTextSize(s, cv2.FONT_HERSHEY_SIMPLEX, 0.9, 2)[0][0]
        cv2.putText(ruler, s, (x - w // 2, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 0, 2, cv2.LINE_AA)
        cv2.line(ruler, (x, 38), (x, 55), 0, 2)
    strip = np.vstack([ruler, strip])
    n = max(1, -(-strip.shape[1] // 1500))
    step, out = strip.shape[1] / n, []
    for k in range(n):  # 200 px on both sides are shown twice: no clef is cut in half
        x0, x1 = int(max(0, k * step - 200)), int(min(strip.shape[1], (k + 1) * step + 200))
        ok, buf = cv2.imencode(".png", strip[:, x0:x1])
        if not ok:
            return None
        out.append(buf.tobytes())
    return out


STRIP_PROMPT = ("The images show one staff of a choir score from left to right, enlarged, in {n} overlapping pieces. "
                "Above the staff is a ruler with numbers, the same numbers in every piece. The staff begins with a "
                "clef. Does another clef stand further on, between the notes or at the end of the staff? Often there "
                "is none. A clef inside a staff is often printed a little smaller. \"treble8\" is a treble "
                "clef with a small 8 right under its tail, \"treble\" one without an 8. Reply with JSON only: every clef "
                "after the first one, each once, from left to right, with the ruler number over its middle: "
                '{{"clefs": [{{"clef": "treble8" | "treble" | "other", "at": <number>}}]}}, or {{"clefs": []}} if '
                'there is none.')


def _ask_clef_places(call, calls, hdir: Path, label: str, staff: int) -> tuple[list[tuple[str, int]], list]:
    """The clefs the model sees inside a staff as (clef, number of homr's items left of it), and those
    items. An answer that cannot be read counts as none seen."""
    path = hdir / f"{label}.musicxml"
    items = _homr_items(path, staff)
    pngs = clef_strip(hdir / f"{label}.jpg", _homr_measure_positions(path) or [], staff)
    if not items or not pngs:
        return [], []
    try:
        res = call(CLEF_SYSTEM, [("image/png", p) for p in pngs], STRIP_PROMPT.format(n=len(pngs)))
    except (llm.FatalLLMError, llm.Stopped):
        raise
    except Exception:
        return [], items
    if calls is not None and res is not None:
        calls.append(res)
    m = re.search(r"\{.*\}", getattr(res, "text", "") or "", re.S)
    try:
        seen = [(str(c["clef"]), _items_left_of(items, float(c["at"]) * RULER)) for c in json.loads(m.group(0))["clefs"]]
    except Exception:
        return [], items
    return [(c, n) for c, n in seen if n > 0], items  # n == 0: the staff's first clef after all


def _cell_heads(cell: str) -> list[tuple[int, set[int]]]:
    """Every main note of a cell: where its token begins and its pitches as staff steps."""
    return [(m.start(), {7 * int(o) + "CDEFGAB".index(s.upper())
                         for s, _, o in re.findall(r"([A-Ga-g])(##|bb|#|b|n)?(-?\d)", m.group("body"))})
            for m in scoretext._TOKEN.finditer(cell)
            if m.group("body") and not m.group("body").startswith(("r", "g"))]


def _plain_clefs_from_second_reading(units: list, hdir: Path, parts: list[dict], n_perc: int = 0,
                                     share: float = 0.8, min_notes: int = 4, call=None,
                                     calls: list | None = None) -> tuple[list[str], dict]:
    """harness-v37: the other direction of _system_clefs_from_second_reading. The overview says treble8
    (a treble clef with an 8 below), but for some measures the part has a plain treble clef; they came
    out an octave low (Human Heart, the lead in m23-m30). homr alone is no proof here: on photos it
    often misses the small 8. A run of systems is moved up only if all of this holds:
      - homr reads the 8 in at least as many of the part's systems as not (a tenor printed without any
        8, as in Everybody Wants to Be a Cat, is left alone and costs no question);
      - in each system of the run homr reads a plain treble and the part's notes an octave higher;
      - the model sees no 8 in the clef at the start of each of them (clef_crop);
      - the change is printed: the model finds a plain treble clef inside or at the end of the system
        before the run, and a treble8 clef in the last one of the run (both unless the piece begins or
        ends there). homr often misses these small clefs; they also tell where the change is.
    Anything unclear (no picture, no answer, no such clef) leaves the text as it is; without `call`
    nothing is done. Returns notes and the clef changes per part as [(measure label, clef)]."""
    changes: dict[str, list[tuple[str, str]]] = {}
    notes: list[str] = []
    if call is None or os.environ.get("HARNESS_SYSTEM_CLEFS", "1") == "0":
        return notes, changes
    ids = [p["id"] for p in parts]
    label_of = lambda ln: re.match(r"m(\S+)", ln).group(1)
    lines = [_measure_lines(u.text) for u in units]
    readings = [_homr_clefs(hdir / f"{u.label}.musicxml") for u in units]
    for pi, part in enumerate(parts):
        pid = part["id"]
        if str(part.get("clef", "")).strip().lower() != "treble8":
            continue
        cell = lambda k, li: arbiter.split_line(lines[k][li])[1].get(pid, "")

        def offsets(k: int, li: int) -> list[int] | None:
            """The part's notes minus homr's in a measure, in steps; None if they do not pair up."""
            heads, hom = _cell_heads(cell(k, li)), readings[k][staff[k]][1][li]
            if len(heads) != len(hom):
                return None
            return [min((p - h for p in ps), key=lambda d: (d not in (0, -7, 7), abs(d))) for (_, ps), h in zip(heads, hom)]

        # the part's staff in each system: as in the other direction, percussion staves may stand above
        staff: dict[int, int] = {}
        plain, with8 = [], 0
        for k, hc in enumerate(readings):
            if not hc or not lines[k] or len(hc) not in (len(ids), len(ids) + n_perc):
                continue
            best = None
            for off in sorted({0, len(hc) - len(ids)}):
                if len(hc[pi + off][0]) != len(lines[k]):
                    continue
                staff[k] = pi + off
                d = [x for li in range(len(lines[k])) for x in offsets(k, li) or []]
                fit = sum(x in (0, -7) for x in d)
                if best is None or fit > best[0]:
                    best = (fit, pi + off, d)
            if best is None:
                continue
            staff[k] = best[1]
            clefs, d = hc[best[1]][0], best[2]
            if clefs[0] == "G-1":
                with8 += 1
            elif clefs[0] == "G":
                plain.append((k, sum(x == -7 for x in d) >= max(min_notes, share * len(d))))
        if not plain or with8 < len(plain):
            continue
        sure = []
        for k, low in plain:
            if not low:
                continue
            png = clef_crop(hdir / f"{units[k].label}.jpg",
                            _homr_measure_positions(hdir / f"{units[k].label}.musicxml") or [], staff[k], 0)
            seen, res = _ask_clef(call, png, True) if png else (None, None)
            if calls is not None and res is not None:
                calls.append(res)
            if seen == "treble":
                sure.append(k)
        runs: list[list[int]] = []
        for k in sure:
            if runs and k == runs[-1][1] + 1:
                runs[-1][1] = k
            else:
                runs.append([k, k])
        for a, b in runs:
            # where the plain clef begins and ends: (system, measure, notes of it before the clef)
            begin, end = (a, 0, 0), (b, len(lines[b]), 0)
            missing = None
            for k, want in ([(a - 1, "treble")] if a > 0 else []) + ([(b, "treble8")] if b < len(units) - 1 else []):
                seen, items = _ask_clef_places(call, calls, hdir, units[k].label, staff[k]) if k in staff else ([], [])
                # into the plain clef: the last one of the system before; back: the first one with an 8
                hit = (seen[-1:] if want == "treble" else [s for s in seen if s[0] == want][:1])
                if not hit or hit[0][0] != want:
                    missing = f"no {want} clef found in {units[k].label}"
                    break
                li = items[hit[0][1] - 1][1]
                left = [it for it in items[:hit[0][1]] if it[1] == li]
                whole = [it for it in items if it[1] == li]
                if len(left) == len(whole):
                    at = (k, li + 1, 0)
                else:
                    n = sum(it[2] for it in left)
                    if n and (" & " in cell(k, li) or sum(it[2] for it in whole) != len(_cell_heads(cell(k, li)))):
                        missing = f"the notes beside the {want} clef in {units[k].label} do not pair up"
                        break
                    at = (k, li, n)
                begin, end = (at, end) if want == "treble" else (begin, at)
            if missing:
                notes.append(f"{units[a].label} {pid}: plain treble clef at the start (second reading and crop), "
                             f"but {missing}: not taken")
                continue
            moved = []
            for k in range(begin[0], end[0] + 1):
                for li in range(len(lines[k])):
                    if (k, li) < begin[:2] or (k, li) > end[:2] or ((k, li) == end[:2] and not end[2]):
                        continue
                    h, cells = arbiter.split_line(lines[k][li])
                    body = cells.get(pid, "")
                    heads = _cell_heads(body)
                    if not heads:
                        continue
                    # already as under the plain clef? (homr's notes, one octave up where it read an 8)
                    d = offsets(k, li)
                    right = 7 if readings[k][staff[k]][0][li] == "G-1" else 0
                    if d and sum(x == right for x in d) >= share * len(d):
                        continue
                    i = heads[begin[2]][0] if (k, li) == begin[:2] and 0 < begin[2] < len(heads) else 0
                    j = heads[end[2]][0] if (k, li) == end[:2] and 0 < end[2] < len(heads) else len(body)
                    cells[pid] = body[:i] + arbiter.shift_octave(body[i:j], 1) + body[j:]
                    lines[k][li] = arbiter.join_line(h, cells, ids)
                    moved.append(label_of(lines[k][li]))
            # shown per measure: a change inside one is written at the next (the pitches are right either way)
            for (k, li, n), clef in ((begin, "treble"), (end, "treble8")):
                li += n > 0
                if li >= len(lines[k]):
                    k, li = k + 1, 0
                if k < len(units) and lines[k]:
                    changes.setdefault(pid, []).append((label_of(lines[k][li]), clef))
            for k in range(begin[0], end[0] + 1):
                units[k].text = "\n".join(lines[k])
            if moved:
                notes.append(f"{units[a].label} {pid}: plain treble clef (second reading, crop and the printed "
                             f"changes) in m{moved[0]}-m{moved[-1]}, written an octave higher")
    return notes, changes


def _resolve_overlaps(units: list) -> list[str]:
    """Two units that claim the same measure number: the merge keeps the first and used to drop the
    second silently, even when it was a different measure (Love of my Life: the first system was
    read with one measure more than located, the real m7 of the next system was lost, 12 notes).
    Now: the same content (a measure read twice) is dropped from the later unit; different content
    is kept and the later units are counted on from there."""
    import difflib
    notes, seen, off = [], {}, 0
    body = lambda ln: re.sub(r"\s*(key|time)=\S+", "", ln.split("|", 1)[1] if "|" in ln else "")
    for u in units:
        ml = _measure_lines(u.text)
        if not ml:
            continue
        if off:
            ml = [re.sub(r"^m(\d+)", lambda m: f"m{int(m.group(1)) + off}", ln) for ln in ml]
        keep = []
        for ln in ml:
            n = _num(ln)
            if n in seen and difflib.SequenceMatcher(None, body(seen[n]), body(ln)).ratio() >= 0.8:
                notes.append(f"{u.label}: m{n} read twice, second copy dropped")
                continue
            keep.append(ln)
        clash = [ln for ln in keep if _num(ln) in seen]
        if clash:
            d = max(seen) - _num(clash[0]) + 1
            notes.append(f"{u.label}: m{_num(clash[0])} is already taken by another measure; this and all later systems counted on by {d}")
            keep = [re.sub(r"^m(\d+)", lambda m: f"m{int(m.group(1)) + d}", ln) for ln in keep]
            off += d
        if keep != _measure_lines(u.text):
            u.text = "\n".join(keep)
        for ln in keep:
            seen[_num(ln)] = ln
    return notes


_KEY = re.compile(r"key=(-?\d+)")


def _stabilize_keys(units: list, start_key: int | None, confirm: int = 2) -> list[str]:
    """Key signatures are reprinted on every system and rarely change. A unit whose key differs
    from the key in effect is taken as a misread (and set back) unless the next `confirm` units
    read the same new key.

    A key that was only read at a change inside the previous system has not been reprinted yet. If
    the next two systems both start with another key, they are two readings of the reprinted
    signature against one of the change: the change is corrected to their key. (Chilly: a change
    from three sharps to none, printed as three naturals, was read as three flats; the two correct
    systems after it were then "set back" to three flats, 175 wrong notes.)"""
    if start_key is None:
        return []
    firsts = []
    for u in units:
        ml = _measure_lines(u.text)
        m = _KEY.search(ml[0].split("|")[0]) if ml else None
        firsts.append(int(m.group(1)) if m else None)
    notes, cur, changed_in = [], start_key, None  # changed_in: (unit, line index) of an unconfirmed change
    for i, (u, k) in enumerate(zip(units, firsts)):
        if k is not None and k != cur:
            nxt = [x for x in firsts[i + 1:i + 1 + confirm]]  # near the end fewer units can confirm
            if nxt and all(x == k for x in nxt):
                pass
            elif changed_in is not None and nxt and nxt[0] == k:
                pu, li = changed_in
                ml = _measure_lines(pu.text)
                h, rest = ml[li].split("|", 1)
                ml[li] = _KEY.sub(f"key={k}", h, count=1) + "|" + rest
                pu.text = "\n".join(ml)
                notes.append(f"{pu.label}: key change to {cur} read, the next two systems start with key={k}: corrected to key={k}")
            else:
                ml = _measure_lines(u.text)
                h, rest = ml[0].split("|", 1)
                ml[0] = _KEY.sub(f"key={cur}", h, count=1) + "|" + rest
                u.text = "\n".join(ml)
                notes.append(f"{u.label}: key={k} read, kept key={cur}")
        # the key in effect after this unit: its last key=, which may be a change inside the system
        changed_in = None
        for li, ln in enumerate(_measure_lines(u.text)):
            m = _KEY.search(ln.split("|")[0])
            if m:
                if li > 0 and int(m.group(1)) != cur:
                    changed_in = (u, li)
                cur = int(m.group(1))
    return notes



_TIME = re.compile(r"time=(\d+)/(\d+)")


_WHY = {"crossing": "two voices cross: which is the upper one rests on the stems alone", "system": "whole system was off, corrected from the second reading", "unread": "no second reading", "rhythm": "second reading has another rhythm", "llm": "readings disagree",
        "llm~": "readings disagree", "homr~": "readings disagree, rhythm too", "homr": "readings disagree, image not normal",
        "neither": "readings disagree, undecided", "nocrop": "readings disagree, undecided",
        "unchecked": "readings disagree, second reading taken unchecked",
        "grace": "grace note the second reading does not have",
        "sign": "readings disagree on an accidental, undecided"}


def _uncertain_spots(units: list, disputes: list, status: dict | None = None) -> list[dict]:
    """Spots the output does not vouch for, for scoring (scaneval.marking) and for the user:
    {"first", "last" (measure numbers), "part" (index into the parts, None = all), "why"}.

    With a second reading (status from arbiter.second_channel) the mark is per cell (measure x
    part): a cell is vouched for only if the second reading confirms it note for note, or the
    arbiter sided with the second reading on a normal image without a rhythm difference. Measured
    on stored runs: Chilly 27 % of the notes marked with 1 of 296 errors outside the marks,
    Butterfly 19 % with 0 of 45 outside; whole not-normal systems instead: 42 % / 14 outside and
    5.5 % / 42 outside (experiments/2026-12-12_night/finer-marking).
    Without a second reading: whole systems whose image is not normal, and undecided disputes."""
    out = []
    for u in units:
        ms = [_num(ln) for ln in _measure_lines(u.text)]
        normal = not u.normal or bool(u.normal.get("ok"))
        whole = None
        if u.index < 0 and u.normal:  # a photo page read as a whole: nothing checks it
            whole = "page read as a whole"
        elif status is None and not normal:
            whole = f"{u.label} image not normal"
        if whole:
            first, last = (min(ms), max(ms)) if ms else (u.first, u.last)
            if first is not None and last is not None:
                out.append({"first": first, "last": last, "part": None, "why": whole,
                            "code": "whole_page" if u.index < 0 else "not_normal"})
            continue
        if status is None:
            continue
        for li, m in enumerate(ms):
            for (lab, l2, pi), st in status.items():
                if lab != u.label or l2 != li or st == "confirmed" or (st == "homr" and normal):
                    continue
                out.append({"first": m, "last": m, "part": pi, "why": _WHY.get(st, st), "code": st})
    if status is None:
        for d in disputes:
            if arbiter.uncertain(d):
                code = "unchecked" if d.verdict == "homr" else d.verdict
                out.append({"first": d.measure, "last": d.measure, "part": d.part_index, "why": _WHY[code],
                            "code": code})
    return out


def _uncertain(spots: list[dict], part_ids: list[str]) -> list[str]:
    """The spots as short text, neighbouring measures of one part and reason joined into ranges."""
    out, runs = [], {}
    for s in sorted(spots, key=lambda s: (s["part"] is not None, s["part"] or 0, s["why"], s["first"])):
        k = (s["part"], s["why"])
        if k in runs and s["first"] <= runs[k][-1][1] + 1:
            runs[k][-1][1] = max(runs[k][-1][1], s["last"])
        else:
            runs.setdefault(k, []).append([s["first"], s["last"]])
    for (part, why), rs in runs.items():
        who = "all parts" if part is None else part_ids[part] if part < len(part_ids) else f"part {part + 1}"
        for a_, b_ in rs:
            out.append(f"{'m%d' % a_ if a_ == b_ else 'm%d-m%d' % (a_, b_)} {who}: uncertain ({why})")
    return out


_CLEF_HINT = {"treble": " (treble clef, pitches as written)", "bass": " (bass clef, pitches as written)",
              "treble8": " (treble clef sounding an octave lower: write every pitch one octave BELOW the written note, in every system)"}


def _clef_hint(part: dict) -> str:
    """The part's clef, found once for the whole piece, is repeated in every system's prompt. Without
    it the model decided system by system whether a tenor staff sounds an octave lower and at times
    wrote one whole system an octave off (Space Oddity, 49 notes)."""
    return _CLEF_HINT.get(str(part.get("clef", "")).strip().lower(), "")


def _fix_accidentals(units: list, start_key: int | None) -> list[str]:
    """harness-v24: implausible printed accidentals (R1 flat on a sharp note -> natural, R2 double
    sign -> single), system after system so a key change carries on. Before the second channel:
    an arbiter verdict for homr keeps the LLM's printed signs, so they should already be right.
    Reasons and evidence: scoretext.implausible_accidentals."""
    notes, fifths = [], start_key or 0
    for u in units:
        if not _measure_lines(u.text):
            continue
        u.text, n, fifths = scoretext.implausible_accidentals(u.text, fifths)
        notes += [f"{u.label} {x}" for x in n]
    return notes


def _safe(fn, *args) -> list[str]:
    """A repair step that fails (an unparseable token) is skipped, not fatal: the paid calls are done."""
    try:
        return fn(*args)
    except Exception as e:
        return [f"{fn.__name__} skipped: {e!r}"[:200]]


def _voice_len(voice: str) -> Fraction | None:
    """Total duration of one voice in quarter notes; None for a bar rest or unreadable voice."""
    voice = voice.strip()
    if not voice or voice == "R":
        return None
    total = Fraction(0)
    for m in scoretext._TOKEN.finditer(voice):
        if m.group("barrest"):
            return None
        if m.group("dur") and not m.group("body").startswith("g"):
            try:
                total += scoretext.parse_duration(m.group("dur"))
            except ValueError:
                return None
    return total or None


def _scale_durations(line: str, factor: Fraction) -> str:
    head, sep, rest = line.partition("|")

    def one(m):
        d = m.group("dur")
        if not d:
            return m.group(0)
        new = scoretext.fmt_duration(scoretext.parse_duration(d) * factor)
        a, b = m.span("dur")
        return m.group(0)[:a - m.start()] + new + m.group(0)[b - m.start():]
    return head + sep + scoretext._TOKEN.sub(one, rest)


def _fix_rhythm_scale(units: list, first_time: str | None, share: float = 0.8) -> list[str]:
    """A unit in which (nearly) every measure has the wrong length for the time signature in
    effect. If the measures fit the piece's opening time signature, a change back to it was
    missed: insert it. Otherwise, if they are exactly half (or twice) as long, the note values
    were read halved (doubled): scale all durations back. Single short or long measures (a real
    2/4 bar) are left alone."""
    def frac(ts: str) -> Fraction:
        n, d = ts.split("/")
        return Fraction(4 * int(n), int(d))

    main = frac(first_time) if first_time and re.fullmatch(r"\d+/\d+", first_time) else None
    notes, cur = [], main
    for u in units:
        ml = _measure_lines(u.text)
        lens_per, t, own_time = [], cur, False
        for k, ln in enumerate(ml):
            m = _TIME.search(ln.split("|")[0])
            if m:
                t = frac(f"{m.group(1)}/{m.group(2)}")
                own_time = own_time or k == 0
            lens = [_voice_len(v) for seg in ln.split("|")[1:] for v in seg.split(":", 1)[-1].split(" & ")]
            lens = {x for x in lens if x is not None}
            if t is not None and len(lens) == 1:
                lens_per.append((lens.pop(), t))
        if len(lens_per) >= 2 and not own_time:
            fits = lambda pred: sum(1 for L, T in lens_per if pred(L, T)) >= share * len(lens_per)
            if main is not None and cur != main and fits(lambda L, T: L == main):
                h, rest = ml[0].split("|", 1)
                ml[0] = f"{h.rstrip()} time={first_time} |{rest}"
                u.text = "\n".join(ml)
                notes.append(f"{u.label}: time={first_time} inserted (measures fit it, not {cur})")
            else:
                for r, f in ((Fraction(1, 2), Fraction(2)), (Fraction(2), Fraction(1, 2))):
                    if fits(lambda L, T: L == r * T):
                        u.text = "\n".join(_scale_durations(ln, f) for ln in ml)
                        notes.append(f"{u.label}: all note values x{f} (measures were {r} of the time signature)")
                        break
        for ln in _measure_lines(u.text):  # time signature in effect after this unit
            m = _TIME.search(ln.split("|")[0])
            if m:
                cur = frac(f"{m.group(1)}/{m.group(2)}")
    return notes


def _perc_tracks(workdir: Path, staves: list[dict], units: list[tuple[str, str]], read: list[str] | None) -> list[tuple]:
    """The percussion tracks from the answers kept in the work folder (<unit>.perc.txt). units:
    (label, ScoreText) per system; read: the systems whose answer belongs to this run (None: any)."""
    from .. import percussion
    pids = [str(p["id"]).strip() for p in staves]
    merged: dict[str, dict] = {i: {} for i in pids}
    for label, text in units:
        f = workdir / f"{label}.perc.txt"
        if (read is not None and label not in read) or not f.exists():
            continue
        labels = [re.match(r"m(\S+)", ln).group(1) for ln in _measure_lines(text)]
        parsed = percussion.parse_text(f.read_text(), pids)
        for i in pids:
            merged[i].update({lab: v for lab, v in parsed[i].items() if lab in labels})
    return [(str(p.get("name") or p["id"]), "body" if percussion.is_body(str(p.get("name") or p["id"])) else "vp",
             merged[str(p["id"]).strip()]) for p in staves]


def _add_slurs(workdir: Path, final: str, units: list[tuple[str, str]], files: list[tuple[Path, list[int] | None]]) -> dict:
    """The slurs of the second reading written into the MusicXML files (path, part of every line; None:
    the parts as they are). The notes are those of final, cut into systems as the units are."""
    from .. import slurs
    m = re.search(r"PARTS:(.*)", final)
    part_ids = [p.partition("=")[0].strip() for p in m.group(1).split(";") if "=" in p] if m else []
    lines = _measure_lines(final)
    sizes = [len(_measure_lines(text)) for _, text in units]
    if sum(sizes) != len(lines):  # a measure read twice was merged: the systems cannot be told apart
        raise ValueError(f"{sum(sizes)} measures in the systems, {len(lines)} in the piece")
    cut, at = [], 0
    for (label, _), n in zip(units, sizes):
        cut.append((label, "\n".join(lines[at:at + n])))
        at += n
    logs = {label: f.read_text() for label, _ in units if (f := workdir / "homr" / f"{label}.homr.log").exists()}
    found, rep = slurs.find(cut, logs, part_ids)
    rep["written"] = 0
    for path, of in files:
        text, n = slurs.add(path.read_text(encoding="utf-8"), found, part_ids, of)
        path.write_text(text, encoding="utf-8")
        rep["written"] = max(rep["written"], n)
    return rep


def write_outputs(workdir: Path, final: str, units: list[tuple[str, str]], perc_tracks: list[tuple], homr: bool,
                  notes: list[str], outdir: Path | None = None) -> dict:
    """The MusicXML files of a finished reading: prediction.musicxml, prediction.split.musicxml (only if
    a voice divides) and prediction.sung.musicxml. No model call. final: the merged ScoreText; units:
    (label, ScoreText) per system; homr: whether the second reader ran (its piano is added). What it
    reads lies in workdir (homr/), the files go to outdir (default: workdir). Raises if final does not
    parse; anything after that is optional and leaves a line in notes."""
    outdir = outdir or workdir
    out, split_file = outdir / "prediction.musicxml", outdir / "prediction.split.musicxml"
    rep = scoretext.to_musicxml(final, out, pitch_mode="written")
    lines_added, part_names, split_names, split_extra, perc_report = {}, [], [], [], None
    split_of: list[int] = []  # for every line of the split file the part it comes from
    try:  # the same piece with divided voices as lines of their own (what a singer's app needs)
        from .. import divisi
        sc, _ = scoretext.parse(final, "written")
        need = divisi.needs(sc)
        part_names = [pt.partName for pt in sc.parts]
        if need:
            names = part_names
            lines_added = {names[i]: n for i, n in need.items()}
            sp, layout = divisi.split(sc, need)
            split_of = [i for i, _ in layout]
            sp.write("musicxml", fp=str(split_file))
            split_names = [pt.partName for pt in sp.parts]
            split_extra = [int(need.get(i, 0)) for i in range(len(names))]
    except Exception as e:
        notes.append(f"split of divided voices failed: {e!r}"[:200])
    slur_report = None
    if homr and os.environ.get("HARNESS_SLURS", "1") != "0":
        try:  # the slurs as homr read them, on the notes of this reading (scaneval.slurs)
            slur_report = _add_slurs(workdir, final, units, [(out, None)] + ([(split_file, split_of)] if split_names else []))
            if slur_report["written"]:
                notes.append(f"slurs from the second reading: {slur_report['written']}")
        except Exception as e:
            notes.append(f"slurs from the second reading failed: {e!r}"[:200])
    if perc_tracks:
        try:
            from .. import percussion
            for f in (out, split_file):
                if f.exists() and (f == out or split_names):
                    text, perc_report = percussion.add_parts(f.read_text(), perc_tracks)
                    f.write_text(text)
            if perc_report:
                notes.append(f"percussion: {perc_report['parts']}, {perc_report['hits']} hits")
        except Exception as e:
            notes.append(f"percussion parts failed: {e!r}"[:200])
    piano_report = None
    if homr and os.environ.get("HARNESS_PIANO", "1") != "0":
        try:  # the piano as homr read it (Terra reads the sung parts only)
            from .. import piano
            systems = []
            for label, utext in units:
                labels = [re.match(r"m(\S+)", ln).group(1) for ln in utext.splitlines() if re.match(r"m\d", ln)]
                hx = workdir / "homr" / f"{label}.musicxml"
                systems.append((labels, hx.read_text() if hx.exists() else None))
            for f in (out, split_file):
                if f.exists() and (f == out or split_names):
                    text, piano_report = piano.add_from_homr(f.read_text(), systems)
                    f.write_text(text)
            if piano_report and piano_report["added"]:
                notes.append(f"piano from the second reading: {piano_report['measures_read']} of "
                                 f"{piano_report['measures']} measures")
        except Exception as e:
            notes.append(f"piano from the second reading failed: {e!r}"[:200])
    sung_report = None
    try:  # the same as sung: a syllable on every sung note, slurs and extender lines over melismas
        from .. import sung
        src = split_file if split_names else out
        sung_report = sung.sing_file(src, outdir / "prediction.sung.musicxml").to_json()
    except Exception as e:
        notes.append(f"sung version failed: {e!r}"[:200])
    return {"measures": rep.measures, "bad_tokens": len(rep.bad_tokens), "duration_mismatches": len(rep.duration_mismatches),
            "lines_added": lines_added, "part_names": part_names, "split_part_names": split_names,
            "split_extra_lines": split_extra, "sung": sung_report, "piano": piano_report, "percussion": perc_report,
            "slurs": slur_report}


def rewrite_outputs(workdir: Path, final: str, outdir: Path, notes: list[str]) -> dict:
    """write_outputs for a finished job from its work folder alone (log.json, homr/, *.perc.txt), with
    another ScoreText than the one read: what an escalation asked for afterwards needs."""
    log = json.loads((workdir / "log.json").read_text())
    units = [(u["unit"], u["text"] or "") for u in log["units"]]
    staves = [p for p in (log["overview"].get("percussion") or []) if isinstance(p, dict) and p.get("id")]
    tracks = []
    if staves and os.environ.get("HARNESS_PERC", "1") != "0" and log.get("percussion_read") != []:
        try:
            tracks = _perc_tracks(workdir, staves, units, log.get("percussion_read"))
        except Exception as e:
            notes.append(f"percussion parts failed: {e!r}"[:200])
    outdir.mkdir(parents=True, exist_ok=True)
    return write_outputs(workdir, final, units, tracks, log.get("second_reading", "off") != "off", notes, outdir)


class HarnessRunner(Runner):
    def __init__(self, provider: str = "openai", model: str = "gpt-6.1-terra", effort: str = "high",
                 repair: bool = True, dry_run: bool = False, workers: int = 8, crop_edge: int | None = None,
                 aux_effort: str = "medium", tight: bool = False, pdf_mode: str = "harness", opts: str = "",
                 warp: bool = False, homr: bool = False, gate: bool = False, structure: bool = False,
                 escalate: str | None = None, escalate_cap_ct: float | None = None):
        self.provider, self.model, self.effort = provider, model, effort
        self.repair, self.dry_run, self.workers = repair, dry_run, workers
        # Claude reads at most 2576 px; OpenAI "original" detail accepts larger images.
        self.crop_edge = crop_edge or (4096 if provider == "openai" else 2576)
        self.page_edge = 2576
        self.aux_effort, self.tight, self.pdf_mode = aux_effort, tight, pdf_mode
        self.warp = warp
        self.gate = gate
        self.homr = homr
        self.structure = structure
        self.escalate = escalate_setting(escalate, provider)  # (provider, model, effort) or None
        cap = ESCALATE_CAP_CT if escalate_cap_ct is None else float(escalate_cap_ct)
        self.escalate_cap_usd = cap / 100 if cap > 0 else None  # None: every marked system
        self.system = SYSTEM_STRUCTURE if structure else SYSTEM
        if homr and homr_mod.binary() is None:
            raise ValueError("option +homr: homr not found (install it in .homr.nosync or set $SCANEVAL_HOMR)")
        self.name = f"harness:{provider}:{model}:{effort}" + (f"+{opts}" if opts else "")
        # per run (run() works on a copy of the runner, so pieces running side by side do not share these)
        self._ledger: list | None = None  # every finished model call, for the cost of a run that fails
        self._progress = self._cancel = self._deadline = self._homr_pool = self._prep_gate = self._homr_stop = None

    @classmethod
    def from_method(cls, method: str, **kw) -> "HarnessRunner":
        base, *opts = method.split("+")
        _, provider, model, *rest = base.split(":")
        o = {}
        for item in opts:
            k, _, v = item.partition("=")
            if k not in OPTIONS:
                raise ValueError(f"unknown harness option {k!r}; known: {', '.join(OPTIONS)}")
            o[k] = v or "1"
        return cls(provider=provider, model=model, effort=rest[0] if rest else "high",
                   aux_effort=o.get("aux", "medium"), crop_edge=int(o["crop"]) if "crop" in o else None,
                   tight="tight" in o, pdf_mode=o.get("pdf", "harness"), repair="norepair" not in o,
                   warp="warp" in o, homr="homr" in o, gate="gate" in o, structure="structure" in o,
                   escalate=o.get("escalate"), escalate_cap_ct=float(o["esccap"]) if "esccap" in o else None,
                   opts="+".join(opts), **kw)

    def config(self) -> dict:
        return {"method": HARNESS_VERSION, "prep": PREP_VERSION, "provider": self.provider, "model": self.model,
                "effort": self.effort, "aux_effort": self.aux_effort, "repair": self.repair,
                "crop_edge": self.crop_edge, "tight": self.tight, "pdf_mode": self.pdf_mode,
                **({"warp": arbiter.sw.VERSION} if self.warp else {}),
                **({"homr": f"homr-1.0.0+{arbiter.ARBITER_VERSION}"} if self.homr else {}), "format": "scoretext-v2-written" if self.structure else "scoretext-v1-written", "output": "musicxml-v2", "sung": "sung-v3",
                **({"escalate": f"{escalate_mod.ESCALATE_VERSION}:{':'.join(self.escalate)}",
                    "escalate_cap_usd": self.escalate_cap_usd} if self.escalate else {})}

    def _check_stop(self) -> None:
        if self._cancel is not None and self._cancel.is_set():
            raise Stopped(True)
        if self._deadline is not None and time.perf_counter() > self._deadline:
            raise Stopped(False)

    def _tick(self, stage: str, done: int = 0, total: int = 0) -> None:
        if self._progress is not None:
            try:
                self._progress(stage, done, total)
            except Exception:  # a broken progress display must not cost the paid run
                pass

    def _call(self, system, images, user, effort=None, max_tokens=128000, stage="transcribe",
              time_limit: float | None = None, retries: int = 4) -> llm.LLMResult:
        self._check_stop()
        res = llm.complete(self.provider, self.model, system, images, user, effort=effort or self.effort,
                           max_tokens=max_tokens, time_limit=time_limit, retries=retries)
        res.meta["stage"] = stage
        if self._ledger is not None:
            self._ledger.append(res)
        return res

    # -------------------------------------------------------------- 1. pages

    def prepare_pages(self, piece: dict, kind: str) -> tuple[list[Image.Image], list[list[str]], list]:
        """Full-resolution grayscale pages, notes, orientation calls.

        Cached in piece["cache_dir"] (else benchmark/cache/<id>__<kind>__<prep>) together with the
        content hashes of the input files: other files under the same id are prepared afresh.
        Photos pass the photo gate here, on the image before the upright/upside-down question, so
        that with +gate a rejected photo costs no model call and is not sent anywhere
        (GateRejected). The gate's verdicts are left in self._prep_gate."""
        cache = Path(piece["cache_dir"]) if piece.get("cache_dir") else inputs.CACHE / f"{piece['id']}__{kind}__{PREP_VERSION}"
        meta, stamp = cache / "pages.json", cache / "source.json"
        self._prep_gate = None
        src = inputs._source(piece, kind)
        try:
            prints = _fingerprint(src, kind)
        except OSError:
            if not meta.exists():
                raise
            prints = None  # the input files are gone, the prepared pages are all there is
        if meta.exists():
            from .. import gate as gate_mod
            if prints is not None and not stamp.exists():
                try:  # a cache from before the stamp existed: taken as is
                    _write(stamp, json.dumps(prints))
                except OSError:
                    prints = None
            if prints is None or _same_source(stamp, prints):
                info = json.loads(meta.read_text())
                if kind != "pdf" and info and all(p.get("gate_version") == gate_mod.VERSION for p in info):
                    self._prep_gate = [p["gate"] for p in info]
                return [Image.open(cache / p["file"]).convert("L") for p in info], [p["notes"] for p in info], []
            for old in [meta, stamp, *cache.glob("page-*.png")]:  # prepared from other files
                old.unlink(missing_ok=True)
        import cv2
        import numpy as np

        from .. import gate as gate_mod
        from .. import preprocess as pp

        pages, calls, gate_log = [], [], []
        if kind == "pdf" and isinstance(src, list):
            for f in src:  # rendered by the caller (the app's sandbox): taken as they are
                with Image.open(f) as im:
                    pages.append((im.convert("L"), []))
        elif kind == "pdf":
            import pymupdf

            with pymupdf.open(src) as doc:
                for pg in doc:
                    zoom = 4400 / max(pg.rect.width, pg.rect.height)
                    pix = pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY)
                    pages.append((Image.frombytes("L", (pix.width, pix.height), pix.samples), []))
        else:
            def clahe(g):
                return cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(g)

            def first(f):  # no model: gray at native resolution, quarter turn, deskew, contrast, gate
                notes: list[str] = []
                im = Image.open(f)
                g = pp.to_gray(im, edge=max(im.size))
                g, _ = pp._quarter_turn(g, notes)
                g, _ = pp._deskew(g, notes)
                return g, notes, judge(clahe(g))

            def judge(c):
                try:
                    return gate_mod.check(c)
                except Exception as e:
                    return {"ok": True, "reasons": [], "message": "", "error": repr(e)[:200]}

            with ThreadPoolExecutor(min(self.workers, 4)) as ex:
                firsts = list(ex.map(first, src))
            if self.gate and not all(v["ok"] for _, _, v in firsts):
                raise GateRejected([v for _, _, v in firsts])

            def upright(item):
                g, notes, verdict = item
                res = self._call("", [("image/jpeg", _encode(Image.fromarray(g), 1024, 80))], ORIENT_USER,
                                 effort="low", max_tokens=2000, stage="orient")
                if "upside" in res.text.lower():
                    notes.append("rotated 180° (LLM orientation check)")
                    c = clahe(np.ascontiguousarray(np.rot90(g, 2)))
                    verdict = judge(c)  # the verdict that is kept is the one on the page as it is read
                else:
                    c = clahe(g)
                return Image.fromarray(c), notes, res, verdict

            with ThreadPoolExecutor(min(self.workers, 4)) as ex:
                done = list(ex.map(upright, firsts))
            del firsts
            pages = [(im, notes) for im, notes, _, _ in done]
            calls = [res for _, _, res, _ in done]
            gate_log = [v for _, _, _, v in done]
        cache.mkdir(parents=True, exist_ok=True)
        info = []
        for i, (im, notes) in enumerate(pages, start=1):
            name = f"page-{i:03d}.png"
            im.save(cache / name, optimize=False)
            keep = bool(gate_log) and "error" not in gate_log[i - 1]  # a verdict that could not be taken is taken again
            info.append({"file": name, "notes": notes,
                         **({"gate": gate_log[i - 1], "gate_version": gate_mod.VERSION} if keep else {})})
        _write(stamp, json.dumps(prints))
        _write(meta, json.dumps(info, indent=1))  # last: pages.json says the cache is whole
        self._prep_gate = gate_log or None
        return [p for p, _ in pages], [n for _, n in pages], calls

    # -------------------------------------------------------------- 2./3. structure

    def _overview(self, pages: list[Image.Image]) -> tuple[dict, llm.LLMResult]:
        small = [("image/jpeg", _encode(p, 1400, 85)) for p in pages]
        res = self._call(OVERVIEW_SYSTEM, small, f"The score has {len(pages)} images (an image may show two pages side by side).", effort=self.aux_effort,
                         max_tokens=16000, stage="overview")
        return _json(res.text), res

    def _locate(self, page: Image.Image) -> tuple[list[dict], llm.LLMResult]:
        """Pages on this image: [{"left", "right", "systems"}], left to right."""
        res = self._call("", [("image/jpeg", _encode(page, self.page_edge))], LOCATE_USER, effort=self.aux_effort,
                         max_tokens=16000, stage="locate")
        return _parse_locate(_json(res.text)), res


    def _crops(self, page: Image.Image, systems: list[dict]) -> list[Image.Image]:
        w, h = page.size
        out = []
        for k, s in enumerate(systems):
            y0, y1 = _crop_rows(s, h)
            c = page.crop((0, y0, w, y1))
            if self.tight:
                c = _tight(c)
            out.append(c)
        return out

    def _warped(self, page: Image.Image, systems: list[dict]) -> list[Image.Image | None]:
        """Straightened image per located system (staffwarp.straighten: one stage where that gives
        a normal image, else a coarse page surface first, else the system in 2 or 3 slices), or
        None where no staves matching the located system are found (then the plain crop is used)."""
        import numpy as np

        from .. import staffwarp

        try:
            res = staffwarp.straighten(np.asarray(page), systems)
        except Exception:
            return [None] * len(systems)
        return [Image.fromarray(img) if img is not None else None for img, _, _ in res]

    # -------------------------------------------------------------- 4./5. transcription + checks

    def _unit_user(self, u: Unit, n_pages: int, parts_txt: str, context: str = "") -> str:
        if u.index >= 0:
            what = (f"This image is system {u.index + 1} of page {u.page}/{n_pages}, cropped and enlarged"
                    f"{f' ({u.staves} staves)' if u.staves else ''}. Edges of the neighbouring systems may be"
                    " visible at the top or bottom: ignore them.")
            if u.warped:
                what += (" The photo has been straightened staff by staff: all staff lines are horizontal"
                         " and evenly spaced; the staves are stacked without gaps.")
        else:
            what = f"This image is page {u.page} of {n_pages}."
        expect = ""
        if u.first is not None:
            expect = f"It starts at measure {u.first}" + (f" and ends at measure {u.last}" if u.last else "") + ".\n"
        return UNIT_USER.format(what=what, parts=parts_txt, expect=expect, context=context)

    def _transcribe(self, u: Unit, user: str) -> None:
        res = self._call(self.system, [u.image], user)
        u.calls.append(res)
        u.text = "\n".join(_measure_lines(res.text))

    def _problems(self, head: str, units: list[Unit], part_ids: list[str]) -> dict[str, list[str]]:
        """Check the merged piece; attribute every problem to the unit that produced the measure."""
        lines, owner, seen = [], [], set()
        probs: dict[str, list[str]] = {u.label: [] for u in units}
        for u in units:
            ml = _measure_lines(u.text)
            if not ml:
                probs[u.label].append("no measure lines at all: transcribe every measure in the image")
            nums = [_num(ln) for ln in ml]
            if u.first is not None and u.last is not None:
                gone = [n for n in range(u.first, u.last + 1) if n not in nums]
                if gone:
                    probs[u.label].append(f"measures missing (this image should contain m{u.first}-m{u.last}): "
                                          + ", ".join(f"m{n}" for n in gone[:30]))
            dup = sorted({n for n in nums if nums.count(n) > 1})
            if dup:
                probs[u.label].append("measure numbers used twice: " + ", ".join(f"m{n}" for n in dup))
            for ln in ml:
                present = {seg.split(":", 1)[0].strip() for seg in ln.split("|")[1:] if ":" in seg}
                missing = [p for p in part_ids if p not in present]
                if missing:
                    probs[u.label].append(f"m{_num(ln)}: parts missing: {', '.join(missing)} (write R if they rest)")
                n = _num(ln)
                if n in seen:
                    continue
                seen.add(n)
                lines.append(ln)
                owner.append(u.label)
        # gaps between consecutive units, judged from what they actually wrote
        spans = [(u, [_num(ln) for ln in _measure_lines(u.text)]) for u in units]
        for (u, a), (_, b) in zip(spans, spans[1:]):
            if a and b and u.last is None and min(b) > max(a) + 1:
                probs[u.label].append(f"measures missing at the end: m{max(a) + 1}-m{min(b) - 1} "
                                      f"(the next part of the score starts at m{min(b)})")
        _, rep = scoretext.parse(head + "\n" + "\n".join(lines), "written")
        by_num = {_num(ln): o for ln, o in zip(lines, owner)}
        closed = any(_few_staves(u, len(part_ids)) for u in units)
        allowed = _short_measures_allowed(rep.duration_mismatches, part_ids, sorted(by_num)) if closed else set()
        for d in rep.duration_mismatches:
            n = int(re.match(r"m(\d+)", d).group(1))
            if n in by_num and n not in allowed:
                probs[by_num[n]].append(f"measure duration wrong: {d} quarter notes")
        for b in rep.bad_tokens + (rep.unknown_head if self.structure else []):
            m = re.match(r"m(\d+)", b)
            if m and int(m.group(1)) in by_num:
                probs[by_num[int(m.group(1))]].append(f"unreadable token {b}")
        return probs

    @staticmethod
    def _merge(head: str, units: list[Unit], first_time: str | None) -> str:
        merged, seen = [], set()
        for u in units:
            for ln in _measure_lines(u.text):
                n = _num(ln)
                if n not in seen:
                    seen.add(n)
                    merged.append(ln)
        if merged and first_time and "time=" not in merged[0].split("|")[0]:
            h, rest = merged[0].split("|", 1)
            merged[0] = f"{h.rstrip()} time={first_time} |{rest}"
        return head + "\n" + "\n".join(merged) + "\n"

    @staticmethod
    def _time_before(final: str, first: int | None) -> str:
        t = None
        for ln in _measure_lines(final):
            if first is not None and _num(ln) >= first:
                break
            m = re.search(r"time=(\d+/\d+)", ln.split("|")[0])
            if m:
                t = m.group(1)
        return t or ""

    # -------------------------------------------------------------- run

    def run(self, piece: dict, kind: str, workdir: Path, progress=None, cancel=None,
            deadline_s: float | None = None) -> RunOutput:
        """One piece. Never raises for something that went wrong on the way, except
        llm.FatalLLMError (no key, unknown model: no other piece can work either). A failure comes
        back as RunOutput(None, error=...) with the cost of the model calls made until then.

        progress(stage, done, total) is called as the run moves on; cancel is a threading.Event;
        deadline_s a limit in seconds. Both are checked before every model call: calls already on
        their way are finished (and paid), no new ones are started. A deadline that falls into the
        last stage (the second channel) keeps the reading made so far instead of dropping it."""
        import copy
        import threading
        import traceback

        job = copy.copy(self)
        job._ledger, job._progress, job._cancel, job._homr_pool, job._prep_gate = [], progress, cancel, None, None
        t0 = time.perf_counter()
        job._deadline = t0 + deadline_s if deadline_s is not None else None
        job._homr_stop = threading.Event()

        def failed(error: str, **extra) -> RunOutput:
            led = job._ledger
            return RunOutput(None, cost_usd=sum(c.cost_usd for c in led), error=error,
                             extra={"llm_calls": len(led), **extra}, latency_s=time.perf_counter() - t0)

        try:
            return job._run(piece, kind, workdir, t0)
        except llm.FatalLLMError as e:  # what was paid until then travels with it
            e.cost_usd, e.llm_calls = sum(c.cost_usd for c in job._ledger), len(job._ledger)
            raise
        except Stopped as e:
            return failed(str(e), stopped="cancelled" if e.cancelled else "deadline")
        except Exception as e:
            return failed(f"{e!r}\n{traceback.format_exc()[-1500:]}", crashed=True)
        finally:
            job._homr_stop.set()  # the second reader starts no further system
            if job._homr_pool is not None:
                job._homr_pool.shutdown(wait=False, cancel_futures=True)

    def _run(self, piece: dict, kind: str, workdir: Path, t0: float) -> RunOutput:
        workdir.mkdir(parents=True, exist_ok=True)
        if self.dry_run:
            return RunOutput(None, error="dry run")
        if kind == "pdf" and self.pdf_mode == "single":
            return self._run_single(piece, kind, workdir, t0)
        self._tick("prepare")
        try:
            pages, prep_notes, calls = self.prepare_pages(piece, kind)
        except GateRejected as e:  # before any model call
            (workdir / "gate.json").write_text(json.dumps(e.log, indent=1))
            msg, bad = _gate_error(e.log)
            return self._out(None, [], t0, error=msg, extra={"gate": e.log, "gate_rejected": bad})
        gate_log: list[dict] = []
        if kind != "pdf":  # photos: are they good enough to read? (no model call; scaneval.gate)
            import numpy as np
            from .. import gate as gate_mod
            gate_log = self._prep_gate or []
            if len(gate_log) != len(pages):  # pages from a cache without verdicts
                try:
                    with ThreadPoolExecutor(self.workers) as ex:
                        gate_log = list(ex.map(lambda pg: gate_mod.check(np.asarray(pg)), pages))
                except Exception as e:
                    gate_log = [{"ok": True, "reasons": [], "message": "", "error": repr(e)[:200]}]
            (workdir / "gate.json").write_text(json.dumps(gate_log, indent=1))
            if self.gate and not all(g["ok"] for g in gate_log):
                msg, bad = _gate_error(gate_log)
                return self._out(None, calls, t0, error=msg, extra={"gate": gate_log, "gate_rejected": bad})
        self._tick("overview")
        whole_pages = kind == "pdf" and self.pdf_mode == "pages"
        with ThreadPoolExecutor(self.workers) as ex:
            f_ov = ex.submit(self._overview, pages)
            f_loc = [] if whole_pages else [ex.submit(self._locate, p) for p in pages]
            ov, ov_res = f_ov.result()
            located = [f.result() for f in f_loc] if f_loc else [([], None) for _ in pages]
        calls.append(ov_res)
        calls.extend(r for _, r in located if r is not None)
        # one entry per sheet page: a photo may show several pages side by side
        sheets: list[tuple[Image.Image, list[dict]]] = []
        for page, (regions, _) in zip(pages, located):
            if not regions:
                sheets.append((page, []))
                continue
            w, h = page.size
            for r in regions:
                x0, x1 = int(r["left"] * w), int(round(r["right"] * w))
                im = page if (x0 <= 0 and x1 >= w) else page.crop((x0, 0, x1, h))
                sheets.append((im, r["systems"]))
        sheets, order_note = _order_sheets(sheets)
        parts, ids_seen = [], set()
        for p in ov.get("parts", []):  # an id named twice would be one part in the score but two in the indices
            if isinstance(p, dict) and p.get("id") and str(p["id"]).strip() not in ids_seen:
                ids_seen.add(str(p["id"]).strip())
                parts.append(p)
        if not parts:
            return self._out(None, calls, t0, error="overview returned no parts",
                             extra={"overview_raw": ov_res.text[:500]})
        part_ids = [str(p["id"]).strip() for p in parts]
        parts_txt = "; ".join(f"{p['id']}={p.get('name', p['id'])}{_clef_hint(p)}" for p in parts)
        head = "PARTS: " + "; ".join(f"{p['id']}={p.get('name', p['id'])}" for p in parts)  # names only, no clef hints
        first_time = str(ov["time"]) if ov.get("time") else None
        key_ctx = ""
        if isinstance(ov.get("key_fifths"), int):
            k = ov["key_fifths"]
            ks = "no sharps or flats" if k == 0 else f"{abs(k)} {'sharp' if k > 0 else 'flat'}{'s' if abs(k) > 1 else ''}"
            key_ctx = (f"The piece starts with key={k} ({ks}). Count the key signature on every staff carefully;"
                       " it only differs if a key change is printed.\n")

        # units: system crops, or the whole page if no system was found
        units: list[Unit] = []
        n_warped = 0
        for pi, (page, systems) in enumerate(sheets, start=1):
            if not systems:
                units.append(Unit(pi, -1, ("image/jpeg", _encode(page, self.page_edge))))
                continue
            crops = self._crops(page, systems)
            if self.warp and kind != "pdf":
                warped = self._warped(page, systems)
                n_warped += sum(w is not None for w in warped)
                crops = [w if w is not None else c for w, c in zip(warped, crops)]
            for k, (s, c) in enumerate(zip(systems, crops)):
                units.append(Unit(pi, k, ("image/jpeg", _encode(c, self.crop_edge, upscale=True)),
                                  first=s["first"], staves=s["staves"],
                                  warped=bool(self.warp and kind != "pdf" and warped[k] is not None)))
        if kind != "pdf":
            def _q(u: Unit):
                import numpy as np
                g = cv2.imdecode(np.frombuffer(u.image[1], np.uint8), cv2.IMREAD_GRAYSCALE)
                u.normal = arbiter.sw.quality(g, u.staves)
            with ThreadPoolExecutor(self.workers) as ex:
                list(ex.map(_q, [u for u in units if u.index >= 0]))
            for u in units:
                if u.index < 0:
                    u.normal = {"ok": False, "traced": 0, "whole_page": True}
        for a, b in zip(units, units[1:]):  # expected last measure = next unit's first - 1
            if a.first is not None and b.first is not None and b.first > a.first:
                a.last = b.first - 1

        homr_pool = self._homr_pool = ThreadPoolExecutor(1) if self.homr else None
        n_read, n_second = [], []
        second_total = sum(1 for u in units if u.index >= 0)

        def second_done() -> None:
            n_second.append(1)
            self._tick("second", len(n_second), second_total)

        if homr_pool and second_total:  # before the first reading starts, so a display knows of both
            self._tick("second", 0, second_total)
        f_homr = (homr_pool.submit(arbiter.read_units, units, workdir / "homr", stop=self._homr_stop, done=second_done)
                  if homr_pool else None)

        def read_one(u: Unit) -> None:
            try:
                self._transcribe(u, self._unit_user(u, len(sheets), parts_txt, key_ctx))
            except (Stopped, llm.FatalLLMError):
                raise
            except Exception as e:  # one system that cannot be read must not cost the other, paid ones
                u.failed = repr(e)[:300]
            n_read.append(1)
            self._tick("read", len(n_read), len(units))

        self._tick("read", 0, len(units))
        with ThreadPoolExecutor(self.workers) as ex:
            list(ex.map(read_one, units))
        start_key = ov.get("key_fifths") if isinstance(ov.get("key_fifths"), int) else None
        units, reorder_note = _reorder_units(units, fixed=kind == "pdf")
        want_count: dict[str, int] = {}
        want_len: dict[str, list] = {}
        first_texts: dict[str, str] = {}
        count_notes: list[str] = []
        if f_homr is not None:
            try:  # the second reader counts the barlines of every system independently
                count_notes, want_count = _counts_from_second_reading(units, self._wait(f_homr),
                                                                      n_parts=len(part_ids), lengths=want_len)
            except (Stopped, llm.FatalLLMError):
                raise
            except Exception as e:
                count_notes = [f"measure counts of the second reading not used: {e!r}"[:200]]
        fix_notes = (order_note + reorder_note + count_notes + _renumber(units) + _stabilize_keys(units, start_key)
                     + _safe(_fix_rhythm_scale, units, first_time))

        def all_problems(us):
            pr = self._problems(head, us, part_ids)
            for x in us:
                h = want_count.get(x.label)
                n = len(_measure_lines(x.text))
                if h is not None and n and n != h:
                    pr[x.label].append(f"an independent count of the barlines finds {h} measures in this system, "
                                       f"your transcription has {n}: count the barlines again and transcribe every measure once"
                                       + _lengths_hint(want_len.get(x.label)))
            return pr

        probs = all_problems(units)
        n_flagged = sum(1 for v in probs.values() if v)
        if self.repair and n_flagged:
            draft = self._merge(head, units, first_time)

            def fix(u: Unit):
                if not probs[u.label]:
                    return
                ctx = ""
                t = self._time_before(draft, u.first if u.first is not None else u.start) or first_time
                if t:
                    ctx = f"Time signature in effect at the start of this image: {t}.\n"
                user = self._unit_user(u, len(sheets), parts_txt, key_ctx + ctx) + "\n\n" + REPAIR_USER.format(
                    problems="\n".join(f"- {p}" for p in probs[u.label][:40]), previous=u.text or "(empty)")
                try:
                    res = self._call(self.system, [u.image], user, stage="repair")
                except (Stopped, llm.FatalLLMError):
                    raise
                except Exception as e:
                    u.failed = u.failed or repr(e)[:300]
                    return
                u.calls.append(res)
                txt = "\n".join(_measure_lines(res.text))
                if u.first is None and u.start is not None:
                    txt = _shift_to(txt, u.start)
                cand = Unit(u.page, u.index, u.image, u.first, u.last, u.staves, txt)
                trial = [cand if x is u else x for x in units]
                new = all_problems(trial)[u.label]
                if _measure_lines(res.text) and len(new) < len(probs[u.label]):
                    u.text, u.repaired = cand.text, True

            self._tick("repair", 0, n_flagged)
            with ThreadPoolExecutor(self.workers) as ex:
                list(ex.map(fix, units))
            fix_notes += _stabilize_keys(units, start_key) + _safe(_fix_rhythm_scale, units, first_time)
            probs = all_problems(units)
        for u in units:
            u.problems = probs[u.label]
            calls.extend(u.calls)
        failed_units, before = [], None  # systems missing in the result: the call failed or its answer has no measures
        for u in units:
            ms = [_num(ln) for ln in _measure_lines(u.text)]
            if ms:
                before = max(ms)
                continue
            failed_units.append({"unit": u.label, "first": u.first, "last": u.last, "after_measure": before,
                                 "error": u.failed or "no measures in the answer"})
        if units and len(failed_units) == len(units):
            return self._out(None, calls, t0, error=f"no system could be read: {failed_units[0]['error']}",
                             extra={"gate": gate_log, "failed_units": failed_units})

        fix_notes += _safe(_resolve_overlaps, units)
        fix_notes += _safe(_fix_accidentals, units, start_key)  # harness-v24, see scoretext.implausible_accidentals
        disputes, status = [], None
        second, second_units = "off", None
        self._tick("check")
        if f_homr is not None:
            def arb_call(system, images, user):  # small questions: seconds; a hung one is asked again
                return self._call(system, images, user, effort="low", max_tokens=4000, stage="arbiter",
                                  time_limit=ARBITER_TIME_LIMIT, retries=2)

            before = [u.text for u in units]
            try:  # the second channel is optional: a failure there must not lose the paid transcription
                homr_results = self._wait(f_homr)
                second_units = [len(homr_results), sum(1 for u in units if u.index >= 0)]
                if not second_units[0]:
                    raise RuntimeError("the second reader read no system")
                kn, start_key = _key_from_second_reading(units, workdir / "homr", start_key)
                fix_notes += kn + _system_keys_from_second_reading(units, workdir / "homr", start_key)
                before = [u.text for u in units]
                first_texts.update({u.label: u.text for u in units})  # for free replays of the second channel
                status = {}
                disputes, arb_calls = arbiter.second_channel(units, part_ids, workdir, start_key, arb_call,
                                                             workers=self.workers, homr_results=homr_results,
                                                             status=status, notes=fix_notes)
                calls.extend(arb_calls)
                second = "ok"
            except llm.FatalLLMError:
                raise
            except Exception as e:
                if isinstance(e, Stopped) and e.cancelled:
                    raise
                for u, t in zip(units, before):
                    u.text = t
                disputes, status = [], None
                second = f"failed: {e!r}"[:300]
                fix_notes.append(f"second channel failed, output is the LLM reading alone: {e!r}"[:300])
            finally:
                homr_pool.shutdown(wait=False)

        # percussion: a job of its own per system (scaneval.percussion), read where it sits, meant in code
        perc_staves = [p for p in (ov.get("percussion") or []) if isinstance(p, dict) and p.get("id")]
        perc_tracks, perc_read = [], []
        if perc_staves and os.environ.get("HARNESS_PERC", "1") != "0":
            from .. import percussion
            try:
                pids = [str(p["id"]).strip() for p in perc_staves]
                staves_txt = "; ".join(f"{p['id']}={p.get('name', p['id'])}" for p in perc_staves)
                jobs, cur_time = [], first_time
                for u in units:
                    ml = _measure_lines(u.text)
                    labels = [re.match(r"m(\S+)", ln).group(1) for ln in ml]
                    t = re.search(r"\btime=(\S+)", ml[0].split("|")[0]) if ml else None
                    jobs.append((u, labels, t.group(1) if t else cur_time))
                    for ln in ml:
                        tt = re.search(r"\btime=(\S+)", ln.split("|")[0])
                        cur_time = tt.group(1) if tt else cur_time

                def perc_job(job):
                    u, labels, t = job
                    if not labels:
                        return u, labels, None
                    user = percussion.PERC_USER.format(first=labels[0], last=labels[-1], n=len(labels),
                                                       time=t or "as printed", staves=staves_txt)
                    return u, labels, self._call(percussion.PERC_SYSTEM, [u.image], user, max_tokens=32000,
                                                 stage="percussion")
                with ThreadPoolExecutor(self.workers) as ex:
                    done = list(ex.map(perc_job, jobs))
                read = []
                for u, labels, res in done:
                    if res is None:
                        continue
                    calls.append(res)
                    (workdir / f"{u.label}.perc.txt").write_text(res.text)
                    read.append(u.label)
                perc_tracks = _perc_tracks(workdir, perc_staves, [(u.label, u.text) for u in units], read)
                perc_read = read
            except llm.FatalLLMError:
                raise
            except Exception as e:
                if isinstance(e, Stopped) and e.cancelled:
                    raise
                fix_notes.append(f"percussion job failed: {e!r}"[:300])

        # a clef change inside a part, from the second reading (v33)
        clef_changes: dict = {}
        if second == "ok":
            keep = [u.text for u in units]
            try:  # a step that fails is skipped, not fatal: the paid calls are done
                cn, clef_changes = _system_clefs_from_second_reading(units, workdir / "homr", parts,
                                                                     len(ov.get("percussion") or []),
                                                                     call=arb_call, calls=calls)
                fix_notes += cn
                pn, plain_changes = _plain_clefs_from_second_reading(units, workdir / "homr", parts,
                                                                     len(ov.get("percussion") or []),
                                                                     call=arb_call, calls=calls)
                fix_notes += pn
                clef_changes.update(plain_changes)  # other parts than above: those start as treble8
            except Exception as e:
                for u, tx in zip(units, keep):
                    u.text = tx
                clef_changes = {}
                fix_notes.append(f"_system_clefs_from_second_reading skipped: {e!r}"[:200])
        # the clefs of the overview go into the MusicXML (code only: no prompt sees this line)
        clefs = [(p["id"], str(p.get("clef", "")).strip().lower()) for p in parts]
        clefs += [(f"{i}@{m}", c) for i, ch in clef_changes.items() for m, c in ch]
        clef_line = "\nCLEFS: " + "; ".join(f"{i}={c}" for i, c in clefs if c in scoretext.CLEFS) \
            if any(c in scoretext.CLEFS for _, c in clefs) else ""
        final = self._merge(head + clef_line, units, first_time)
        spots = _uncertain_spots(units, disputes, status)
        uncertain = _uncertain(spots, part_ids)
        (workdir / "scoretext.txt").write_text(final)
        (workdir / "log.json").write_text(json.dumps({
            "overview": ov, "prep_notes": prep_notes, "fixes": fix_notes, "located": [r for r, _ in located],
            **({"arbiter": arbiter.summary(disputes)} if self.homr else {}),
            "uncertain": uncertain, "uncertain_spots": spots,
"second_reading": second, "second_reading_units": second_units, "failed_units": failed_units,
            "percussion_read": perc_read,
            "cell_status": {f"{k[0]}|{k[1]}|{k[2]}": v for k, v in (status or {}).items()},
            "units": [{"unit": u.label, "first": u.first, "last": u.last, "repaired": u.repaired, "warped": u.warped,
                       "normal": u.normal, "problems_left": u.problems, "text": u.text,
                        "first_text": first_texts.get(u.label)} for u in units]},
            indent=1, ensure_ascii=False))
        for u in units:  # crops for inspection (and the images the escalation shows the stronger model)
            (workdir / f"{u.label}.jpg").write_bytes(u.image[1])
        esc_report = None
        if self.escalate:  # v35: the marked systems re-read by a stronger model (scaneval.escalate)
            final, esc_report, spots = self._escalate(workdir, final, fix_notes, spots)
            uncertain = _uncertain(spots, part_ids)
        out = workdir / "prediction.musicxml"
        try:
            files = write_outputs(workdir, final, [(u.label, u.text) for u in units], perc_tracks,
                                  bool(self.homr), fix_notes)
        except Exception as e:
            return self._out(None, calls, t0, error=f"scoretext parse failed: {e!r}")
        extra = {"gate": gate_log, "gate_rejected": [i + 1 for i, g in enumerate(gate_log) if not g["ok"]],
                 "lines_added": files["lines_added"], "part_names": files["part_names"], "split_part_names": files["split_part_names"],
                 "split_extra_lines": files["split_extra_lines"], "second_reading": second, "second_reading_units": second_units,
                 "failed_units": failed_units, "pages": len(pages), "sheets": len(sheets), "units": len(units), "measures": files["measures"],
                 "bad_tokens": files["bad_tokens"], "duration_mismatches": files["duration_mismatches"],
                 "units_warped": n_warped, "units_flagged": n_flagged, "units_repaired": sum(u.repaired for u in units),
                 "problems_left": sum(len(u.problems) for u in units), "prep_notes": prep_notes,
                 "fixes": fix_notes, "units_not_normal": sum(1 for u in units if u.normal and not u.normal["ok"]),
                 "uncertain": uncertain, "uncertain_spots": spots, "sung": files["sung"], "piano": files["piano"], "percussion": files["percussion"],
                 "percussion_staves": perc_staves, **({"escalation": esc_report} if esc_report else {}),
                 **({"arbiter": arbiter.summary(disputes)} if self.homr else {})}
        return self._out(out, calls, t0, extra=extra)

    def _run_single(self, piece, kind, workdir, t0) -> RunOutput:
        """Clean PDFs: one call over all pages (like LLM solo) but with written accidentals, so key
        signatures and accidental scope are applied in code."""
        images = inputs.page_images(piece, kind, self.page_edge)
        res = self._call(SINGLE_SYSTEM, images, f"Transcribe the attached score ({len(images)} page images, in order) "
                         "into ScoreText.", stage="single")
        (workdir / "response.txt").write_text(res.text)
        out = workdir / "prediction.musicxml"
        text, acc_notes, _ = scoretext.implausible_accidentals(res.text)  # harness-v24 (written ScoreText)
        try:
            rep = scoretext.to_musicxml(text, out, pitch_mode="written")
        except Exception as e:
            return self._out(None, [res], t0, error=f"scoretext parse failed: {e!r}")
        return self._out(out, [res], t0, extra={"pages": len(images), "measures": rep.measures, "fixes": acc_notes,
                                                "bad_tokens": len(rep.bad_tokens),
                                                "duration_mismatches": len(rep.duration_mismatches)})

    def _escalate(self, workdir: Path, final: str, notes: list[str], spots: list[dict]) -> tuple[str, dict | None, list[dict]]:
        """+escalate. Optional like the second channel: a failure keeps the reading as it was. A deadline
        reached on the way leaves the systems not yet answered as they were; a cancel stops the run.
        The reading before the escalation stays in scoretext.before_escalation.txt; log.json gets the
        report under "escalation" and the marks after it (uncertain_spots; before: uncertain_spots_before_escalation)."""
        provider, model, effort = self.escalate
        self._tick("escalate")

        def call(prov, mod, system, images, user, effort="high"):
            self._check_stop()
            res = llm.complete(prov, mod, system, images, user, effort=effort, max_tokens=64000,
                               time_limit=ESCALATE_TIME_LIMIT, retries=2)
            res.meta["stage"] = "escalate"
            if self._ledger is not None:
                self._ledger.append(res)
            return res
        try:
            text, rep, new_spots = escalate_mod.run_step(workdir, provider, model, effort, call, parallel=self.workers,
                                                         cap_usd=self.escalate_cap_usd)
        except llm.FatalLLMError:
            raise
        except Exception as e:  # noqa: BLE001 - the reading made so far is kept
            notes.append(f"escalation failed, output is the reading before it: {e!r}"[:300])
            return final, {"error": repr(e)[:300]}, spots
        if self._cancel is not None and self._cancel.is_set():
            raise Stopped(True)
        if text != final:
            (workdir / "scoretext.before_escalation.txt").write_text(final)
            (workdir / "scoretext.txt").write_text(text)
        log = json.loads((workdir / "log.json").read_text())
        log["escalation"] = rep
        if new_spots != spots:
            log["uncertain_spots_before_escalation"] = log.get("uncertain_spots")
            log["uncertain_before_escalation"] = log.get("uncertain")
            ids = [p.split("=")[0].strip() for p in final.splitlines()[0][len("PARTS:"):].split(";")]
            log["uncertain_spots"], log["uncertain"] = new_spots, _uncertain(new_spots, ids)
        (workdir / "log.json").write_text(json.dumps(log, indent=1, ensure_ascii=False))
        if rep.get("cells_changed"):
            notes.append(f"escalation ({model}): {rep['cells_changed']} of {rep['cells']} marked cells re-read differently")
        if rep.get("systems_marked", 0) > rep.get("systems", 0):
            notes.append(f"escalation cap {100 * (self.escalate_cap_usd or 0):.0f} ct: {rep['systems']} of "
                         f"{rep['systems_marked']} marked systems asked")
        return text, rep, new_spots

    def _wait(self, fut):
        """The second reader's result; cancel and deadline are looked at while waiting."""
        from concurrent.futures import TimeoutError as Late
        while True:
            try:
                return fut.result(timeout=2)
            except Late:
                self._check_stop()

    def _out(self, path, calls, t0, error=None, extra=None) -> RunOutput:
        if self._ledger:  # every finished call of this run, also those of a stage that failed afterwards
            calls = list(self._ledger)
        tokens = {"input": sum(c.input_tokens for c in calls), "output": sum(c.output_tokens for c in calls),
                  "cache_read": sum(c.cache_read_tokens for c in calls),
                  "cache_write": sum(c.cache_write_tokens for c in calls)}
        extra = dict(extra or {})
        extra["llm_calls"] = len(calls)
        by: dict[str, dict] = {}
        for c in calls:
            st = by.setdefault(c.meta.get("stage", "?"), {"calls": 0, "usd": 0.0, "in": 0, "out": 0})
            st["calls"] += 1
            st["usd"] = round(st["usd"] + c.cost_usd, 4)
            st["in"] += c.input_tokens + c.cache_read_tokens
            st["out"] += c.output_tokens
        extra["cost_by_stage"] = by
        return RunOutput(path, cost_usd=sum(c.cost_usd for c in calls), tokens=tokens, error=error,
                         extra=extra, latency_s=time.perf_counter() - t0)
