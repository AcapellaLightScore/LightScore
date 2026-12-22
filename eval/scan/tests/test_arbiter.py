from types import SimpleNamespace

import cv2
import numpy as np

from scaneval import arbiter, homr
from scaneval.homr import Event, Staff

LOG = ("noise\nWriting XML [[clef_G2 _ _ _ _ upper, keySignature_2 . . . . ., note_4 F4 # _ _ upper, chord . . . . ., "
       "note_4 A4 _ _ _ upper, note_16G D4 _ _ _ upper, rest_4 _ _ _ _ upper, barline . . . . ., note_2 B4 _ _ _ upper, "
       "newline . . . . ., clef_G2_8vb _ _ _ _ upper, note_2 C5 _ _ _ upper, barline . . . . ., rest_2 _ _ _ _ upper, "
       "newline . . . . .]]\nFinished")


def test_homr_log_becomes_staves_with_measures_chords_and_clefs():
    st = homr.parse_log(LOG)
    assert [s.clef for s in st] == ["treble", "treble8"]
    carried = homr.parse_log(LOG.replace("newline . . . . .]]", "newline . . . . ., rest_2 _ _ _ _ upper]]"))
    assert carried[2].clef == "treble8"  # no clef token: the clef of the staff above stays in effect
    listed = homr.parse_log(LOG.replace("upper, newline . . . . ., clef_G2_8vb", "upper, newline . . . . .], [clef_F4"))
    assert [s.clef for s in listed] == ["treble", "bass"]  # one bracketed list per staff
    m1 = st[0].measures[0]
    assert [(e.rest, e.dur) for e in m1] == [(False, "4"), (True, "4")]  # grace note dropped
    assert m1[0].pitches == [("F", 4, 1), ("A", 4, None)]
    assert m1[0].steps() == [3 + 28, 5 + 28]
    assert len(st[0].measures) == 2 and len(st[1].measures) == 2


def test_cells_parse_chords_lyrics_dynamics_and_skip_divisi_and_bar_rests():
    c = arbiter.parse_cell('!p C4/8~"la la" [E4 G4]/4. r/8 gD5/16')
    assert [(r, d, ps) for _, r, d, ps in c.events] == [(False, "8", [("C", 4)]), (False, "4.", [("E", 4), ("G", 4)]),
                                                        (True, "8", [])]
    assert arbiter.parse_cell("C4/2 & A3/2") is None
    assert arbiter.parse_cell("R") is None
    assert arbiter.parse_cell('C4/4"rock & roll"') is not None


def test_same_rhythm_needs_equal_durations_rests_and_chord_sizes():
    c = arbiter.parse_cell("C4/4 [E4 G4]/4 r/2")
    ok = [Event(False, "4", [("D", 4, None)]), Event(False, "4", [("F", 4, None), ("A", 4, None)]), Event(True, "2", [])]
    assert arbiter.same_rhythm(c, ok)
    assert not arbiter.same_rhythm(c, ok[:2] + [Event(True, "4", [])])
    assert not arbiter.same_rhythm(c, [ok[0], Event(False, "4", [("F", 4, None)]), ok[2]])


def test_rewrite_keeps_rhythm_lyrics_ties_and_follows_the_key_signature():
    n = lambda s: arbiter._num(s[0], int(s[1]))  # noqa: E731
    body = 'E4/8~"la" r/8 [B3 D4]/4'
    out = arbiter.rewrite_cell(body, [[n("F4")], [], [n("C4"), n("E4")]], [[1], [], [None, None]], key=2)
    assert out == 'F4/8~"la" r/8 [C4 E4]/4'  # F# is in the key: no accidental in written mode
    out = arbiter.rewrite_cell("E4/4", [[n("F4")]], [[0]], key=2)
    assert out == "Fn4/4"
    out = arbiter.rewrite_cell("E4/4", [[n("F4")]], [[None]], key=2, written=False)
    assert out == "F#4/4"


def test_staves_assigned_by_rhythm_when_homr_finds_an_extra_staff():
    parts = [[["4", "4", "2"]], [["2", "2"]]]
    st = lambda ds: Staff("treble", [[Event(False, d, [("C", 4, None)]) for d in ds]])  # noqa: E731
    assert arbiter.assign_staves([st(["1"]), st(["4", "4", "2"]), st(["2", "2"])], parts) == [1, 2]
    assert arbiter.assign_staves([st(["4", "4", "2"]), st(["2", "2"])], parts) == [0, 1]


def _units():
    text = 'm5 key=0 | S: C5/4 D5/4 | B: C3/2\nm6 | S: E5/2 | B: R'
    return [SimpleNamespace(label="p1s1", index=0, image=("image/jpeg", b""), staves=2, text=text)]


def _homr():
    ev = lambda s, d: Event(False, d, [(s[0], int(s[1]), None)])  # noqa: E731
    # soprano read one step lower in m5 by the LLM's standard: homr says B4 C5; bass agrees an octave up
    return {"p1s1": [Staff("treble", [[ev("B4", "4"), ev("C5", "4")], [ev("E5", "2")]]),
                     Staff("bass", [[ev("C4", "2")], [Event(True, "1", [])]])]}


def test_second_channel_finds_disputes_aligns_octaves_and_applies_verdicts(tmp_path, monkeypatch):
    monkeypatch.setattr(arbiter, "system_geometry", lambda g, n, hints=None: arbiter.Geometry([np.zeros((10, 100), np.uint8)] * n, [0, 50, 99], -1, 0, 1.0, []))
    monkeypatch.setattr(arbiter, "crop_png", lambda *a: b"png")
    monkeypatch.setattr(arbiter.cv2, "imdecode", lambda *a: np.zeros((10, 100), np.uint8))
    asked = []

    def call(system, images, user):
        asked.append(user)
        pick_homr = "1: B4" in user  # whichever position homr's reading has
        return SimpleNamespace(text='{"choice": "%s"}' % ("1" if pick_homr else "2"), cost_usd=0.001)

    units = _units()
    disputes, results = arbiter.second_channel(units, ["S", "B"], tmp_path, 0, call, homr_results=_homr())
    assert len(disputes) == 1 and disputes[0].measure == 5 and disputes[0].part == "S"
    assert disputes[0].verdict == "homr" and len(results) == 1
    assert units[0].text.splitlines()[0] == "m5 key=0 | S: B4/4 C5/4 | B: C3/2"  # bass: octave shift, no dispute
    s = arbiter.summary(disputes)
    assert s["homr"] == 1 and s["uncertain"] == []


def test_dispute_without_crop_takes_homr_unchecked_and_stays_marked(tmp_path, monkeypatch):
    # v23: no crop, same rhythm -> homr's pitches (right 121:21 by wrong notes on stored runs), still marked
    monkeypatch.setattr(arbiter, "system_geometry", lambda g, n, hints=None: None)
    monkeypatch.setattr(arbiter.cv2, "imdecode", lambda *a: np.zeros((10, 100), np.uint8))
    units = _units()
    status = {}
    disputes, results = arbiter.second_channel(units, ["S", "B"], tmp_path, 0, lambda *a: None, homr_results=_homr(),
                                               status=status)
    assert [d.verdict for d in disputes] == ["homr"] and results == []
    assert units[0].text.splitlines()[0] == "m5 key=0 | S: B4/4 C5/4 | B: C3/2"
    assert status[("p1s1", 0, 0)] == "unchecked"
    assert arbiter.summary(disputes)["uncertain"] == ["m5 S"]


def test_dispute_without_crop_and_other_rhythm_stays_as_read(tmp_path, monkeypatch):
    monkeypatch.setattr(arbiter, "system_geometry", lambda g, n, hints=None: None)
    monkeypatch.setattr(arbiter.cv2, "imdecode", lambda *a: np.zeros((10, 100), np.uint8))
    hr = _homr()
    hr["p1s1"][0].measures[0] = [Event(False, "8", [("B", 4, None)]), Event(False, "4.", [("C", 5, None)])]
    units = _units()
    before = units[0].text
    disputes, _ = arbiter.second_channel(units, ["S", "B"], tmp_path, 0, lambda *a: None, homr_results=hr)
    assert [d.verdict for d in disputes] == ["nocrop"]
    assert units[0].text == before
    assert arbiter.summary(disputes)["uncertain"] == ["m5 S"]


def test_measure_bounds_accept_a_missed_first_or_last_barline():
    assert arbiter.measure_bounds([10, 60, 110], 200, 2) == [10, 60, 110]
    assert arbiter.measure_bounds([10, 60], 200, 2) == [10, 60, 199]
    assert arbiter.measure_bounds([60, 110], 112, 2) == [10, 60, 110]
    assert arbiter.measure_bounds([60], 112, 3) is None


def test_same_shape_ignores_durations_but_not_rests_or_chord_sizes():
    c = arbiter.parse_cell("C4/16 D4/16 r/8 [E4 G4]/2")
    ev = lambda d, n=1: Event(False, d, [("C", 4, None)] * n)  # noqa: E731
    assert arbiter.same_shape(c, [ev("8"), ev("8"), Event(True, "4", []), ev("2", 2)])
    assert not arbiter.same_rhythm(c, [ev("8"), ev("8"), Event(True, "4", []), ev("2", 2)])
    assert not arbiter.same_shape(c, [ev("8"), ev("8"), ev("4"), ev("2", 2)])
    assert not arbiter.same_shape(c, [ev("8"), ev("8"), Event(True, "4", []), ev("2")])


def test_dispute_with_other_durations_keeps_the_llm_rhythm(tmp_path, monkeypatch):
    monkeypatch.setattr(arbiter, "system_geometry", lambda g, n, hints=None: arbiter.Geometry([np.zeros((10, 100), np.uint8)] * n, [0, 50, 99], -1, 0, 1.0, []))
    monkeypatch.setattr(arbiter, "crop_png", lambda *a, **k: b"png")
    monkeypatch.setattr(arbiter.cv2, "imdecode", lambda *a: np.zeros((10, 100), np.uint8))
    hr = _homr()
    hr["p1s1"][0].measures[0] = [Event(False, "8", [("B", 4, None)]), Event(False, "4.", [("C", 5, None)])]
    units = _units()
    call = lambda s, i, u: SimpleNamespace(text='{"choice": "%s"}' % ("1" if "1: B4" in u else "2"), cost_usd=0)  # noqa: E731
    disputes, _ = arbiter.second_channel(units, ["S", "B"], tmp_path, 0, call, homr_results=hr)
    assert disputes[0].extra["rhythm"] == "differs" and disputes[0].durs == ["4", "4"]
    assert units[0].text.splitlines()[0] == "m5 key=0 | S: B4/4 C5/4 | B: C3/2"


XML = ('<score-partwise><part id="P1"><measure number="1">'
       '<note><pitch><step>C</step><octave>5</octave></pitch><type>quarter</type><!-- imgpos: 100, 50 --></note>'
       '<note><chord /><pitch><step>E</step><octave>5</octave></pitch><type>quarter</type><!-- imgpos: 101, 40 --></note>'
       '<note><grace /><pitch><step>D</step><octave>5</octave></pitch><type>eighth</type><!-- imgpos: 120, 45 --></note>'
       '<note><rest /><type>eighth</type><dot /><!-- imgpos: 150, 52 --></note>'
       '</measure></part></score-partwise>')


def test_homr_xml_positions_skip_chords_and_graces_and_align_to_the_log():
    parts = homr.xml_positions(XML)
    assert parts == [[(False, "4", 100.0, 50.0), (True, "8.", 150.0, 52.0)]]
    st = [Staff("treble", [[Event(False, "4", [("C", 5, None)])], [Event(True, "8.", [])]])]  # other measure split
    assert homr.attach_positions(st, parts) == 2
    assert (st[0].measures[1][0].x, st[0].measures[1][0].y) == (150.0, 52.0)


def _geo():
    st = SimpleNamespace(y=lambda x: 100.0, ss=np.array([10.0]))
    st2 = SimpleNamespace(y=lambda x: 200.0, ss=np.array([10.0]))
    return arbiter.Geometry([None, None], [], -1, 0, 2.0, [st, st2])


def _d(xs, ys, prev_x=None, next_x=None, staff=0):
    return SimpleNamespace(staff_index=staff, extra={"xs": xs, "ys": ys, "prev_x": prev_x, "next_x": next_x})


def test_position_bounds_and_their_sanity_checks():
    g = _geo()
    assert arbiter.position_bounds(_d([50, 70], [98, 104], 30, 90), g) == ([80, 160], [100, 140])
    assert arbiter.position_bounds(_d([50, 70], [98, 104]), g) == ([40, 200], [100, 140])  # 3 staff spaces margin
    assert arbiter.position_bounds(_d([70, 50], [98, 104], 30, 90), g) is None  # x must ascend
    assert arbiter.position_bounds(_d([50, 70], [98, 104], 60, 90), g) is None  # previous measure overlaps
    assert arbiter.position_bounds(_d([50, 70], [198, 204], 30, 90), g) is None  # notes sit on the other staff
    assert arbiter.position_bounds(_d([50, None], [98, 104], 30, 90), g) is None


def test_system_geometry_keeps_the_staves_the_other_reader_has():
    # three staves on the page, homr read only the lower two: geometry for exactly those two
    img = np.full((520, 1600), 255, np.uint8)
    for y in (100, 260, 420):
        for k in (-2, -1, 0, 1, 2):
            img[y + 12 * k:y + 12 * k + 2, 60:1540] = 0
    hints = [np.array([(400.0, 250.0), (900.0, 272.0)]), np.array([(500.0, 430.0), (1000.0, 410.0)])]
    g = arbiter.system_geometry(img, 2, hints)
    assert g is not None and [round(float(np.median(st.ys)) / 10) for st in g.staves] == [26, 42]
    assert g.guessed == -1 and g.weak == ()
    assert arbiter.system_geometry(img, 2) is None  # without hints: three staves for two, no geometry


def test_clef_offsets_fix_a_constant_clef_misread_but_not_small_shifts():
    def f(label, llm_steps, homr_steps):
        cell = SimpleNamespace(events=[(None, False, "4", [(arbiter.STEPS[n % 7], n // 7)]) for n in llm_steps])
        meas = [SimpleNamespace(steps=lambda n=n: [n]) for n in homr_steps]
        return (SimpleNamespace(label=label), 0, 0, 0, cell, meas)
    bass = [20, 20, 22, 21, 19]  # C3.. as the LLM read them
    found = [f("a", bass, [n - 12 for n in bass]),  # homr read the bass staff in treble clef
             f("b", bass, [n - 1 for n in bass]),  # constant one step: could be either reader's error
             f("c", bass[:3], [n - 12 for n in bass[:3]])]  # too few notes to tell
    found.append(f("d", bass, [n - 7 for n in bass]))  # a whole octave: the LLM's octave slip, not a clef
    assert arbiter.clef_offsets(found, ["B1"], {"B1": 0}) == {("a", "B1"): 12}


def test_resegment_regroups_homr_notes_when_a_barline_was_missed():
    E = lambda s, d="4": Event(False, d, [(s, 4, None)])
    st = Staff("treble", [[E("C"), E("D"), E("E"), E("F"), E("G", "2")], [E("A", "1")]])  # m1+m2 merged
    cells = [arbiter.parse_cell("C4/4 D4/4 E4/4 F4/4"), arbiter.parse_cell("G4/2 r/2"),
             arbiter.parse_cell("A4/1")]
    out = arbiter.resegment(st, cells)
    assert [[e.pitches[0][0] for e in m] for m in out.measures] == [["C", "D", "E", "F"], [], ["A"]]


def test_triplets_in_the_homr_log_use_the_scoretext_duration():
    st = homr.parse_staff(["clef_G2", "note_12 G4", "note_12 A4", "note_12 B4", "rest_4"])
    assert [e.dur for e in st.measures[0]] == ["8t", "8t", "8t", "4"]


def test_tenor_guide_lines_are_labelled_in_the_sounding_octave():
    assert arbiter.line_pitches("treble8", -1) == [("F", 4), ("D", 4), ("B", 3), ("G", 3), ("E", 3)]
    assert arbiter.line_pitches("bass", 0)[0] == ("A", 3)


def test_second_channel_reports_a_status_per_cell(tmp_path):
    unit = SimpleNamespace(label="p1s1", index=0, staves=2, image=("image/jpeg", b""),
                           text="m1 | S: C5/4 D5/4 | B: C3/2\nm2 | S: R | B: C3/4 D3/4")
    hr = {"p1s1": [Staff("treble", [[Event(False, "4", [("C", 5, None)]), Event(False, "4", [("D", 5, None)])], []]),
                   Staff("bass", [[Event(False, "2", [("C", 3, None)])], [Event(False, "4", [("C", 3, None)]), Event(False, "8", [("D", 3, None)])]])]}
    status = {}
    arbiter.second_channel([unit], ["S", "B"], tmp_path, 0, None, homr_results=hr, status=status)
    assert status == {("p1s1", 0, 0): "confirmed", ("p1s1", 0, 1): "confirmed", ("p1s1", 1, 1): "rhythm"}
    assert len(hr["p1s1"][0].measures) == 2  # the caller's readings are untouched


def test_a_part_written_an_octave_off_in_one_system_is_corrected(tmp_path):
    def unit(label, octv):
        return SimpleNamespace(label=label, index=0, staves=1, image=("image/jpeg", b""),
                               text=f'm1 | T: C{octv}/4"la" D{octv}/4 E{octv}/4 F{octv}/4\nm2 | T: G{octv}/4 A{octv}/4 Bb{octv}/4 [C{octv} E{octv}]/4')
    def staff():
        return Staff("treble", [[Event(False, "4", [(s, 4, None)]) for s in "CDEF"],
                                [Event(False, "4", [("G", 4, None)]), Event(False, "4", [("A", 4, None)]), Event(False, "4", [("B", 4, -1)]),
                                 Event(False, "4", [("C", 4, None), ("E", 4, None)])]])
    us = [unit("p1s1", 4), unit("p1s2", 5), unit("p1s3", 4)]
    hr = {u.label: [staff()] for u in us}
    status, notes = {}, []
    arbiter.second_channel(us, ["T"], tmp_path, 0, None, homr_results=hr, status=status, notes=notes)
    assert us[1].text == us[0].text and len(notes) == 1 and set(status.values()) == {"confirmed"}
    assert arbiter.shift_octave('Bb4/8"Bb4" [C#5 E5]/4 r/8', -1) == 'Bb3/8"Bb4" [C#4 E4]/4 r/8'


def test_printed_accidentals_of_a_cell_are_kept_note_by_note():
    assert arbiter.printed_alters('An5/4"oh" r/8 [Gn4 Bb4]/8 C#5/2') == [[0], [], [0, -1], [1]]
    # letters from the second reading, accidentals as the LLM printed them (key of 5 flats)
    assert arbiter.rewrite_cell("An5/4 G5/4", [[36], [35]], arbiter.printed_alters("An5/4 G5/4"), -5) == "Dn5/4 C5/4"


def test_cell_with_two_voices_is_confirmed_when_homr_has_the_same_pitches(tmp_path):
    unit = SimpleNamespace(label="p1s1", index=0, staves=1, image=("image/jpeg", b""),
                           text='m1 | S: D5/2."new" & A4/8 B4/8~ B4/2\nm2 | S: D5/2 B4/4\nm3 | S: C5/2. & A4/2.')
    ev = lambda d, *ps: Event(False, d, [(p[0], int(p[1]), None) for p in ps])
    hr = {"p1s1": [Staff("treble", [[ev("8", "A4", "D5"), ev("8", "B4"), ev("2", "B4")],   # same notes, homr's own grouping
                                    [ev("2", "D5"), ev("4", "B4")],
                                    [ev("2.", "A4", "E5")]])]}                              # another upper note
    status = {}
    arbiter.second_channel([unit], ["S"], tmp_path, 0, None, homr_results=hr, status=status)
    assert status == {("p1s1", 0, 0): "confirmed", ("p1s1", 1, 0): "confirmed", ("p1s1", 2, 0): "unread"}
    assert arbiter.voices_pitches('C5/4"a & b" & [A4 E4]/4') == [30, 33, 35]


def test_crossing_voices_are_recognised():
    assert not arbiter.voices_cross("D5/2. & A4/8 B4/8~ B4/2")
    assert arbiter.voices_cross("B3/4 C4/4 A3/4 & G3/4 A3/4 C4/4")   # the second voice ends above the first
    assert not arbiter.voices_cross("C5/2 r/2 & r/2 E5/2")            # never at the same time


def test_fresh_reading_of_a_divided_cell_agrees_or_not():
    first = 'D5/2."new" & A4/8 B4/8~ B4/2'
    assert arbiter.check_agrees(first, "voice1: D5/2.\nvoice2: A4/8 B4/8 B4/2")
    assert arbiter.check_agrees(first, "voice1: D4/2.\nvoice2: A3/8 B3/8 B3/2")       # another octave: letters count
    assert not arbiter.check_agrees(first, "voice1: D5/2.\nvoice2: G4/8 B4/8 B4/2")
    assert arbiter.check_agrees("[B4 C5]/2.", "voice1: C5/2.\nvoice2: B4/2.")          # chord read as two voices
    assert arbiter.check_agrees("[B4 C5]/2.", "voice1: [B4 C5]/2.\nvoice2: -")
    crossing = "B3/4 C4/4 A3/4 & G3/4 A3/4 C4/4"
    assert arbiter.check_agrees(crossing, "voice1: B3/4 C4/4 A3/4\nvoice2: G3/4 A3/4 C4/4")
    assert not arbiter.check_agrees(crossing, "voice1: B3/4 C4/4 C4/4\nvoice2: G3/4 A3/4 A3/4")  # same notes, other lines
    assert not arbiter.check_agrees(first, "sorry")


def test_signs_that_only_restate_the_key_are_not_printed_signs():
    # key of 3 flats: "Eb" says nothing, "En" and "F#" are printed signs
    assert arbiter.printed_alters("Eb4/4 En4/4 F#4/4 G4/4", -3) == [[None], [0], [1], [None]]
    # a natural on a letter the key leaves natural is still a printed sign (Sandman m29: "Cn4" read a
    # step above a B natural in two flats; homr's B3 keeps the natural)
    assert arbiter.printed_alters("Cn4/2 C4/4", -2) == [[0], [None]]
    assert arbiter.rewrite_cell("Cn4/2 C4/4", [[27], [27]], arbiter.printed_alters("Cn4/2 C4/4", -2), -2) == "Bn3/2 B3/4"


def test_arbiter_verdict_for_homr_keeps_the_sign_the_llm_saw(tmp_path):
    # the LLM put the note a fifth too high but saw the natural; homr has the right line and no sign
    unit = SimpleNamespace(label="p1s1", index=0, staves=1, image=("image/jpeg", b""),
                           text="m1 key=-5 | S: An5/2 A5/2\nm2 | S: D5/1\nm3 | S: D5/1")
    ev = lambda d, p: Event(False, d, [(p[0], int(p[1]), None)])
    hr = {"p1s1": [Staff("treble", [[ev("2", "D5"), ev("2", "D5")], [ev("1", "D5")], [ev("1", "D5")]])]}
    d = arbiter.Dispute("p1s1", 0, 1, "S", 0, 0, "treble", 0, ["2", "2"], [[40], [40]], [[36], [36]], [[None], [None]], 3,
                        extra={"key": -5})
    cell = arbiter.split_line(unit.text.splitlines()[0])[1]["S"]
    mine = arbiter.printed_alters(cell, -5)
    alters = [[(m_[j] if h is None else h) for j, h in enumerate(hs)] for hs, m_ in zip(d.homr_alters, mine)]
    assert arbiter.rewrite_cell(cell, d.homr, alters, -5) == "Dn5/2 D5/2"


def test_fresh_reading_and_homr_together_overrule_the_first_reading_of_a_divided_cell():
    n = lambda *ps: sorted(arbiter._num(p[0], int(p[1:])) for p in ps)
    first = 'G3/4."let" A3/8 B3/4"me" & Db3/4. F3/8~ G3/4'   # Scarborough Fair m163: one step too high
    fresh = "voice1: F3/4. G3/8 A3/4\nvoice2: D3/4. E3/8 F3/4"
    theirs = n("F3", "G3", "A3", "D3", "E3", "F3")
    # syllables, the tie and the printed flat stay where they were
    assert arbiter.check_overrules(first, fresh, theirs) == 'F3/4."let" G3/8 A3/4"me" & Db3/4. E3/8~ F3/4'
    assert arbiter.check_overrules(first, fresh, n("F3", "G3", "A3", "D3", "E3")) is None      # homr has other notes
    assert arbiter.check_overrules(first, fresh, n("F2", "G2", "A2", "D2", "E2", "F2")) is None  # another octave
    assert arbiter.check_overrules(first, fresh, None) is None                                   # no second reading
    assert arbiter.check_overrules(first, "voice1: F3/4 G3/4 A3/4\nvoice2: D3/4. E3/8 F3/4", theirs) is None  # rhythm
    assert arbiter.check_overrules(first, "voice1: F3/4. G3/8 A3/4\nvoice2: -", n("F3", "G3", "A3")) is None  # voices
    assert arbiter.check_overrules(first, "sorry", theirs) is None
    # a note head shared by both voices may count once in homr
    assert arbiter.check_overrules("G3/2. & G3/2.", "voice1: F3/2.\nvoice2: F3/2.", n("F3")) == "F3/2. & F3/2."
    # chords are left alone, and so is a cell homr already agrees with
    assert arbiter.check_overrules("[G3 B3]/2. & E3/2.", "voice1: [F3 A3]/2.\nvoice2: D3/2.", n("F3", "A3", "D3")) is None
    assert arbiter.check_overrules("F3/2. & D3/2.", "voice1: D3/2.\nvoice2: F3/2.", n("D3", "F3")) is None
    # an ampersand inside a syllable does not split the cell
    assert arbiter.check_overrules('G3/2."you & me" & E3/2.', "voice1: F3/2.\nvoice2: D3/2.", n("F3", "D3")) == \
        'F3/2."you & me" & D3/2.'


def _stub_geometry(monkeypatch):
    import cv2
    monkeypatch.setattr(arbiter, "system_geometry", lambda *a, **k: SimpleNamespace(bars=[], strips=[np.zeros((10, 100), np.uint8)]))
    monkeypatch.setattr(arbiter, "measure_bounds", lambda *a, **k: [0, 30, 60, 100])
    monkeypatch.setattr(arbiter, "crop_png", lambda *a, **k: b"png")
    return cv2.imencode(".jpg", np.full((40, 200), 255, np.uint8))[1].tobytes()


def test_divided_cell_is_rewritten_in_the_second_channel_only_with_homr_behind_the_fresh_reading(tmp_path, monkeypatch):
    jpg = _stub_geometry(monkeypatch)
    ev = lambda d, *ps: Event(False, d, [(p[0], int(p[1]), None) for p in ps])
    text = 'm1 | B: G3/2.~"ply" & E3/2.\nm2 | B: G3/2."thyme" & E3/2.\nm3 | B: C3/2. & C3/2.\nm4 | B: F3/2.'
    mk = lambda t=text: SimpleNamespace(label="p1s1", index=0, staves=1, image=("image/jpeg", jpg), text=t)
    # homr: m1 as the fresh reading, m2 not, m3 far away from the first reading, m4 confirms the part's octave
    staff = lambda: Staff("bass", [[ev("2.", "D3", "F3")], [ev("2.", "C3", "F3")], [ev("2.", "D2", "F2")], [ev("2.", "F3")]])
    asked = []

    def call(system, images, user):
        asked.append(system)
        return SimpleNamespace(text="voice1: F2/2.\nvoice2: D2/2." if len(asked) == 3 else "voice1: F3/2.\nvoice2: D3/2.", cost_usd=0.0)
    unit, status, notes = mk(), {}, []
    arbiter.second_channel([unit], ["B"], tmp_path, 0, call, workers=1, homr_results={"p1s1": [staff()]}, status=status, notes=notes)
    assert asked == [arbiter.CHECK_SYSTEM] * 3
    # m1 rewritten and the tied note of m2 moved along; m3 is not a slip of a few steps and stays
    assert unit.text == 'm1 | B: F3/2.~"ply" & D3/2.\nm2 | B: F3/2."thyme" & E3/2.\nm3 | B: C3/2. & C3/2.\nm4 | B: F3/2.'
    # the rewritten cell keeps its mark: the notes are vouched for, their order and voices are not
    assert status == {("p1s1", 0, 0): "unread", ("p1s1", 1, 0): "unread", ("p1s1", 2, 0): "unread", ("p1s1", 3, 0): "confirmed"}
    assert len(notes) == 1 and "p1s1 B line 1" in notes[0]
    import json
    log = json.loads((tmp_path / "homr" / "divided_checks.json").read_text())
    assert [c.get("rewritten") for c in log] == ['F3/2.~"ply" & D3/2.', None, None]

    # a part without any single-voice cell: octave and clef are unknown, nothing is rewritten
    asked.clear()
    alone = mk('m1 | B: G3/2."ply" & E3/2.')
    arbiter.second_channel([alone], ["B"], tmp_path / "b", 0, call, workers=1,
                           homr_results={"p1s1": [Staff("bass", [[ev("2.", "D3", "F3")]])]}, status={})
    assert asked and alone.text == 'm1 | B: G3/2."ply" & E3/2.'

    # homr an octave above the model's convention (tenor): compared in the model's octave
    asked.clear()
    tenor = mk('m1 | T: G3/2."ply" & E3/2.\nm2 | T: F3/2.\nm3 | T: F3/2.')
    hr = {"p1s1": [Staff("treble", [[ev("2.", "D4", "F4")], [ev("2.", "F4")], [ev("2.", "F4")]])]}
    arbiter.second_channel([tenor], ["T"], tmp_path / "t", 0, call, workers=1, homr_results=hr, status={})
    assert tenor.text.splitlines()[0] == 'm1 | T: F3/2."ply" & D3/2.'


def test_tied_note_in_the_neighbouring_measure_follows_a_rewritten_one():
    old, new = 'G3/2.~"ply" & G3/2.~', 'F3/2.~"ply" & F3/2.~'
    assert arbiter.tie_partner(old, new, 'G3/4 G3/4"Pars-" & G3/4 A3/4', True) == 'F3/4 G3/4"Pars-" & F3/4 A3/4'
    assert arbiter.tie_partner(old, new, 'A3/4 G3/4 & G3/4 A3/4', True) == 'A3/4 G3/4 & F3/4 A3/4'   # only the voice that fits
    assert arbiter.tie_partner(old, new, 'G3/2.', True) is None                                      # other voices
    assert arbiter.tie_partner('G3/2. & G3/2.', 'F3/2. & F3/2.', 'G3/4 & G3/4', True) is None        # no tie
    # backwards: the measure before ends with a tie into the rewritten note
    assert arbiter.tie_partner('G3/2 A3/4 & E3/2.', 'F3/2 A3/4 & E3/2.', 'C3/2 G3/4~ & E3/2.~', False) == 'C3/2 F3/4~ & E3/2.~'
    assert arbiter.tie_partner('G3/2 A3/4 & E3/2.', 'F3/2 A3/4 & E3/2.', 'C3/2 G3/4 & E3/2.', False) is None


def test_fresh_reading_does_not_overrule_by_more_than_a_few_steps():
    n = lambda *ps: sorted(arbiter._num(p[0], int(p[1:])) for p in ps)
    assert arbiter.check_overrules("A2/2. & G2/2.", "voice1: G4/2.\nvoice2: E4/2.", n("G4", "E4")) is None   # another clef
    assert arbiter.check_overrules("F#3/2 & A3/2", "voice1: C4/2\nvoice2: A3/2", n("C4", "A3")) == "C#4/2 & A3/2"  # 4 steps


def test_two_voice_staves_are_split_into_upper_and_lower_lines():
    # v25, In the Bleak: S/A on one staff, T/B on the other; chords become two voice lines
    sa = Staff("treble", [[Event(False, "4", [("A", 4, None), ("F", 4, None)]), Event(True, "4", [])],
                          [Event(False, "2", [("C", 5, None)])]])
    tb = Staff("bass", [[Event(False, "4", [("C", 4, None), ("F", 3, None)]), Event(True, "4", [])],
                        [Event(False, "2", [("A", 3, None), ("F", 3, None)])]])
    lines = arbiter.split_voice_staves([sa, tb], 4)
    assert [ln.phys for ln in lines] == [0, 0, 1, 1] and all(ln.phys_n == 2 for ln in lines)
    assert [e.pitches[0][0] for e in (lines[0].measures[0][0], lines[1].measures[0][0])] == ["A", "F"]
    assert lines[0].measures[0][1].rest and lines[1].measures[0][1].rest
    assert lines[0].measures[1][0].pitches == lines[1].measures[1][0].pitches == [("C", 5, None)]  # one note: both
    assert arbiter.split_voice_staves([sa, tb, sa, tb], 4) == [sa, tb, sa, tb]  # open score: unchanged


def test_dispute_on_a_voice_line_is_not_taken_unchecked():
    d = SimpleNamespace(verdict="nocrop", extra={"rhythm": "same", "voice_line": True})
    arbiter.take_unchecked([d])
    assert d.verdict == "nocrop"


# ---------------------------------------------------------------- arbiter-v2: one question per note

def _drawn_measure(heads: list[tuple[int, int]]) -> tuple[bytes, list[int]]:
    """A treble staff with filled noteheads (x in the strip, diatonic number), cropped as the
    harness crops a located measure: the guide lines labelled, a tick above every note."""
    import cv2
    import numpy as np
    S = arbiter.S
    mid = arbiter.ABOVE * S
    strip = np.full((int(2 * arbiter.ABOVE * S), 640), 255, np.uint8)
    for i in range(5):
        y = int(mid + (i - 2) * S)
        cv2.line(strip, (0, y), (639, y), 0, 1)
    bottom = arbiter._num("E", 4)
    for x, n in heads:
        y = int(mid + 2 * S - (n - bottom) * S / 2)
        cv2.ellipse(strip, (x, y), (int(0.65 * S), int(0.45 * S)), -20, 0, 360, 0, -1)
    xs = [x for x, _ in heads]
    return arbiter.crop_png(strip, [100, 540], 0, "treble", 0, True, marks=xs), xs


def _dispute(llm_, homr_):
    d = arbiter.Dispute("p1s1", 0, 5, "S", 0, 0, "treble", 0, ["4"] * len(llm_), llm_, homr_,
                        [[None]] * len(llm_), 1)
    d.extra["located"], d.extra["guides"] = "positions", True
    return d


def test_note_places_are_named_by_line_space_and_ledger_line():
    b = arbiter._num("E", 4)
    assert arbiter.place(b, b) == "on the first line from the bottom"
    assert arbiter.place(b + 3, b) == "in the second space from the bottom"
    assert arbiter.place(b - 2, b) == "on the first ledger line below the staff"
    assert arbiter.place(b - 3, b) == "just below the first ledger line below the staff"
    assert arbiter.place(b + 10, b) == "on the first ledger line above the staff"
    assert arbiter.describe([b - 2], b) == "C4, on the first ledger line below the staff"
    assert arbiter.describe([], b) == "a rest"


def test_arbiter_asks_once_per_differing_note_and_needs_every_note_for_one_side():
    from scaneval import llm
    N = arbiter._num
    printed = [N("E", 4), N("A", 4), N("C", 5)]
    png, _ = _drawn_measure([(180, printed[0]), (320, printed[1]), (460, printed[2])])
    d = _dispute([[N("E", 4)], [N("G", 4)], [N("B", 4)]], [[n] for n in printed])
    qs = arbiter.note_questions(d, png)
    assert [i for i, _, _ in qs] == [1, 2]  # the first note is the same in both readings
    asked = []

    def truthful(system, images, user):
        asked.append(user)
        if "Two transcriptions differ on this note" not in user:
            return llm.LLMResult(text='{"choice": "neither"}', model="m")
        one = user.split("\n1: ")[1].split("\n")[0]
        right = arbiter._name(printed[1]) if "A4" in user else arbiter._name(printed[2])
        return llm.LLMResult(text='{"choice": "%s"}' % ("1" if one.startswith(right) else "2"), model="m")
    res = arbiter.decide(d, png, truthful)
    assert d.verdict == "homr" and d.extra["asked"] == "notes" and len(res) == 2

    def split(system, images, user):  # the notes disagree: the measure question decides
        if "Two transcriptions differ on this note" not in user:
            return llm.LLMResult(text='{"choice": "1"}', model="m")
        return llm.LLMResult(text='{"choice": "%s"}' % ("1" if "A4" in user else "2"), model="m")
    d2 = _dispute(d.llm, d.homr)
    res = arbiter.decide(d2, png, split)
    assert d2.extra["asked"] == "notes+measure" and len(res) == 3 and d2.verdict in ("llm", "homr")
    assert d2.extra["note_votes"] and len(set(d2.extra["note_votes"].values())) == 2


def test_arbiter_asks_per_measure_without_note_positions_or_when_switched_off(monkeypatch):
    from scaneval import llm
    N = arbiter._num
    png, _ = _drawn_measure([(180, N("E", 4)), (320, N("A", 4))])
    seen = []

    def call(system, images, user):
        seen.append(user)
        return llm.LLMResult(text='{"choice": "1"}', model="m")
    d = _dispute([[N("E", 4)], [N("G", 4)]], [[N("E", 4)], [N("A", 4)]])
    d.extra["located"] = "barlines"
    arbiter.decide(d, png, call)
    assert d.extra["asked"] == "measure" and len(seen) == 1
    monkeypatch.setenv("ARBITER_NOTES", "0")
    d = _dispute([[N("E", 4)], [N("G", 4)]], [[N("E", 4)], [N("A", 4)]])
    arbiter.decide(d, png, call)
    assert d.extra["asked"] == "measure"
    monkeypatch.delenv("ARBITER_NOTES")
    d = _dispute([[N("E", 4)], [N("G", 4)]], [[N("E", 4)], [N("A", 4)]])
    arbiter.decide(d, png, call)
    assert d.extra["asked"] == "notes"


def test_homr_counts_grace_notes_per_measure():
    staff = homr.parse_staff(["clef_G2", "note_8G E4 b _ _ upper", "note_4 F4 _ _ _ upper", "barline", "note_2 G4 _ _ _ upper",
                              "chord", "note_2 B4 _ _ _ upper", "barline", "note_16G G4 _ _ _ upper", "chord",
                              "note_16G B4 _ _ _ upper", "note_1 C5 _ _ _ upper"])
    assert [len(m) for m in staff.measures] == [1, 1, 1]
    assert staff.graces == [1, 0, 1]  # a grace chord counts once


def test_grace_note_the_second_reading_lacks_marks_the_cell(tmp_path, monkeypatch):
    from types import SimpleNamespace
    log = ("Writing XML [[clef_G2 _ _ _ _ upper, note_2 D4 _ _ _ upper, note_2 E4 _ _ _ upper, barline . . . . ., "
           "note_8G F4 _ _ _ upper, note_1 D4 _ _ _ upper, barline . . . . .]]\nFinished")
    staves = homr.parse_log(log)
    assert staves and staves[0].graces == [0, 1]
    text = "m1 key=0 time=4/4 | S: D4/2 E4/2\nm2 | S: gF4/8 gG4/8 D4/1"

    def run():
        u = SimpleNamespace(label="p1s1", index=0, staves=1, text=text, first=1, last=2, normal={}, image=("image/jpeg", b""))
        status = {}
        arbiter.second_channel([u], ["S"], tmp_path, 0, lambda *a: None, homr_results={"p1s1": staves}, status=status)
        return status
    status = run()
    assert status[("p1s1", 0, 0)] == "confirmed"
    assert status[("p1s1", 1, 0)] == "grace"  # two grace notes read, homr has one
    monkeypatch.setenv("ARBITER_GRACE", "0")
    assert run()[("p1s1", 1, 0)] == "confirmed"


def test_sign_differences_read_homr_alterations_as_sounding():
    # key 0: the LLM wrote Ab then A natural; homr's log gives the sounding alteration, None = natural
    steps = [[arbiter._num("A", 4)], [arbiter._num("A", 4)], [arbiter._num("B", 4)]]
    mine = [[-1], [0], [None]]
    assert arbiter.sign_differences(steps, mine, [[-1], [None], [None]], 0) == ([], mine)
    ev, implied = arbiter.sign_differences(steps, mine, [[-1], [-1], [None]], 0)
    assert ev == [1] and implied[1] == [None]  # homr hears Ab: the natural would not be there
    # key of one flat: homr repeats the key's flat on every B; a B natural in homr is None
    assert arbiter.sign_differences(steps, [[None], [None], [None]], [[None], [None], [-1]], -1) == ([], [[None], [None], [None]])
    ev, implied = arbiter.sign_differences(steps, [[None], [None], [None]], [[None], [None], [None]], -1)
    assert ev == [2] and implied[2] == [0]


def test_sign_cell_rewrite_and_switch(tmp_path, monkeypatch):
    cell = arbiter.parse_cell('Ab4/4 An4/4 [F4 B4]/2')
    assert arbiter.cell_signs(cell) == [[-1], [0], [None, None]]
    assert arbiter.resign_cell(cell, [1, 2], [[-1], [None], [None, -1]]) == 'Ab4/4 A4/4 [F4 Bb4]/2'
    from types import SimpleNamespace
    log = ("Writing XML [[clef_G2 _ _ _ _ upper, note_4 A4 b _ _ upper, note_4 A4 b _ _ upper, note_2 C5 _ _ _ upper, "
           "barline . . . . .]]\nFinished")
    staves = homr.parse_log(log)

    def run():
        png = cv2.imencode(".png", np.full((40, 40), 255, np.uint8))[1].tobytes()
        u = SimpleNamespace(label="p1s1", index=0, staves=1, text="m1 key=0 time=4/4 | S: Ab4/4 An4/4 C5/2", first=1, last=1,
                            normal={}, image=("image/png", png))
        status = {}
        ds, _ = arbiter.second_channel([u], ["S"], tmp_path, 0, lambda *a: None, homr_results={"p1s1": staves}, status=status)
        return ds, status
    ds, status = run()
    assert ds == [] and status[("p1s1", 0, 0)] == "confirmed"  # off by default
    monkeypatch.setenv("ARBITER_SIGNS", "1")
    monkeypatch.setattr(arbiter, "system_geometry", lambda *a: None)  # staves not traced: no crop
    ds, status = run()
    assert len(ds) == 1 and ds[0].extra["signs"]["events"] == [1]
    assert status[("p1s1", 0, 0)] == "sign"  # no crop here: undecided, marked, nothing changed


def test_an_octave_shift_moves_grace_notes_too():
    from scaneval import arbiter
    assert arbiter.shift_octave('B4/8 gD5/8 E5/8"Eg5" F#5/4~ r/4', -1) == 'B3/8 gD4/8 E4/8"Eg5" F#4/4~ r/4'
