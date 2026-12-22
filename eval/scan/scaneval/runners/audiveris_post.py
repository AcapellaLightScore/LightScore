"""Deterministic post-processing of Audiveris MusicXML. Uses only the
prediction itself, never the ground truth.

merge_fragmented_parts
    Audiveris collates parts across systems by their (OCR-read) names. When
    later systems use abbreviations ("T.", "Bar.") or OCR misreads ("Sl" for
    "S1"), every system gets new parts and a 4-voice choir becomes 15 parts.
    Audiveris marks staves absent from a system with
    <staff-details print-object="no"> at the system start. We rebuild N parts
    (N = max staves present in any system) by assigning, per system, the
    present staves top-to-bottom to slots 1..N. Systems with fewer staves are
    aligned to slots by clef (order-preserving).

fix_tenor_clef
    Choral convention: a tenor part written in a G clef sounds an octave lower
    (treble-8). Audiveris often misses the small "8" and exports a plain G
    clef. For parts whose name looks like a tenor, add clef-octave-change -1.
"""

from __future__ import annotations

import copy
import re
from xml.etree import ElementTree as ET

# ------------------------------------------------------------------ helpers


def _measures(part: ET.Element) -> list[ET.Element]:
    return part.findall("measure")


def _is_system_start(m: ET.Element | None, idx: int) -> bool:
    if m is None:
        return False
    if idx == 0:
        return True
    pr = m.find("print")
    return pr is not None and (pr.get("new-system") == "yes" or pr.get("new-page") == "yes")


def _absent(m: ET.Element | None) -> bool:
    if m is None:
        return True
    for sd in m.iter("staff-details"):
        if sd.get("print-object") == "no":
            return True
    return False


def _clef_sig(el: ET.Element | None) -> str:
    if el is None:
        return "?"
    sign = el.findtext("sign", "?")
    oc = el.findtext("clef-octave-change", "0")
    return f"{sign}{oc}"


class _State:
    """Running attribute state of a source part (divisions, key, time, clef)."""

    def __init__(self):
        self.attrs: dict[str, ET.Element] = {}

    def update(self, m: ET.Element | None) -> None:
        if m is None:
            return
        for at in m.findall("attributes"):
            for child in at:
                if child.tag in ("divisions", "key", "time", "clef", "staves", "transpose"):
                    self.attrs[child.tag] = copy.deepcopy(child)


ATTR_ORDER = ["divisions", "key", "time", "staves", "clef", "transpose"]


def _with_state(m: ET.Element, state: _State) -> ET.Element:
    """Copy of measure m whose first <attributes> restates the source part's full
    running state, so it stays correct when moved into another part."""
    m2 = copy.deepcopy(m)
    at = m2.find("attributes")
    if at is None:
        at = ET.Element("attributes")
        # attributes must come after <print>, before notes
        pos = 1 if m2.find("print") is not None and list(m2)[0].tag == "print" else 0
        m2.insert(pos, at)
    present = {c.tag for c in at}
    for tag in ATTR_ORDER:
        if tag in state.attrs and tag not in present:
            at.append(copy.deepcopy(state.attrs[tag]))
    # restore schema order
    kids = sorted(list(at), key=lambda c: ATTR_ORDER.index(c.tag) if c.tag in ATTR_ORDER else 99)
    for c in list(at):
        at.remove(c)
    for c in kids:
        at.append(c)
    return m2


# ------------------------------------------------------------------ merge


def merge_fragmented_parts(xml: bytes) -> tuple[bytes, dict]:
    root = ET.fromstring(xml)
    parts = root.findall("part")
    if len(parts) <= 1:
        return xml, {"merged": False}
    raw = [_measures(p) for p in parts]
    # align by measure number, not index: fragments sometimes lack a measure
    order = [m.get("number") for m in max(raw, key=len)]
    mlists: list[list[ET.Element | None]] = []
    for ml in raw:
        by_num = {m.get("number"): m for m in ml}
        mlists.append([by_num.get(num) for num in order])
    n_meas = len(order)
    # system boundaries from the first part (all parts share layout)
    starts = [i for i in range(n_meas) if any(_is_system_start(ml[i], i) for ml in mlists)]
    systems = [(s, (starts[k + 1] if k + 1 < len(starts) else n_meas)) for k, s in enumerate(starts)]

    present: list[list[int]] = []
    for s, _ in systems:
        present.append([pi for pi, ml in enumerate(mlists) if not _absent(ml[s])])
    n_slots = max(len(p) for p in present)
    if n_slots == len(parts):
        return xml, {"merged": False, "parts": len(parts)}

    # clef of each source part at each system start (running state)
    states = [_State() for _ in parts]
    clef_at: dict[tuple[int, int], str] = {}
    for i in range(n_meas):
        for pi, ml in enumerate(mlists):
            states[pi].update(ml[i])
            if i in starts:
                clef_at[(pi, i)] = _clef_sig(states[pi].attrs.get("clef"))

    full = [k for k, p in enumerate(present) if len(p) == n_slots]
    slot_clef = []
    for slot in range(n_slots):
        clefs = [clef_at[(present[k][slot], systems[k][0])] for k in full]
        slot_clef.append(max(set(clefs), key=clefs.count) if clefs else "?")

    def assign(k: int) -> dict[int, int]:
        pres = present[k]
        if len(pres) == n_slots:
            return dict(enumerate(pres))
        # order-preserving alignment of present staves to slots maximizing clef matches
        s0 = systems[k][0]
        a, b = len(pres), n_slots
        best = [[-1.0] * (b + 1) for _ in range(a + 1)]
        back = [[None] * (b + 1) for _ in range(a + 1)]
        for j in range(b + 1):
            best[0][j] = 0.0
        for i in range(1, a + 1):
            for j in range(i, b + 1):
                skip = best[i][j - 1] if j - 1 >= i else -1.0
                take = best[i - 1][j - 1] + (1.0 if clef_at[(pres[i - 1], s0)] == slot_clef[j - 1] else 0.0)
                if take >= skip:
                    best[i][j], back[i][j] = take, "take"
                else:
                    best[i][j], back[i][j] = skip, "skip"
        mapping, i, j = {}, a, b
        while i > 0:
            if back[i][j] == "take":
                mapping[j - 1] = pres[i - 1]
                i, j = i - 1, j - 1
            else:
                j -= 1
        return mapping

    # names: from the first full system
    ref = present[full[0]] if full else present[0]
    plist = root.find("part-list")
    score_parts = {sp.get("id"): sp for sp in plist.findall("score-part")}
    new_ids = [f"P{k + 1}" for k in range(n_slots)]
    new_plist = ET.Element("part-list")
    for k in range(n_slots):
        src_id = parts[ref[k]].get("id") if k < len(ref) else None
        sp = copy.deepcopy(score_parts[src_id]) if src_id in score_parts else ET.Element("score-part")
        sp.set("id", new_ids[k])
        for el in sp.iter():
            if el.get("id") and el is not sp:
                el.set("id", f"{new_ids[k]}-{el.get('id')}")
        if sp.find("part-name") is None:
            ET.SubElement(sp, "part-name").text = f"Voice {k + 1}"
        new_plist.append(sp)

    new_parts = [ET.Element("part", id=new_ids[k]) for k in range(n_slots)]
    states = [_State() for _ in parts]
    sys_idx = 0
    mapping = assign(0)
    for i in range(n_meas):
        if sys_idx + 1 < len(systems) and i == systems[sys_idx + 1][0]:
            sys_idx += 1
            mapping = assign(sys_idx)
        for pi, ml in enumerate(mlists):
            states[pi].update(ml[i])
        is_start = i == systems[sys_idx][0]
        for slot in range(n_slots):
            src = mapping.get(slot)
            if src is not None and mlists[src][i] is None:
                src = None
            if src is None:
                # slot absent in this system: whole-measure rest (copy length from any present part)
                any_src = next((v for v in mapping.values() if mlists[v][i] is not None), None)
                if any_src is None:
                    any_src = next(pi for pi in range(len(parts)) if mlists[pi][i] is not None)
                m = ET.Element("measure", number=order[i] or str(i + 1))
                note = ET.SubElement(m, "note")
                ET.SubElement(note, "rest", measure="yes")
                durs = [int(x.findtext("duration", "0")) for x in mlists[any_src][i].findall("note")
                        if x.find("chord") is None and x.find("voice") is not None and x.findtext("voice") == "1"]
                ET.SubElement(note, "duration").text = str(sum(durs) or 1)
                new_parts[slot].append(_with_state(m, states[any_src]) if is_start else m)
                continue
            m = mlists[src][i]
            new_parts[slot].append(_with_state(m, states[src]) if is_start else copy.deepcopy(m))

    for p in parts:
        root.remove(p)
    root.remove(plist)
    # part-list must precede parts; keep everything else (work, identification, defaults...)
    idx = len([c for c in root if c.tag in ("work", "movement-number", "movement-title", "identification",
                                             "defaults", "credit")])
    root.insert(idx, new_plist)
    for p in new_parts:
        root.append(p)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True), {
        "merged": True, "parts_before": len(parts), "parts_after": n_slots, "systems": len(systems),
        "partial_systems": sum(1 for p in present if len(p) < n_slots),
    }


# ------------------------------------------------------------------ tenor clef

_TENOR = re.compile(r"^\s*(t|ten|tenor|tenore|ténor)\b|^\s*t\s*[\.\s]?\s*(1|2|i|ii|l)?\s*\.?\s*$", re.I)


def fix_tenor_clef(xml: bytes) -> tuple[bytes, dict]:
    """In tenor parts, treat a plain G clef as treble-8: add the octave change
    and move every note written under it down one octave (MusicXML stores
    written pitch explicitly, the clef alone does not change it)."""
    root = ET.fromstring(xml)
    names = {sp.get("id"): (sp.findtext("part-name") or "", sp.findtext("part-abbreviation") or "")
             for sp in root.iter("score-part")}
    fixed, notes_moved = [], 0
    for part in root.findall("part"):
        name, abbr = names.get(part.get("id"), ("", ""))
        if not (_TENOR.search(name) or _TENOR.search(abbr)):
            continue
        plain_g = False  # current clef is a G clef that we corrected
        touched = False
        for meas in part.findall("measure"):
            for el in meas:
                if el.tag == "attributes":
                    for clef in el.findall("clef"):
                        if clef.findtext("sign") == "G":
                            if clef.find("clef-octave-change") is None:
                                ET.SubElement(clef, "clef-octave-change").text = "-1"
                                plain_g, touched = True, True
                            else:
                                plain_g = False
                        else:
                            plain_g = False
                elif el.tag == "note" and plain_g:
                    pitch = el.find("pitch")
                    if pitch is not None and pitch.find("octave") is not None:
                        o = pitch.find("octave")
                        o.text = str(int(o.text) - 1)
                        notes_moved += 1
        if touched:
            fixed.append(name or abbr)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True), {
        "tenor_parts_fixed": fixed, "tenor_notes_moved": notes_moved}


POSTPROCESSORS = {"merge": merge_fragmented_parts, "tenorclef": fix_tenor_clef}
