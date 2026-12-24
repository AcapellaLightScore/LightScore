"""Piano parts: out of the note scoring, scored softly (scaneval.piano). Synthetic scores only."""
import music21 as m21

from scaneval import evaluate, piano


def _part(name, measures, inst=None):
    p = m21.stream.Part()
    p.partName = name
    if inst is not None:
        p.insert(0, inst)
    for i, notes in enumerate(measures, 1):
        m = m21.stream.Measure(number=i)
        if i == 1:
            m.insert(0, m21.meter.TimeSignature("4/4"))
        for x in notes:
            m.append(m21.chord.Chord(x.split("+"), quarterLength=1) if "+" in x else
                     m21.note.Rest(quarterLength=1) if x == "r" else m21.note.Note(x, quarterLength=1))
        p.append(m)
    return p


def _write(tmp_path, name, parts):
    s = m21.stream.Score()
    for p in parts:
        s.insert(0, p)
    out = tmp_path / f"{name}.musicxml"
    s.write("musicxml", out)
    return out


SOP = [["C5", "D5", "E5", "F5"], ["G5", "F5", "E5", "D5"]]
PNO = [["C3+E3+G3", "C3+E3+G3", "G2+B2+D3", "G2+B2+D3"], ["C3+E3+G3", "F3+A3+C4", "G2+B2+D3", "C3+E3+G3"]]


def test_piano_is_found_by_part_name_not_by_a_default_instrument():
    assert piano.is_piano(_part("Piano", [["C4"]]))
    assert piano.is_piano(_part("Pno.", [["C4"]]))
    assert piano.is_piano(_part("Klavier", [["C4"]]))
    assert not piano.is_piano(_part("Tenor 1", [["C4"]], m21.instrument.Piano()))  # MuseScore default instrument
    assert not piano.is_piano(_part("Soprano", [["C4"]]))


def test_piano_stays_out_of_the_note_scoring_and_is_scored_softly(tmp_path):
    gt = _write(tmp_path, "gt", [_part("Soprano", SOP), _part("Piano", PNO)])
    # voices perfect, no piano read: note accuracy untouched, piano coverage 0
    only_voices = _write(tmp_path, "v", [_part("Soprano", SOP)])
    r = evaluate.evaluate_files(gt, only_voices)
    assert r.summary()["note_accuracy"] == 1.0 and r.counts.gt_notes == 8
    assert r.piano["piano_read"] is False and r.piano["coverage"] == 0.0
    # piano read an octave lower and one chord a step off: still plausible, voices still perfect
    rough = [["C2+E2+G2", "C2+E2+G2", "G1+B1+D2", "G1+B1+D2"], ["C2+E2+G2", "F2+A2+C3", "A1+C2+E2", "C2+E2+G2"]]
    r = evaluate.evaluate_files(gt, _write(tmp_path, "p", [_part("Soprano", SOP), _part("Piano", rough)]))
    assert r.summary()["note_accuracy"] == 1.0
    assert r.piano["coverage"] == 1.0 and r.piano["plausible"] == 1.0
    assert 0.8 < r.piano["note_f1"] < 1.0
    # a piano part in the reading that the GT does not have is not counted as extra notes
    r = evaluate.evaluate_files(only_voices, _write(tmp_path, "q", [_part("Soprano", SOP), _part("Piano", PNO)]))
    assert r.summary()["note_accuracy"] == 1.0 and r.piano is None


def test_a_wrong_piano_measure_is_not_plausible(tmp_path):
    gt = _write(tmp_path, "gt", [_part("Soprano", SOP), _part("Piano", PNO)])
    off = [PNO[0], ["D3+F#3+A3", "D3+F#3+A3", "E3+G#3+B3", "E3+G#3+B3"]]
    r = evaluate.evaluate_files(gt, _write(tmp_path, "p", [_part("Soprano", SOP), _part("Piano", off)]))
    assert r.piano["plausible"] == 0.5


def _voice_score(repeat: bool = False) -> str:
    bar = '<barline location="right"><bar-style>light-heavy</bar-style><repeat direction="backward"/></barline>' if repeat else ""
    ms = "".join(
        f'<measure number="{n}">' + ('<attributes><divisions>1</divisions><key><fifths>0</fifths></key>'
                                      '<time><beats>2</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>' if n == 1 else "")
        + f'<note><pitch><step>C</step><octave>5</octave></pitch><duration>2</duration><voice>1</voice><type>half</type>'
          f'<lyric number="1"><syllabic>single</syllabic><text>la{n}</text></lyric></note>' + (bar if n == 2 else "") + "</measure>"
        for n in (1, 2, 3))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<score-partwise version="4.0"><part-list><score-part id="S">'
            '<part-name>Soprano</part-name></score-part></part-list><part id="S">' + ms + "</part></score-partwise>")


def _homr_system(n_measures: int, piano: bool = True) -> str:
    def meas(i, staves):
        a = ('<attributes><divisions>2</divisions><staves>2</staves><part-symbol>brace</part-symbol><clef number="1"><sign>G</sign>'
             '<line>2</line></clef><clef number="2"><sign>F</sign><line>4</line></clef></attributes>' if staves and i == 0 else "")
        notes = ('<note><pitch><step>E</step><octave>4</octave></pitch><duration>4</duration><voice>1</voice><staff>1</staff></note>'
                 '<backup><duration>4</duration></backup><note><pitch><step>C</step><octave>3</octave></pitch><duration>4</duration>'
                 '<voice>5</voice><staff>2</staff></note>') if staves else \
                '<note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><voice>1</voice></note>'
        return f'<measure number="{i + 1}"><print new-system="yes"/>{a}{notes}</measure>'
    parts = '<part id="P1">' + "".join(meas(i, False) for i in range(n_measures)) + "</part>"
    if piano:
        parts += '<part id="P2">' + "".join(meas(i, True) for i in range(n_measures)) + "</part>"
    return '<score-partwise><part-list/>' + parts + "</score-partwise>"


def test_homrs_piano_is_added_measure_by_measure():
    import xml.etree.ElementTree as ET
    from scaneval import piano
    # system 1: m1-2 with piano; system 2: m3, homr found an extra barline (2 measures): left out
    text, rep = piano.add_from_homr(_voice_score(), [(["1", "2"], _homr_system(2)), (["3"], _homr_system(2))])
    assert rep["added"] and rep["measures_read"] == 2 and rep["count_mismatch"] == ["3"]
    root = ET.fromstring(text)
    pp = root.find("part[@id='P-piano']")
    assert root.find("part-list/score-part[@id='P-piano']/part-name").text == "Piano"
    assert [m.get("number") for m in pp.findall("measure")] == ["1", "2", "3"]
    assert pp.find("measure/attributes/staves").text == "2" and pp.find("measure/attributes/time/beats").text == "2"
    assert not pp.findall(".//print")
    m3 = pp.findall("measure")[2]
    assert [n.find("rest").get("measure") for n in m3.findall("note")] == ["yes", "yes"]
    assert m3.find("note/duration").text == "4"  # 2/4 at homr's divisions 2


def test_no_piano_leaves_the_score_alone():
    from scaneval import piano
    src = _voice_score()
    # one system of three with a braced pair (a stray brace): below half, nothing added
    text, rep = piano.add_from_homr(src, [(["1"], _homr_system(1, False)), (["2"], _homr_system(1)), (["3"], _homr_system(1, False))])
    assert text == src and not rep["added"]


def test_sung_version_unfolds_the_piano_and_gives_it_no_text():
    import xml.etree.ElementTree as ET
    from scaneval import piano, sung
    text, _ = piano.add_from_homr(_voice_score(repeat=True), [(["1", "2", "3"], _homr_system(3))])
    out, rep = sung.sing(text)
    root = ET.fromstring(out)
    s, p = root.find("part[@id='S']"), root.find("part[@id='P-piano']")
    assert len(s.findall("measure")) == len(p.findall("measure")) == 5  # 1 2 1 2 3
    assert not p.findall(".//lyric") and s.findall(".//lyric")
