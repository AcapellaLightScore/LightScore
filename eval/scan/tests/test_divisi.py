from fractions import Fraction as F

from scaneval import divisi, events, scoretext


def _score(text):
    return scoretext.parse("PARTS: S=Soprano; A=Alto\n" + text)[0]


def _line(ev, name):
    part = next(p for p in ev.parts if p.name == name)
    return [[(n.spelling, n.duration) for n in m.notes] for m in part.measures]


def test_part_without_divided_notes_gets_no_extra_line():
    s = _score("m1 time=4/4 | S: C5/1 | A: E4/1\n")
    assert divisi.needs(s) == {}
    out, layout = divisi.split(s)
    assert [p.partName for p in out.parts] == ["Soprano", "Alto"] and layout == [(0, 0), (1, 0)]


def test_chord_and_second_voice_go_to_an_extra_line_that_otherwise_repeats_the_part():
    s = _score('m1 time=4/4 | S: C5/2"la" [B4 D5]/2"lu" | A: E4/1\n'
               'm2 | S: D5/2. r/4 & A4/4 B4/4 B4/2 | A: E4/1\n')
    assert divisi.needs(s) == {0: 1}
    out, layout = divisi.split(s)
    ev = events.extract(out)
    assert [p.name for p in ev.parts] == ["Soprano 1", "Soprano", "Alto"] and layout == [(0, 1), (0, 0), (1, 0)]
    assert _line(ev, "Soprano 1") == [[("C5", F(2)), ("D5", F(2))], [("D5", F(3)), ("", F(1))]]
    assert _line(ev, "Soprano") == [[("C5", F(2)), ("B4", F(2))], [("A4", F(1)), ("B4", F(1)), ("B4", F(2))]]
    lyr = [n.lyric for m in next(p for p in ev.parts if p.name == "Soprano").measures for n in m.notes]
    assert lyr[:2] == ["la", "lu"]


def test_three_notes_give_two_extra_lines_and_two_notes_leave_the_middle_on_the_part():
    s = _score("m1 time=4/4 | S: [G4 B4 D5]/2 [A4 C5]/2 | A: E4/1\n")
    out, _ = divisi.split(s)
    ev = events.extract(out)
    assert [p.name for p in ev.parts] == ["Soprano 1", "Soprano 2", "Soprano", "Alto"]
    assert _line(ev, "Soprano 1") == [[("D5", F(2)), ("C5", F(2))]]
    assert _line(ev, "Soprano 2") == [[("B4", F(2)), ("A4", F(2))]]
    assert _line(ev, "Soprano") == [[("G4", F(2)), ("A4", F(2))]]


def test_a_part_can_be_given_a_line_it_does_not_need():
    s = _score("m1 time=4/4 | S: C5/1 | A: E4/1\n")
    out, layout = divisi.split(s, {1: 1})
    ev = events.extract(out)
    assert [p.name for p in ev.parts] == ["Soprano", "Alto 1", "Alto"]
    assert _line(ev, "Alto 1") == _line(ev, "Alto") == [[("E4", F(4))]]


def test_crossing_voices_stay_on_their_lines_by_stem_direction():
    # the first voice (stems up) dips below the second in measure 2: it still is line 1
    s = _score("m1 time=4/4 | S: D5/1 & A4/1 | A: E4/1\nm2 | S: G4/1 & B4/1 | A: E4/1\n")
    ev = events.extract(divisi.split(s)[0])
    assert _line(ev, "Soprano 1") == [[("D5", F(4))], [("G4", F(4))]]
    assert _line(ev, "Soprano") == [[("A4", F(4))], [("B4", F(4))]]


def test_stems_decide_not_the_order_of_the_voices_in_the_file(tmp_path):
    s = _score("m1 time=4/4 | S: D5/1 & A4/1 | A: E4/1\n")
    m = s.parts[0].getElementsByClass("Measure")[0]
    for v, d in zip(m.voices, ("down", "up")):  # as in some exports: the lower voice first, stems say so
        for n in v.notes:
            n.stemDirection = d
    ev = events.extract(divisi.split(s)[0])
    assert _line(ev, "Soprano 1") == [[("A4", F(4))]] and _line(ev, "Soprano") == [[("D5", F(4))]]
    assert "A4/1 & D5/1" in scoretext.from_score(s)  # written with the stems-up voice first


def test_a_voice_written_in_two_pieces_is_one_voice():
    # the lower voice continues after a rest as a third voice: still only two lines
    s = _score("m1 time=4/4 | S: C5/1 & A4/2 r/2 & r/2 A4/2 | A: E4/1\n")
    m = s.parts[0].getElementsByClass("Measure")[0]
    for v, d in zip(m.voices, ("up", "down", "down")):
        for n in v.notes:
            n.stemDirection = d
    assert divisi.needs(s) == {0: 1}
    ev = events.extract(divisi.split(s)[0])
    assert _line(ev, "Soprano") == [[("A4", F(2)), ("A4", F(2))]] and _line(ev, "Soprano 1") == [[("C5", F(4))]]


def test_closed_score_voices_keep_their_own_rests():
    """S and A on one staff are different singers: where the alto rests, its line rests (own_rests),
    instead of taking the soprano's notes as a divided voice would (the divisi convention)."""
    import music21 as m21
    from scaneval import divisi
    m = m21.stream.Measure(number=1)
    m.insert(0, m21.meter.TimeSignature("2/4"))
    up, down = m21.stream.Voice(id="1"), m21.stream.Voice(id="2")
    for p in ("C5", "D5"):
        n = m21.note.Note(p, quarterLength=1); n.stemDirection = "up"; up.append(n)
    a = m21.note.Note("A4", quarterLength=1); a.stemDirection = "down"
    down.append(a); down.append(m21.note.Rest(quarterLength=1))
    m.insert(0, up); m.insert(0, down)
    part = m21.stream.Part([m]); part.partName = "Soprano Alto"
    s = m21.stream.Score([part])

    def lines(own):
        out, lay = divisi.split(s, own_rests=own)
        return {pn.partName: [("r" if e.isRest else e.nameWithOctave) for e in pn.recurse().notesAndRests] for pn in out.parts}
    assert lines(False)["Soprano Alto"] == ["A4", "D5"]  # divisi: the lower line follows the upper in its rest
    assert lines(True)["Soprano Alto"] == ["A4", "r"]    # closed score: the alto rests
    assert lines(True)["Soprano Alto 1"] == ["C5", "D5"]
