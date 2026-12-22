"""Harness checks and merging, offline (no model calls)."""

import re
from scaneval.runners.harness import HarnessRunner, Unit

IMG = ("image/jpeg", b"")
HEAD = "PARTS: S=Soprano; A=Alto"


def _u(page, idx, text, first=None, last=None):
    return Unit(page, idx, IMG, first=first, last=last, text=text)


def test_problems_are_attributed_to_the_unit_that_wrote_the_measure():
    h = HarnessRunner()
    a = _u(1, 0, "m1 key=0 time=2/4 | S: C4/2 | A: C4/2\nm2 | S: C4/4 | A: C4/2", first=1, last=3)
    b = _u(1, 1, "m4 | S: D4/2", first=4, last=4)
    probs = h._problems(HEAD, [a, b], ["S", "A"])
    assert any("m3" in p and "missing" in p for p in probs["p1s1"])  # m3 never written
    assert any("duration" in p and "m2" in p for p in probs["p1s1"])  # S has 1 of 2 quarters
    assert any("parts missing: A" in p for p in probs["p1s2"])
    assert not any("duration" in p for p in probs["p1s2"])


def test_running_time_signature_is_used_across_units():
    h = HarnessRunner()
    a = _u(1, 0, "m1 key=0 time=3/8 | S: C4/4. | A: C4/4.", first=1, last=1)
    b = _u(2, 0, "m2 | S: C4/4. | A: C4/4.", first=2)  # 3/8 carries over: no problem
    assert h._problems(HEAD, [a, b], ["S", "A"]) == {"p1s1": [], "p2s1": []}


def test_merge_dedupes_and_adds_initial_time():
    a = _u(1, 0, "m1 key=0 | S: C4/4 | A: C4/4\nm2 | S: D4/4 | A: D4/4")
    b = _u(1, 1, "m2 | S: E4/4 | A: E4/4\nm3 | S: F4/4 | A: F4/4")
    out = HarnessRunner._merge(HEAD, [a, b], "1/4")
    lines = out.splitlines()
    assert lines[1].startswith("m1 key=0 time=1/4 |")
    assert [ln.split()[0] for ln in lines[1:]] == ["m1", "m2", "m3"] and "D4" in lines[2]
    assert HarnessRunner._time_before(out, 3) == "1/4"


def test_gap_between_units_is_flagged_on_the_earlier_u():
    h = HarnessRunner()
    a = _u(1, -1, "m1 key=0 time=1/4 | S: C4/4 | A: C4/4\nm2 | S: C4/4 | A: C4/4")
    b = _u(2, -1, "m6 | S: C4/4 | A: C4/4")
    probs = h._problems(HEAD, [a, b], ["S", "A"])
    assert any("m3-m5" in p for p in probs["p1"]) and probs["p2"] == []


def test_locate_accepts_two_pages_and_old_form():
    from scaneval.runners.harness import _parse_locate
    two = _parse_locate({"pages": [
        {"left": 0.48, "right": 1.0, "systems": [{"top": 0.5, "bottom": 0.7, "first_measure": 30, "staves": 6},
                                                  {"top": 0.1, "bottom": 0.3, "first_measure": 20, "staves": 6}]},
        {"left": 0.0, "right": 0.52, "systems": [{"top": 0.1, "bottom": 0.3, "first_measure": 1}]},
        {"left": 0.9, "right": 0.95, "systems": []}]})  # too narrow: dropped
    assert [(r["left"], r["right"]) for r in two] == [(0.0, 0.5), (0.5, 1.0)]
    assert [s["first"] for s in two[1]["systems"]] == [20, 30]  # sorted top to bottom
    old = _parse_locate({"systems": [{"top": 0.2, "bottom": 0.4, "first_measure": 5, "staves": 4}]})
    assert old == [{"left": 0.0, "right": 1.0, "systems": [{"top": 0.2, "bottom": 0.4, "first": 5, "staves": 4}]}]
    assert _parse_locate({}) == [{"left": 0.0, "right": 1.0, "systems": []}]


def test_two_page_photo_becomes_two_sheets(tmp_path, monkeypatch):
    from PIL import Image
    from scaneval.runners import harness as H
    r = H.HarnessRunner.from_method("harness:openai:gpt-6.1-terra:medium+aux=low")
    photo = Image.new("L", (2000, 1000), 255)
    monkeypatch.setattr(r, "prepare_pages", lambda piece, kind: ([photo], [[]], []))
    monkeypatch.setattr(r, "_overview", lambda pages: ({"parts": [{"id": "S"}], "time": "4/4"}, None))
    monkeypatch.setattr(r, "_locate", lambda page: ([
        {"left": 0.0, "right": 0.5, "systems": [{"top": 0.1, "bottom": 0.3, "first": 1, "staves": 1}]},
        {"left": 0.5, "right": 1.0, "systems": [{"top": 0.1, "bottom": 0.3, "first": 2, "staves": 1}]}], None))
    seen = []

    def fake_transcribe(u, user):
        seen.append((u.label, user))
        u.text = f"m{u.first} | S: C4/1"
    monkeypatch.setattr(r, "_transcribe", fake_transcribe)
    monkeypatch.setattr(r, "_out", lambda path, calls, t0, error=None, extra=None: (path, error, extra))
    path, error, extra = r.run({"id": "x"}, "photo", tmp_path)
    assert error is None and extra["sheets"] == 2 and extra["units"] == 2
    assert sorted(l for l, _ in seen) == ["p1s1", "p2s1"]
    assert all("/2" in u for _, u in seen)  # "page k/2"
    assert (tmp_path / "scoretext.txt").read_text().count("\nm") == 2


def test_units_without_located_measure_numbers_continue_the_numbering():
    from scaneval.runners.harness import _renumber
    a = _u(1, 0, "m1 key=2 | S: R\nm2 | S: R", first=1)
    b = _u(2, 0, "m1 key=2 | S: R\nm2 | S: R\nm3 | S: R")  # model counted from 1
    c = _u(2, 1, "m1 key=2 | S: R")
    notes = _renumber([a, b, c])
    assert b.text.splitlines()[0].startswith("m3 key=2") and b.text.splitlines()[-1].startswith("m5 ")
    assert c.text.startswith("m6 ") and b.start == 3 and len(notes) == 2


def test_isolated_key_misreads_are_set_back_but_real_changes_kept():
    from scaneval.runners.harness import _stabilize_keys
    keys = [2, 0, 2, 1, 1, 2, 3, 3, 3]
    us = [_u(1, i, f"m{i + 1} key={k} | S: F4/1") for i, k in enumerate(keys)]
    _stabilize_keys(us, 2)
    got = [int(u.text.split("key=")[1].split()[0]) for u in us]
    assert got == [2, 2, 2, 2, 2, 2, 3, 3, 3]


def test_key_change_inside_a_system_carries_into_the_next_system():
    from scaneval.runners.harness import _stabilize_keys
    a = _u(1, 0, "m61 key=0 | S: F4/1\nm64 key=-4 | S: F4/1")  # change in the middle of a system
    b = _u(1, 1, "m65 key=-4 | S: F4/1\nm68 key=3 | S: F4/1")
    c = _u(1, 2, "m69 key=3 | S: F4/1")
    notes = _stabilize_keys([a, b, c], 0)
    assert notes == [] and b.text.startswith("m65 key=-4") and c.text.startswith("m69 key=3")


def test_halved_note_values_across_a_unit_are_doubled_but_single_short_bar_kept():
    from scaneval.runners.harness import _fix_rhythm_scale
    halved = _u(1, 0, 'm5 | S: r/8 A4/4."sing" | B: R\nm6 | S: B4/4 B4/8 B4/8 | B: A2/8 A2/8 A2/4\nm7 | S: E5/2~ | B: R')
    normal = _u(1, 1, "m8 time=2/4 | S: F4/4 F4/4 | B: R\nm9 time=4/4 | S: C4/1 | B: R\nm10 | S: [C4 E4]/2 r/2 | B: R")
    notes = _fix_rhythm_scale([halved, normal], "4/4")
    assert halved.text.splitlines()[0] == 'm5 | S: r/4 A4/2."sing" | B: R'
    assert "B4/2 B4/4 B4/4" in halved.text and "E5/1~" in halved.text
    assert "F4/4 F4/4" in normal.text and len(notes) == 1


def test_missed_return_to_the_main_time_signature_is_inserted_not_rescaled():
    from scaneval.runners.harness import _fix_rhythm_scale
    a = _u(1, 0, "m1 time=4/4 | S: C4/1\nm2 time=2/4 | S: C4/2")
    b = _u(1, 1, "m3 | S: C4/1\nm4 | S: D4/2 E4/2")  # the 4/4 after the 2/4 bar was not written
    notes = _fix_rhythm_scale([a, b], "4/4")
    assert b.text.startswith("m3 time=4/4 |") and "C4/1" in b.text and len(notes) == 1


def test_uncertain_spots_without_second_reading_mark_whole_systems_and_undecided_disputes():
    from types import SimpleNamespace
    from scaneval.runners.harness import _uncertain, _uncertain_spots
    a = _u(1, 0, "m1 | S: F4/1\nm2 | S: F4/1")
    b = _u(1, 1, "m3 | S: F4/1")
    a.normal = {"ok": False, "traced": 3, "bend": 4.2, "tilt": 0.5, "cover": 0.7}
    b.normal = {"ok": True}
    d = [SimpleNamespace(verdict="neither", measure=3, part="S", part_index=0),
         SimpleNamespace(verdict="homr", measure=3, part="A", part_index=1)]
    spots = _uncertain_spots([a, b], d)
    assert [(s["first"], s["last"], s["part"]) for s in spots] == [(1, 2, None), (3, 3, 0)]
    assert _uncertain(spots, ["S", "A"])[0].startswith("m1-m2 all parts: uncertain")


def test_uncertain_spots_with_second_reading_mark_every_unconfirmed_cell():
    from scaneval.runners.harness import _uncertain, _uncertain_spots
    a = _u(1, 0, "m1 | S: F4/1 | A: D4/1\nm2 | S: F4/1 | A: D4/1")
    b = _u(1, 1, "m3 | S: F4/1 | A: D4/1")
    a.normal, b.normal = {"ok": False, "traced": 1}, {"ok": True, "traced": 2}
    status = {("p1s1", 0, 0): "confirmed", ("p1s1", 0, 1): "homr",  # homr verdict on a bad image: not vouched for
              ("p1s1", 1, 0): "unread", ("p1s1", 1, 1): "confirmed",
              ("p1s2", 0, 0): "homr", ("p1s2", 0, 1): "rhythm"}  # homr verdict on a normal image: trusted
    spots = _uncertain_spots([a, b], [], status)
    assert sorted((s["first"], s["part"]) for s in spots) == [(1, 1), (2, 0), (3, 1)]
    assert any(t.startswith("m3 A: uncertain (second reading has another rhythm") for t in _uncertain(spots, ["S", "A"]))


def test_key_change_in_the_second_to_last_system_is_kept():
    from scaneval.runners.harness import _stabilize_keys
    us = [_u(1, i, f"m{i + 1} key={k} | S: F4/1") for i, k in enumerate([0, 0, 0, 3, 3])]
    assert _stabilize_keys(us, 0) == [] and us[3].text.startswith("m4 key=3")


def test_units_claiming_the_same_measure_number_lose_nothing():
    from scaneval.runners.harness import _resolve_overlaps
    a = _u(1, 0, "m1 | S: C4/1\nm2 | S: D4/1\nm3 | S: E4/1")
    b = _u(1, 1, "m3 | S: G4/2 A4/2\nm4 | S: B4/1")  # a different m3: keep it, count on
    c = _u(1, 2, "m5 | S: C5/1\nm6 | S: D5/1")
    d = _u(1, 3, "m6 | S: D5/1\nm7 | S: E5/1")  # its first measure is c's last one read again
    notes = _resolve_overlaps([a, b, c, d])
    assert b.text.splitlines()[0].startswith("m4 | S: G4/2") and c.text.startswith("m6 ")
    assert d.text == "m8 | S: E5/1" and len(notes) == 2


def test_sheets_are_put_in_the_order_of_their_first_measure():
    from scaneval.runners.harness import _order_sheets
    a, b, c = ("A", [{"first": 1}, {"first": 9}]), ("B", [{"first": 45}, {"first": 50}]), ("C", [{"first": 24}, {"first": 30}])
    out, note = _order_sheets([a, b, c])
    assert [x[0] for x in out] == ["A", "C", "B"] and note
    assert _order_sheets([a, ("B", [{"first": None}]), c]) == ([a, ("B", [{"first": None}]), c], [])  # unknown: leave
    assert _order_sheets([a, c, b])[1] == []


def test_page_order_is_checked_against_measure_counts():
    from scaneval.runners.harness import _renumber, _reorder_units
    def unit(page, k, first, n):
        u = _u(page, k, "\n".join(f"m{first + i} | S: C4/1" for i in range(n)))
        u.first = first
        return u
    # true order of the photos: 1, 2, 4, 3; photo 2's numbers were misread as 34 and 39 (really 14, 19)
    us = [unit(1, 0, 1, 8), unit(1, 1, 9, 5), unit(4, 0, 22, 4), unit(4, 1, 26, 4),
          unit(3, 0, 30, 8), unit(3, 1, 38, 4), unit(2, 0, 34, 5), unit(2, 1, 39, 3)]
    out, notes = _reorder_units(us)
    assert [u.page for u in out] == [1, 1, 2, 2, 4, 4, 3, 3] and out[2].first is None
    _renumber(out)
    assert [int(u.text.split()[0][1:]) for u in out] == [1, 9, 14, 19, 22, 26, 30, 38]


def test_page_order_stays_when_one_system_has_a_measure_too_many():
    from scaneval.runners.harness import _reorder_units
    def unit(page, k, first, n):
        u = _u(page, k, "\n".join(f"m{first + i} | S: C4/1" for i in range(n)))
        u.first = first
        return u
    # Love of my Life: the first system was read with 7 measures instead of 6; the order is right
    us = [unit(1, 0, 1, 7), unit(1, 1, 7, 5), unit(1, 2, 12, 5), unit(2, 0, 17, 7), unit(2, 1, 24, 6),
          unit(2, 2, 30, 6), unit(2, 3, 36, 6), unit(3, 0, 42, 4), unit(3, 1, 46, 5), unit(3, 2, 51, 4), unit(3, 3, 55, 5)]
    out, notes = _reorder_units(us)
    assert [u.page for u in out] == [1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3]


def test_pdf_pages_keep_their_order_and_a_pickup_starts_at_measure_0():
    from scaneval.runners.harness import _renumber, _reorder_units
    def unit(page, k, first, n):
        u = _u(page, k, "\n".join(f"m{first + i} | S: C4/1" for i in range(n)))
        u.first = first
        return u
    def lot_like_christmas():  # pickup + 2 measures, then 2 per system; pages 4-5 one per system
        return [unit(1, 0, 1, 3), unit(1, 1, 3, 2), unit(1, 2, 5, 2), unit(2, 0, 7, 2), unit(2, 1, 9, 2),
                unit(2, 2, 11, 2), unit(3, 0, 13, 2), unit(3, 1, 15, 2), unit(4, 0, 17, 1), unit(4, 1, 18, 1),
                unit(4, 2, 19, 1), unit(5, 0, 20, 1), unit(5, 1, 21, 2)]
    out, notes = _reorder_units(lot_like_christmas())
    assert [u.page for u in out][0] == 4  # as photos the pickup made pages 4, 5 fit better (harness-v29)
    out, notes = _reorder_units(lot_like_christmas(), fixed=True)
    assert [u.page for u in out] == sorted(u.page for u in out) and "pickup" in notes[0]
    _renumber(out)
    assert [int(u.text.split()[0][1:]) for u in out][:4] == [0, 3, 5, 7]
    # without a pickup nothing moves
    out, notes = _reorder_units([unit(1, 0, 1, 2), unit(1, 1, 3, 2)], fixed=True)
    assert out[0].first == 1 and not notes


def test_system_keys_are_checked_against_the_second_reading(tmp_path, monkeypatch):
    from scaneval.runners.harness import _system_keys_from_second_reading
    # Feeling Good m39: a change to one sharp read as six; homr has one sharp on all five staves
    us = [_u(1, 0, "m37 key=6 time=12/8 | S: E4/1"), _u(1, 1, "m39 key=6 | S: E4/1\nm40 | S: E4/1"),
          _u(2, 0, "m41 | S: E4/1")]
    for u, keys in zip(us, ([6] * 5, [1] * 5, [6, 6, 1, 6, 1])):
        (tmp_path / f"{u.label}.homr.log").write_text("Writing XML [[" + ", newline, ".join(
            f"clef_G2, keySignature_{k}, note_1 E4 _ _ _ upper" for k in keys) + "]]")
    notes = _system_keys_from_second_reading(us, tmp_path, 6)
    assert us[0].text.startswith("m37 key=6") and us[1].text.startswith("m39 key=1 |") and len(notes) == 1
    assert us[2].text.startswith("m41 |")  # homr has 6 on only 3 of 5 staves (60 %): left as read
    monkeypatch.setenv("ARBITER_SYSTEM_KEYS", "0")
    assert _system_keys_from_second_reading([_u(1, 0, "m1 key=0 | S: E4/1")], tmp_path, 0) == []


def test_clef_of_each_part_goes_into_every_system_prompt():
    from scaneval.runners.harness import _clef_hint
    assert "octave BELOW" in _clef_hint({"id": "T", "clef": "treble8"}) and "bass clef" in _clef_hint({"id": "B", "clef": "Bass"})
    assert _clef_hint({"id": "S"}) == "" and _clef_hint({"id": "S", "clef": "alto"}) == ""


def test_opening_key_is_corrected_from_the_second_reading(tmp_path):
    from scaneval.runners.harness import _key_from_second_reading
    us = [_u(1, 0, "m1 key=-5 time=4/4 | S: G4/1"), _u(1, 1, "m2 key=-5 | S: G4/1"), _u(2, 0, "m3 key=2 | S: G4/1")]
    for u, keys in zip(us, ([-4] * 6, [-4] * 5 + [-2], [2] * 8)):
        (tmp_path / f"{u.label}.homr.log").write_text(" ".join(f"keySignature_{k}" for k in keys))
    notes, key = _key_from_second_reading(us, tmp_path, -5)
    assert key == -4 and notes and us[0].text.startswith("m1 key=-4 time=4/4") and us[1].text.startswith("m2 key=-4")
    assert us[2].text.startswith("m3 key=2")                     # a later key of the piece is left alone
    assert _key_from_second_reading(us, tmp_path, -4) == ([], -4)  # agreement: nothing happens


def test_measure_counts_of_the_second_reading_correct_wrong_located_numbers():
    from types import SimpleNamespace
    from scaneval.runners.harness import _counts_from_second_reading
    def unit(k, first, last, n):
        u = _u(1, k, "\n".join(f"m{first + i} | S: C4/1" for i in range(n)))
        u.first, u.last = first, last
        return u
    staff = lambda n: SimpleNamespace(measures=[[]] * n)
    # the second system really starts at m59; located as 60, so the first one was told to end at m59
    a, b, c = unit(0, 53, 59, 7), unit(1, 60, 65, 6), unit(2, 66, None, 8)
    hr = {"p1s1": [staff(6)] * 4, "p1s2": [staff(7)] * 4, "p1s3": [staff(8), staff(8), staff(7), staff(8)]}  # last: no agreement
    notes, want = _counts_from_second_reading([a, b, c], hr)
    assert want == {"p1s1": 6, "p1s2": 7} and (a.first, a.last, b.first, b.last, c.first) == (53, 58, 59, 65, 66)
    assert b.text.startswith("m59 ") and len(notes) == 2


def test_a_misread_key_change_inside_a_system_is_corrected_by_the_two_systems_after_it():
    from scaneval.runners.harness import _stabilize_keys
    us = [_u(1, 0, "m1 key=3 | S: F4/1\nm2 key=-3 | S: F4/1"),  # the change to no accidentals, read as three flats
          _u(1, 1, "m3 key=0 | S: F4/1"), _u(1, 2, "m4 key=0 | S: F4/1\nm5 key=-5 | S: F4/1"), _u(2, 0, "m6 key=-5 | S: F4/1")]
    notes = _stabilize_keys(us, 3)
    assert "m2 key=0 " in us[0].text and us[1].text.startswith("m3 key=0") and us[2].text.startswith("m4 key=0")
    assert len(notes) == 1 and "corrected to key=0" in notes[0]
    # one deviating system after a change is still a misread of that system
    us = [_u(1, 0, "m1 key=3 | S: F4/1\nm2 key=-3 | S: F4/1"), _u(1, 1, "m3 key=0 | S: F4/1"), _u(1, 2, "m4 key=-3 | S: F4/1")]
    _stabilize_keys(us, 3)
    assert "m2 key=-3 " in us[0].text and us[1].text.startswith("m3 key=-3")


def test_fix_accidentals_carries_the_key_from_system_to_system():
    # harness-v24: the key change in the first system decides R1 in the second
    from types import SimpleNamespace
    from scaneval.runners.harness import _fix_accidentals
    units = [SimpleNamespace(label="p1s1", index=0, text="m1 key=0 | T: C4/1\nm2 key=3 | T: C4/1"),
             SimpleNamespace(label="p1s2", index=1, text="m3 | T: Cb4/2 Fbb4/2")]
    notes = _fix_accidentals(units, 0)
    assert units[1].text == "m3 | T: Cn4/2 Fb4/2"
    assert len(notes) == 2 and notes[0].startswith("p1s2 accidental m3 T")


def test_measure_count_from_two_staves_only_where_the_page_has_fewer_staves_than_parts():
    from types import SimpleNamespace
    from scaneval.runners.harness import _counts_from_second_reading
    st = lambda n: SimpleNamespace(measures=[[]] * n)
    units = [SimpleNamespace(label="p1s1", first=1, last=4, staves=2, text=""),
             SimpleNamespace(label="p1s2", first=5, last=8, staves=2, text="")]
    notes, want = _counts_from_second_reading(units, {"p1s1": [st(5), st(5)], "p1s2": [st(5), st(5)]}, n_parts=4)
    assert want == {"p1s1": 5, "p1s2": 5} and units[0].last == 5 and units[1].first == 6
    open_ = [SimpleNamespace(label="p1s1", first=1, last=4, staves=4, text="")]  # homr found 2 of 4 staves
    assert _counts_from_second_reading(open_, {"p1s1": [st(5), st(5)]}, n_parts=4)[1] == {}


def test_pickup_and_measure_split_over_two_lines_are_short_on_purpose():
    from scaneval.runners.harness import _short_measures_allowed
    parts = ["S", "A"]
    mm = ["m1 S: 1 vs 4", "m1 A: 1 vs 4",  # pickup
          "m5 S: 3 vs 4", "m5 A: 3 vs 4", "m6 S: 1 vs 4", "m6 A: 1 vs 4",  # 3 + 1 beats
          "m9 S: 3 vs 4", "m9 A: 2 vs 4"]  # parts disagree: a real problem
    assert _short_measures_allowed(mm, parts, [1, 2, 3, 4, 5, 6, 7, 8, 9]) == {1, 5, 6}


def test_two_staff_systems_pass_homr_measure_lengths_to_the_repair():
    from types import SimpleNamespace
    from fractions import Fraction as F
    from scaneval.homr import Event, Staff
    from scaneval.runners.harness import _counts_from_second_reading, _lengths_hint
    q = lambda: Event(False, "4", [("C", 4, None)])
    bars = lambda lens, extra=None: Staff("treble", [[q() for _ in range(n)] for n in lens])
    units = [SimpleNamespace(label="p1s2", first=6, last=None, staves=2, text="")]
    lens = {}
    # read as 2 parts of two voices each (staves = parts = 2): the count still comes from 2 staves
    _, want = _counts_from_second_reading(units, {"p1s2": [bars([1, 4, 4, 4, 3]), bars([2, 4, 4, 4, 3])]},
                                          n_parts=2, lengths=lens)
    assert want == {"p1s2": 5} and lens["p1s2"] == [None, F(4), F(4), F(4), F(3)]
    hint = _lengths_hint(lens["p1s2"])
    assert "?, 4, 4, 4, 3" in hint and "own measure" in hint
    assert _lengths_hint([F(4)] * 4) == "" and _lengths_hint(None) == ""


def test_percussion_staves_are_read_in_a_job_of_their_own(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from PIL import Image
    from scaneval.runners import harness as H
    r = H.HarnessRunner.from_method("harness:openai:gpt-6.1-terra:none+aux=low")
    page = Image.new("L", (1000, 1400), 255)
    monkeypatch.setattr(r, "prepare_pages", lambda piece, kind: ([page], [[]], []))
    monkeypatch.setattr(r, "_overview", lambda pages: ({"parts": [{"id": "S"}], "time": "2/4",
                                                        "percussion": [{"id": "VP", "name": "VP"}, {"id": "CL", "name": "Hand Clap"}]}, None))
    monkeypatch.setattr(r, "_locate", lambda p: ([{"left": 0.0, "right": 1.0, "systems": [{"top": 0.1, "bottom": 0.4, "first": 1, "staves": 3}]}], None))

    def fake_transcribe(u, user):
        u.text = "m1 time=2/4 | S: C5/2\nm2 | S: D5/2"
    asked = []

    def fake_call(system, images, user, **kw):
        asked.append((kw.get("stage"), user))
        return SimpleNamespace(text="```perc\nm1 | VP: F4/4 C5/4 | CL: r/4 B4x/4\nm2 | VP: F4/2 | CL: R\n```", meta={})
    monkeypatch.setattr(r, "_transcribe", fake_transcribe)
    monkeypatch.setattr(r, "_call", fake_call)
    monkeypatch.setattr(r, "_out", lambda path, calls, t0, error=None, extra=None: (path, error, extra))
    path, error, extra = r.run({"id": "x"}, "pdf", tmp_path)
    assert error is None and [s for s, _ in asked] == ["percussion"]
    assert "measure 1 and ends at measure 2" in asked[0][1] and "VP=VP; CL=Hand Clap" in asked[0][1]
    assert extra["percussion"]["parts"] == ["Vocal Percussion", "Body Percussion"]
    from scaneval import percussion as P
    tr = P.tracks(path.read_text())
    assert [h.cls for h in tr["vp"][0][0]] == ["kick", "snare"] and [h.cls for h in tr["body"][0][0]] == ["clap"]
    monkeypatch.setenv("HARNESS_PERC", "0")
    asked.clear()
    path, error, extra = r.run({"id": "x"}, "pdf", tmp_path / "off")
    assert asked == [] and extra["percussion"] is None


def _homr_xml(staves):
    """A minimal homr MusicXML: staves = [[(clef or None, [(step, octave), ...]), ...per measure], ...]."""
    parts = []
    for i, measures in enumerate(staves):
        ms = []
        for j, (clef, notes) in enumerate(measures):
            attr = ""
            if clef:
                sign, _, oc = clef.partition("-")
                attr = (f"<attributes><clef><sign>{sign}</sign><line>2</line>"
                        + (f"<clef-octave-change>-{oc}</clef-octave-change>" if oc else "") + "</clef></attributes>")
            ns = "".join(f"<note><pitch><step>{s}</step><octave>{o}</octave></pitch><duration>1</duration></note>"
                         for s, o in notes)
            ms.append(f'<measure number="{j + 1}">{attr}{ns}</measure>')
        parts.append(f'<part id="P{i}">{"".join(ms)}</part>')
    return f"<score-partwise>{''.join(parts)}</score-partwise>"


def test_a_clef_change_to_treble8_is_read_from_the_second_reading(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from scaneval.runners import harness
    hdir = tmp_path / "homr"
    hdir.mkdir()
    # alto: plain treble in m1, a treble clef with an 8 below from m2 on; homr writes the notes as
    # they sound (an octave below the written ones), the LLM read them as written
    (hdir / "p1s1.musicxml").write_text(_homr_xml([
        [("G", [("G", 4)] * 4), (None, [("A", 4)] * 4), (None, [("B", 4)] * 4)],
        [("G", [("D", 4)] * 4), ("G-1", [("D", 4)] * 4), (None, [("E", 4)] * 4)],
    ]))
    (hdir / "p1s2.musicxml").write_text(_homr_xml([
        [("G", [("G", 4)] * 4), (None, [("G", 4)] * 4)],
        [("G-1", [("D", 4)] * 4), ("G", [("D", 4)] * 4)],
    ]))
    units = [SimpleNamespace(label="p1s1", text="\n".join([
                 "m1 key=0 time=4/4 | S: G4/4 G4/4 G4/4 G4/4 | A: D4/4 D4/4 D4/4 D4/4",
                 'm2 | S: A4/4 A4/4 A4/4 A4/4 | A: D5/4"la" D5/4 D5/4 D5/4',
                 "m3 | S: B4/4 B4/4 B4/4 B4/4 | A: E5/4 E5/4 E5/4 E5/4"])),
             SimpleNamespace(label="p1s2", text="\n".join([
                 "m4 | S: G4/4 G4/4 G4/4 G4/4 | A: D5/4 D5/4 D5/4 D5/4",
                 "m5 | S: G4/4 G4/4 G4/4 G4/4 | A: D4/4 D4/4 D4/4 D4/4"]))]
    parts = [{"id": "S", "clef": "treble"}, {"id": "A", "clef": "treble"}]
    notes, changes = harness._system_clefs_from_second_reading(units, hdir, parts)
    assert 'A: D4/4"la" D4/4 D4/4 D4/4' in units[0].text and "A: E4/4 E4/4" in units[0].text
    assert "A: D4/4 D4/4 D4/4 D4/4" in units[1].text.splitlines()[0]
    assert units[1].text.splitlines()[1].endswith("A: D4/4 D4/4 D4/4 D4/4")
    assert "S: A4/4" in units[0].text  # the soprano is untouched
    assert changes == {"A": [("2", "treble8"), ("5", "treble")]}
    assert len(notes) == 2
    # the clef changes reach the MusicXML, the pitches stay as written in the text
    from scaneval import scoretext
    text = "PARTS: S=Soprano; A=Alto\nCLEFS: S=treble; A=treble; A@2=treble8; A@5=treble\n" + \
        "\n".join(ln for u in units for ln in u.text.splitlines()) + "\n"
    score, _ = scoretext.parse(text)
    alto = score.parts[1]
    kinds = [(m.number, type(c).__name__) for m in alto.getElementsByClass("Measure") for c in m.getElementsByClass("Clef")]
    assert kinds == [(1, "TrebleClef"), (2, "Treble8vbClef"), (5, "TrebleClef")]
    assert alto.measure(2).notes[0].pitch.nameWithOctave == "D4"
    # the other direction is not taken: a treble8 part that homr reads as a plain treble stays
    units2 = [SimpleNamespace(label="p1s2", text="m4 | S: G4/4 G4/4 G4/4 G4/4 | A: D4/4 D4/4 D4/4 D4/4\n"
                                                 "m5 | S: G4/4 G4/4 G4/4 G4/4 | A: D4/4 D4/4 D4/4 D4/4")]
    before = units2[0].text
    assert harness._system_clefs_from_second_reading(units2, hdir, [{"id": "S", "clef": "treble"},
                                                                    {"id": "A", "clef": "treble8"}]) == ([], {})
    assert units2[0].text == before
    monkeypatch.setenv("HARNESS_SYSTEM_CLEFS", "0")
    assert harness._system_clefs_from_second_reading(units, hdir, parts) == ([], {})


def test_the_clef_question_keeps_homrs_8_only_where_the_crop_shows_it(tmp_path):
    import cv2
    import pytest
    import numpy as np
    from types import SimpleNamespace
    from scaneval.runners import harness
    hdir = tmp_path / "homr"
    hdir.mkdir()
    xml = _homr_xml([
        [("G", [("G", 4)] * 4), (None, [("A", 4)] * 4)],
        [("G-1", [("D", 4)] * 4), (None, [("D", 4)] * 4)],
    ])
    # positions as homr writes them: staff 1 around y=100, staff 2 around y=300, notes from x=200 on
    parts = xml.split("<part ")
    out = [parts[0]]
    for i, part in enumerate(parts[1:]):
        k = [0]

        def pos(m, i=i):
            k[0] += 1
            return f"<!-- imgpos: {150 + 60 * k[0]}, {100 + 200 * i} --><note>"
        out.append(__import__("re").sub(r"<note>", pos, part))
    for lab in ("p1s1", "p1s2"):
        (hdir / f"{lab}.musicxml").write_text("<part ".join(out))
        cv2.imwrite(str(hdir / f"{lab}.jpg"), np.full((400, 800), 255, np.uint8))
    units = [SimpleNamespace(label=l, text=f"m{n} key=0 time=4/4 | S: G4/4 G4/4 G4/4 G4/4 | A: D5/4 D5/4 D5/4 D5/4\n"
                                         f"m{n + 1} | S: A4/4 A4/4 A4/4 A4/4 | A: D5/4 D5/4 D5/4 D5/4")
             for l, n in (("p1s1", 1), ("p1s2", 3))]
    answers = {"p1s1": '{"clef": "treble"}', "p1s2": '{"clef": "treble8"}'}
    asked, calls = [], []

    def call(system, images, user):
        assert images[0][0] == "image/png" and "start of the staff" in user
        asked.append(images[0][1])
        return SimpleNamespace(text=answers["p1s1" if len(asked) == 1 else "p1s2"], cost_usd=0.001)
    notes, changes = harness._system_clefs_from_second_reading(
        units, hdir, [{"id": "S", "clef": "treble"}, {"id": "A", "clef": "treble"}], call=call, calls=calls)
    assert len(asked) == 2 and len(calls) == 2
    assert "A: D5/4" in units[0].text  # the crop shows no 8: homr's clef not taken
    assert "A: D4/4" in units[1].text and "A: D5" not in units[1].text  # the crop shows the 8
    assert changes == {"A": [("3", "treble8")]}
    assert any("not taken" in n for n in notes)

    # a failed question (an API error, not a fatal one) keeps homr's reading and the step goes on
    for u, n in zip(units, (1, 3)):
        u.text = (f"m{n} key=0 time=4/4 | S: G4/4 G4/4 G4/4 G4/4 | A: D5/4 D5/4 D5/4 D5/4\n"
                  f"m{n + 1} | S: A4/4 A4/4 A4/4 A4/4 | A: D5/4 D5/4 D5/4 D5/4")

    def broken(system, images, user):
        raise RuntimeError("spend limit")
    calls = []
    notes, changes = harness._system_clefs_from_second_reading(
        units, hdir, [{"id": "S", "clef": "treble"}, {"id": "A", "clef": "treble"}], call=broken, calls=calls)
    assert calls == [] and "A: D4/4" in units[0].text and "A: D4/4" in units[1].text
    assert changes == {"A": [("1", "treble8")]}
    assert sum("failed" in n for n in notes) == 2

    def fatal(system, images, user):
        raise harness.llm.FatalLLMError("bad key")
    for u, n in zip(units, (1, 3)):
        u.text = (f"m{n} key=0 time=4/4 | S: G4/4 G4/4 G4/4 G4/4 | A: D5/4 D5/4 D5/4 D5/4\n"
                  f"m{n + 1} | S: A4/4 A4/4 A4/4 A4/4 | A: D5/4 D5/4 D5/4 D5/4")
    with pytest.raises(harness.llm.FatalLLMError):
        harness._system_clefs_from_second_reading(
            units, hdir, [{"id": "S", "clef": "treble"}, {"id": "A", "clef": "treble"}], call=fatal, calls=[])


def test_the_clef_crop_follows_the_staff_lines_not_the_notes(tmp_path):
    """Daft Punk p5s1-p6s2: the alto sings high above its lines; a crop placed by the notes' heights
    cut off the small 8 below the clef."""
    import cv2
    import numpy as np
    from scaneval.runners import harness
    img = np.full((600, 900), 255, np.uint8)
    for top in (100, 380):  # two staves, space 12
        for i in range(5):
            cv2.line(img, (20, top + 12 * i), (880, top + 12 * i), 0, 2)
    cv2.rectangle(img, (60, 380 + 48 + 22), (70, 380 + 48 + 34), 0, -1)  # the "8" below staff 2
    path = tmp_path / "s.jpg"
    cv2.imwrite(str(path), img)
    positions = [[[(200, 124), (300, 124)]], [[(200, 330), (300, 335)]]]  # staff 2's notes far above it
    png = harness.clef_crop(path, positions, 1, 0)
    crop = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
    z = crop.shape[0] / 360
    lines = [y for y in range(crop.shape[0]) if (crop[y] < 128).mean() > 0.8]
    assert len(lines) >= 5  # all five lines in the crop
    assert (crop[int(max(lines) + 5):, :] < 128).any()  # and the 8 below them
    assert z == 1


def test_measures_after_the_clef_change_follow_when_the_part_wrote_them_an_octave_high_too(tmp_path):
    """2026-12-18 run, Daft Punk p9s1: homr's alto has a treble8 clef in m69-m70 and a plain treble
    from m71; the reading wrote all four measures an octave high (m71-m72 too). Before, the plain-
    treble measures counted against the change and nothing was moved."""
    from types import SimpleNamespace
    from scaneval.runners import harness
    hdir = tmp_path / "homr"
    hdir.mkdir()
    (hdir / "p1s1.musicxml").write_text(_homr_xml([
        [("G", [("G", 4)] * 4), (None, [("A", 4)] * 4), ("G", [("B", 4)] * 4), (None, [("C", 5)] * 4)],
        [("G-1", [("D", 4)] * 4), (None, [("E", 4)] * 4), ("G", [("C", 4)] * 4), (None, [("D", 4)] * 4)],
    ]))
    text = "\n".join([
        "m1 key=0 time=4/4 | S: G4/4 G4/4 G4/4 G4/4 | A: D5/4 D5/4 D5/4 D5/4",
        "m2 | S: A4/4 A4/4 A4/4 A4/4 | A: E5/4 E5/4 E5/4 E5/4",
        "m3 | S: B4/4 B4/4 B4/4 B4/4 | A: C5/4 C5/4 C5/4 C5/4",
        "m4 | S: C5/4 C5/4 C5/4 C5/4 | A: D5/4 D5/4 D5/4 D5/4"])
    parts = [{"id": "S", "clef": "treble"}, {"id": "A", "clef": "treble"}]
    u = SimpleNamespace(label="p1s1", text=text)
    notes, changes = harness._system_clefs_from_second_reading([u], hdir, parts)
    lines = u.text.splitlines()
    assert [ln.split("| A: ")[1].split()[0] for ln in lines] == ["D4/4", "E4/4", "C4/4", "D4/4"]
    assert changes == {"A": [("1", "treble8"), ("3", "treble")]}  # the 8 only where homr reads it
    assert any("after the clef change in m3-m4" in n for n in notes)
    # a plain-treble measure the part wrote as homr reads it stays: only the treble8 measures move
    text2 = text.replace("m3 | S: B4/4 B4/4 B4/4 B4/4 | A: C5/4 C5/4 C5/4 C5/4",
                         "m3 | S: B4/4 B4/4 B4/4 B4/4 | A: C4/4 C4/4 C4/4 C4/4").replace(
                         "A: D5/4 D5/4 D5/4 D5/4\n", "A: D5/4 D5/4 D5/4 D5/4\n", 1)
    text2 = text2.replace("m4 | S: C5/4 C5/4 C5/4 C5/4 | A: D5/4 D5/4 D5/4 D5/4",
                          "m4 | S: C5/4 C5/4 C5/4 C5/4 | A: D4/4 D4/4 D4/4 D4/4")
    u2 = SimpleNamespace(label="p1s1", text=text2)
    notes, changes = harness._system_clefs_from_second_reading([u2], hdir, parts)
    assert [ln.split("| A: ")[1].split()[0] for ln in u2.text.splitlines()] == ["D4/4", "E4/4", "C4/4", "D4/4"]
    assert not any("after the clef change" in n for n in notes)


def _lead_with_a_plain_clef(tmp_path, first8="G-1"):
    """Two parts, three systems of two measures. The lead T has a treble clef with an 8 below; a plain
    treble clef stands before m2 (end of p1s1), one with an 8 after the first note of m4 (p1s2). homr
    misses both small clefs and reads p1s2 as plain; the reading wrote m2-m4 an octave low."""
    import cv2
    import numpy as np
    from types import SimpleNamespace
    hdir = tmp_path / "homr"
    hdir.mkdir(exist_ok=True)

    def xml(clef, octaves):
        staves = _homr_xml([[("G", [("G", 4)] * 4), (None, [("G", 4)] * 4)],
                            [(clef, [("D", o) for o in octaves[:4]]), (None, [("D", o) for o in octaves[4:]])]])
        out = []
        for i, part in enumerate(staves.split("<part ")):
            k = [0]

            def pos(m, i=i):
                k[0] += 1
                return f"<note><!-- imgpos: {120 + 80 * k[0]}, {200 * i - 76} -->"
            out.append(re.sub(r"<note>", pos, part))
        return "<part ".join(out)
    img = np.full((420, 900), 255, np.uint8)
    for top in (100, 300):
        for j in range(5):
            cv2.line(img, (20, top + 12 * j), (880, top + 12 * j), 0, 2)
    for lab, clef, octs in (("p1s1", first8, [3] * 8), ("p1s2", "G", [4] * 8), ("p1s3", "G-1", [3] * 8)):
        (hdir / f"{lab}.musicxml").write_text(xml(clef, octs))
        cv2.imwrite(str(hdir / f"{lab}.jpg"), img)
    units = [SimpleNamespace(label=f"p1s{s + 1}", text="\n".join(
                 f"m{m} | S: G4/4 G4/4 G4/4 G4/4 | T: D3/4\"la\" D3/4 D3/4 D3/4" for m in (2 * s + 1, 2 * s + 2)))
             for s in range(3)]
    return hdir, units, [{"id": "S", "clef": "treble"}, {"id": "T", "clef": "treble8"}]


def _answers(*texts):
    from types import SimpleNamespace
    left, asked = list(texts), []

    def call(system, images, user):
        asked.append(("ruler" in user, len(images)))
        return SimpleNamespace(text=left.pop(0), cost_usd=0.001)
    return call, asked


def test_a_plain_treble_clef_inside_a_treble8_part_is_taken_where_it_is_printed(tmp_path):
    """Human Heart, 2026-12-22: the lead's plain treble clef in m23-m30 (39 notes an octave low)."""
    from scaneval.runners import harness
    hdir, units, parts = _lead_with_a_plain_clef(tmp_path)
    # items at x = 200, 280, ... 760: the clef before m2 at 480 (no. 12), the one in m4 at 560 (no. 14)
    call, asked = _answers('{"clef": "treble"}', '{"clefs": [{"clef": "treble", "at": 12}]}',
                           '{"clefs": [{"clef": "treble8", "at": 14}]}')
    calls = []
    notes, changes = harness._plain_clefs_from_second_reading(units, hdir, parts, call=call, calls=calls)
    assert [a[0] for a in asked] == [False, True, True] and len(calls) == 3
    t = [ln.split("| T: ")[1] for u in units for ln in u.text.splitlines()]
    low, high = 'D3/4"la" D3/4 D3/4 D3/4', 'D4/4"la" D4/4 D4/4 D4/4'
    assert t == [low, high, high, 'D4/4"la" D3/4 D3/4 D3/4', low, low]
    assert all("S: G4/4 G4/4 G4/4 G4/4" in ln for u in units for ln in u.text.splitlines())
    assert changes == {"T": [("2", "treble"), ("5", "treble8")]}
    assert any("m2-m4" in n for n in notes)


def test_a_plain_treble_clef_needs_every_proof(tmp_path, monkeypatch):
    from scaneval.runners import harness
    go = lambda *texts, **kw: _run_plain(harness, tmp_path, texts, **kw)
    # the opening clef has its 8 after all, or no readable answer: homr missed it, nothing more is asked
    assert go('{"clef": "treble8"}') == (True, {}, 1)
    assert go("I cannot tell") == (True, {}, 1)
    # no plain clef found in the staff before
    assert go('{"clef": "treble"}', '{"clefs": []}') == (True, {}, 2)
    # no way back found in the last staff
    assert go('{"clef": "treble"}', '{"clefs": [{"clef": "treble", "at": 12}]}', "none") == (True, {}, 3)
    # a part printed without an 8 more often than with one costs no question
    assert go(first8="G") == (True, {}, 0)
    # without a model, or switched off, nothing is done
    hdir, units, parts = _lead_with_a_plain_clef(tmp_path)
    assert harness._plain_clefs_from_second_reading(units, hdir, parts) == ([], {})
    monkeypatch.setenv("HARNESS_SYSTEM_CLEFS", "0")
    assert go() == (True, {}, 0)


def _run_plain(harness, tmp_path, texts, **kw):
    hdir, units, parts = _lead_with_a_plain_clef(tmp_path, **kw)
    if kw:  # p1s3 too: homr sees no 8 anywhere
        (hdir / "p1s3.musicxml").write_text((hdir / "p1s2.musicxml").read_text())
    before = [u.text for u in units]
    call, asked = _answers(*texts)
    _, changes = harness._plain_clefs_from_second_reading(units, hdir, parts, call=call, calls=[])
    return [u.text for u in units] == before, changes, len(asked)


def test_the_place_of_a_clef_survives_a_note_position_that_is_far_off():
    from scaneval.runners.harness import _items_left_of
    items = [(x, 0, True) for x in (1382, 1419, 1123, 1604, 1700)]
    assert _items_left_of(items, 1550) == 3 and _items_left_of(items, 1650) == 4
    assert _items_left_of(items, 1900) == 5 and _items_left_of(items, 1000) == 0
