"""Second pitch channel + arbiter.

1. homr reads every system crop independently of the LLM (scaneval.homr).
2. Wherever the LLM reading and homr agree on the rhythm of a (measure, part) cell but put a note
   on a different staff position, the cell is a dispute. Only staff positions (letter + octave)
   are compared; accidentals are left to the LLM reading.
3. Each dispute goes to an arbiter call: one staff of one measure, straightened, enlarged to 60 px
   per staff space, the five lines drawn in thin colour and labelled with their pitch, and the two
   readings in random order. Answer "1", "2" or "neither".
4. If the arbiter picks homr's reading, the cell's pitches are replaced; "neither" and disputes
   without a usable crop stay as the LLM read them and are reported as uncertain.

Measured on 102 stored disputes (README, 2026-12-11): Terra 89 right, 8 neither, 6 wrong.
"""

from __future__ import annotations

import dataclasses
import json
import os
import random
import collections
import re
import statistics
from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

from . import llm

import cv2
import numpy as np

from . import staffwarp as sw
from .homr import STEPS, Event, Staff  # noqa: F401
from .scoretext import key_alter

ARBITER_VERSION = "arbiter-v2"  # v2: one question per differing note where the notehead is found (experiments/2026-12-16_decision)
S = sw.SPACE
SYSTEM_VOTES = 3  # measures the arbiter looks at when a whole system is off by a constant
ZOOM_SPACE = 60  # px per staff space in the arbiter crop
ABOVE = 6.0  # staff spaces kept above and below the middle line
LINES = {"treble": [("F", 5), ("D", 5), ("B", 4), ("G", 4), ("E", 4)],
         "treble8": [("F", 4), ("D", 4), ("B", 3), ("G", 3), ("E", 3)],
         "bass": [("A", 3), ("F", 3), ("D", 3), ("B", 2), ("G", 2)]}

def line_pitches(clef: str, octave: int) -> list[tuple[str, int]]:
    """Pitches of the five lines, top to bottom, in the LLM's (sounding) frame. `octave` is the
    part's shift LLM - homr in octaves. homr's log writes a treble8 staff at written pitch (G4 where
    the LLM says G3), so the shift of such a part is -1 and must be applied to the WRITTEN lines;
    applying it to the sounding treble8 lines labelled tenor staves an octave too low."""
    base = LINES["treble" if clef == "treble8" else clef]
    return [(s_, o + octave) for s_, o in base]


# ---------------------------------------------------------------- ScoreText cells

_SPLIT = re.compile(r'(?:\[[^\]]*\]|"[^"]*"|[^\s"\[]+)+')
_TOK = re.compile(r'^(\[[^\]]*\]|[A-Ga-g](?:##|bb|#|b|n)?-?\d|r)/([^~"\s]+)(.*)$')
_P = re.compile(r"^([A-Ga-g])(##|bb|#|b|n)?(-?\d)$")


@dataclass
class Cell:
    """One voice of one part in one measure line of the LLM reading."""
    tokens: list[str]
    events: list[tuple[int, bool, str, list[tuple[str, int]]]]  # (token index, rest, dur, [(step, octave)])


def parse_cell(body: str) -> Cell | None:
    """None if the cell has divisi (" & ") or nothing to compare (bar rest only)."""
    if "&" in "".join(body.split('"')[0::2]):
        return None
    toks = _SPLIT.findall(body.strip())
    ev = []
    for i, t in enumerate(toks):
        if t.startswith("!") or t.startswith("g"):
            continue
        if t == "R":
            return None
        m = _TOK.match(t)
        if not m:
            return None
        head = m.group(1)
        if head == "r":
            ev.append((i, True, m.group(2), []))
            continue
        ps = []
        for p in head.strip("[]").split():
            q = _P.match(p)
            if not q:
                return None
            ps.append((q.group(1).upper(), int(q.group(3))))
        ev.append((i, False, m.group(2), ps))
    return Cell(toks, ev) if ev else None


def _has_pitch(body: str) -> bool:
    """Does a cell contain any pitched note (lyrics in quotes aside)?"""
    return bool(re.search(r"(?<![A-Za-z])[A-Ga-g](?:##|bb|#|b|n)?-?\d", "".join(body.split('"')[0::2])))


def voices_pitches(body: str, shared_once: bool = False) -> list[int] | None:
    """All pitches of a cell with several voices (" & "), as sorted staff-step numbers; None if a
    voice cannot be read. shared_once: a note both voices have at the same time (one note head
    with two stems, written out in both voices) counts once."""
    from .scoretext import parse_duration
    seen: set = set()
    every: list[int] = []
    for v in re.split(r'&(?=(?:[^"]*"[^"]*")*[^"]*$)', body):
        v = v.strip()
        if v in ("", "R"):
            continue
        cell = parse_cell(v)
        if cell is None:
            return None
        t = 0
        for _, rest, d, ps in cell.events:
            try:
                ql = parse_duration(d)
            except Exception:
                return None
            for s_, o in ps:
                seen.add((t, _num(s_, o)))
                every.append(_num(s_, o))
            t += ql
    return sorted(n for _, n in seen) if shared_once else sorted(every)


def _divided(body: str) -> bool:
    plain = "".join(body.split('"')[0::2])
    return "&" in plain or "[" in plain


CHECK_SYSTEM = "You read one measure of sheet music exactly as printed. Answer only in the requested format."


def check_prompt(clef: str, octave: int, key: int) -> str:
    lp = line_pitches(clef, octave)
    return (f"The image shows one staff ({_CLEF.get(clef, clef)}) of a choir score, straightened and enlarged. The measure "
            f"in question lies between the two small blue marks at the top edge. The orange lines lie on the five staff "
            f"lines and are labelled with the pitch of a note ON that line (top to bottom: "
            f"{', '.join(f'{s_}{o}' for s_, o in lp)}); a note between two lines has the letter in between. "
            f"Key signature: {abs(key)} {'flats' if key < 0 else 'sharps'}.\n"
            f"In this measure the staff carries more than one note at a time (a chord, or two voices with their own "
            f"stems). Read the measure afresh. Write all notes with stems UP as voice 1 and all notes with stems DOWN as "
            f"voice 2; notes sharing one stem are a chord [..]. Format per event: <letter><octave>/<duration> "
            f"(1 2 4 8 16, '.' for a dot), rests r/<duration>, chord [C4 E4]/4. Letters as on the labelled lines, no "
            f"accidentals. Reply exactly:\nvoice1: ...\nvoice2: ...   (write 'voice2: -' if there is only one)")


def _letters(voice: str) -> list[int] | None:
    cell = parse_cell(voice.strip())
    if cell is None:
        return None
    return [n for _, _, _, ps in cell.events for n in sorted(_num(s_, o) % 7 for s_, o in ps)]


def check_agrees(body: str, answer: str) -> bool:
    """Does the fresh reading (voice1: / voice2: lines) have the notes of the first reading? Letter
    names only (the octave of a tenor staff is a convention, accidentals were not asked for).
    Two voices must agree voice by voice, so that crossing voices are vouched for too; a cell
    whose voices do not cross may also agree as a whole (the check sometimes writes a chord where
    the first reading has two voices, and the other way round)."""
    v1, v2 = re.search(r"voice1:\s*(.*)", answer or ""), re.search(r"voice2:\s*(.*)", answer or "")
    theirs = [v.group(1).strip() for v in (v1, v2) if v and v.group(1).strip() not in ("", "-")]
    mine = [v.strip() for v in re.split(r'&(?=(?:[^"]*"[^"]*")*[^"]*$)', body) if v.strip() not in ("", "R")]
    a, b = [_letters(v) for v in mine], [_letters(v) for v in theirs]
    if not a or not b or any(x is None for x in a + b):
        return False
    if len(a) == len(b) and a == b:
        return True
    if len(mine) > 1 and voices_cross(body):
        return False
    flat = lambda vs: sorted(n for v in vs for n in v)
    once = lambda text: sorted(n % 7 for n in (voices_pitches(" & ".join(text), shared_once=True) or []))
    return flat(a) == flat(b) or once(mine) == once(theirs)


def check_overrules(body: str, answer: str, theirs: list[int] | None, max_move: int = 4) -> str | None:
    """The cell with the pitches of the fresh reading, if that reading and homr agree against the
    first one; None otherwise. The fresh reading alone is unreliable, homr alone too in divided
    cells, but they are independent of each other: the same notes in both, octaves included, and
    the same rhythm voice by voice as in the first reading (so that syllables, ties and printed
    accidentals stay where they are). Cells with chords are left alone (which note of a chord
    carries which accidental would be a guess), and so is a note that would move by more than
    max_move staff steps (in the stored runs no rewrite moved a note further than 4).
    Known limits, which is why the caller leaves the cell marked: homr vouches for the notes of
    the measure, not for their order or voice; an accidental stays at its position even if the
    letter under it changes. Scarborough Fair p8s3: the first reading had the
    whole divided bass line one step too high in two runs, homr and the check both had it right."""
    if not theirs:
        return None
    v1, v2 = re.search(r"voice1:\s*(.*)", answer or ""), re.search(r"voice2:\s*(.*)", answer or "")
    new = [v.group(1).strip() for v in (v1, v2) if v and v.group(1).strip() not in ("", "-")]
    parts = re.split(r'(&)(?=(?:[^"]*"[^"]*")*[^"]*$)', body)
    old_i = [i for i, v in enumerate(parts) if v != "&" and v.strip() not in ("", "R")]
    if len(new) != len(old_i) or "[" in "".join(body.split('"')[0::2]) or "[" in "".join(new):
        return None
    a, b = [parse_cell(parts[i]) for i in old_i], [parse_cell(v) for v in new]
    if any(c is None for c in a + b):
        return None
    for x, y in zip(a, b):
        if [(r, d) for _, r, d, _ in x.events] != [(r, d) for _, r, d, _ in y.events]:
            return None
    mine = voices_pitches(body)
    fresh = " & ".join(new)
    if mine is None or theirs not in (voices_pitches(fresh), voices_pitches(fresh, shared_once=True)):
        return None
    if theirs in (mine, voices_pitches(body, shared_once=True)):
        return None  # nothing to change
    for x, y in zip(a, b):  # a slip is a step or a few; more is another clef or octave frame, not a slip
        for (_, _, _, p), (_, _, _, q) in zip(x.events, y.events):
            if p and abs(_num(*p[0]) - _num(*q[0])) > max_move:
                return None
    for i, x, y in zip(old_i, a, b):
        toks = list(x.tokens)
        for (ti, rest, _, _), (_, _, _, ps) in zip(x.events, y.events):
            if rest:
                continue
            m = _TOK.match(toks[ti])
            q = _P.match(m.group(1))
            toks[ti] = f"{ps[0][0]}{q.group(2) or ''}{ps[0][1]}/{m.group(2)}{m.group(3)}"
        lead = parts[i][:len(parts[i]) - len(parts[i].lstrip())]
        trail = parts[i][len(parts[i].rstrip()):]
        parts[i] = lead + " ".join(toks) + trail
    return "".join(parts)


def tie_partner(old: str, new: str, neighbour: str, forward: bool) -> str | None:
    """A measure next to a rewritten one, with the note a tie connects it to moved along: tied
    notes have one pitch. forward: neighbour is the following measure. Only where the neighbour
    had the old pitch (the first reading was consistent with itself) and the same voices; None
    if nothing changes."""
    sp = lambda body: re.split(r'(&)(?=(?:[^"]*"[^"]*")*[^"]*$)', body)
    po, pn, pb = sp(old), sp(new), sp(neighbour)
    if not (len(po) == len(pn) == len(pb)):
        return None
    changed = False
    for i in range(0, len(po), 2):
        a, b, c = parse_cell(po[i]), parse_cell(pn[i]), parse_cell(pb[i])
        if a is None or b is None or c is None or len(a.events) != len(b.events):
            continue
        mine_i, theirs_i = (-1, 0) if forward else (0, -1)
        (_, r1, _, p1), (_, _, _, p2), (ti, r3, _, p3) = a.events[mine_i], b.events[mine_i], c.events[theirs_i]
        if r1 or r3 or len(p1) != 1 or len(p3) != 1 or p1 == p2 or p3 != p1:
            continue
        tied = (a.tokens[a.events[-1][0]] if forward else c.tokens[ti])
        if "~" not in _TOK.match(tied).group(3).split('"')[0]:
            continue
        toks = list(c.tokens)
        m = _TOK.match(toks[ti])
        q = _P.match(m.group(1))
        toks[ti] = f"{p2[0][0]}{q.group(2) or ''}{p2[0][1]}/{m.group(2)}{m.group(3)}"
        pb[i] = pb[i][:len(pb[i]) - len(pb[i].lstrip())] + " ".join(toks) + pb[i][len(pb[i].rstrip()):]
        changed = True
    return "".join(pb) if changed else None


def voices_cross(body: str) -> bool:
    """Is a later voice of the cell ever above an earlier one while both sound? (The first voice is
    the one with the stems up, i.e. normally the upper one.)"""
    from .scoretext import parse_duration
    lines = []
    for v in re.split(r'&(?=(?:[^"]*"[^"]*")*[^"]*$)', body):
        cell = parse_cell(v.strip())
        if cell is None:
            continue
        t, spans = 0, []
        for _, rest, d, ps in cell.events:
            try:
                ql = parse_duration(d)
            except Exception:
                return True  # cannot tell: do not vouch
            if not rest and ps:
                ns = [_num(s_, o) for s_, o in ps]
                spans.append((t, t + ql, min(ns), max(ns)))
            t += ql
        lines.append(spans)
    for i, up in enumerate(lines):
        for low in lines[i + 1:]:
            if any(a0 < b1 and b0 < a1 and alo < bhi for a0, a1, alo, _ in up for b0, b1, _, bhi in low):
                return True
    return False


def split_line(line: str) -> tuple[str, dict[str, str]]:
    segs = line.split(" | ")
    parts = {}
    for s in segs[1:]:
        pid, _, body = s.partition(":")
        parts[pid.strip()] = body.strip()
    return segs[0], parts


def join_line(head: str, parts: dict[str, str], order: list[str]) -> str:
    return head + " | " + " | ".join(f"{p}: {parts[p]}" for p in order if p in parts)


def _num(step: str, octave: int) -> int:
    return STEPS.index(step) + 7 * octave


def _name(n: int) -> str:
    return f"{STEPS[n % 7]}{n // 7}"


def same_rhythm(cell: Cell, meas: list[Event]) -> bool:
    if len(cell.events) != len(meas):
        return False
    return all(r == e.rest and d == e.dur and (r or len(ps) == len(e.pitches))
               for (_, r, d, ps), e in zip(cell.events, meas))


def same_shape(cell: Cell, meas: list[Event]) -> bool:
    """Same sequence of notes and rests (and chord sizes); durations may differ. homr often reads
    a rhythm detail differently (16ths vs 8ths) while its staff positions are right, so the
    pitches are still comparable note by note; the rhythm is always kept from the LLM reading."""
    if len(cell.events) != len(meas):
        return False
    return all(r == e.rest and (r or len(ps) == len(e.pitches)) for (_, r, _, ps), e in zip(cell.events, meas))


# ---------------------------------------------------------------- staff -> part assignment

def _sim(a: list[str], b: list[str]) -> float:
    if not a or not b:
        return 0.0
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b):
            cur.append(prev[j] + 1 if x == y else max(prev[j + 1], cur[j]))
        prev = cur
    return 2 * prev[-1] / (len(a) + len(b))


def split_voice_staves(staves: list[Staff], n_parts: int) -> list[Staff]:
    """harness-v25 (2026-12-14, experiments/2026-12-14_bleak): two voices per staff (In the Bleak:
    S/A and T/B, 4 parts on 2 staves). homr reads such a staff as one line of chords, and a staff
    can be paired with one part only, so no cell got a second reading at all, although homr's
    reading of the PDF was right note for note. Where there are exactly half as many staves as
    parts, every staff becomes two lines: the top note of each chord (upper voice) and the bottom
    note (lower voice); a single note goes to both (unison, or one voice not read). Each line keeps
    its staff (phys) for the crops. Otherwise the staves are returned as they are."""
    if not staves or len(staves) * 2 != n_parts:
        return staves

    def one(e: Event, top: bool) -> Event:
        if e.rest or len(e.pitches) <= 1:
            return Event(e.rest, e.dur, list(e.pitches), e.x, e.y)
        ps = sorted(e.pitches, key=lambda p: _num(p[0], p[1]))
        return Event(False, e.dur, [ps[-1] if top else ps[0]], e.x, e.y)

    out = []
    for i, st in enumerate(staves):
        for top in (True, False):
            out.append(Staff(st.clef, [[one(e, top) for e in m] for m in st.measures], phys=i, phys_n=len(staves)))
    return out


def assign_staves(staves: list[Staff], rhythms: list[list[list[str]]], min_score: float = 0.6) -> list[int | None]:
    """Monotone assignment of homr staves to parts by rhythm similarity; rhythms[p][i] = list of
    durations of part p in measure i of the LLM reading. Identity if the counts agree."""
    P = len(rhythms)
    if len(staves) == P:
        return list(range(P))
    sc = [[sum(_sim([e.dur for e in m], rhythms[p][i]) for i, m in enumerate(st.measures[:len(rhythms[p])]))
           / max(1, len(rhythms[p])) for p in range(P)] for st in staves]
    n = len(staves)

    @lru_cache(None)
    def best(i: int, p: int) -> tuple[float, tuple]:
        if p == P:
            return 0.0, ()
        if i == n:
            s, rest = best(i, p + 1)
            return s, (None,) + rest
        t = best(i + 1, p + 1)
        take = (t[0] + sc[i][p], (i,) + t[1])
        skip_staff = best(i + 1, p)
        sp = best(i, p + 1)
        skip_part = (sp[0], (None,) + sp[1])
        return max(take, skip_staff, skip_part, key=lambda x: x[0])

    out = list(best(0, 0)[1])
    return [w if w is not None and sc[w][p] >= min_score else None for p, w in enumerate(out)]


# ---------------------------------------------------------------- disputes

@dataclass
class Dispute:
    unit: str
    line: int  # index of the measure line in the unit text
    measure: int
    part: str
    part_index: int
    staff_index: int  # homr staff = staff in the image
    clef: str
    octave: int  # octaves added to homr's reading to match the LLM's
    durs: list[str]
    llm: list[list[int]]  # per event: diatonic numbers (empty for rests)
    homr: list[list[int]]
    homr_alters: list[list[int | None]]
    measures_in_unit: int
    verdict: str = ""  # "llm", "homr", "neither", "nocrop" (with extra["system_status"] "unchecked": homr taken, no crop)
    raw: str = ""
    cost: float = 0.0
    extra: dict = field(default_factory=dict)

    def key(self) -> str:
        return f"m{self.measure} {self.part}"


def octave_shifts(pairs: dict[str, list[int]]) -> dict[str, int]:
    """per part: median diatonic distance LLM - homr in rhythm-matched cells, in whole octaves"""
    return {p: round(statistics.median(d) / 7) if d else 0 for p, d in pairs.items()}


def resegment(staff: Staff, cells: list) -> Staff:
    """homr's measures, regrouped to the LLM's measures when the counts differ (a barline missed
    or invented). Both note sequences are aligned on (rest, chord size, duration); an LLM measure
    gets homr's events only if every one of its events is matched, in one contiguous run, else it
    stays empty (and is not compared)."""
    import difflib
    hev = [e for m in staff.measures for e in m]
    key = lambda rest, n, dur: (rest, n, dur)
    hk = [key(e.rest, len(e.pitches), e.dur) for e in hev]
    lk, owner = [], []
    for li, c in enumerate(cells):
        for _, rest, dur, ps in (c.events if c else []):
            lk.append(key(rest, len(ps), dur))
            owner.append(li)
    to_h = {}
    for a, b, n in difflib.SequenceMatcher(None, lk, hk, autojunk=False).get_matching_blocks():
        for i in range(n):
            to_h[a + i] = b + i
    measures = []
    for li, c in enumerate(cells):
        idx = [i for i, o in enumerate(owner) if o == li]
        hs = [to_h.get(i) for i in idx]
        if idx and None not in hs and hs == list(range(hs[0], hs[0] + len(hs))):
            measures.append([hev[h] for h in hs])
        else:
            measures.append([])
    return dataclasses.replace(staff, measures=measures)


def clef_offsets(found, part_ids, shift, min_notes: int = 4, share: float = 0.6) -> dict:
    """(unit label, part) -> constant diatonic offset of homr's reading in that system, if homr
    evidently read the staff with the wrong clef: most of its notes are off by the same amount, and
    that amount is at least 4 steps (a clef mix-up, e.g. treble for bass = 12). Small constant
    offsets are not corrected: they are as likely the LLM's error as homr's."""
    res: dict[tuple, list[int]] = {}
    for u, li, pi, w, cell, meas, *_ in found:
        pid = part_ids[pi]
        for (_, rest, _, ps), e in zip(cell.events, meas):
            if not rest:
                res.setdefault((u.label, pid), []).append(
                    min(_num(s_, o) for s_, o in ps) - e.steps()[0] - 7 * shift[pid])
    out = {}
    for k, r in res.items():
        if len(r) < min_notes:
            continue
        m, c = collections.Counter(r).most_common(1)[0]
        # a whole number of octaves is not a clef misread (treble/bass = 12, alto = 6): there the
        # LLM wrote the part an octave off in this system (We Will Rock You, bass, 26 notes); such
        # cells must stay unconfirmed instead of being aligned silently
        if abs(m) >= 4 and m % 7 != 0 and c >= share * len(r):
            out[k] = m
    return out


def octave_slips(found, part_ids, shift, min_notes: int = 6, share: float = 0.8) -> dict:
    """(unit label, part) -> whole octaves by which the LLM wrote that part too high (+) or low (-)
    in that one system. Seen twice with the transcription run without reasoning: We Will Rock You
    bass (26 notes) and Space Oddity tenor (49 notes), each a whole system an octave off while the
    same part is right everywhere else. homr's octave does not depend on reading the small 8 of a
    tenor clef (its log is at written pitch), and the part's octave relation to homr is fixed over
    the piece (shift), so a system where nearly all notes differ by exactly 7k steps is the LLM's
    slip. Only if the part is compared in at least two other systems that do not slip."""
    res: dict[tuple, list[int]] = {}
    for u, li, pi, w, cell, meas, *_ in found:
        pid = part_ids[pi]
        for (_, rest, _, ps), e in zip(cell.events, meas):
            if not rest:
                res.setdefault((u.label, pid), []).append(
                    min(_num(s_, o) for s_, o in ps) - e.steps()[0] - 7 * shift[pid])
    out, fine = {}, collections.Counter()
    for (label, pid), r in res.items():
        m, c = collections.Counter(r).most_common(1)[0]
        if len(r) >= min_notes and m != 0 and m % 7 == 0 and c >= share * len(r):
            out[(label, pid)] = m // 7
        elif m == 0:
            fine[pid] += 1
    return {k: v for k, v in out.items() if fine[k[1]] >= 2}


def shift_octave(body: str, k: int) -> str:
    """A ScoreText cell with every pitch moved by k octaves (lyrics in quotes untouched). A grace note
    (gD4) goes to the octave nearest the note it leads to (the next main note, else the last one):
    readings write it sometimes with its main notes and sometimes already right. Until 2026-12-18 the
    letter g hid grace notes from the shift, and Daft Punk's alto kept 6 of them an octave high after
    the v33 clef shift; moving them always made another reading's right ones wrong."""
    segs = body.split('"')
    pat = re.compile(r"(?<![A-Za-z])(g?)([A-Ga-g])((?:##|bb|#|b|n)?)(-?\d)")
    letters = "CDEFGAB"
    toks = []  # (seg, start, end, grace, letter, acc, octave) of every pitch outside quotes
    for i in range(0, len(segs), 2):
        for m in pat.finditer(segs[i]):
            toks.append([i, m.start(), m.end(), bool(m.group(1)), m.group(2), m.group(3), int(m.group(4))])
    for t in toks:
        if not t[3]:
            t[6] += k
    step = lambda t: 7 * t[6] + letters.index(t[4].upper())
    for j, t in enumerate(toks):
        if t[3]:
            main = next((u for u in toks[j + 1:] if not u[3]), None) or next(
                (u for u in reversed(toks[:j]) if not u[3]), None)
            if main is None:
                t[6] += k
            else:  # as written or moved with the cell: whichever is nearer its main note
                moved = [*t[:6], t[6] + k]
                if abs(step(main) - step(moved)) < abs(step(main) - step(t)):
                    t[6] += k
    for t in sorted(toks, key=lambda t: (t[0], -t[1])):
        i, a, b = t[0], t[1], t[2]
        segs[i] = segs[i][:a] + ("g" if t[3] else "") + t[4] + t[5] + str(t[6]) + segs[i][b:]
    return '"'.join(segs)


def _positions(staff: Staff, li: int) -> dict:
    ms = staff.measures
    if not any(e.x is not None for m in ms for e in m):
        return {}
    prev = [e.x for e in (ms[li - 1] if li > 0 else []) if e.x is not None]
    nxt = [e.x for e in (ms[li + 1] if li + 1 < len(ms) else []) if e.x is not None]
    return {"xs": [e.x for e in ms[li]], "ys": [e.y for e in ms[li]],
            "prev_x": prev[-1] if prev else None, "next_x": nxt[0] if nxt else None}


# ---------------------------------------------------------------- crops

@dataclass
class Geometry:
    strips: list  # straightened staff images on a common x axis (S px per staff space)
    bars: list[int]  # barline x in strip coordinates (fallback only)
    guessed: int  # index of an extrapolated staff, -1 if none
    x0: int  # strip x = (image x - x0) * scale
    scale: float
    staves: list  # StaffTrace per staff, top to bottom
    weak: tuple = ()  # staves found only by the guided search and not well confirmed: no guide lines

    def to_strip(self, x: float) -> float:
        return (x - self.x0) * self.scale


def staff_hints(staves: list[Staff]) -> list[np.ndarray]:
    """homr's note positions per staff: where to look again for a staff the tracer missed."""
    return [np.array([(e.x, e.y) for m in st.measures for e in m if e.x is not None and e.y is not None],
                     float).reshape(-1, 2) for st in staves]


def system_geometry(gray: np.ndarray, n: int, hints: list[np.ndarray] | None = None):
    """Straightened staves (common x axis) and barline x positions of one system image.
    hints: per staff, points near it (staff_hints); used only for staves the tracer does not find."""
    staves, _ = sw.trace_staves(gray, hints if hints and len(hints) == n else None)
    staves = sorted(staves, key=lambda st: float(np.median(st.ys)))
    if hints and len(hints) == n and len(staves) > n and all(len(h) for h in hints):
        # more staves traced than the other reader has (it missed one): keep the ones it read
        mid = [(float(np.median(h[:, 0])), float(np.median(h[:, 1]))) for h in hints]
        pick = [int(np.argmin([abs(float(st.y(x)) - y) for st in staves])) for x, y in mid]
        near = all(abs(float(staves[i].y(x)) - y) < 4 * float(np.median(staves[i].ss)) for i, (x, y) in zip(pick, mid))
        if near and all(b > a for a, b in zip(pick, pick[1:])):
            staves = [staves[i] for i in pick]
    guessed = -1
    if len(staves) == n - 1 and len(staves) >= 2:  # one staff missed (crop edge, shadow): extrapolate it
        gap = float(np.median(np.diff([np.median(st.ys) for st in staves])))
        top, bot = float(np.median(staves[0].ys)), float(np.median(staves[-1].ys))
        if top - gap > 2 * np.median(staves[0].ss):
            staves = [dataclasses.replace(staves[0], ys=staves[0].ys - gap)] + staves
            guessed = 0
        elif bot + gap < gray.shape[0] - 2 * np.median(staves[-1].ss):
            staves = staves + [dataclasses.replace(staves[-1], ys=staves[-1].ys + gap)]
            guessed = len(staves) - 1
    if len(staves) != n:
        return None
    x0 = max(0, min(st.x0 for st in staves) - sw.STRIP)
    x1 = min(gray.shape[1], max(st.x1 for st in staves) + sw.STRIP)
    sp = float(np.median([np.median(st.ss) for st in staves]))
    scale = S / sp
    strips = [sw.rectify(gray, st, above=ABOVE, below=ABOVE, x0=x0, x1=x1, scale=scale) for st in staves]
    # barlines: long near-vertical segments that cross a whole staff, confirmed in half the staves
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    vert = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(3, int(1.5 * sp)))))
    segs = cv2.HoughLinesP(vert, 1, np.pi / 360, 40, minLineLength=int(3.6 * sp), maxLineGap=int(0.6 * sp))
    segs = [] if segs is None else [q for q in np.asarray(segs).reshape(-1, 4).astype(int)
                                    if abs(q[0] - q[2]) < 0.25 * abs(q[1] - q[3])]
    per = []
    for st in staves:
        xs = []
        for ax, ay, bx, by in segs:
            if ay > by:
                ax, ay, bx, by = bx, by, ax, ay
            xm = (ax + bx) / 2
            ym, sm = st.y(xm), st.s(xm)
            if ay <= ym - 1.8 * sm and by >= ym + 1.8 * sm:
                xs.append((ax + (bx - ax) * (ym - ay) / max(1, by - ay) - x0) * scale)
        per.append(sorted(xs))
    allx = sorted(x for xs in per for x in xs)
    groups: list[list[float]] = []
    for x in allx:
        if groups and x - groups[-1][-1] < 1.2 * S:
            groups[-1].append(x)
        else:
            groups.append([x])
    bars: list[float] = []
    for g in groups:
        votes = sum(any(abs(x - np.median(g)) < 1.5 * S for x in xs) for xs in per)
        if votes >= max(1, (n + 1) // 2):
            x = float(np.median(g))
            if bars and x - bars[-1] < 3.5 * S:  # double/final barline, repeat sign
                bars[-1] = x
            else:
                bars.append(x)
    if len(bars) >= 3 and bars[1] - bars[0] < 0.5 * float(np.median(np.diff(bars))):
        bars = bars[1:]  # brace/bracket + start barline at the system's left edge
    weak = tuple(i for i, st in enumerate(staves) if st.guided
                 and (st.found.mean() < 0.5 or not sw.residual(sw.rectify(gray, st))[1] >= 0.8))
    return Geometry(strips, [int(b) for b in bars], guessed, x0, scale, staves, weak)


def measure_bounds(bars: list[int], width: int, nm: int) -> list[int] | None:
    if len(bars) == nm + 1:
        return bars
    if len(bars) == nm and nm >= 1:  # one barline missed: at the end if there is room, else the start
        med = float(np.median(np.diff(bars))) if len(bars) > 1 else width / nm
        return bars + [width - 1] if width - bars[-1] > 0.5 * med else [max(0, bars[0] - int(med))] + bars
    return None


def position_bounds(d: "Dispute", g: Geometry) -> tuple[list[int], list[int]] | None:
    """Measure extent from homr's note positions: from halfway to the previous measure's last
    event to halfway to the next measure's first event (strip coordinates), plus the x of every
    event of the measure for the markers. None if a sanity check fails:
    every event has a position, x ascends, the measure lies between its neighbours, and the
    events' y is closest to the staff the dispute belongs to."""
    xs, ys = d.extra.get("xs"), d.extra.get("ys")
    if not xs or any(x is None for x in xs):
        return None
    tol = 1.5 * float(np.median(g.staves[d.staff_index].ss)) if g.staves else 2.0
    if any(b < a - tol for a, b in zip(xs, xs[1:])):  # chord and second-voice heads jitter a little
        return None
    prev_x, next_x = d.extra.get("prev_x"), d.extra.get("next_x")
    if (prev_x is not None and prev_x >= min(xs)) or (next_x is not None and next_x <= max(xs)):
        return None
    yv = [y for y in ys if y is not None]
    if yv:
        xm, ym = float(np.median(xs)), float(np.median(yv))
        near = int(np.argmin([abs(st.y(xm) - ym) for st in g.staves]))
        if near != d.staff_index:
            return None
    sp = float(np.median(g.staves[d.staff_index].ss))
    a = (prev_x + min(xs)) / 2 if prev_x is not None else min(xs) - 3 * sp
    b = (max(xs) + next_x) / 2 if next_x is not None else max(xs) + 3 * sp
    return [int(g.to_strip(a)), int(g.to_strip(b))], [int(g.to_strip(x)) for x in xs]


def crop_png(strip: np.ndarray, bounds: list[int], k: int, clef: str, octave: int, guides: bool = True,
             marks: list[int] | None = None) -> bytes:
    """guides=False for a staff whose position was extrapolated: labelled lines that miss the real
    ones mislead the arbiter (seen in the first real run)."""
    a0, b0 = bounds[k], bounds[k + 1]
    w = b0 - a0
    a, b = max(0, a0 - int(0.25 * w)), min(strip.shape[1], b0 + int(0.25 * w))
    c = cv2.cvtColor(strip[:, a:b], cv2.COLOR_GRAY2BGR)
    z = ZOOM_SPACE / S
    if c.shape[1] * z > 1400:  # final size first: labels and ticks are then drawn at a fixed, readable size
        z = 1400 / c.shape[1]
    c = cv2.resize(c, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC if z >= 1 else cv2.INTER_AREA)
    sp = S * z
    mid = ABOVE * sp
    for i, (step, octv) in enumerate(line_pitches(clef, octave) if guides else []):
        y = int(mid + (i - 2) * sp)
        cv2.line(c, (0, y), (c.shape[1], y), (0, 140, 255), 1)
        cv2.putText(c, f"{step}{octv}", (4, y - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 90, 220), 2)
    for x in (marks if marks else (a0, b0)):  # the measure's notes (or its barlines), marked at the top edge
        cv2.line(c, (int((x - a) * z), 0), (int((x - a) * z), 18), (200, 0, 0), 3)
    ok, buf = cv2.imencode(".png", c)
    return buf.tobytes()


# ---------------------------------------------------------------- one question per note (arbiter-v2)
#
# experiments/2026-12-16_decision: on the stored disputes since v20, Terra asked once per differing
# note on a narrow crop (the notehead framed, the staff-line labels beside it) decided no dispute
# wrong (175 right, 12 undecided of 187), against 7 wrong asked per measure. A dispute is decided
# per note where every differing note's head is found in the measure crop; else per measure, as
# before. The note crops are cut from the measure crop itself (its ticks and guide lines), so they
# are the same pixels the experiment asked about. ARBITER_NOTES=0 switches it off.

_ORD = ["first", "second", "third", "fourth", "fifth", "sixth"]
NOTE_PROMPT = ("The image shows a short piece of one staff ({clef}) from a choir score, enlarged. At the left, the "
               "pitch of each of the five staff lines is written next to it (as sung); thin orange lines lie on the "
               "staff lines. One note is framed in red. Two transcriptions differ on this note:\n"
               "1: {one}\n2: {two}\n"
               "Look at the framed notehead: does it sit on a line or in a space, and which one? Count ledger lines "
               "carefully. Then decide which transcription matches the image. "
               'Reply with JSON only: {{"choice": "1" | "2" | "neither"}}')


def _runs(idx) -> list[list[int]]:
    out: list[list[int]] = []
    for c in idx:
        if out and c - out[-1][-1] <= 2:
            out[-1].append(c)
        else:
            out.append([c])
    return out


def crop_ticks(img: np.ndarray) -> list[float]:
    """x of the blue ticks crop_png draws at the top edge (BGR (200, 0, 0); the crop is grey otherwise)."""
    top = img[:18]
    cols = np.where(((top[:, :, 0] > 150) & (top[:, :, 1] < 80) & (top[:, :, 2] < 80)).any(axis=0))[0]
    return [sum(r) / len(r) for r in _runs(cols)]


def guide_lines(img: np.ndarray) -> list[int]:
    """y of the orange guide lines crop_png draws (BGR (0, 140, 255))."""
    m = (img[:, :, 2] > 200) & (np.abs(img[:, :, 1].astype(int) - 140) < 50) & (img[:, :, 0] < 90)
    rows = np.where(m.sum(axis=1) > 0.3 * img.shape[1])[0]
    return [int(sum(r) / len(r)) for r in _runs(rows)]


def place(n: int, bottom: int) -> str:
    """Where diatonic number n sits on a five-line staff whose bottom line is `bottom`."""
    o = n - bottom
    if 0 <= o <= 8:
        return f"on the {_ORD[o // 2]} line from the bottom" if o % 2 == 0 else f"in the {_ORD[o // 2]} space from the bottom"
    if o == -1:
        return "in the space just below the bottom line"
    if o == 9:
        return "in the space just above the top line"
    if o < 0:
        k = -o
        return f"on the {_ORD[k // 2 - 1]} ledger line below the staff" if k % 2 == 0 else f"just below the {_ORD[k // 2 - 1]} ledger line below the staff"
    k = o - 8
    return f"on the {_ORD[k // 2 - 1]} ledger line above the staff" if k % 2 == 0 else f"just above the {_ORD[k // 2 - 1]} ledger line above the staff"


def describe(ns: list[int], bottom: int) -> str:
    if not ns:
        return "a rest"
    return " and ".join(f"{_name(n)}, {place(n, bottom)}" for n in ns)


def bottom_line(clef: str, octave: int) -> int:
    return min(_num(s_, o) for s_, o in line_pitches(clef, octave))


def head_x(img: np.ndarray, x: float, reach: float) -> float | None:
    """The centre of the filled notehead nearest to homr's x (within reach): staff lines, stems and
    text thinned away by an opening about half a staff space wide; None if none is found (homr's x
    lies at times on the stem, a notehead width off, so the tick alone does not frame the note)."""
    ys = guide_lines(img)
    sp = (ys[-1] - ys[0]) / 4 if len(ys) == 5 else None
    if not sp:
        return None
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    _, bw = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    k = max(3, int(0.55 * sp))
    bw = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    n, _, stats, cents = cv2.connectedComponentsWithStats(bw)
    best = None
    for j in range(1, n):
        w, h = stats[j, 2], stats[j, 3]
        cx, cy = cents[j]
        if 0.7 * sp <= w <= 2.2 * sp and 0.5 * sp <= h <= 1.6 * sp and abs(cx - x) <= reach \
                and ys[0] - 5 * sp <= cy <= ys[-1] + 5 * sp:
            if best is None or abs(cx - x) < abs(best - x):
                best = cx
    return best


def note_crop(img: np.ndarray, xs: list[float], i: int) -> bytes | None:
    """The i-th note of a measure crop: a window around its notehead, framed in red, with the
    staff-line labels from the crop's left edge, scaled to 700 px high. None without a found head."""
    gaps0 = [abs(xs[i] - xs[j]) for j in (i - 1, i + 1) if 0 <= j < len(xs)]
    x = head_x(img, xs[i], 0.5 * min(gaps0) if gaps0 else 60)
    if x is None:  # half notes, crowded spots
        return None
    gaps = [abs(x - xs[j]) for j in (i - 1, i + 1) if 0 <= j < len(xs)]
    hw = int(max(70, 0.9 * min(gaps))) if gaps else 90
    a, b = max(0, int(x - hw)), min(img.shape[1], int(x + hw))
    win = img[:, a:b].copy()
    cx = int(x - a)
    fw = int(max(22, 0.35 * min(gaps))) if gaps else 30
    cv2.rectangle(win, (max(0, cx - fw), 20), (min(win.shape[1] - 1, cx + fw), win.shape[0] - 2), (0, 0, 230), 2)
    out = np.hstack([img[:, :48], np.full((img.shape[0], 12, 3), 255, np.uint8), win])
    z = 700 / out.shape[0]  # crops come at different zooms: the same height for every question
    out = cv2.resize(out, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC)
    ok, buf = cv2.imencode(".png", out)
    return buf.tobytes()


def note_questions(d: "Dispute", png: bytes, seed: str = "1") -> list[tuple[int, bytes, str]] | None:
    """(event index, note crop, user prompt) for every note on which the readings differ, the
    options in the same order as the measure question; None when the dispute is asked per measure
    (no note positions, no guide lines, a note far off the staff, or a notehead not found)."""
    if d.extra.get("located") != "positions" or not d.extra.get("guides", True) or not png:
        return None
    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return None
    xs = crop_ticks(img)
    diff = [i for i, (a, b) in enumerate(zip(d.llm, d.homr)) if sorted(a) != sorted(b)]
    if len(xs) != len(d.durs) or not diff:
        return None
    bottom = bottom_line(d.clef, d.octave)
    if any(not -8 <= n - bottom <= 16 for i in diff for n in d.llm[i] + d.homr[i]):
        return None  # more than four ledger lines off: the staff frame does not fit (octave)
    flip = random.Random(f"{seed}-{d.unit}-{d.measure}-{d.part}").random() < 0.5
    out = []
    for i in diff:
        crop = note_crop(img, xs, i)
        if crop is None:
            return None
        first, second = (d.homr[i], d.llm[i]) if flip else (d.llm[i], d.homr[i])
        out.append((i, crop, NOTE_PROMPT.format(clef=_CLEF[d.clef], one=describe(first, bottom),
                                                two=describe(second, bottom))))
    return out


# ---------------------------------------------------------------- accidentals (sign disputes, off by default)

_SIGN = {"#": 1, "##": 2, "b": -1, "bb": -2, "n": 0}
_SIGN_NAME = {None: "no accidental", 1: "a sharp sign", 2: "a double-sharp sign", -1: "a flat sign",
              -2: "a double-flat sign", 0: "a natural sign"}


def cell_signs(cell: "Cell") -> list[list[int | None]]:
    """Per event, the accidental the LLM printed in front of each note (None = none), chord notes
    low to high, exactly as written (a sign the key already gives is kept: it may cancel an earlier one)."""
    out = []
    for ti, rest, _, ps in cell.events:
        if rest:
            out.append([])
            continue
        notes = []
        for h in _TOK.match(cell.tokens[ti]).group(1).strip("[]").split():
            m = _P.match(h)
            notes.append((_num(m.group(1).upper(), int(m.group(3))), _SIGN.get(m.group(2) or "")))
        out.append([a for _, a in sorted(notes, key=lambda x: x[0])])
    return out


def sounding(steps: list[list[int]], signs: list[list[int | None]], key: int) -> list[list[int]]:
    """The alteration each note sounds with: its own sign, else the last sign on that staff position
    earlier in the measure, else the key signature."""
    carry: dict[int, int] = {}
    out = []
    for ns, al in zip(steps, signs):
        ev = []
        for n, a in zip(ns, al):
            if a is not None:
                carry[n] = a
            ev.append(carry.get(n, key_alter(key, STEPS[n % 7])))
        out.append(ev)
    return out


def sign_differences(steps: list[list[int]], mine: list[list[int | None]], theirs: list[list[int | None]],
                     key: int) -> tuple[list[int], list[list[int | None]]]:
    """Events where the second reading sounds another alteration than the LLM's reading, and the
    accidentals the second reading implies there (None = none printed; elsewhere the LLM's).
    theirs: homr's alteration per note as its log gives it, which is the SOUNDING one (key and
    earlier signs applied) and has no naturals: None means natural (all dev logs, 2026-12-17: 0
    naturals in 45,000 notes, a key's flat repeated on every note)."""
    base = sounding(steps, mine, key)
    printed = [list(al) for al in mine]
    events = []
    for i, (x, al) in enumerate(zip(base, theirs)):
        y = [0 if a is None else a for a in al]
        if len(x) != len(y) or x == y:
            continue
        for j, (a, b) in enumerate(zip(x, y)):
            if a != b:
                bare = mine[:i] + [mine[i][:j] + [None] + mine[i][j + 1:]] + mine[i + 1:]
                printed[i][j] = None if sounding(steps, bare, key)[i][j] == b else b
        events.append(i)
    return events, printed


def resign_cell(cell: "Cell", events: list[int], signs: list[list[int | None]]) -> str:
    """The cell with the given events' accidentals replaced (staff positions and the rest kept)."""
    toks = list(cell.tokens)
    for i in events:
        ti, _, _, ps = cell.events[i]
        m = _TOK.match(toks[ti])
        heads = sorted(m.group(1).strip("[]").split(), key=lambda h: _num(_P.match(h).group(1).upper(), int(_P.match(h).group(3))))
        new = []
        for h, a in zip(heads, signs[i]):
            q = _P.match(h)
            new.append(f"{q.group(1)}{'' if a is None else {1: '#', 2: '##', -1: 'b', -2: 'bb', 0: 'n'}[a]}{q.group(3)}")
        head = new[0] if len(new) == 1 and not m.group(1).startswith("[") else "[" + " ".join(new) + "]"
        toks[ti] = f"{head}/{m.group(2)}{m.group(3)}"
    return " ".join(toks)


SIGN_PROMPT = ("The image shows a short piece of one staff ({clef}) from a choir score, enlarged. At the left, the "
               "pitch of each of the five staff lines is written next to it (as sung). One note is framed in red; "
               "the note in question sits {where}. Two transcriptions agree on where it sits but differ on the "
               "accidental printed directly in front of it (to its left, at the same height):\n"
               "1: {one}\n2: {two}\n"
               "Look closely just left of that notehead. A sign further left in the measure or in the key "
               "signature does not count. Which transcription matches the image? "
               'Reply with JSON only: {{"choice": "1" | "2" | "neither"}}')


def sign_questions(d: "Dispute", png: bytes, seed: str = "1") -> list[tuple[int, bytes, str]] | None:
    """(event index, note crop, user prompt) for every note of a sign dispute; None if a note cannot
    be framed (then the dispute stays undecided and the cell as read)."""
    if d.extra.get("located") != "positions" or not d.extra.get("guides", True) or not png:
        return None
    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return None
    xs = crop_ticks(img)
    sg = d.extra["signs"]
    if len(xs) != len(d.durs):
        return None
    bottom = bottom_line(d.clef, d.octave)
    flip = random.Random(f"{seed}-{d.unit}-{d.measure}-{d.part}").random() < 0.5
    out = []
    for i in sg["events"]:
        crop = note_crop(img, xs, i)
        if crop is None or any(not -8 <= n - bottom <= 16 for n in d.llm[i]):
            return None
        js = [j for j, (a, b) in enumerate(zip(sg["mine"][i], sg["theirs"][i])) if a != b]
        if len(js) != 1:
            return None  # two notes of one chord differ: which sign belongs to which head is not asked
        j = js[0]
        one, two = _SIGN_NAME[sg["mine"][i][j]], _SIGN_NAME[sg["theirs"][i][j]]
        if flip:
            one, two = two, one
        out.append((i, crop, SIGN_PROMPT.format(clef=_CLEF[d.clef], where=place(d.llm[i][j], bottom), one=one, two=two)))
    return out


# ---------------------------------------------------------------- the arbiter call

SYSTEM = "You check sheet-music transcriptions against the image. Answer only with the requested JSON."
_DUR = {"1": "whole", "2": "half", "2.": "dotted half", "4": "quarter", "4.": "dotted quarter", "8": "eighth",
        "8.": "dotted eighth", "16": "16th", "16.": "dotted 16th", "32": "32nd"}
_CLEF = {"treble": "treble clef", "treble8": "treble clef with a small 8 below", "bass": "bass clef"}


def _fmt(reading: list[list[int]], durs: list[str]) -> str:
    return ", ".join(("rest" if not ns else "+".join(_name(n) for n in ns)) + f" ({_DUR.get(d, d)})"
                     for ns, d in zip(reading, durs))


def prompt(d: Dispute, first: list[list[int]], second: list[list[int]]) -> str:
    lines = line_pitches(d.clef, d.octave)
    guide = ("The thin orange lines lie on the five staff lines and are labelled with the pitch of that line (as sung). "
             if d.extra.get("guides", True) else
             "The five staff lines are, top to bottom (as sung): "
             + ", ".join(f"{s_}{o}" for s_, o in lines) + ". ")
    return (f"The image shows one staff ({_CLEF[d.clef]}) from a photographed choir score, straightened and "
            "enlarged. " + guide + (
                f"The measure in question has {len(d.durs)} notes and rests; each is marked by a small blue tick at the "
                "top edge, directly above it (a little of the neighbouring measures is visible at the sides). "
                if d.extra.get("located") == "positions" else
                "The measure in question lies between the two small blue marks at the top edge (a little of the "
                "neighbouring measures is visible at the sides). ") + "Two transcriptions of this measure have the same notes and "
            "rests in the same order (rhythm as shown) but differ in pitch; letter names only, accidentals are left out because only the staff position matters here:\n"
            f"1: {_fmt(first, d.durs)}\n2: {_fmt(second, d.durs)}\n"
            "Look at each notehead: does it sit on a line or in a space, and which one? Then decide which transcription "
            'matches the image. Reply with JSON only: {"choice": "1" | "2" | "neither"}')


def _choice(text: str) -> str:
    m = re.search(r'"choice"\s*:\s*"?(1|2|neither)', text or "")
    return m.group(1) if m else "neither"


def decide(d: Dispute, png: bytes, call, seed: str = "1", notes: bool | None = None) -> list:
    """call(system, images, user) -> LLMResult; sets d.verdict, returns the calls' results. Per note
    where note_questions finds every differing note: a side wins when every note is answered for it
    (d.extra["asked"] = "notes"); when the notes disagree, the measure question decides
    ("notes+measure"); without note questions per measure only ("measure")."""
    flip = random.Random(f"{seed}-{d.unit}-{d.measure}-{d.part}").random() < 0.5
    side = {"1": "homr" if flip else "llm", "2": "llm" if flip else "homr"}
    if d.extra.get("signs"):
        return _decide_signs(d, png, call, seed, side)
    if notes is None:
        notes = os.environ.get("ARBITER_NOTES", "1") != "0"
    qs = note_questions(d, png, seed) if notes else None
    if qs:
        def one(q):
            return call(SYSTEM, [("image/png", q[1])], q[2])
        try:
            with ThreadPoolExecutor(min(4, len(qs))) as ex:
                res = list(ex.map(one, qs))
        except (llm.Stopped, llm.FatalLLMError):
            raise
        except Exception as e:  # noqa: BLE001 - one failed call: the cell stays as read, marked
            d.verdict, d.raw = "neither", f"call failed: {e!r}"[:200]
            return []
        votes = [side.get(_choice(r.text), "neither") for r in res]
        d.extra["note_votes"] = {str(q[0]): v for q, v in zip(qs, votes)}
        if len(set(votes)) == 1 and votes[0] != "neither":
            d.verdict, d.extra["asked"] = votes[0], "notes"
            d.raw = " | ".join(r.text[:60] for r in res)[:200]
            d.cost = sum(r.cost_usd for r in res)
            return res
        # the notes disagree or a note fits neither: asked per measure as well. On the stored set the
        # measure question decided all 12 such disputes right; leaving them undecided only marked them.
        more = decide(d, png, call, seed, notes=False)
        d.extra["asked"] = "notes+measure"
        d.cost += sum(r.cost_usd for r in res)
        return res + more
    first, second = (d.homr, d.llm) if flip else (d.llm, d.homr)
    try:
        res = call(SYSTEM, [("image/png", png)], prompt(d, first, second))
    except (llm.Stopped, llm.FatalLLMError):
        raise
    except Exception as e:  # one failed arbiter call: leave the cell as read, marked uncertain
        d.verdict, d.raw = "neither", f"call failed: {e!r}"[:200]
        return []
    d.verdict = side.get(_choice(res.text), "neither")
    d.extra["asked"] = "measure"
    d.raw, d.cost = res.text[:200], res.cost_usd
    return [res]


def _decide_signs(d: Dispute, png: bytes, call, seed: str, side: dict) -> list:
    """A sign dispute: one question per note; a side wins when every note is answered for it,
    otherwise nothing changes (no measure fallback: the measure question is about staff positions)."""
    qs = sign_questions(d, png, seed)
    d.extra["asked"] = "signs"
    if not qs:
        d.verdict = "neither"
        return []
    try:
        with ThreadPoolExecutor(min(4, len(qs))) as ex:
            res = list(ex.map(lambda q: call(SYSTEM, [("image/png", q[1])], q[2]), qs))
    except (llm.Stopped, llm.FatalLLMError):
        raise
    except Exception as e:  # noqa: BLE001
        d.verdict, d.raw = "neither", f"call failed: {e!r}"[:200]
        return []
    votes = [side.get(_choice(r.text), "neither") for r in res]
    d.extra["note_votes"] = {str(q[0]): v for q, v in zip(qs, votes)}
    d.verdict = votes[0] if len(set(votes)) == 1 else "neither"
    d.raw = " | ".join(r.text[:60] for r in res)[:200]
    d.cost = sum(r.cost_usd for r in res)
    return res


# ---------------------------------------------------------------- applying a verdict

def _pitch_token(n: int, alter: int | None, key: int, written: bool) -> str:
    """ScoreText pitch for diatonic number n. homr's alteration (None = none printed / known)
    becomes an accidental only where it departs from the key signature (written mode)."""
    step, octv = STEPS[n % 7], n // 7
    ka = key_alter(key, step)
    a = ka if alter is None else alter
    if written:
        acc = "" if a == ka else {1: "#", 2: "##", -1: "b", -2: "bb", 0: "n"}[a]
    else:
        acc = {1: "#", 2: "##", -1: "b", -2: "bb", 0: ""}[a]
    return f"{step}{acc}{octv}"


def rewrite_cell(body: str, homr_steps: list[list[int]], homr_alters: list[list[int | None]], key: int,
                 written: bool = True) -> str:
    cell = parse_cell(body)
    toks = list(cell.tokens)
    for (ti, rest, dur, ps), ns, al in zip(cell.events, homr_steps, homr_alters):
        if rest or sorted(_num(s, o) for s, o in ps) == ns:
            continue
        m = _TOK.match(toks[ti])
        new = [_pitch_token(n, a, key, written) for n, a in zip(ns, al)]
        head = new[0] if len(new) == 1 and not m.group(1).startswith("[") else "[" + " ".join(new) + "]"
        toks[ti] = f"{head}/{m.group(2)}{m.group(3)}"
    return " ".join(toks)


def printed_alters(body: str, key: int | None = None) -> list[list[int | None]] | None:
    """Per event of a cell, the accidentals the LLM wrote (None = none printed), chord notes from
    low to high. Used when a whole system's letters are replaced by the second reading: homr gives
    no naturals, the LLM read them at the right notes (Hymn m66-69: "An5" for a D natural)."""
    cell = parse_cell(body)
    if cell is None:
        return None
    acc = {"#": 1, "##": 2, "b": -1, "bb": -2, "n": 0, None: None, "": None}
    out = []
    for ti, rest, _, ps in cell.events:
        if rest:
            out.append([])
            continue
        head = _TOK.match(cell.tokens[ti]).group(1).strip("[]").split()
        notes = []
        for h in head:
            m = _P.match(h)
            if m:
                a = acc.get(m.group(2))
                if key is not None and a and a == key_alter(key, m.group(1).upper()):
                    a = None  # a sharp or flat the key already gives: says nothing about a printed sign
                # A natural is kept even on a letter the key leaves natural: the LLM writes one only
                # where it sees the sign, and the sign belongs to the note head next to it, wherever
                # homr puts that head (Sandman T1 m29-30, 2 flats: read as "Cn4" a step too high,
                # homr's B3 got the key's flat, 4 errors; 2026-12-14)
                notes.append((_num(m.group(1).upper(), int(m.group(3))), a))
        out.append([a for _, a in sorted(notes, key=lambda x: x[0])])
    return out


def summary(disputes: list[Dispute]) -> dict:
    c = {}
    for d in disputes:
        c[d.verdict] = c.get(d.verdict, 0) + 1
    return {"disputes": len(disputes), **c, "cost_usd": round(sum(d.cost for d in disputes), 4),
            "uncertain": [d.key() for d in disputes if uncertain(d)]}


def take_unchecked(disputes: list[Dispute]) -> None:
    """v23: an uncropped dispute with the same rhythm, outside a system-wide vote, takes homr's
    pitches; extra["system_status"] = "unchecked" keeps the cell marked. Not on a voice line cut out
    of a two-voice staff (v25): where homr read one note of two, both lines got it, so one of them
    is wrong for certain (In the Bleak photo, m6 S and A, replay)."""
    for d in disputes:
        if d.extra.get("voice_line") or d.extra.get("signs"):
            continue
        if d.verdict == "nocrop" and d.extra.get("rhythm") == "same" and "system_offset" not in d.extra:
            d.verdict = "homr"
            d.extra["system_status"] = "unchecked"


def uncertain(d: Dispute) -> bool:
    """the dispute leaves its cell unvouched for: undecided, or homr taken without a check (v23)"""
    return d.verdict in ("neither", "nocrop") or (getattr(d, "extra", None) or {}).get("system_status") == "unchecked"


def to_json(disputes: list[Dispute]) -> str:
    return json.dumps([{k: v for k, v in dataclasses.asdict(d).items()} for d in disputes], indent=0)


# ---------------------------------------------------------------- the whole second channel

_KEYRE = re.compile(r"\bkey=(-?\d+)")


def second_channel(units, part_ids: list[str], workdir, start_key: int | None, call, written: bool = True,
                   workers: int = 8, homr_results: dict | None = None,
                   status: dict | None = None, notes: list | None = None,
                   _fix_octaves: bool = True, check_divided: bool = True) -> tuple[list[Dispute], list]:
    """units: harness Units (label, image, staves, text). call(system, images, user) -> LLMResult.
    homr_results: label -> list[Staff] (already read, e.g. in parallel with the transcription).
    Rewrites u.text in place where the arbiter sides with homr, and in a divided cell where a fresh
    reading and homr agree against the first reading (that cell keeps its mark); returns
    (disputes, arbiter LLM results).

    status (optional dict, filled in place): (unit label, line index, part index) -> what the second
    reading says about that cell, for every cell with pitched notes: "confirmed" (homr read the same
    notes, rests, durations and staff positions), "rhythm" (same positions, other durations), the
    arbiter's verdict for a dispute ("homr", "llm", "neither", "nocrop"; "homr~"/"llm~" if the
    durations differed), or "unread" (no comparable homr reading). On Chilly and Butterfly nearly
    all errors lie outside the "confirmed" cells (experiments/2026-12-12_night/finer-marking)."""
    from concurrent.futures import ThreadPoolExecutor
    from .homr import read
    hdir = workdir / "homr"
    hdir.mkdir(parents=True, exist_ok=True)
    if homr_results is None:
        homr_results = read_units(units, hdir)
    key = start_key or 0
    found: list[tuple] = []  # (unit, line idx, part idx, staff idx, cell, measure, key)
    regrouped: set[tuple] = set()
    used: dict[str, list[Staff]] = {}
    two_voices: list[tuple] = []  # cells with a second voice (" & "): compared as a bag of pitches below
    divided: list[tuple] = []  # cells with a chord or a second voice: checked afresh at the end if unconfirmed
    homr_meas: dict[tuple, list] = {}  # homr's notes of a cell, where its barlines are its own
    homr_graces: dict[tuple, int] = {}  # homr's grace notes in a cell, where known
    pairs: dict[str, list[int]] = {p: [] for p in part_ids}
    for u in units:
        lines = [ln for ln in u.text.splitlines() if re.match(r"m\d", ln)]
        staves = list(homr_results.get(u.label) or [])  # a copy: regrouping must not change the caller's readings
        if getattr(u, "staves", None) is not None and u.staves == len(staves) and u.staves < len(part_ids):
            staves = split_voice_staves(staves, len(part_ids))  # the page has fewer staves than parts, not homr
        used[u.label] = staves
        keys = []
        for ln in lines:
            m = _KEYRE.search(ln.split("|")[0])
            key = int(m.group(1)) if m else key
            keys.append(key)
        cells = [split_line(ln)[1] for ln in lines]
        if status is not None:
            for li, c in enumerate(cells):
                for pi, pid in enumerate(part_ids):
                    if _has_pitch(c.get(pid, "")):
                        status[(u.label, li, pi)] = "unread"
                        if _divided(c.get(pid, "")):
                            divided.append((u, li, pi, pid, keys[li], len(lines)))
        if not staves or not lines:
            continue
        rhythms = [[[e[2] for e in (parse_cell(c.get(p, "")) or Cell([], [])).events] for c in cells] for p in part_ids]
        assign = assign_staves(staves, rhythms)
        for pi, (pid, w) in enumerate(zip(part_ids, assign)):
            if w is None:
                continue
            if len(staves[w].measures) != len(lines):  # homr missed or added barlines: regroup its notes
                staves[w] = resegment(staves[w], [parse_cell(c.get(pid, "")) for c in cells])
                regrouped.add((u.label, w))
            for li, c in enumerate(cells):
                cell = parse_cell(c.get(pid, ""))
                meas = staves[w].measures[li]
                if not regrouped & {(u.label, w)}:
                    homr_meas[(u.label, li, pi)] = meas
                    if len(staves[w].graces) == len(staves[w].measures):
                        homr_graces[(u.label, li, pi)] = staves[w].graces[li]
                if cell is None and voices_pitches(c.get(pid, "")) is not None:
                    two_voices.append((u.label, li, pi, pid, voices_pitches(c.get(pid, "")), meas))
                if cell is None or not same_shape(cell, meas):
                    continue
                for (_, rest, _, ps), e in zip(cell.events, meas):
                    if not rest:
                        pairs[pid].append(min(_num(s_, o) for s_, o in ps) - e.steps()[0])
                found.append((u, li, pi, w, cell, meas, keys[li], len(lines), len(staves)))
    shift = octave_shifts(pairs)
    if status is not None:
        # A cell with two voices has no event-by-event counterpart in homr's single sequence, but the
        # same notes must be there. On the 14 dev pieces (run 2026-12-12_v14) homr had the same
        # pitches in 402 of 445 divided cells and the LLM was right in every one of them; in the 23
        # cells where homr differed the LLM was wrong in 15 (experiments/2026-12-12_night/
        # divisi_homr_check.py). So: same pitches = confirmed, otherwise the cell stays marked.
        for label, li, pi, pid, mine, meas in two_voices:
            theirs = sorted(n + 7 * shift[pid] for e in meas for n in e.steps())
            cell_body = split_line([ln for ln in next(x for x in units if x.label == label).text.splitlines()
                                    if re.match(r"m\d", ln)][li])[1].get(pid, "")
            # homr reads a note head with two stems sometimes once, sometimes twice: either count fits
            if theirs and theirs in (mine, voices_pitches(cell_body, shared_once=True)):
                # the pitches are vouched for, not which voice sings which: where the voices cross,
                # that depends on the stems alone, which homr does not give (Mondlicht: 21 errors
                # in such cells would have gone unmarked)
                body = split_line([ln for ln in next(x for x in units if x.label == label).text.splitlines()
                                   if re.match(r"m\d", ln)][li])[1].get(pid, "")
                status[(label, li, pi)] = "crossing" if voices_cross(body) else "confirmed"
    slips = octave_slips(found, part_ids, shift) if _fix_octaves else {}
    if slips:  # correct the LLM text, then compare everything afresh
        for u in units:
            mine = {pid: k for (label, pid), k in slips.items() if label == u.label}
            if not mine:
                continue
            out_lines = []
            for ln in u.text.splitlines():
                if re.match(r"m\d", ln):
                    h, parts = split_line(ln)
                    for pid, k in mine.items():
                        if pid in parts:
                            parts[pid] = shift_octave(parts[pid], -k)
                    ln = join_line(h, parts, part_ids)
                out_lines.append(ln)
            u.text = "\n".join(out_lines)
            for pid, k in mine.items():
                if notes is not None:
                    notes.append(f"{u.label} {pid}: written {abs(k)} octave(s) too {'high' if k > 0 else 'low'} in this system "
                                 f"(second reading and the part's other systems agree), corrected")
        if status is not None:
            status.clear()
        return second_channel(units, part_ids, workdir, start_key, call, written, workers, homr_results, status,
                              notes, _fix_octaves=False, check_divided=check_divided)
    local = clef_offsets(found, part_ids, shift)
    # A constant offset in one system is homr's clef misread only if homr read another clef there
    # than it reads for this part elsewhere. With the usual clef, homr is consistent with itself
    # and it may be the LLM that slipped (Hymn of Acxiom p2s2: soprano written a fifth too high, 32
    # notes; the offset was "corrected" on homr's side and the wrong cells counted as confirmed).
    usual: dict[str, collections.Counter] = {p: collections.Counter() for p in part_ids}
    here: dict[tuple, str] = {}
    for u, li, pi, w, *_ in found:
        here[(u.label, part_ids[pi])] = used[u.label][w].clef
        if not local.get((u.label, part_ids[pi])):
            usual[part_ids[pi]][used[u.label][w].clef] += 1
    slipped = {k for k in local if usual[k[1]] and here.get(k) == usual[k[1]].most_common(1)[0][0]}
    # Who is off cannot be told from the two readings alone: taking homr's pitches there fixed Hymn
    # p2s2 (-17 errors) and Chilly p6s4 (-20) but broke We Will Rock You p2s1 (+19, homr was a sixth
    # off under its usual clef). So the arbiter looks at up to SYSTEM_VOTES measures of that staff
    # and the majority decides for the whole system (below); without a majority the cells stay
    # unconfirmed (marked).
    slip_off = {k: local.pop(k) for k in slipped}
    clefs: dict[str, collections.Counter] = {p: collections.Counter() for p in part_ids}
    for u, li, pi, w, *_ in found:
        if not local.get((u.label, part_ids[pi])):
            clefs[part_ids[pi]][used[u.label][w].clef] += 1
    disputes: list[Dispute] = []
    for u, li, pi, w, cell, meas, k, nm, nst in found:
        pid = part_ids[pi]
        fix = local.get((u.label, pid), 0)
        llm_ = [sorted(_num(s_, o) for s_, o in ps) for _, _, _, ps in cell.events]
        hom = [[n + 7 * shift[pid] + fix for n in e.steps()] for e in meas]
        if llm_ == hom:
            if status is not None:
                status[(u.label, li, pi)] = "confirmed" if same_rhythm(cell, meas) else "rhythm"
                # A grace note the second reading does not have: on the dev runs every such grace
                # note was a misreading (a speck, Hymn photo m94), every grace note homr also had was
                # printed (experiments/2026-12-17_accidentals). The cell stays as read but is marked,
                # so the escalation looks at it. ARBITER_GRACE=0 switches it off.
                mine = sum(t.startswith("g") for t in cell.tokens)
                theirs = homr_graces.get((u.label, li, pi))
                if (mine and theirs is not None and mine > theirs and status[(u.label, li, pi)] == "confirmed"
                        and os.environ.get("ARBITER_GRACE", "1") != "0"):
                    status[(u.label, li, pi)] = "grace"
            # Sign disputes (built 2026-12-17, OFF unless ARBITER_SIGNS=1): same staff positions,
            # another sounding alteration. The arbiter compares staff positions only, so such cells
            # count as confirmed (Chilly photo m63: homr had the naturals right, the LLM not). Free
            # replay on the v27 dev run: 127 such disputes, homr right in only ~5 notes; taking homr
            # in all of them +123 errors, so even a 96 % arbiter loses more than it wins
            # (experiments/2026-12-17_accidentals). Not after a clef fix (homr's signs sit on other
            # letters then) and not in a system-wide offset.
            if fix or (u.label, pid) in slip_off or os.environ.get("ARBITER_SIGNS", "0") != "1" or not same_rhythm(cell, meas):
                continue
            mine_s = cell_signs(cell)
            theirs_s = [[a for _, _, a in sorted(e.pitches, key=lambda p: _num(p[0], p[1]))] for e in meas]
            ev, implied = sign_differences(llm_, mine_s, theirs_s, k if k is not None else 0)
            if not ev:
                continue
            line = [ln for ln in u.text.splitlines() if re.match(r"m\d", ln)][li]
            st_ = used[u.label][w]
            disputes.append(Dispute(u.label, li, int(re.match(r"m(\d+)", line).group(1)), pid, pi,
                                    w if st_.phys is None else st_.phys, used[u.label][w].clef, shift[pid],
                                    [e_[2] for e_ in cell.events], llm_, hom, theirs_s, nm,
                                    extra={"key": k, "staves": nst if st_.phys_n is None else st_.phys_n,
                                           **({"voice_line": True} if st_.phys is not None else {}),
                                           "rhythm": "same", "signs": {"events": ev, "mine": mine_s, "theirs": implied},
                                           **_positions(used[u.label][w], li)}))
            continue
        diffs = [abs(x - y) for a_, b_ in zip(llm_, hom) for x, y in zip(a_, b_)]
        if (u.label, w) in regrouped and diffs and sum(x == 0 for x in diffs) < 0.5 * len(diffs):
            continue  # regrouped measure that mostly disagrees: more likely another measure's notes
        system = (u.label, pid) in slip_off
        if not system and diffs and statistics.median(diffs) > 4:  # homr on another staff or clef: not a reading to weigh
            continue
        alters = [[a if not fix else None for _, _, a in sorted(e.pitches, key=lambda p: _num(p[0], p[1]))]
                  for e in meas]  # after a clef fix homr's accidentals sit on other letters: let the key decide
        clef = used[u.label][w].clef
        if fix and clefs[pid]:
            clef = clefs[pid].most_common(1)[0][0]
        line = [ln for ln in u.text.splitlines() if re.match(r"m\d", ln)][li]
        st_ = used[u.label][w]  # a voice line cut out of a staff points at that staff for the crop
        disputes.append(Dispute(u.label, li, int(re.match(r"m(\d+)", line).group(1)), pid, pi,
                                w if st_.phys is None else st_.phys,
                                clef, shift[pid], [ev[2] for ev in cell.events], llm_, hom,
                                alters, nm, extra={"key": k, "staves": nst if st_.phys_n is None else st_.phys_n,
                                                   **({"voice_line": True} if st_.phys is not None else {}),
                                                   "rhythm": "same" if same_rhythm(cell, meas) else "differs",
                                                   **({"clef_fix": fix} if fix else {}),
                                                   **({"system_offset": slip_off[(u.label, pid)]} if system else {}),
                                                   **_positions(used[u.label][w], li)}))
    # a system-wide offset: only the measures with most notes go to the arbiter, the rest follow the vote
    by_system: dict[tuple, list[Dispute]] = {}
    for d in disputes:
        if "system_offset" in d.extra:
            by_system.setdefault((d.unit, d.part), []).append(d)
    for ds in by_system.values():
        for d in sorted(ds, key=lambda d: -sum(len(x) for x in d.llm))[SYSTEM_VOTES:]:
            d.extra["follows_vote"] = True
    # crops
    geo = {}
    jobs = []
    for d in disputes:
        if d.extra.get("follows_vote"):
            continue
        u = next(x for x in units if x.label == d.unit)
        if d.unit not in geo:
            gray = cv2.imdecode(np.frombuffer(u.image[1], np.uint8), cv2.IMREAD_GRAYSCALE)
            geo[d.unit] = system_geometry(gray, d.extra["staves"], staff_hints(homr_results[d.unit]))
        g = geo[d.unit]
        if g is None:  # staves not traced. A plain crop around homr's positions was tried and hurt
            d.verdict = "nocrop"  # (smudged system, homr on the wrong staff, no way to check): keep as read
            continue
        d.extra["guides"] = d.staff_index != g.guessed and d.staff_index not in g.weak
        pb = position_bounds(d, g)
        if pb is not None:
            d.extra["located"] = "positions"
            png = crop_png(g.strips[d.staff_index], pb[0], 0, d.clef, d.octave, d.extra["guides"], marks=pb[1])
        else:
            bounds = measure_bounds(g.bars, g.strips[0].shape[1], d.measures_in_unit)
            xs = [g.to_strip(x) for x in (d.extra.get("xs") or []) if x is not None]
            # barlines alone can be off by a measure without notice; with homr positions present
            # they must agree with them (most of the measure's notes inside the bounds)
            inside = [x for x in xs if bounds and bounds[d.line] <= x <= bounds[d.line + 1]]
            if bounds is None or (xs and len(inside) < 0.7 * len(xs)):
                d.verdict = "nocrop"
                continue
            d.extra["located"] = "barlines"
            png = crop_png(g.strips[d.staff_index], bounds, d.line, d.clef, d.octave, d.extra["guides"])
        jobs.append((d, png))
        (hdir / f"{d.unit}_m{d.measure}_{d.part}.png").write_bytes(jobs[-1][1])
    results = []
    with ThreadPoolExecutor(workers) as ex:
        results = [r for rs in ex.map(lambda j: decide(j[0], j[1], call), jobs) for r in rs]
    for (label, pid), ds in by_system.items():
        votes = collections.Counter(d.verdict for d in ds if not d.extra.get("follows_vote"))
        off = ds[0].extra["system_offset"]
        if votes["homr"] >= 2 and votes["homr"] > votes["llm"]:
            for d in ds:
                d.verdict = "homr"
                d.extra["system_status"] = "system"  # corrected, but kept marked: accidentals come from homr
            if notes is not None:
                notes.append(f"{label} {pid}: the LLM wrote this whole system {off:+d} steps off; arbiter vote "
                             f"{votes['homr']}:{votes['llm']} for the second reading, its pitches taken")
        elif votes["llm"] >= 2 and votes["llm"] > votes["homr"]:
            for d in ds:  # the second reading is the one that is off: aligned by the offset it may still confirm
                same = d.llm == [[n + off for n in ns] for ns in d.homr]
                d.verdict = "llm"
                d.extra["system_status"] = ("confirmed" if d.extra.get("rhythm") == "same" else "rhythm") if same else "llm"
        else:
            for d in ds:
                if d.extra.get("follows_vote") or d.verdict in ("homr", "llm"):
                    d.verdict = "neither"  # no majority: nothing is changed, the cells stay marked
    # harness-v23 (2026-12-14, experiments/2026-12-14_nocrop): a dispute that could not be cropped
    # used to keep the LLM's pitches. Counted against the GT on 11 stored runs, in such disputes
    # with the same rhythm the LLM's pitches had 121 wrong notes, homr's 21. Free replay on 7 runs:
    # 81 errors fewer in all (Chilly 66 -> 46 in the step-3 run), one piece worse once (I Sing You
    # Sing m18, +4). So homr's pitches are taken there, unchecked: the cell stays marked
    # ("unchecked"). With another rhythm or in a system-wide vote nothing changes.
    take_unchecked(disputes)
    if status is not None:
        for d in disputes:
            if d.extra.get("system_status"):
                status[(d.unit, d.line, d.part_index)] = d.extra["system_status"]
                continue
            if d.extra.get("signs"):  # positions confirmed; the sign decided for the LLM keeps the cell vouched for
                status[(d.unit, d.line, d.part_index)] = {"llm": "confirmed", "homr": "homr"}.get(d.verdict, "sign")
                continue
            status[(d.unit, d.line, d.part_index)] = d.verdict + ("~" if d.extra.get("rhythm") == "differs" and d.verdict in ("homr", "llm") else "")
    # apply
    for d in disputes:
        if d.verdict != "homr":
            continue
        u = next(x for x in units if x.label == d.unit)
        lines = u.text.splitlines()
        idx = [i for i, ln in enumerate(lines) if re.match(r"m\d", ln)][d.line]
        head, parts = split_line(lines[idx])
        if d.extra.get("signs"):
            parts[d.part] = resign_cell(parse_cell(parts[d.part]), d.extra["signs"]["events"], d.extra["signs"]["theirs"])
            lines[idx] = join_line(head, parts, list(parts))
            u.text = "\n".join(lines)
            continue
        # Accidentals: homr often gives none where signs are printed (Hymn p2s2: 130 notes, not one
        # natural, in a passage full of them), while the LLM sees the signs even when it puts the
        # note head a step off. So a sign the LLM printed is kept on the same note, unless homr
        # read a sign of its own there. After a whole-system correction homr's signs are not used.
        mine = printed_alters(parts[d.part], d.extra.get("key"))
        alters = d.homr_alters
        if mine is not None and len(mine) == len(alters):
            system = "system_offset" in d.extra
            alters = [[(m_[j] if (system or h is None) else h) for j, h in enumerate(hs)] if len(m_) == len(hs) else hs
                      for hs, m_ in zip(alters, mine)]
        parts[d.part] = rewrite_cell(parts[d.part], d.homr, alters, d.extra["key"], written)
        lines[idx] = join_line(head, parts, list(parts))
        u.text = "\n".join(lines)
    # Divided cells nothing vouches for yet: the model reads that one measure of that one staff
    # afresh, without the first reading. If the two readings agree the cell is confirmed. Tested on
    # 62 such cells (experiments/2026-12-12_night/divisi_checker.py): agreement in 33, 32 of them
    # right. A differing answer alone changes nothing (unreliable: 2 of 9 right); since harness-v22
    # it rewrites the cell where homr has exactly its notes (see the block marked harness-v22).
    if status is not None and check_divided and call is not None:
        todo = []
        for u, li, pi, pid, k, nm in divided:
            if status.get((u.label, li, pi)) not in ("unread", "crossing"):
                continue
            if u.label not in geo:
                gray = cv2.imdecode(np.frombuffer(u.image[1], np.uint8), cv2.IMREAD_GRAYSCALE)
                geo[u.label] = (system_geometry(gray, len(part_ids), staff_hints(homr_results[u.label]))
                                if gray is not None and homr_results.get(u.label) else None)
            g = geo[u.label]
            bounds = measure_bounds(g.bars, g.strips[0].shape[1], nm) if g is not None and len(g.strips) == len(part_ids) else None
            if bounds is None:
                continue
            clef = clefs[pid].most_common(1)[0][0] if clefs[pid] else "treble"
            body = split_line([ln for ln in u.text.splitlines() if re.match(r"m\d", ln)][li])[1].get(pid, "")
            todo.append((u.label, li, pi, body, crop_png(g.strips[pi], bounds, li, clef, shift[pid]),
                         check_prompt(clef, shift[pid], k)))

        def ask(job):
            try:
                return call(CHECK_SYSTEM, [("image/png", job[4])], job[5])
            except (llm.Stopped, llm.FatalLLMError):
                raise
            except Exception:
                return None
        with ThreadPoolExecutor(workers) as ex:
            answers = list(ex.map(ask, todo))
        log = []
        for (label, li, pi, body, _, _), r in zip(todo, answers):
            ok = r is not None and check_agrees(body, r.text)
            if ok:
                status[(label, li, pi)] = "confirmed"
            # harness-v22 (2026-12-13, experiments/2026-12-13_divided): a differing fresh reading used to
            # change nothing. Where homr has exactly its notes, two independent readings stand against
            # the first one and the cell takes the fresh pitches. Replay on the stored runs v16, v20
            # and v21: 29 rewrites in 21 distinct measures (20 of them in Scarborough Fair), every one
            # removed errors, none added one. Not applied to a part without any single-voice cell
            # homr confirms: its octave and clef are then unknown, and the fresh reading and homr
            # would share the same wrong frame. The cell KEEPS its mark ("unread"): the notes are
            # vouched for, their order and voices are not. To switch the rule off, skip this block.
            took = None
            pid = part_ids[pi]
            if not ok and r is not None and (label, li, pi) in homr_meas and pairs[pid] and clefs[pid]:
                theirs = sorted(n + 7 * shift[pid] for e in homr_meas[(label, li, pi)] for n in e.steps())
                took = check_overrules(body, r.text, theirs)
            if took is not None:
                u = next(x for x in units if x.label == label)
                lines = u.text.splitlines()
                at = [i for i, ln in enumerate(lines) if re.match(r"m\d", ln)]
                head, parts = split_line(lines[at[li]])
                parts[pid] = took
                lines[at[li]] = join_line(head, parts, list(parts))
                for lj, forward in ((li + 1, True), (li - 1, False)):  # a tie into the next / from the last measure
                    if 0 <= lj < len(at):
                        h2, p2 = split_line(lines[at[lj]])
                        moved = tie_partner(body, took, p2.get(pid, ""), forward)
                        if moved is not None:
                            p2[pid] = moved
                            lines[at[lj]] = join_line(h2, p2, list(p2))
                u.text = "\n".join(lines)
                if notes is not None:
                    notes.append(f"{label} {pid} line {li + 1}: divided measure rewritten (fresh reading and second reading agree against the first)")
            if r is not None:
                results.append(r)
            log.append({"unit": label, "line": li, "part": part_ids[pi], "first": body,
                        "answer": r.text[:300] if r is not None else None, "agrees": bool(ok),
                        **({"rewritten": took} if took is not None else {})})
        (hdir / "divided_checks.json").write_text(json.dumps(log, indent=1, ensure_ascii=False))
    (hdir / "disputes.json").write_text(to_json(disputes))
    return disputes, [r for r in results if r is not None]


def read_units(units, hdir, workers: int = 3, stop=None, done=None) -> dict:
    """Run homr on every system crop (whole-page units are skipped). stop: a threading.Event; once
    set, no further system is started (the run that asked is over). done: called after every system,
    from the thread that read it."""
    from concurrent.futures import ThreadPoolExecutor
    from .homr import read
    hdir.mkdir(parents=True, exist_ok=True)
    todo = [u for u in units if u.index >= 0]
    for u in todo:
        p = hdir / f"{u.label}.jpg"
        if not p.exists() or p.read_bytes() != u.image[1]:  # a rerun into the same folder has other crops
            p.write_bytes(u.image[1])
            for stale in (hdir / f"{u.label}.jpg.homr.log", hdir / f"{u.label}.homr.log", hdir / f"{u.label}.musicxml"):
                stale.unlink(missing_ok=True)

    def one(u):
        if stop is not None and stop.is_set():
            return None
        r = read(hdir / f"{u.label}.jpg")
        if done is not None:
            done()
        return r

    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(one, todo))
    return {u.label: r for u, r in zip(todo, res) if r}
