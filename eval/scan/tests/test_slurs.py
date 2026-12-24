"""Slurs from homr's log on the notes of the reading (scaneval.slurs). Synthetic notes only."""
import xml.etree.ElementTree as ET
from fractions import Fraction as F

import music21 as m21
import pytest

from scaneval import scoretext, slurs, sung, unfold
from scaneval.runners import harness


def log(*staves: str) -> str:
    """"C4/4( D4/4 E4/8) | r/2 & ..." -> homr's log; "(" starts, ")" ends a slur, "C4.E4/2" is a chord."""
    def token(t: str) -> list[str]:
        if t == "|":
            return ["barline . . . . ."]
        mark = {"(": "slurStart", ")": "slurStop", ")(": "slurStart_slurStop"}
        heads, dur = t.split("/")
        d = dur.rstrip("()")
        out = []
        for h in heads.split("."):
            p = h.rstrip("()")
            m = mark.get(h[len(p):] or dur[len(d):], "_")
            out += ["chord . . . . ."] if out else []
            out.append(f"rest_{d} _ _ _ _ upper" if p == "r" else f"note_{d} {p} _ _ {m} upper")
        return out
    body = "], [".join(", ".join(["clef_G2 _ _ _ _ upper"] + [x for t in s.split() for x in token(t)]
                                 + ["newline . . . . ."]) for s in staves)
    return f"Writing XML [[{body}]]\n"


def found(units, logs, parts=("S",)):
    got, rep = slurs.find([(f"p1s{i + 1}", t) for i, t in enumerate(units)],
                          {f"p1s{i + 1}": x for i, x in enumerate(logs)}, list(parts))
    return [(s.part, s.first.line, s.first.onset, s.last.line, s.last.onset) for s in got], rep


def test_a_slur_joins_syllables_and_a_tie_is_left_out():
    got, rep = found(['m1 | S: C4/4"One" D4/4"two" E4/2~"three"\nm2 | S: E4/2 r/2'],
                     [log("C4/4( D4/4) E4/2( | E4/2) r/2")])
    assert got == [("S", 0, 0, 0, 1)]
    assert rep["ties"] == 1


def test_the_reading_decides_what_is_a_tie():
    # homr is a step off on the second note: still the tie the reading has
    got, _ = found(['m1 | S: C4/2~"ah" C4/2'], [log("C4/2( D4/2)")])
    assert got == []


def test_tie_and_slur_begin_on_one_head():
    # homr marks the head once: the tie takes the start, the slur's end is left over
    got, _ = found(['m1 | S: E4/4"a-" E4/2~"men" E4/4\nm2 | S: D4/4 C4/4 r/2'],
                   [log("E4/4 E4/2( E4/4) | D4/4 C4/4) r/2")])
    assert got == [("S", 0, 1, 1, 1)]


def test_slur_ends_on_a_tied_note():
    got, _ = found(['m1 | S: F4/4"ah" E4/4 D4/2~\nm2 | S: D4/2 r/2'], [log("F4/4( E4/4 D4/2( | D4/2) r/2")])
    assert got == [("S", 0, 0, 1, 0)]


def test_over_the_end_of_a_system_but_not_over_a_rest():
    text = ['m1 | S: C4/2"a" D4/2"b"', 'm2 | S: E4/2"c" F4/2"d"']
    assert found(text, [log("C4/2 D4/2("), log("E4/2) F4/2")])[0] == [("S", 0, 2, 1, 0)]
    text = ['m1 | S: D4/2"b" r/2', 'm2 | S: E4/2"c" F4/2"d"']
    assert found(text, [log("D4/2( r/2"), log("E4/2) F4/2")])[0] == []
    # and never into the system after the next
    text = ['m1 | S: C4/1"a"', 'm2 | S: D4/1"b"', 'm3 | S: E4/1"c"']
    assert found(text, [log("C4/1("), log("D4/1"), log("E4/1)")])[0] == []


def test_a_missed_barline_and_a_missed_note_do_not_shift_the_slurs():
    got, _ = found(['m1 | S: C4/4"a" D4/4"b" E4/4"c" F4/4"d"\nm2 | S: G4/4"e" A4/4"f" B4/4"g" C5/4"h"'],
                   [log("C4/4 D4/4 F4/4 G4/4 A4/4( B4/4) C5/4")])
    assert got == [("S", 1, 1, 1, 2)]


def test_a_staff_that_was_read_as_something_else_gives_none():
    got, rep = found(['m1 | S: C4/4"a" C4/4"b" C4/4"c" C4/4"d"'], [log("A4/8( F4/8) A4/8 F4/8 B4/2")])
    assert got == [] and rep["staves_unlike"] == 1


def test_two_parts_on_one_staff():
    got, _ = found(['m1 | S: E4/2"a" F4/2 | A: C4/2"a" D4/2'], [log("C4(.E4(/2 D4).F4)/2")], ("S", "A"))
    assert got == [("S", 0, 0, 0, 2), ("A", 0, 0, 0, 2)]


def test_heads_of_a_chord_go_with_the_nearest():
    a, starts, stops = slurs.arcs(slurs.staff_notes(slurs.homr.parse_tokens(log("C4(.G4(/2 D4).A4)/2"))[0]))
    n = slurs.arbiter._num
    assert {(x[1], y[1]) for x, y in a} == {(n("C", 4), n("D", 4)), (n("G", 4), n("A", 4))}
    assert not starts and not stops


def _xml(tmp_path, text):
    scoretext.to_musicxml(text, tmp_path / "a.musicxml", pitch_mode="written")
    return (tmp_path / "a.musicxml").read_text()


def _marks(xml):
    return [[(m.get("number"), n.findtext("pitch/step"), s.get("type")) for m in p.findall("measure")
             for n in m.findall("note") for s in n.findall("notations/slur")] for p in ET.fromstring(xml).findall("part")]


HEAD = "PARTS: S=Soprano; A=Alto\n"


def test_written_into_the_musicxml_and_nothing_else_changes(tmp_path):
    xml = _xml(tmp_path, HEAD + 'm1 time=4/4 | S: C4/4"a" D4/4"b" E4/2"c" | A: R')
    s = slurs.Slur("S", slurs.Spot(0, F(0), 28), slurs.Spot(0, F(1), 29))
    missing = slurs.Slur("S", slurs.Spot(0, F(0), 35), slurs.Spot(0, F(1), 29))
    out, n = slurs.add(xml, [s, missing], ["S", "A"])
    assert n == 1
    assert _marks(out) == [[("1", "C", "start"), ("1", "D", "stop")], []]
    root = ET.fromstring(out)
    for note in root.iter("note"):
        for box in note.findall("notations"):
            for x in box.findall("slur"):
                box.remove(x)
            if not len(box):
                note.remove(box)
    assert [ET.tostring(x).split() for x in root.iter("note")] == [ET.tostring(x).split() for x in ET.fromstring(xml).iter("note")]


def test_overlapping_slurs_get_different_numbers(tmp_path):
    xml = _xml(tmp_path, HEAD + 'm1 time=4/4 | S: C4/4"a" D4/4"b" E4/4"c" F4/4"d" | A: R')
    spot = lambda t: slurs.Spot(0, F(t), 28 + t)
    out, _ = slurs.add(xml, [slurs.Slur("S", spot(0), spot(3)), slurs.Slur("S", spot(1), spot(2))], ["S", "A"])
    types = [s.get("type") + s.get("number") for s in ET.fromstring(out).iter("slur")]
    assert types == ["start1", "start2", "stop2", "stop1"]


def _job(tmp_path, final, logs):
    (tmp_path / "homr").mkdir()
    for k, v in logs.items():
        (tmp_path / "homr" / f"{k}.homr.log").write_text(v)
    notes = []
    rep = harness.write_outputs(tmp_path, final, [("p1s1", final.split("\n", 1)[1])], [], True, notes)
    return rep, notes


def test_the_output_files_carry_them_also_on_divided_lines(tmp_path):
    rep, notes = _job(tmp_path, 'PARTS: S=Soprano\nm1 time=4/4 | S: [C4 E4]/2"a" [D4 F4]/2"b"\nm2 | S: G4/1"c"',
                      {"p1s1": log("C4.E4(/2 D4.F4)/2 | G4/1")})
    assert rep["slurs"]["written"] == 1 and "slurs from the second reading: 1" in notes
    assert _marks((tmp_path / "prediction.musicxml").read_text()) == [[("1", "C", "start"), ("1", "D", "stop")]]
    split = _marks((tmp_path / "prediction.split.musicxml").read_text())
    assert sorted(split) == [[], [("1", "E", "start"), ("1", "F", "stop")]]
    assert sum(map(len, _marks((tmp_path / "prediction.sung.musicxml").read_text()))) == 2


def test_switched_off(tmp_path, monkeypatch):
    monkeypatch.setenv("HARNESS_SLURS", "0")
    rep, _ = _job(tmp_path, 'PARTS: S=Soprano\nm1 time=4/4 | S: C4/2"a" D4/2"b"', {"p1s1": log("C4/2( D4/2)")})
    assert rep["slurs"] is None and "<slur" not in (tmp_path / "prediction.musicxml").read_text()


def test_half_a_slur_does_not_survive_a_jump(tmp_path):
    xml = _xml(tmp_path, HEAD + 'm1 time=4/4 repeat-start | S: C4/1"a" | A: R\nm2 repeat-end | S: D4/1"b" | A: R\nm3 | S: E4/1"c" | A: R')
    out, _ = slurs.add(xml, [slurs.Slur("S", slurs.Spot(1, F(0), 29), slurs.Spot(2, F(0), 30))], ["S", "A"])
    root = ET.fromstring(out)
    unfold.unfold(root)
    got = [(m.get("number"), s.get("type")) for m in root.find("part") for s in m.iter("slur")]
    assert got == [("4", "start"), ("5", "stop")]  # the pass that goes back has no curve into nowhere


def test_a_slur_for_some_verses_stays_with_the_verses_that_hold(tmp_path):
    # verse 1 sings two syllables under the printed slur, verse 2 holds one (hymns print it dashed)
    xml = _xml(tmp_path, HEAD + 'm1 time=4/4 repeat-start | S: C4/2"In""What" D4/2"the" | A: R\n'
                                'm2 repeat-end | S: E4/2"bleak""can" F4/2"mid""I" | A: R')
    both = [slurs.Slur("S", slurs.Spot(i, F(0), 28 + 2 * i), slurs.Spot(i, F(2), 29 + 2 * i)) for i in (0, 1)]
    out, _ = slurs.add(xml, both, ["S", "A"])
    root = ET.fromstring(out)
    unfold.unfold(root)
    got = [(m.get("number"), s.get("type")) for m in root.find("part") for s in m.iter("slur")]
    # m1 only in the second pass (sung as m3); m2 joins two syllables in every verse and stays
    assert got == [("2", "start"), ("2", "stop"), ("3", "start"), ("3", "stop"), ("4", "start"), ("4", "stop")]
    assert "some-verses" not in ET.tostring(root, encoding="unicode")


def test_a_guessed_vocable_is_held_only_under_the_slur(tmp_path):
    text = 'm1 time=4/4 | S: C4/4"doo" C4/4"doo" C4/4"doo" r/4 | A: R\nm2 | S: C4/4 D4/4 E4/4 F4/4 | A: R'
    xml = _xml(tmp_path, HEAD + text)
    out, _ = slurs.add(xml, [slurs.Slur("S", slurs.Spot(1, F(0), 28), slurs.Spot(1, F(1), 29))], ["S", "A"])
    m2 = ET.fromstring(sung.sing(out)[0]).find("part").findall("measure")[1]
    assert [n.findtext("lyric/text") for n in m2.findall("note")] == ["doo", None, "doo", "doo"]


def test_measured_against_a_reference(tmp_path):
    xml = _xml(tmp_path, HEAD + 'm1 time=4/4 | S: C4/4"a" D4/4"b" E4/4"c" F4/4 | A: R')
    spot = lambda t: slurs.Spot(0, F(t), 28 + t)
    ref, _ = slurs.add(xml, [slurs.Slur("S", spot(0), spot(1)), slurs.Slur("S", spot(2), spot(3))], ["S", "A"])
    mine, _ = slurs.add(xml, [slurs.Slur("S", spot(0), spot(1)), slurs.Slur("S", spot(1), spot(3))], ["S", "A"])
    a, b = (m21.converter.parseData(x, format="musicxml") for x in (ref, mine))
    assert slurs.soft(a, b) == {"gt": 2, "read": 2, "right": 1, "several_gt": 1, "several_right": 1}
