"""Piano staves: kept out of the note scoring, scored softly on their own (owner, 2026-12-17).

LightScore is a rehearsal app. A piano part, whether a rehearsal reduction or a real accompaniment,
is worth having, but it is not what the 99 % target is about. So:

- `split` takes the piano parts out of a score before the voices are compared. A part is piano if
  its name says so (Piano, Pno., Pf., Klavier, Keyboard, Organ, Orgel, Accompaniment), on either side.
- `soft` compares the piano parts measure by measure, through the measure alignment of the voices:
  - coverage: GT measures with piano notes where the reading has piano notes;
  - plausible: measures whose pitch classes mostly match (precision >= 0.75 and recall >= 0.5 on
    the sets of pitch classes);
  - note_f1: notes matched by pitch class within a sixteenth of the GT onset (octave and length
    ignored).

None of these enter note_accuracy.
"""

from __future__ import annotations

import collections
import re

import music21 as m21

_NAME = re.compile(r"\b(piano|pno|pf|klavier|keyboard|organ|orgel|accomp)", re.I)
PLAUSIBLE_PRECISION, PLAUSIBLE_RECALL, ONSET_TOLERANCE = 0.75, 0.5, 0.25


def is_piano(part) -> bool:
    """By the part's name; the instrument only when the part has no name (MuseScore files often
    keep the default instrument "Piano" for sung parts: Dance With Somebody, every voice)."""
    names = [part.partName or ""]  # music21 fills a missing abbreviation from the instrument ("Pno")
    if not names[0].strip():
        try:
            inst = part.getInstrument(returnDefault=False)
        except Exception:  # noqa: BLE001
            inst = None
        if inst is not None:
            names = [inst.instrumentName or ""]
    return any(_NAME.search(n) for n in names)


def split(score: m21.stream.Score) -> list:
    """Removes the piano parts from score (in place) and returns them."""
    out = [p for p in score.parts if is_piano(p)]
    for p in out:
        score.remove(p)
    return out


def _measures(parts: list) -> list[tuple[str, list[tuple[float, int]]]]:
    """Per measure, in written order: (label as scaneval.events gives it, [(onset in quarters, midi)]),
    the notes of all piano staves together."""
    rows: list[tuple[str, list]] = []
    for k, p in enumerate(parts):
        for i, m in enumerate(p.getElementsByClass(m21.stream.Measure)):
            label = str(m.measureNumberWithSuffix() if hasattr(m, "measureNumberWithSuffix") else m.number)
            notes = [(float(n.getOffsetInHierarchy(m)), pt.midi) for n in m.recurse().notes
                     if not n.duration.isGrace for pt in n.pitches]
            if k == 0:
                rows.append((label, notes))
            elif i < len(rows):
                rows[i][1].extend(notes)
    return rows


def _occurrences(labels) -> list[tuple[str, int]]:
    seen: collections.Counter = collections.Counter()
    out = []
    for lab in labels:
        out.append((lab, seen[lab]))
        seen[lab] += 1
    return out


def soft(gt_parts: list, pred_parts: list, pairs: list[tuple[str | None, str | None]]) -> dict | None:
    """pairs: the voices' measure alignment, (GT label, prediction label) in order. None if the GT
    has no piano."""
    if not gt_parts:
        return None
    g_rows, p_rows = _measures(gt_parts), _measures(pred_parts) if pred_parts else []
    g_at = dict(zip(_occurrences(l for l, _ in g_rows), (n for _, n in g_rows)))
    p_at = dict(zip(_occurrences(l for l, _ in p_rows), (n for _, n in p_rows)))
    gl, pl = collections.Counter(), collections.Counter()
    c = collections.Counter()
    seen_g = set()
    for g, p in pairs:
        gk = (g, gl[g]) if g is not None else None
        pk = (p, pl[p]) if p is not None else None
        if g is not None:
            gl[g] += 1
        if p is not None:
            pl[p] += 1
        if gk is None or gk not in g_at:
            continue
        seen_g.add(gk)
        gn, pn = g_at[gk], p_at.get(pk, []) if pk else []
        _measure(gn, pn, c)
    for gk, gn in g_at.items():  # GT measures the voices' alignment did not reach
        if gk not in seen_g:
            _measure(gn, [], c)
    def ratio(a, b):
        return round(a / b, 4) if b else None
    prec, rec = ratio(c["matched"], c["pred_notes"]), ratio(c["matched"], c["gt_notes"])
    return {"piano_read": bool(pred_parts),
            "coverage": ratio(c["covered"], c["measures"]),
            "plausible": ratio(c["plausible"], c["measures"]),
            "note_f1": round(2 * prec * rec / (prec + rec), 4) if prec and rec else 0.0,
            "counts": dict(c)}


def _measure(gn: list, pn: list, c: collections.Counter) -> None:
    c["gt_notes"] += len(gn)
    c["pred_notes"] += len(pn)
    if not gn:
        return
    c["measures"] += 1
    if not pn:
        return
    c["covered"] += 1
    gs, ps = {m % 12 for _, m in gn}, {m % 12 for _, m in pn}
    if len(gs & ps) / len(ps) >= PLAUSIBLE_PRECISION and len(gs & ps) / len(gs) >= PLAUSIBLE_RECALL:
        c["plausible"] += 1
    free = list(pn)
    for on, m in sorted(gn):
        hit = next((x for x in free if x[1] % 12 == m % 12 and abs(x[0] - on) <= ONSET_TOLERANCE), None)
        if hit is not None:
            free.remove(hit)
            c["matched"] += 1


# ---------------------------------------------------------------- reading: homr's piano into the output
#
# Terra reads the sung parts only. homr reads every staff of a system and groups a braced pair of
# staves into one part named "Piano" (Brahms 35 of 36 systems, The Rose 12 of 12; other pieces at
# most 5 % of their systems, closed scores and stray braces). The piano of the output is homr's,
# measure by measure, where the piece has one: the lowest two-staff part of a system, under at least
# one other part, in at least half of the systems.

PIANO_ID, PIANO_NAME, MIN_SHARE = "P-piano", "Piano", 0.5


def homr_piano(xml_text: str):
    """The <measure> elements of homr's piano part in one system, or None."""
    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    parts = root.findall("part")
    if len(parts) < 2:
        return None
    last = parts[-1]
    st = last.find("measure/attributes/staves")
    if st is None or (st.text or "").strip() != "2":
        return None
    return last.findall("measure")


def _rest_measure(ET, divisions: int, quarters: float):
    m = ET.Element("measure")
    d = max(1, round(divisions * quarters))
    for staff in ("1", "2"):
        if staff == "2":
            b = ET.SubElement(m, "backup"); ET.SubElement(b, "duration").text = str(d)
        n = ET.SubElement(m, "note")
        ET.SubElement(n, "rest", measure="yes")
        ET.SubElement(n, "duration").text = str(d)
        ET.SubElement(n, "voice").text = "1" if staff == "1" else "5"
        ET.SubElement(n, "staff").text = staff
    return m


def add_from_homr(xml_text: str, systems: list[tuple[list[str], str | None]]) -> tuple[str, dict]:
    """systems: per system, in order, (the measure numbers it was read with, homr's MusicXML of it
    or None). Returns the score with a part "Piano" after the sung parts, its measures index-aligned
    with the first part (so unfolding repeats carries it along), and a report. The score comes back
    unchanged when the piece has no piano."""
    import copy
    import xml.etree.ElementTree as ET

    rep = {"systems": len(systems), "with_piano": 0, "measures": 0, "measures_read": 0, "count_mismatch": []}
    by_label: dict[str, object] = {}
    readable = 0
    for labels, xml in systems:
        if xml is None:
            continue
        readable += 1
        ms = homr_piano(xml)
        if ms is None:
            continue
        rep["with_piano"] += 1
        if len(ms) != len(labels):  # homr missed or added a barline: this system's piano is left out
            rep["count_mismatch"].append(labels[0] if labels else "?")
            continue
        for lab, m in zip(labels, ms):
            by_label.setdefault(lab, m)
    rep["added"] = bool(readable and rep["with_piano"] >= MIN_SHARE * readable)
    if not rep["added"]:
        return xml_text, rep

    root = ET.fromstring(xml_text)
    parts = root.findall("part")
    plist = root.find("part-list")
    if not parts or plist is None:
        rep["added"] = False
        return xml_text, rep
    sp = ET.SubElement(plist, "score-part", id=PIANO_ID)
    ET.SubElement(sp, "part-name").text = PIANO_NAME
    part = ET.SubElement(root, "part", id=PIANO_ID)
    divisions, quarters, first, state = 1, 4.0, True, {}
    for vm in parts[0].findall("measure"):
        a = vm.find("attributes")
        if a is not None and a.find("time") is not None:
            t = a.find("time")
            try:
                quarters = int(t.findtext("beats")) * 4 / int(t.findtext("beat-type"))
            except (TypeError, ValueError):
                pass
        lab = vm.get("number") or ""
        src = by_label.get(lab)
        rep["measures"] += 1
        if src is not None:
            m = copy.deepcopy(src)
            for el in list(m):
                if el.tag in ("print", "barline"):
                    m.remove(el)
            d = m.find("attributes/divisions")
            if d is not None:
                divisions = int(d.text)
            a = m.find("attributes")
            if a is not None and not first:  # each system of homr restates key, time, clefs: keep changes only
                for el in list(a):
                    k = el.tag + ":" + el.get("number", "")
                    v = ET.tostring(el)
                    if el.tag in ("staves", "part-symbol") or state.get(k) == v:
                        a.remove(el)
                    state[k] = v
                if not len(a):
                    m.remove(a)
            elif a is not None:
                state.update({el.tag + ":" + el.get("number", ""): ET.tostring(el) for el in a})
            rep["measures_read"] += 1
        else:
            m = _rest_measure(ET, divisions, quarters)
        m.attrib.clear()
        m.set("number", lab)
        if vm.get("implicit"):
            m.set("implicit", vm.get("implicit"))
        if first:  # the part's opening attributes: divisions, key, time, two staves, clefs
            a = m.find("attributes")
            if a is None:
                a = ET.Element("attributes"); m.insert(0, a)
            va = vm.find("attributes")
            want = [("divisions", lambda: _text(ET, "divisions", str(divisions)))]
            for tag in ("key", "time"):
                if a.find(tag) is None and va is not None and va.find(tag) is not None:
                    want.append((tag, lambda tag=tag: copy.deepcopy(va.find(tag))))
            want += [("staves", lambda: _text(ET, "staves", "2"))]
            for tag, make in want:
                if a.find(tag) is None:
                    a.append(make())
            if a.find("clef") is None:
                for num, sign, line in (("1", "G", "2"), ("2", "F", "4")):
                    c = ET.SubElement(a, "clef", number=num)
                    ET.SubElement(c, "sign").text = sign; ET.SubElement(c, "line").text = line
            order = ("divisions", "key", "time", "staves", "part-symbol", "clef")
            kids = sorted(list(a), key=lambda e: order.index(e.tag) if e.tag in order else len(order))
            for e in list(a):
                a.remove(e)
            a.extend(kids)
            state.update({el.tag + ":" + el.get("number", ""): ET.tostring(el) for el in a})
            first = False
        for b in vm.findall("barline"):  # repeat signs as in the sung parts (shown; unfolding reads part 1)
            m.append(copy.deepcopy(b))
        part.append(m)
    head = xml_text[: xml_text.find("<score-partwise")] if "<score-partwise" in xml_text else '<?xml version="1.0" encoding="UTF-8"?>\n'
    return head + ET.tostring(root, encoding="unicode"), rep


def _text(ET, tag: str, text: str):
    e = ET.Element(tag); e.text = text
    return e
