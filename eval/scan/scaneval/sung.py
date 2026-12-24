"""The score as sung: a syllable for every sung note, slurs and extender lines over melismas.

The evaluation compares the score as printed with the ground truth. The app needs it as sung:
every line (part, or voice of a part) carries the text it sings, also where the print gives the
text only once for several voices, and a syllable held over several notes is marked as such
(slur over the notes, extender line after the syllable, as MuseScore writes it).

Works on MusicXML directly (nothing else in the file changes), so it applies alike to a
prediction, a split prediction and a ground truth.

    events(root)              -> every note of the file with its time, line and syllable
    sing(xml_text)            -> (new xml_text, Report)
    sing_file(src, dst)       -> Report

A sung note is a pitched note that is not a grace note, not the second note of a chord and not
the continuation of a tie. A line is a part, or one voice of a part. Rules, for each run of sung
notes without a syllable in a line (the notes up to the next rest or syllable), in this order:

1. **Text from a parallel line.** Another line with a syllable on the run's first note whose
   syllables and this line's notes fall together on at least half of the onsets of the measures
   around the run (`MIN_SHARED`). Best match first, then lines of the same printed part, then the
   nearest staff. A run that follows the line's own syllable without a rest takes the text only
   from a line that sings that same syllable there; a line whose last printed syllable is a
   vocable (doo) keeps it unless the match is close (`CLOSE`). A run held on the line's own syllable
   takes no words the line sings itself right after (the other voice's text must go on there with
   the line's next syllable). Run notes that get no syllable are
   held on the syllable before. A copied word ending without a word start before it becomes a word.
2. **Melisma.** A run that follows the line's own syllable without a rest is held on it.
3. **A repeated measure** (ostinato printed with its text once): a measure without any text that
   has the rhythm of an earlier measure of the line with text on every note takes that text.
4. **A vocable** (doo, la, ba ...; also any short syllable the print repeats on consecutive notes
   at least twice): the line's own last one if sung within the last 8 quarters, else one another
   line sings in the same measures (same printed part first). On every note of the run except those
   a slur holds on the note before.
5. Otherwise **unresolved** (counted in the report with part and measure).

Rules 3 and 4 guess: their syllables get `color="#808080"` so a review can find them. The rules run
up to four rounds (a line can take text from one that got it the round before). Then every syllable
held beyond its note (tied notes, or a run held on it) gets a slur over the notes it is held on
(not over tied notes only, nor where a slur is printed) and, if it ends its word, an extender line
(`<extend type="start"/>` on the syllable, `<lyric><extend type="stop"/></lyric>` on the last
note), as MuseScore writes it. The first verse only; nothing printed is changed or removed except
the syllable type of a word continued by copied text.

Before the rules, repeats, endings, jumps and verses are written out as sung (scaneval.unfold;
`sing(..., unfold=False)` keeps the printed order). The reading does not capture them yet, so on
a prediction this changes nothing today.
"""
from __future__ import annotations

import copy
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

SUNG_VERSION = "sung-v3"  # v2: a held syllable keeps out words the line sings itself next; v3: unfolds repeats and verses
VOCABLES = ("doo", "du", "dum", "dm", "da", "ba", "bap", "dap", "la", "oo", "ooh", "ah", "aah", "oh", "mm", "mmm", "hm", "n", "nn", "ng", "wa", "wah", "pa", "ta", "ti", "di", "dn")
GUESSED_COLOR = "#808080"
MIN_SHARED = 0.5  # share of onsets two lines must have in common for one to take the other's text
CLOSE = 0.8       # ... above which that text wins over the line's own vocable (doo) just before


@dataclass
class Ev:
    part: int            # index of the <part>
    voice: str           # <voice> text ("1" if absent)
    line: tuple          # (part, voice): the unit that sings one melody
    measure: int         # index of the measure in the part
    t: Fraction          # absolute onset in quarters (measure starts shared by all parts)
    dur: Fraction        # quarters
    el: ET.Element       # the <note>
    rest: bool
    sung: bool           # pitched, not grace, not a chord's second note, not a tie continuation
    tie_start: bool
    tie_stop: bool
    syl: str | None      # first verse text ("" if only an extender), None if no first-verse lyric
    syllabic: str        # single/begin/middle/end ("" if none)
    extend: str          # type of the first verse's <extend> ("" if none)
    slur_start: bool
    slur_stop: bool
    printed: bool = False  # the syllable was in the file before (not filled in)


def _verse1(note: ET.Element):
    lyr = note.findall("lyric")
    if not lyr:
        return None
    def num(l):
        n = l.get("number", "1")
        return int(n) if n.isdigit() else 99
    return min(lyr, key=num)


def events(root: ET.Element) -> list[Ev]:
    """Every <note> of every part, in file order, with an absolute onset. Measure i starts at the
    same time in every part: the sum of the longest measure lengths before it."""
    parts = root.findall("part")
    raw: list[list[list[tuple]]] = []  # part -> measure -> [(onset in measure, dur, note)]
    lengths: list[list[Fraction]] = []
    for part in parts:
        div = Fraction(1)
        pm, pl = [], []
        for meas in part.findall("measure"):
            cur = Fraction(0); far = Fraction(0); last_onset = Fraction(0)
            notes = []
            for el in meas:
                if el.tag == "attributes":
                    d = el.find("divisions")
                    if d is not None and d.text:
                        div = Fraction(int(float(d.text)))
                elif el.tag == "backup":
                    cur -= Fraction(int(el.findtext("duration", "0"))) / div
                elif el.tag == "forward":
                    cur += Fraction(int(el.findtext("duration", "0"))) / div
                elif el.tag == "note":
                    dur = Fraction(int(el.findtext("duration", "0") or 0)) / div if el.find("grace") is None else Fraction(0)
                    if el.find("chord") is not None:
                        notes.append((last_onset, dur, el))
                        continue
                    notes.append((cur, dur, el))
                    last_onset = cur
                    cur += dur
                far = max(far, cur)
            pm.append(notes); pl.append(far)
        raw.append(pm); lengths.append(pl)
    n_meas = max((len(l) for l in lengths), default=0)
    starts, t = [], Fraction(0)
    for i in range(n_meas):
        starts.append(t)
        t += max((l[i] for l in lengths if i < len(l)), default=Fraction(0))
    out: list[Ev] = []
    for pi, pm in enumerate(raw):
        for mi, notes in enumerate(pm):
            for onset, dur, el in notes:
                voice = el.findtext("voice", "1").strip() or "1"
                rest = el.find("rest") is not None
                ties = {x.get("type") for x in el.findall("tie")} | {x.get("type") for x in el.findall("notations/tied")}
                slurs = {x.get("type") for x in el.findall("notations/slur")}
                ly = _verse1(el)
                syl = None; syllabic = ""; extend = ""
                if ly is not None:
                    syl = "".join(x.text or "" for x in ly.findall("text"))
                    syllabic = ly.findtext("syllabic", "") or ("single" if syl else "")
                    ex = ly.find("extend")
                    extend = (ex.get("type") or "start") if ex is not None else ""
                sung = (not rest and el.find("grace") is None and el.find("chord") is None
                        and not ("stop" in ties and "start" not in ties) and not ("stop" in ties and "start" in ties))
                out.append(Ev(pi, voice, (pi, voice), mi, starts[mi] + onset, dur, el, rest, sung,
                              "start" in ties, "stop" in ties, syl, syllabic, extend,
                              "start" in slurs, "stop" in slurs))
    return out


# ---------------------------------------------------------------- filling in

@dataclass
class Report:
    sung_notes: int = 0            # sung notes (attacks) in the file
    with_syllable_before: int = 0  # ... that carry a printed syllable
    filled_parallel: int = 0       # syllables taken from a parallel line
    filled_vocable: int = 0        # vocables (doo, la, ...) repeated from the line or a line nearby
    filled_repeat: int = 0         # text of an earlier measure of the line with the same rhythm
    melisma_notes: int = 0         # sung notes held on the syllable before
    slurs_added: int = 0
    extenders_added: int = 0
    unresolved: int = 0            # sung notes left without a syllable
    unresolved_at: list = field(default_factory=list)  # (part name, measure number) per note
    unfolded: dict = field(default_factory=dict)  # scaneval.unfold: measures printed / sung, order

    def to_json(self) -> dict:
        d = dict(self.__dict__)
        d["unresolved_at"] = d["unresolved_at"][:200]
        return d


_WORD = re.compile(r"[^\w']+")


def _plain(s: str) -> str:
    return _WORD.sub("", s.replace("’", "'")).casefold()


def _sibling_key(part: ET.Element) -> str:
    return re.sub(r"-div\d+$", "", part.get("id", ""))


class _State:
    def __init__(self, root: ET.Element):
        self.root = root
        self.parts = root.findall("part")
        names = {sp.get("id"): (sp.findtext("part-name") or sp.get("id")) for sp in root.iter("score-part")}
        self.names = [names.get(p.get("id"), p.get("id")) for p in self.parts]
        self.family = [_sibling_key(p) for p in self.parts]
        self.ev = events(root)
        for e in self.ev:
            e.printed = bool(e.syl)
        self.lines: dict[tuple, list[Ev]] = {}
        for e in self.ev:
            if e.el.find("chord") is None:
                self.lines.setdefault(e.line, []).append(e)
        for L in self.lines.values():
            L.sort(key=lambda e: e.t)
        # vocables: syllables sung for their sound (doo, ba, la): the common ones, and any single
        # syllable the print repeats on consecutive notes of a line
        # (at least twice: "wird, wird" once in a text is a word, not a sound)
        self.vocables = set(VOCABLES)
        pairs: dict[str, int] = {}
        for L in self.lines.values():
            sung = [e for e in L if e.sung and e.syl]
            for a, b in zip(sung, sung[1:]):
                w = _plain(a.syl)
                if a.syllabic == b.syllabic == "single" and w == _plain(b.syl) and 0 < len(w) <= 4 and w.isalpha():
                    pairs[w] = pairs.get(w, 0) + 1
        self.vocables |= {w for w, n in pairs.items() if n >= 2}
        self.measure_span = {}
        for e in self.ev:
            a, b = self.measure_span.get(e.measure, (e.t, e.t))
            self.measure_span[e.measure] = (min(a, e.t), max(b, e.t + e.dur))

    def end_of(self, L: list[Ev], i: int) -> Fraction:
        """End of the sung note L[i] including the notes tied to it."""
        t = L[i].t + L[i].dur
        j = i + 1
        while j < len(L) and not L[j].rest and not L[j].sung and L[j].tie_stop and L[j].t == t:
            t += L[j].dur
            j += 1
        return t

    def runs(self, L: list[Ev]):
        """Runs of sung notes without a syllable: (indices of the sung notes, index of the syllable
        note right before or None, index of the next event after the run or None)."""
        out = []
        i = 0
        while i < len(L):
            e = L[i]
            if not (e.sung and not e.syl):
                i += 1
                continue
            idx = []
            j = i
            while j < len(L) and not L[j].rest and not (L[j].sung and L[j].syl):
                if L[j].sung:
                    if idx and self.end_of(L, idx[-1]) != L[j].t:
                        break
                    idx.append(j)
                j += 1
            # the syllable note right before, reached without a rest or a gap in time
            prev = None
            k = i - 1
            while k >= 0 and not L[k].rest and not L[k].sung:
                k -= 1
            if k >= 0 and L[k].sung and L[k].syl and self.end_of(L, k) == L[i].t:
                prev = k
            nxt = j if j < len(L) else None
            out.append((idx, prev, nxt))
            i = j if j > i else i + 1
        return out


def _add_lyric(note: ET.Element, text: str, syllabic: str) -> ET.Element:
    ly = ET.Element("lyric", {"number": "1"})
    ET.SubElement(ly, "syllabic").text = syllabic or "single"
    ET.SubElement(ly, "text").text = text
    _insert(note, ly, before=("play", "listen"))
    return ly


def _insert(parent: ET.Element, child: ET.Element, before: tuple) -> None:
    kids = list(parent)
    for k, c in enumerate(kids):
        if c.tag in before:
            parent.insert(k, child)
            return
    parent.append(child)


def _notations(note: ET.Element) -> ET.Element:
    n = note.find("notations")
    if n is None:
        n = ET.Element("notations")
        _insert(note, n, before=("lyric", "play", "listen"))
    return n


def _set(e: Ev, text: str, syllabic: str, L: list[Ev] | None = None, i: int | None = None,
         guessed: bool = False) -> None:
    if any(l.get("number", "1") == "1" and l.find("text") is not None for l in e.el.findall("lyric")):
        return  # never a second first-verse syllable on a note
    ly = _add_lyric(e.el, text, syllabic)
    if guessed:  # inferred from context, not printed for this line nor sung with it: grey, for review
        ly.set("color", GUESSED_COLOR)
    e.syl, e.syllabic = text, syllabic or "single"
    if L is not None and syllabic in ("middle", "end"):
        # the word goes on from the syllable before: that one must not end its word
        for k in range(i - 1, -1, -1):
            q = L[k]
            if q.rest:
                break
            if q.sung and q.syl:
                if q.syllabic in ("single", "end"):
                    q.syllabic = "begin" if q.syllabic == "single" else "middle"
                    ly = _verse1(q.el)
                    sy = ly.find("syllabic")
                    if sy is None:
                        sy = ET.Element("syllabic")
                        ly.insert(0, sy)
                    sy.text = q.syllabic
                break


def _parallel(st: _State, line: tuple, L: list[Ev], idx: list[int], prev: int | None):
    """The line that best shares this run's rhythm and sings text on its first note:
    {time: (text, syllabic)} for the run's notes it gives a syllable to, or None.
    Ranked by how well the other line's syllables and the run's notes fall together (Jaccard of
    the onsets), then lines of the same printed part, then the nearest staff."""
    t0 = L[idx[0]].t
    t1 = st.end_of(L, idx[-1])
    attacks = {L[i].t for i in idx}
    # rhythm compared over the whole measures the run touches: a single note between rests says
    # nothing about whether two lines sing together
    w0 = st.measure_span[L[idx[0]].measure][0]
    w1 = max(st.measure_span[L[idx[-1]].measure][1], t1)
    mine = {e.t for e in L if e.sung and w0 <= e.t < w1}
    best, best_key, best_line = None, None, None
    for other, M in st.lines.items():
        if other == line:
            continue
        syl = {e.t: e for e in M if e.sung and e.syl and t0 <= e.t < t1}
        if t0 not in syl:
            continue
        both = set(syl) & attacks
        theirs = {e.t for e in M if e.sung and e.syl and w0 <= e.t < w1}
        jac = len(mine & theirs) / len(mine | theirs)
        if jac < MIN_SHARED:
            continue
        if prev is not None:
            # the run follows the line's own syllable: take the other line's text only if it sings
            # the same words there (else the run is a melisma of this line)
            p = L[prev]
            same = [e for e in M if e.sung and e.syl and e.t == p.t]
            if not same or _plain(same[0].syl) != _plain(p.syl):
                continue
            # ... and only if this line's own text after the run goes on where the other line's
            # does after the copied syllables ("love" held while the other voice sings "of my",
            # then this voice sings "of my" itself: a melisma, not "love my of my")
            j = idx[-1] + 1
            while j < len(L) and not L[j].rest and not L[j].sung:
                j += 1  # tied notes
            mine_next = L[j] if j < len(L) and L[j].sung and L[j].syl and L[j].t == t1 else None
            if mine_next is not None:  # the line goes on with its own text without a rest
                last = max(t for t in syl if t in attacks) if set(syl) & attacks else t0
                theirs_next = next((e for e in M if e.sung and e.syl and e.t > last), None)
                if theirs_next is None or _plain(theirs_next.syl) != _plain(mine_next.syl):
                    continue
        key = (round(jac, 3), st.family[other[0]] == st.family[line[0]], -abs(other[0] - line[0]), other[1] == line[1])
        if best_key is None or key > best_key:
            best, best_key, best_line = {t: syl[t] for t in both}, key, other
    if best is None:
        return None, 0.0
    src = st.lines[best_line]
    return {t: (e.syl, _consistent(src, e)) for t, e in best.items()}, best_key[0]


def _consistent(M: list[Ev], e: Ev) -> str:
    """e's syllable type as it can stand: a syllable that claims to go on from a word, where the
    syllable before it in its own line ends its word (a misread), starts a word instead."""
    if e.syllabic not in ("middle", "end"):
        return e.syllabic
    before = [x for x in M if x.sung and x.syl and x.t < e.t]
    if before and before[-1].syllabic in ("begin", "middle"):
        return e.syllabic
    return "begin" if e.syllabic == "middle" else "single"


def _fill(st: _State, rep: Report) -> bool:
    changed = False
    for line, L in st.lines.items():
        for idx, prev, nxt in st.runs(L):
            if any(L[i].syl for i in idx):
                continue  # filled meanwhile by a rule for a whole measure; the next round looks again
            src, share = _parallel(st, line, L, idx, prev)
            own = _own_vocable(st, L, idx) if prev is None else None
            if src and own is not None and share < CLOSE and _printed_vocable(st, L, idx):
                src = None  # the line goes on with its own sound (doo) rather than a loosely parallel text
            if src:
                for i in idx:
                    if L[i].t in src:
                        _set(L[i], *src[L[i].t], L, i)
                        rep.filled_parallel += 1
                changed = True
                continue
            if prev is not None:
                continue  # melisma of the syllable before
            if _repeat_measure(st, L, idx, rep):
                changed = True
                continue
            # after a rest: the line's own last vocable, repeated (doo, la, ...), else one nearby
            word = own if own is not None else _vocable_nearby(st, line, L, idx)
            if word is not None:
                held = [(s, e) for _, s, e in _slur_numbers(st)[line[0]]]
                for n, i in enumerate(idx):
                    if n == 0 or not any(s < L[i].t <= e for s, e in held):  # a note under a slur holds the one before
                        _set(L[i], word, "single", guessed=True)
                        rep.filled_vocable += 1
                changed = True
    return changed


def _own_vocable(st: _State, L: list[Ev], idx: list[int]) -> str | None:
    """The vocable the line sang last before this run, if not too long ago (two 4/4 measures)."""
    k = idx[0] - 1
    while k >= 0 and not (L[k].sung and L[k].syl):
        k -= 1
    if k >= 0 and L[k].syllabic == "single" and _plain(L[k].syl) in st.vocables \
            and L[idx[0]].t - st.end_of(L, k) <= 8:
        return L[k].syl
    return None


def _printed_vocable(st: _State, L: list[Ev], idx: list[int]) -> bool:
    """Is the last syllable printed for this line before the run a vocable (doo)?"""
    for k in range(idx[0] - 1, -1, -1):
        if L[k].sung and L[k].printed:
            return L[k].syllabic == "single" and _plain(L[k].syl) in st.vocables
    return False


def _repeat_measure(st: _State, L: list[Ev], idx: list[int], rep: Report) -> bool:
    """A measure of the run with no text at all that repeats the rhythm of an earlier measure of
    the same line with text on every note (an ostinato printed with its text once): that text."""
    done = False
    by_m: dict[int, list[int]] = {}
    for i in idx:
        by_m.setdefault(L[i].measure, []).append(i)
    for m, ii in by_m.items():
        # every note of the measure without text (a first note held over from the measure before
        # counts too: the earlier measure says whether it is sung anew)
        here = [k for k, e in enumerate(L) if e.measure == m and e.sung]
        if any(L[k].syl for k in here) or not set(ii) <= set(here):
            continue
        m0 = st.measure_span[m][0]
        shape = tuple(L[k].t - m0 for k in here)
        for mm in range(m - 1, -1, -1):
            there = [k for k, e in enumerate(L) if e.measure == mm and e.sung]
            if not there or tuple(L[k].t - st.measure_span[mm][0] for k in there) != shape:
                continue
            if all(L[k].syl for k in there):
                for a, b in zip(here, there):
                    _set(L[a], L[b].syl, L[b].syllabic, guessed=True)
                    rep.filled_repeat += 1
                done = True
                break
    return done


def _vocable_nearby(st: _State, line: tuple, L: list[Ev], idx: list[int]) -> str | None:
    """The vocable another line sings in the measures of the run (doo, dah), preferring a line of
    the same printed part, then the nearest staff."""
    w0 = st.measure_span[L[idx[0]].measure][0]
    w1 = st.measure_span[L[idx[-1]].measure][1]
    best, best_key = None, None
    for other, M in st.lines.items():
        if other == line:
            continue
        for e in M:
            if e.sung and e.syl and e.syllabic == "single" and w0 <= e.t < w1 and _plain(e.syl) in st.vocables:
                key = (st.family[other[0]] == st.family[line[0]], -abs(other[0] - line[0]), -abs(e.t - L[idx[0]].t))
                if best_key is None or key > best_key:
                    best, best_key = e.syl, key
    return best


def _slur_numbers(st: _State) -> dict[int, list[tuple]]:
    """Existing slurs per part: (number, start time, stop time)."""
    out: dict[int, list[tuple]] = {}
    for pi in range(len(st.parts)):
        open_: dict[str, Fraction] = {}
        spans = []
        for e in sorted((e for e in st.ev if e.part == pi), key=lambda e: e.t):
            for s in e.el.findall("notations/slur"):
                n = s.get("number", "1")
                if s.get("type") == "start":
                    open_[n] = e.t
                elif s.get("type") == "stop" and n in open_:
                    spans.append((n, open_.pop(n), e.t))
        spans += [(n, t, Fraction(10 ** 9)) for n, t in open_.items()]
        out[pi] = spans
    return out


def _mark_melismas(st: _State, rep: Report) -> None:
    """A syllable held beyond its note (over tied notes or over following notes without a
    syllable, with no rest in between) gets an extender line if it ends its word, and a slur if
    it is held over notes of their own (not only tied ones)."""
    slurs = _slur_numbers(st)
    for line, L in st.lines.items():
        for i, p in enumerate(L):
            if not (p.sung and p.syl):
                continue
            j, run = i, []
            while True:
                k = j + 1
                if k >= len(L) or L[k].rest:
                    break
                if not L[k].sung and L[k].tie_stop:
                    j = k
                    continue
                if L[k].sung and not L[k].syl and st.end_of(L, j if not run else run[-1]) == L[k].t:
                    run.append(k)
                    j = k
                    continue
                break
            if j == i:
                continue
            rep.melisma_notes += len(run)
            if run:
                t0, t1 = p.t, L[run[-1]].t
                has_slur = any(s <= t0 < e or s < t1 <= e or (t0 <= s and e <= t1) for _, s, e in slurs[line[0]])
                if not has_slur:
                    used = {n for n, s, e in slurs[line[0]] if s <= t1 and t0 <= e}
                    num = next((str(n) for n in range(1, 7) if str(n) not in used), None)
                    if num is not None:
                        ET.SubElement(_notations(p.el), "slur", {"type": "start", "number": num})
                        ET.SubElement(_notations(L[run[-1]].el), "slur", {"type": "stop", "number": num})
                        slurs[line[0]].append((num, t0, t1))
                        rep.slurs_added += 1
            if p.syllabic in ("single", "end") and not p.extend:
                ly = _verse1(p.el)
                kids = list(ly)
                pos = max((k for k, c in enumerate(kids) if c.tag in ("syllabic", "text", "elision")), default=-1) + 1
                ly.insert(pos, ET.Element("extend", {"type": "start"}))
                p.extend = "start"
                if _verse1(L[j].el) is None:
                    stop = ET.Element("lyric", {"number": "1"})
                    ET.SubElement(stop, "extend", {"type": "stop"})
                    _insert(L[j].el, stop, before=("play", "listen"))
                rep.extenders_added += 1


def _drop_repeated(root: ET.Element) -> None:
    """The reading names the key at the start of every line of the page; a key, time or clef that is already in force
    would be drawn again in the middle of a line. Only what changes something stays."""
    for part in root.findall("part"):
        now: dict[tuple, str] = {}
        for m in part.findall("measure"):
            for a in m.findall("attributes"):
                for tag in ("key", "time", "clef"):
                    there = a.findall(tag)
                    said = [(tag, c.get("number", "1"), "|".join(f"{e.tag}={(e.text or '').strip()}" for e in c.iter() if e is not c))
                            for c in there]
                    if there and all(now.get(k[:2]) == k[2] for k in said):
                        for c in there:
                            a.remove(c)
                    now.update({k[:2]: k[2] for k in said})
                if len(a) == 0:
                    m.remove(a)


def sing(xml_text: str, unfold: bool = True) -> tuple[str, Report]:
    """unfold: first write repeats, endings, jumps and verses out as sung (scaneval.unfold);
    False keeps the printed order (to compare with a printed file note by note)."""
    root = ET.fromstring(xml_text)
    rep = Report()
    if unfold:
        from . import unfold as _unfold

        rep.unfolded = _unfold.unfold(root).to_json()
    # piano and percussion parts get no syllables (and lend none): taken out while the rules run, put back after
    from .piano import _NAME as _piano_name

    from .percussion import is_percussion_part

    pnames = {sp.get("id") for sp in root.iter("score-part") if _piano_name.search(sp.findtext("part-name") or "")}
    piano_parts = [p for p in root.findall("part") if p.get("id") in pnames or is_percussion_part(p)]
    for p in piano_parts:
        root.remove(p)
    st = _State(root)
    sung = [e for e in st.ev if e.sung]
    rep.sung_notes = len(sung)
    rep.with_syllable_before = sum(1 for e in sung if e.syl)
    for _ in range(4):  # text taken from a line that got it in the round before
        if not _fill(st, rep):
            break
    _mark_melismas(st, rep)
    for line, L in st.lines.items():
        for idx, prev, nxt in st.runs(L):
            if prev is None:
                rep.unresolved += len(idx)
                rep.unresolved_at += [(st.names[line[0]], st.parts[line[0]].findall("measure")[L[i].measure].get("number"))
                                      for i in idx]
    for p in piano_parts:
        root.append(p)
    _drop_repeated(root)
    head = xml_text[: xml_text.find("<score-partwise")] if "<score-partwise" in xml_text else '<?xml version="1.0" encoding="UTF-8"?>\n'
    return head + ET.tostring(root, encoding="unicode"), rep


def sing_file(src, dst, unfold: bool = True) -> Report:
    text, rep = sing(Path(src).read_text(encoding="utf-8"), unfold)
    Path(dst).write_text(text, encoding="utf-8")
    return rep
