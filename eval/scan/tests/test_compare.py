"""Original and notes beside each other: the drawn page of test_places.py, no model and no second reader."""
import pytest

from scaneval import compare, places, scoretext
from test_places import H, SPACE, W, _job, _page

# the heads on the drawn page stand at 300, 450 | 700, 850 | 1100, 1300 on every staff, on the middle line
SYSTEM = [(0, 300), (2, 450)], [(0, 700), (2, 850)], [(0, 1100), (2, 1300)]
TEXT = "PARTS: S=Soprano; A=Alto\n" + "\n".join(
    f"m{i}{' time=4/4' if i == 1 else ''} | S: B4/2 B4/2 | A: B4/2 B4/2" for i in range(1, 7)) + "\n"


def _located(tmp_path, page):
    _job(tmp_path, page)
    out = tmp_path / "prediction.musicxml"
    scoretext.to_musicxml(TEXT, out)
    return places.located(tmp_path, out)


@pytest.mark.parametrize("lean,bend", [(0.0, 0.0), (0.1, 0.0), (-0.08, 25.0)])
def test_staves_and_beats_follow_the_page(tmp_path, lean, bend):
    printed, systems = _located(tmp_path, _page(lean, bend))
    assert [s["page"] for s in systems] == [1, 1] and [n for s in systems for n in s["numbers"]] == list("123456")
    assert len(printed) == 6
    for s, top in zip(systems, (200, 700)):
        assert s["of"] == [0, 1] and len(s["widths"]) == 3 and abs(s["widths"][1] - 400 / SPACE) < 0.8
        for staff, line in zip((0, 180), s["staves"]):
            assert len(line) == 3 * 4 + 1
            for x, y, dx, dy in line:
                x, middle = x * W, top + staff + 2 * SPACE
                assert abs(y * H - middle - bend * ((x - 800) / 700) ** 2) < 3
                assert abs(dy * H - 4 * SPACE) < 3 and abs(dx * W - lean * 4 * SPACE) < 3
        for line in s["notes"]:
            for m, (beats, want) in enumerate(zip(line, SYSTEM)):
                left, right = ((None, 600), (600, 1000), (1000, 1497))[m]
                assert [b for b, _ in beats] == [b for b, _ in want]
                if left is not None:  # the first barline of a system is where the staff starts
                    for (_, got), (_, x) in zip(beats, want):
                        assert abs(left + got * (right - left) - x) < 1.5 * SPACE


def test_a_system_that_cannot_be_placed_keeps_its_numbers(tmp_path):
    _job(tmp_path, _page())
    (tmp_path / "p1s1.jpg").unlink()
    out = tmp_path / "prediction.musicxml"
    scoretext.to_musicxml(TEXT, out)
    lost, found = places.located(tmp_path, out)[1]
    assert lost["page"] is None and lost["numbers"] == ["1", "2", "3"] and not lost.get("staves")
    assert found["page"] == 1


def test_beats_are_counted_in_quarters(tmp_path):
    out = tmp_path / "p.musicxml"
    scoretext.to_musicxml("PARTS: S=Soprano\nm1 time=3/8 | S: B4/8 r/8 C5/8\nm2 | S: R\n", out)
    part_of, notes, length = compare.lines_of(out)
    assert part_of == [0] and length == [1.5, 1.5]
    assert [(b, h) for b, h, _ in notes[0][0]] == [(0.0, [0.0]), (0.5, []), (1.0, [-0.5])]


class _Staff:
    def __init__(self, *beats):
        class E:  # one event of the second reader
            def __init__(self, dur, x):
                self.dur, self.x = dur, x
        self.phys, self.measures = None, [[E(*b) for b in beats]]


def test_a_second_reader_who_points_outside_the_measure_is_not_believed():
    place = lambda k, m, x: x / 100
    assert compare._seen([_Staff(("4", 20), ("2.", 50))], 1, place) == {0: [{0.0: 0.2, 1.0: 0.5}]}
    assert compare._seen([_Staff(("4", 20), ("2.", 130))], 1, place) == {0: [{}]}


def test_percussion_gets_the_staff_that_is_left():
    assert compare._filled([0, 1, None], [True, True, True], 3) == [0, 1, 2]
    assert compare._filled([0, None, None, 2], [True, True, False, True], 3) == [0, 1, None, 2]  # the silent one is not printed
    assert compare._filled([0, None], [True, True], 1) == [0, None]
