"""Other readings of uncertain places (readings.py), on made-up notes."""
import json

from scaneval import arbiter, homr, readings

PARTS = "PARTS: S=Sopran; A=Alt"
UNIT = "m1 key=1 | S: F4/4 Fn4/8 F4/8 r/2 | A: D4/2 D4/2\nm2 | S: G4/1 | A: B3/1\nm3 | S: A4/1 | A: C4/1"
FIRST = "m1 key=1 | S: F4/4 G4/4 r/2 | A: D4/2 D4/2\nm2 | S: A4/1 | A: B3/2\nm3 | S: B4/1 | A: C4/1"


def folder(tmp_path, spots, first=FIRST):
    (tmp_path / "homr").mkdir()
    (tmp_path / "scoretext.txt").write_text(PARTS + "\n" + UNIT)
    (tmp_path / "log.json").write_text(json.dumps({"uncertain_spots": spots, "units": [{"unit": "p1s1", "text": UNIT, "first_text": first}]}))
    return tmp_path


def test_a_cell_is_given_as_it_sounds():
    cell = arbiter.parse_cell("F4/4 Fn4/8 F4/8 r/2")
    # G major: the plain F is sharp, the natural holds until the barline.
    assert readings._of_cell(cell, 1) == [["4", "F#4"], ["8", "F4"], ["8", "F4"], ["2", ""]]


def test_only_marked_places_that_fill_the_measure_and_differ(tmp_path):
    w = folder(tmp_path, [{"first": 1, "last": 2, "part": 0}, {"first": 2, "last": 2, "part": 1}])
    assert readings.find(w) == [
        {"measure": 0, "part": 0, "notes": [["4", "F#4"], ["4", "G4"], ["2", ""]]},
        {"measure": 1, "part": 0, "notes": [["1", "A4"]]},  # the Alt's half note does not fill measure 2, measure 3 is certain
    ]


def test_the_second_readers_notes_come_first(tmp_path, monkeypatch):
    w = folder(tmp_path, [{"first": 2, "last": 2, "part": None}], first="")
    (w / "homr" / "p1s1.homr.log").write_text("")
    def staff(*measures):
        return homr.Staff("treble", [[homr.Event(not p, d, p) for d, p in m] for m in measures])
    f, d = ("F", 4, 0), ("D", 4, None)
    staves = [staff([("4", [("F", 4, 1)]), ("8", [f]), ("8", [f]), ("2", [])], [("1", [("C", 5, None)])], [("1", [("A", 4, None)])]),
              staff([("2", [d]), ("2", [d])], [("1", [("B", 3, None)])], [("1", [("C", 4, None)])])]
    monkeypatch.setattr(readings.homr, "read", lambda _: staves)
    assert readings.find(w) == [{"measure": 1, "part": 0, "notes": [["1", "C5"]]}]


def test_odd_durations_are_no_reading():
    assert readings._long([["4", "C4"], ["2", ""]]) == readings._long([["2.", "C4"]])
    assert readings._long([["4t.", "C4"]]) is None
