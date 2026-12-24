"""Percussion standard, PercText, writer, soft score (no model)."""
from fractions import Fraction as F

from scaneval import percussion as P


def test_classes_from_instrument_name_and_print():
    assert P.classify("A4", False, 41) == "tom_low" and P.classify("C5", True, 37) == "rim"  # GM keys first
    assert P.classify("E4", False, 39, "Hand Clap") == "clap"
    assert P.classify("B4", True, None, "Hand Clap") == "clap"            # a one-line clap staff
    assert P.classify("F4", False, None, "Stomp") == "stomp"
    assert P.classify("F4", False, None, "Clap/Stomp") == "stomp" and P.classify("E5", True, None, "Clap/Stomp") == "clap"
    assert P.classify("F4", False) == "kick" and P.classify("C5", False) == "snare" and P.classify("G5", True) == "hihat"
    assert P.classify("D4", True) == "hihat_pedal" and P.classify("F5", False) == "tom_high"
    assert P.is_body("Hand Clap") and P.is_body("Stampfen") and not P.is_body("VP") and not P.is_body("Vocal Percussion")


def test_perctext_cells():
    v = P.parse_cell(" F4/8 [F4 G5x]/8 r/4 C5/2 & D4x/4 r/4 D4x/2")
    assert [(e.onset, e.dur, e.hits) for e in v[0]] == [
        (F(0), F(1, 2), [("F4", False)]), (F(1, 2), F(1, 2), [("F4", False), ("G5", True)]),
        (F(1), F(1), []), (F(2), F(2), [("C5", False)])]
    assert len(v) == 2 and v[1][0].hits == [("D4", True)] and v[1][2].onset == 2
    t = P.parse_text("```perc\nm3 | VP: R | CL: B4x/4 r/4\nm4 | VP: F4/2 F4/2\n```", ["VP", "CL"])
    assert t["VP"]["3"] == [[]] and t["CL"]["3"][0][0].hits == [("B4", True)] and len(t["VP"]["4"][0]) == 2


VOICES = ('<?xml version="1.0" encoding="UTF-8"?>\n<score-partwise version="4.0"><part-list><score-part id="S">'
          '<part-name>Soprano</part-name></score-part></part-list><part id="S">'
          '<measure number="1"><attributes><divisions>1</divisions><time><beats>2</beats><beat-type>4</beat-type></time>'
          '</attributes><note><pitch><step>C</step><octave>5</octave></pitch><duration>2</duration><voice>1</voice>'
          '<type>half</type></note></measure><measure number="2"><note><pitch><step>D</step><octave>5</octave></pitch>'
          '<duration>2</duration><voice>1</voice><type>half</type></note></measure></part></score-partwise>')


def test_writer_puts_hits_in_the_standard_and_scores_them():
    vp = P.parse_text("m1 | VP: [F4 G5x]/8 G5x/8 C5/4\nm2 | VP: R", ["VP"])["VP"]
    cl = P.parse_text("m1 | CL: r/4 B4x/4\nm2 | CL: B4x/4 B4x/4", ["CL"])["CL"]
    out, rep = P.add_parts(VOICES, [("VP", "vp", vp), ("Hand Clap", "body", cl)])
    assert rep["parts"] == ["Vocal Percussion", "Body Percussion"] and rep["classes"] == {"clap": 3, "kick": 1, "hihat": 2, "snare": 1}
    tr = P.tracks(out)
    m1 = [(h.onset, h.place, h.x, h.cls) for h in tr["vp"][0][0]]
    assert m1 == [(0, "F4", False, "kick"), (0, "G5", True, "hihat"), (F(1, 2), "G5", True, "hihat"), (1, "C5", False, "snare")]
    assert [(h.place, h.x, h.cls) for h in tr["body"][0][1]] == [("E5", True, "clap")] * 2  # the clap's place
    assert "<midi-unpitched>40</midi-unpitched>" in out  # GM 39, counted from 1
    s = P.soft(out, out, [("1", "1"), ("2", "2")])
    assert s["vp"]["class_f1"] == 1.0 and s["body"]["hit_f1"] == 1.0
    none = P.soft(out, VOICES, [("1", "1"), ("2", "2")])["vp"]  # a reading without percussion
    assert none["read"] is False and none["hit_f1"] == 0.0 and none["counts"]["gt"] == 4


def test_percussion_is_kept_out_of_the_voices_and_the_sung_text():
    import xml.etree.ElementTree as ET
    from scaneval import sung
    vp = P.parse_text("m1 | VP: F4/4 F4/4\nm2 | VP: F4/2", ["VP"])["VP"]
    out, _ = P.add_parts(VOICES.replace("<type>half</type></note>", '<type>half</type><lyric><syllabic>single</syllabic><text>la</text></lyric></note>', 1), [("VP", "vp", vp)])
    text, rep = sung.sing(out)
    root = ET.fromstring(text)
    assert not root.find("part[@id='P-vp']").findall(".//lyric") and root.find("part[@id='P-vp']") is not None
