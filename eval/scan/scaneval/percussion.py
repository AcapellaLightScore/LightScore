"""Percussion: one standard for what the scan writes, and a soft score (owner, 2026-12-17).

Tracks
------
A score's percussion becomes at most two parts:

- **Body percussion** (`BODY_NAME`): clap, stomp, snap, pat. A part whose name says so (Hand Clap,
  Clap/Stomp, Klatschen, Stampfen ...).
- **Vocal percussion** (`VP_NAME`): every other percussion part, whatever it is called (VP, Vocal
  Percussion, Beatbox, Drums, Perc.) and however it is notated (drum kit on five lines, one line).

Sounds
------
Every hit gets one sound class. Its place on a percussion staff and its notehead are the ones the
LightScore app already uses (src/percussion.ts): the app plays a hit by its height (low = a thump,
high = a clap or hi-hat). The beatbox syllable follows Standard Beatbox Notation (SBN, Splinter and
Tyte 2006) where it has one. It is a hint for display, not scored.

How a hit is classified:
1. By its instrument, where the file names one (<instrument> -> <midi-unpitched>, General MIDI).
   MuseScore files have this.
2. Else by the part (body percussion: by the part's name, then by height).
3. Else by place and notehead, as drum-kit notation prints them (the table below, then the
   nearest common reading).

Scoring
-------
Percussion stays out of note_accuracy, like the piano. `soft` matches hits per aligned measure by
onset:
- `hit_f1`: onsets only;
- `group_f1`: onset and group (low: kick, stomp, low tom, pedal hi-hat; mid: snare, rim, clap, pat,
  toms; high: hi-hats, cymbals, snap);
- `class_f1`: onset and sound class.
"""

from __future__ import annotations

import collections
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from fractions import Fraction

VP_NAME, BODY_NAME = "Vocal Percussion", "Body Percussion"


@dataclass(frozen=True)
class Sound:
    cls: str
    place: str  # display step+octave on a percussion staff (treble positions)
    x: bool  # cross notehead
    gm: int | None  # General MIDI percussion key
    group: str
    sbn: str  # beatbox syllable (display hint)
    body: bool = False


SOUNDS = {s.cls: s for s in [
    Sound("kick", "F4", False, 36, "low", "b"),
    Sound("snare", "C5", False, 38, "mid", "pf"),
    Sound("rim", "C5", True, 37, "mid", "k"),
    Sound("hihat", "G5", True, 42, "high", "t"),
    Sound("hihat_open", "G5", True, 46, "high", "tss"),
    Sound("hihat_pedal", "D4", True, 44, "low", "ts"),
    Sound("tom_low", "A4", False, 41, "low", "dm"),
    Sound("tom_mid", "D5", False, 47, "mid", "dm"),
    Sound("tom_high", "F5", False, 50, "mid", "dm"),
    Sound("ride", "F5", True, 51, "high", "t"),
    Sound("crash", "A5", True, 49, "high", "kss"),
    Sound("other", "B4", False, None, "mid", ""),
    Sound("stomp", "F4", False, 36, "low", "", True),
    Sound("pat", "A4", False, None, "mid", "", True),
    Sound("clap", "E5", True, 39, "mid", "", True),
    Sound("snap", "G5", True, None, "high", "", True),
]}

_GM = {35: "kick", 36: "kick", 37: "rim", 38: "snare", 40: "snare", 39: "clap", 41: "tom_low", 43: "tom_low",
       45: "tom_mid", 47: "tom_mid", 48: "tom_high", 50: "tom_high", 42: "hihat", 44: "hihat_pedal",
       46: "hihat_open", 49: "crash", 52: "crash", 55: "crash", 57: "crash", 51: "ride", 53: "ride", 59: "ride"}

# printed place and notehead -> class (drum-kit notation), for files without instruments and for readings
_PRINTED = {(s.place, s.x): s.cls for s in SOUNDS.values() if not s.body and s.cls not in ("hihat_open",)}
_PRINTED.update({("E4", False): "kick", ("E5", False): "tom_mid", ("G4", False): "tom_low", ("E5", True): "hihat_open",
                 ("B5", True): "crash", ("A5", False): "crash", ("G5", False): "hihat", ("B4", True): "other",
                 ("G4", True): "other", ("D5", True): "other"})

_BODY_NAME = re.compile(r"klatsch|clap|stampf|stomp|stamp|schnips|snap|patsch|thigh|\bpat\b|body|k[öo]rper", re.I)
_BODY_ONE = [(re.compile(r"klatsch|clap", re.I), "clap"), (re.compile(r"stampf|stomp|stamp", re.I), "stomp"),
             (re.compile(r"schnips|snap", re.I), "snap"), (re.compile(r"patsch|thigh|\bpat\b", re.I), "pat")]
_STEPS = "CDEFGAB"


def _height(place: str) -> int:
    return int(place[1:]) * 7 + _STEPS.index(place[0])


def is_body(name: str) -> bool:
    return bool(_BODY_NAME.search(name or ""))


def classify(place: str, x: bool, gm: int | None = None, part_name: str = "") -> str:
    """The sound class of one hit (see the module docstring for the order)."""
    body = is_body(part_name)
    if gm is not None and gm in _GM:
        c = _GM[gm]
        if body:  # a body part written with kit instruments: kick = stomp, snare/rim = clap
            c = {"kick": "stomp", "snare": "clap", "rim": "clap", "hihat": "snap"}.get(c, c)
            if c not in ("stomp", "clap", "snap", "pat"):
                c = "clap"
        return c
    if body:
        named = [c for r, c in _BODY_ONE if r.search(part_name)]
        if len(named) == 1:
            return named[0]
        h = _height(place)  # more than one: feet low, hands high
        return "stomp" if h <= _height("G4") else "pat" if h <= _height("B4") else "snap" if x and h >= _height("F5") else "clap"
    if (place, x) in _PRINTED:
        return _PRINTED[(place, x)]
    h = _height(place)
    nearest = min(((abs(h - _height(p)), c) for (p, xx), c in _PRINTED.items() if xx == x), default=(0, "other"))
    return nearest[1]


# ---------------------------------------------------------------- reading MusicXML


@dataclass
class Hit:
    measure: int  # index of the measure in the part
    label: str
    onset: Fraction  # quarters from the start of the measure
    place: str
    x: bool
    cls: str


def _parts(root) -> list[tuple[str, str, ET.Element, dict[str, int]]]:
    """(id, name, part element, instrument id -> General MIDI key) for every part."""
    out = []
    names, gm = {}, {}
    for sp in root.iter("score-part"):
        pid = sp.get("id")
        names[pid] = " ".join((sp.findtext("part-name") or "").split())
        keys = {}
        for mi in sp.findall("midi-instrument"):
            u = mi.findtext("midi-unpitched")
            if u and u.strip().isdigit():
                keys[mi.get("id")] = int(u) - 1  # MusicXML counts the keys from 1
        gm[pid] = keys
    for p in root.findall("part"):
        out.append((p.get("id"), names.get(p.get("id"), ""), p, gm.get(p.get("id"), {})))
    return out


def is_percussion_part(part: ET.Element) -> bool:
    if part.find(".//unpitched") is not None:
        return True
    return any((c.findtext("sign") or "").strip() == "percussion" for c in part.iter("clef"))


def hits(part: ET.Element, name: str = "", gm: dict[str, int] | None = None) -> list[Hit]:
    """Every struck note of a percussion part (ties continued, grace notes and rests left out)."""
    gm = gm or {}
    out: list[Hit] = []
    div = Fraction(1)
    for mi, meas in enumerate(part.findall("measure")):
        cur, last = Fraction(0), Fraction(0)
        for el in meas:
            if el.tag == "attributes" and el.findtext("divisions"):
                div = Fraction(int(el.findtext("divisions")))
            elif el.tag == "backup":
                cur -= Fraction(int(el.findtext("duration") or 0)) / div
            elif el.tag == "forward":
                cur += Fraction(int(el.findtext("duration") or 0)) / div
            elif el.tag == "note":
                dur = Fraction(int(el.findtext("duration") or 0)) / div
                chord = el.find("chord") is not None
                onset = last if chord else cur
                if not chord:
                    last = cur
                    cur += dur
                if el.find("grace") is not None or el.find("rest") is not None:
                    continue
                if any(t.get("type") == "stop" for t in el.findall("tie")) and not any(
                        t.get("type") == "start" for t in el.findall("tie")):
                    continue
                u, p = el.find("unpitched"), el.find("pitch")
                if u is not None:
                    place = (u.findtext("display-step") or "B").strip() + (u.findtext("display-octave") or "4").strip()
                elif p is not None:
                    place = (p.findtext("step") or "B").strip() + (p.findtext("octave") or "4").strip()
                else:
                    continue
                if not re.fullmatch(r"[A-G]\d", place):
                    place = "B4"
                head = (el.findtext("notehead") or "").strip()
                x = head in ("x", "cross", "circle-x")
                inst = el.find("instrument")
                key = gm.get(inst.get("id")) if inst is not None else None
                out.append(Hit(mi, meas.get("number") or str(mi + 1), onset, place, x, classify(place, x, key, name)))
    return out


def tracks(xml_text: str) -> dict[str, list[list[Hit]]]:
    """The percussion parts of a score by track kind ("body", "vp"), each a list of per-measure hits."""
    root = ET.fromstring(xml_text)
    out: dict[str, list] = {"body": [], "vp": []}
    for pid, name, part, gm in _parts(root):
        if not is_percussion_part(part):
            continue
        hs = hits(part, name, gm)
        n = len(part.findall("measure"))
        per = [[] for _ in range(n)]
        for h in hs:
            per[h.measure].append(h)
        out["body" if is_body(name) else "vp"].append(per)
    return out


def _merge(parts: list[list[list[Hit]]]) -> list[list[Hit]]:
    if not parts:
        return []
    n = max(len(p) for p in parts)
    return [[h for p in parts if i < len(p) for h in p[i]] for i in range(n)]


# ---------------------------------------------------------------- scoring


def _occurrences(labels):
    seen: collections.Counter = collections.Counter()
    out = []
    for lab in labels:
        out.append((lab, seen[lab]))
        seen[lab] += 1
    return out


def _labels(per: list[list[Hit]], xml_labels: list[str]) -> dict:
    return dict(zip(_occurrences(xml_labels), per))


def _match(gn: list[Hit], pn: list[Hit], c: collections.Counter, key: str, same) -> None:
    free = list(pn)
    for g in sorted(gn, key=lambda h: h.onset):
        hit = next((p for p in free if p.onset == g.onset and same(g, p)), None)
        if hit is not None:
            free.remove(hit)
            c[key] += 1


def soft(gt_xml: str, pred_xml: str, pairs: list[tuple[str | None, str | None]]) -> dict | None:
    """pairs: the voices' measure alignment, (GT label, prediction label) in order. None if the GT
    has no percussion."""
    groot, proot = ET.fromstring(gt_xml), ET.fromstring(pred_xml)
    gt, pr = tracks(gt_xml), tracks(pred_xml)
    if not any(gt.values()):
        return None

    def labels(root):
        ps = root.findall("part")
        return [m.get("number") or str(i + 1) for i, m in enumerate(ps[0].findall("measure"))] if ps else []
    gl, pl = labels(groot), labels(proot)
    out = {}
    for kind in ("body", "vp"):
        if not gt[kind]:
            continue
        g_at, p_at = _labels(_merge(gt[kind]), gl), _labels(_merge(pr[kind]), pl)
        c: collections.Counter = collections.Counter()
        cg, cp = collections.Counter(), collections.Counter()
        seen = set()
        for g, p in pairs:
            gk = (g, cg[g]) if g is not None else None
            pk = (p, cp[p]) if p is not None else None
            if g is not None:
                cg[g] += 1
            if p is not None:
                cp[p] += 1
            if gk is None or gk not in g_at:
                continue
            seen.add(gk)
            _score(g_at[gk], p_at.get(pk, []) if pk else [], c)
        for gk, gn in g_at.items():
            if gk not in seen:
                _score(gn, [], c)

        def f1(k):
            prec = c[k] / c["pred"] if c["pred"] else 0.0
            rec = c[k] / c["gt"] if c["gt"] else 0.0
            return round(2 * prec * rec / (prec + rec), 4) if prec and rec else 0.0
        out[kind] = {"read": bool(pr[kind]), "hit_f1": f1("hit"), "group_f1": f1("group"), "class_f1": f1("class"),
                     "counts": dict(c),
                     "classes_gt": dict(collections.Counter(h.cls for m in _merge(gt[kind]) for h in m).most_common())}
    return out


def _score(gn: list[Hit], pn: list[Hit], c: collections.Counter) -> None:
    c["gt"] += len(gn)
    c["pred"] += len(pn)
    _match(gn, pn, c, "hit", lambda a, b: True)
    _match(gn, pn, c, "group", lambda a, b: SOUNDS[a.cls].group == SOUNDS[b.cls].group)
    _match(gn, pn, c, "class", lambda a, b: a.cls == b.cls)


# ---------------------------------------------------------------- music21 side (voice scoring)


def split(score) -> list:
    """Removes the percussion parts from a music21 score (in place) and returns them."""
    import music21 as m21

    out = []
    for p in score.parts:
        if any(isinstance(n, m21.note.Unpitched) or isinstance(n, m21.percussion.PercussionChord)
               for n in p.recurse().notes) or any(isinstance(c, m21.clef.PercussionClef)
                                                  for c in p.recurse().getElementsByClass(m21.clef.Clef)):
            out.append(p)
    for p in out:
        score.remove(p)
    return out


# ---------------------------------------------------------------- reading: the percussion job
#
# Terra reads the sung parts; the percussion staves are read in a job of their own, one call per
# system that has them, in a small notation of their own (PercText). A hit is written where it sits
# on the staff (named as on a treble staff) and with its notehead. What it means is decided in
# code (classify), so a misread meaning cannot come from the model.

PERC_SYSTEM = """You transcribe the PERCUSSION staves of a choral score into a compact text notation:
vocal percussion / beatbox, drum-kit parts, and body percussion (clapping, stomping, snapping).
Transcribe only the percussion staves named in the request; ignore the sung staves and any piano.

Format: one line per measure, e.g.
m12 | VP: F4/8 [F4 G5x]/8 r/8 G5x/8 C5/4 r/4 | CL: B4x/4 r/4 B4x/4 r/4
- A hit is the position of its notehead on the staff, named as if the staff had a treble clef
  (bottom line E4, bottom space F4, middle line B4, third space C5, top line F5, space above G5,
  first ledger line above A5, space below D4), then x if the notehead is a cross (x), then / and
  its duration. Other noteheads (diamond, slash, circle, triangle): write them without x.
- On a one-line staff, write every hit as B4 (B4x for a cross).
- Hits struck together: [F4 C5x]/8. A rest: r/4. A whole-measure rest: R.
- Durations: 1 whole, 2 half, 4 quarter, 8 eighth, 16 sixteenth, 32; dots: 4. 8.; triplets:
  8t for every note of an eighth triplet. Tremolo strokes or a roll: the note's own duration.
- Two voices on one staff (stems up and stems down in different rhythms): the upper voice, then
  " & ", then the lower voice. Each voice adds up to the time signature on its own.
- Every measure of the image, in order, numbered as given in the request; every staff named in
  the request on every line (R where it rests).
Output only the lines inside one ```perc code block."""

PERC_USER = """This image is one system of a choral score, cropped and enlarged.
It starts at measure {first} and ends at measure {last} ({n} measures; time signature {time} at its start).
Percussion staves (use exactly these ids, top to bottom): {staves}.
Transcribe the percussion staves of all {n} measures."""

_PTOK = re.compile(r"(?P<rest>R)(?=\s|$)|(?P<body>\[[^\]]+\]|[A-G]\d+x?|r)/(?P<dur>\d+\.*t?)")


@dataclass
class Event:
    onset: Fraction
    dur: Fraction
    hits: list[tuple[str, bool]]  # (place, cross); empty: a rest


def parse_cell(cell: str) -> list[list[Event]]:
    """One staff's cell: its voices, each a list of events (rests included)."""
    from .scoretext import parse_duration

    voices = []
    for vtxt in cell.split("&"):
        on, ev = Fraction(0), []
        for m in _PTOK.finditer(vtxt):
            if m.group("rest"):
                continue
            d = parse_duration(m.group("dur"))
            body = m.group("body")
            if body == "r":
                hs = []
            else:
                hs = [(t[:-1], True) if t.endswith("x") else (t, False) for t in body.strip("[]").split()]
                hs = [(p, x) for p, x in hs if re.fullmatch(r"[A-G]\d", p)]
            ev.append(Event(on, d, hs))
            on += d
        voices.append(ev)
    return voices


def parse_text(text: str, ids: list[str]) -> dict[str, dict[str, list[list[Event]]]]:
    """PercText -> {staff id: {measure label: voices}}."""
    out: dict[str, dict] = {i: {} for i in ids}
    body = text.split("```perc", 1)[1].split("```", 1)[0] if "```perc" in text else text
    for line in body.splitlines():
        m = re.match(r"\s*m(\S+)\s*(.*)$", line)
        if not m:
            continue
        label = m.group(1)
        for seg in m.group(2).split("|"):
            if ":" not in seg:
                continue
            sid, cell = seg.split(":", 1)
            sid = sid.strip()
            if sid in out:
                out[sid][label] = parse_cell(cell)
    return out


def to_text(hits_per_measure: list[list[Hit]], labels: list[str], sid: str = "VP") -> str:
    """GT hits back to PercText (for round-trip tests: no durations kept, every hit an onset-to-
    next-onset note in one voice)."""
    from .scoretext import fmt_duration

    lines = []
    for lab, hs in zip(labels, hits_per_measure):
        ons = sorted({h.onset for h in hs})
        if not ons:
            lines.append(f"m{lab} | {sid}: R")
            continue
        toks, cur = [], Fraction(0)
        for i, o in enumerate(ons):
            if o > cur:
                toks.append(f"r/{fmt_duration(o - cur)}")
            nxt = ons[i + 1] if i + 1 < len(ons) else None
            d = (nxt - o) if nxt is not None else Fraction(1, 4)
            group = [h for h in hs if h.onset == o]
            body = " ".join(f"{h.place}{'x' if h.x else ''}" for h in group)
            toks.append(f"[{body}]/{fmt_duration(d)}" if len(group) > 1 else f"{body}/{fmt_duration(d)}")
            cur = o + d
        lines.append(f"m{lab} | {sid}: " + " ".join(toks))
    return "\n".join(lines)


_TYPES = [(Fraction(4), "whole"), (Fraction(2), "half"), (Fraction(1), "quarter"), (Fraction(1, 2), "eighth"),
          (Fraction(1, 4), "16th"), (Fraction(1, 8), "32nd"), (Fraction(1, 16), "64th")]
DIVISIONS = 48


def _type_of(d: Fraction) -> tuple[str | None, int, bool]:
    """(type, dots, triplet) for a duration in quarters."""
    for trip in (False, True):
        base_d = d * Fraction(3, 2) if trip else d
        for b, name in _TYPES:
            for dots, f in ((0, Fraction(1)), (1, Fraction(3, 2)), (2, Fraction(7, 4))):
                if base_d == b * f:
                    return name, dots, trip
    return None, 0, False


def _note(ET_, onset_chord: bool, dur: Fraction, place: str | None, x: bool, voice: int, inst: str | None):
    n = ET_.Element("note")
    if onset_chord:
        ET_.SubElement(n, "chord")
    if place is None:
        ET_.SubElement(n, "rest")
    else:
        u = ET_.SubElement(n, "unpitched")
        ET_.SubElement(u, "display-step").text = place[0]
        ET_.SubElement(u, "display-octave").text = place[1:]
    ET_.SubElement(n, "duration").text = str(max(1, round(dur * DIVISIONS)))
    if inst:
        ET_.SubElement(n, "instrument", id=inst)
    ET_.SubElement(n, "voice").text = str(voice)
    t, dots, trip = _type_of(dur)
    if t:
        ET_.SubElement(n, "type").text = t
        for _ in range(dots):
            ET_.SubElement(n, "dot")
    if trip:
        tm = ET_.SubElement(n, "time-modification")
        ET_.SubElement(tm, "actual-notes").text = "3"
        ET_.SubElement(tm, "normal-notes").text = "2"
    if place is not None:
        ET_.SubElement(n, "stem").text = "up" if voice == 1 else "down"
        if x:
            ET_.SubElement(n, "notehead").text = "x"
    return n


def _pieces(d: Fraction) -> list[Fraction]:
    """A length as notated values (a rest of 5/4 quarters = 1 + 1/4), largest first."""
    out = []
    plain = [b for b, _ in _TYPES] + [b * Fraction(3, 2) for b, _ in _TYPES]
    plain.sort(reverse=True)
    while d > 0:
        step = next((b for b in plain if b <= d), None)
        if step is None:
            break
        out.append(step); d -= step
    return out


def _rest(ET_, m, d: Fraction, voice: int) -> None:
    if _type_of(d)[0]:
        m.append(_note(ET_, False, d, None, False, voice, None))
        return
    for piece in _pieces(d):
        m.append(_note(ET_, False, piece, None, False, voice, None))


def _mark_tuplets(m) -> None:
    """Triplet notes get a bracket start and stop (<tuplet>), three notes' worth at a time: without
    them MuseScore refuses the file."""
    by_voice: dict[str, list] = {}
    for n in m.findall("note"):
        if n.find("chord") is not None:
            continue
        by_voice.setdefault(n.findtext("voice") or "1", []).append(n)
    for notes in by_voice.values():
        group, acc, unit = [], Fraction(0), None

        def close():
            if group:
                for el, kind in ((group[0], "start"), (group[-1], "stop")):
                    nt = el.find("notations")
                    if nt is None:
                        nt = ET.SubElement(el, "notations")
                    ET.SubElement(nt, "tuplet", type=kind)
        for n in notes:
            d = Fraction(int(n.findtext("duration") or 0), DIVISIONS)
            if n.find("time-modification") is None:
                close(); group, acc, unit = [], Fraction(0), None
                continue
            if unit is None:
                unit = d * 3  # three triplet notes of the first one's length
            group.append(n); acc += d
            if acc >= unit:
                close(); group, acc, unit = [], Fraction(0), None
        close()


def add_parts(xml_text: str, tracks_in: list[tuple[str, str, dict[str, list[list[Event]]]]]) -> tuple[str, dict]:
    """tracks_in: (source staff name, kind "vp"/"body", {measure label: voices}) per percussion staff
    read. Writes at most two parts, "Vocal Percussion" and "Body Percussion", in the standard: every
    hit classified (by the source staff's name, place and notehead) and written at its class's place
    and notehead, with its General MIDI instrument. Measures index-aligned with the first part."""
    import copy

    rep = {"parts": [], "hits": 0, "classes": {}}
    if not tracks_in:
        return xml_text, rep
    root = ET.fromstring(xml_text)
    parts, plist = root.findall("part"), root.find("part-list")
    if not parts or plist is None:
        return xml_text, rep
    first = parts[0].findall("measure")
    classes: collections.Counter = collections.Counter()
    for kind, pname, pid in (("vp", VP_NAME, "P-vp"), ("body", BODY_NAME, "P-body")):
        src = [(n, t) for n, k, t in tracks_in if k == kind]
        if not src:
            continue
        rep["parts"].append(pname)
        sp = ET.Element("score-part", id=pid)
        ET.SubElement(sp, "part-name").text = pname
        used: dict[str, str] = {}
        part = ET.Element("part", id=pid)
        quarters = Fraction(4)
        for mi, vm in enumerate(first):
            va = vm.find("attributes")
            if va is not None and va.find("time") is not None:
                try:
                    quarters = Fraction(int(va.findtext("time/beats")) * 4, int(va.findtext("time/beat-type")))
                except (TypeError, ValueError):
                    pass
            lab = vm.get("number") or str(mi + 1)
            m = ET.SubElement(part, "measure", number=lab)
            if vm.get("implicit"):
                m.set("implicit", vm.get("implicit"))
            if mi == 0:
                a = ET.SubElement(m, "attributes")
                ET.SubElement(a, "divisions").text = str(DIVISIONS)
                if va is not None and va.find("time") is not None:
                    a.append(copy.deepcopy(va.find("time")))
                c = ET.SubElement(a, "clef"); ET.SubElement(c, "sign").text = "percussion"; ET.SubElement(c, "line").text = "2"
            elif va is not None and va.find("time") is not None:
                a = ET.SubElement(m, "attributes"); a.append(copy.deepcopy(va.find("time")))
            voices = [v for name, t in src for v in t.get(lab, []) if any(e.hits for e in v)]
            if not voices:
                voices = [[Event(Fraction(0), quarters, [])]]
            for vi, v in enumerate(voices[:4]):
                voice = vi + 1
                if vi:
                    b = ET.SubElement(m, "backup"); ET.SubElement(b, "duration").text = str(round(quarters * DIVISIONS))
                cur = Fraction(0)
                name = next((nm for nm, t in src for vv in t.get(lab, []) if vv is v), "")
                for e in v:
                    if e.onset > cur:
                        _rest(ET, m, e.onset - cur, voice)
                    if not e.hits:
                        _rest(ET, m, e.dur, voice)
                    else:
                        if not _type_of(e.dur)[0]:  # a hit of no notated length: the longest that is, then a rest
                            e = Event(e.onset, (_pieces(e.dur) or [e.dur])[0], e.hits)
                        seen = set()
                        for k, (place, x) in enumerate(e.hits):
                            cls = classify(place, x, None, name if kind == "body" else "")
                            if kind == "body" and not SOUNDS[cls].body:
                                cls = "clap"
                            s = SOUNDS[cls]
                            if (s.place, s.x) in seen:
                                continue
                            seen.add((s.place, s.x))
                            used.setdefault(cls, f"{pid}-{cls}")
                            classes[cls] += 1
                            rep["hits"] += 1
                            m.append(_note(ET, bool(seen) and len(seen) > 1, e.dur, s.place, s.x, voice, used[cls]))
                    cur = e.onset + e.dur
                if cur < quarters and vi == 0 and v:
                    _rest(ET, m, quarters - cur, voice)
            _mark_tuplets(m)
        for cls, iid in used.items():
            si = ET.SubElement(sp, "score-instrument", id=iid)
            ET.SubElement(si, "instrument-name").text = cls
        for cls, iid in used.items():
            if SOUNDS[cls].gm is not None:
                mi_ = ET.SubElement(sp, "midi-instrument", id=iid)
                ET.SubElement(mi_, "midi-channel").text = "10"
                ET.SubElement(mi_, "midi-unpitched").text = str(SOUNDS[cls].gm + 1)
        plist.append(sp)
        root.append(part)
    rep["classes"] = dict(classes.most_common())
    head = xml_text[: xml_text.find("<score-partwise")] if "<score-partwise" in xml_text else '<?xml version="1.0" encoding="UTF-8"?>\n'
    return head + ET.tostring(root, encoding="unicode"), rep
