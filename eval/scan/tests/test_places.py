"""Where the measures lie on the original: a drawn page with leaning barlines, no model and no second reader."""
import json

import cv2
import numpy as np
import pytest

from scaneval import places, scoretext, sung

W, H, SPACE = 1600, 1200, 16


def _page(lean=0.0, bend=0.0):
    """Two systems of two staves with three measures each; barlines at 600 and 1000 (at the system's middle)."""
    g = np.full((H, W), 255, np.uint8)
    xs = np.arange(100, 1500)
    for top in (200, 700):
        for staff in (0, 180):
            for i in range(5):
                y = top + staff + i * SPACE + bend * ((xs - 800) / 700) ** 2
                for x, v in zip(xs, y):
                    g[int(v):int(v) + 2, x] = 0
            mid = top + 90 + 2 * SPACE
            for bar in (600, 1000, 1497):
                for v in range(top + staff, top + staff + 4 * SPACE + 2):
                    x = int(bar + lean * (v - mid))
                    y = int(v + bend * ((x - 800) / 700) ** 2)
                    g[y:y + 2, x:x + 3] = 0
            for x in (300, 450, 700, 850, 1100, 1300):  # notes: a head and a stem
                y = int(top + staff + 2 * SPACE + bend * ((x - 800) / 700) ** 2)
                cv2.ellipse(g, (x, y), (9, 7), 0, 0, 360, 0, -1)
                g[y - 50:y, x + 8:x + 10] = 0
    return g


def _job(tmp_path, page, notes=()):
    (tmp_path / "pages").mkdir()
    cv2.imwrite(str(tmp_path / "pages" / "page-001.png"), page)
    (tmp_path / "pages" / "pages.json").write_text(json.dumps([{"file": "page-001.png", "notes": list(notes)}]))
    units = []
    for k, first in enumerate((1, 4)):
        text = "\n".join(f"m{first + i} time=4/4 | S: C5/1 | A: C4/1" for i in range(3))
        units.append({"unit": f"p1s{k + 1}", "first": first, "last": first + 2, "text": text, "warped": False})
        cv2.imwrite(str(tmp_path / f"p1s{k + 1}.jpg"), page)
    systems = [{"top": t / H, "bottom": (t + 180 + 64) / H, "staves": 2} for t in (200, 700)]
    (tmp_path / "log.json").write_text(json.dumps({
        "overview": {"parts": [{"id": "S"}, {"id": "A"}]}, "prep_notes": [list(notes)],
        "located": [[{"left": 0.0, "right": 1.0, "systems": systems}]], "units": units}))


@pytest.mark.parametrize("lean,bend", [(0.0, 0.0), (0.1, 0.0), (-0.08, 25.0)])
def test_measures_follow_leaning_barlines_and_bent_staves(tmp_path, lean, bend):
    _job(tmp_path, _page(lean, bend))
    got = places.printed_measures(tmp_path)
    assert [m["number"] for m in got] == ["1", "2", "3", "4", "5", "6"]
    for m, bar in zip(got[:2], (600, 1000)):
        (_, _, tr, br, _, _) = m["shape"]
        mid = 200 + 90 + 2 * SPACE
        for x, y in (tr, br):  # the right side lies on the barline, above and below
            assert abs(x * W - (bar + lean * (y * H - mid))) < 9
        assert m["shape"][0][1] * H < 200 and br[1] * H > 200 + 180 + 64
        s, a = m["staves"]
        assert s[0][1] * H < 200 < 264 < s[5][1] * H < a[5][1] * H
    assert got[3]["shape"][0][1] > got[0]["shape"][5][1]  # the second system starts below the first


def test_the_turn_of_a_page_is_undone(tmp_path):
    _job(tmp_path, _page(), ["rotated 180° (LLM orientation check)"])
    got = places.printed_measures(tmp_path)
    x, y = got[0]["shape"][0]  # top left of the page as read = bottom right of the picture as given
    assert x > 0.85 and y > 0.8


def test_back_undoes_what_preparing_did():
    from scaneval import preprocess as pp
    g = np.full((300, 200), 255, np.uint8)
    cv2.circle(g, (60, 220), 6, 0, -1)
    r = pp._rotate(np.ascontiguousarray(np.rot90(g, 1)), 3.0, 255)
    y, x = [int(v.mean()) for v in np.nonzero(r < 100)]
    fx, fy = places._back(["rotated 90° (x)", "deskewed +3.0°"], r.shape[1], r.shape[0])(x, y)
    assert abs(fx * 200 - 60) < 2 and abs(fy * 300 - 220) < 2


def test_uncertain_places_count_in_sung_measures(tmp_path):
    _job(tmp_path, _page())
    printed, as_sung = tmp_path / "prediction.musicxml", tmp_path / "prediction.sung.musicxml"
    text = "PARTS: S=Soprano; A=Alto\n" + "\n".join(f"m{i} time=4/4 | S: C5/1 | A: C4/1" for i in range(1, 7)) + "\n"
    scoretext.to_musicxml(text, printed)
    once = printed.read_text()
    as_sung.write_text(once)
    spots = [{"first": 2, "last": 3, "part": 1, "split_parts": [1], "code": "unread", "why": ""}]
    got = places.find(tmp_path, as_sung, printed, [], spots, [])
    assert got["sung"] == [0, 1, 2, 3, 4, 5] and got["lines"] == [0, 1]
    assert got["uncertain"] == [{"measure": 2, "parts": [1], "code": "unread"}, {"measure": 3, "parts": [1], "code": "unread"}]
    # measure 2 sung again at the end: both times point at the same printed measure
    got = places.find(tmp_path, as_sung, printed, ["1", "2", "3", "4", "2", "5"], spots, [])
    assert got["sung"] == [0, 1, 2, 3, 1, 4] and [u["measure"] for u in got["uncertain"]] == [2, 3, 5]
    with pytest.raises(ValueError):
        places.find(tmp_path, as_sung, printed, ["1", "2"], spots, [])


def test_a_system_that_cannot_be_placed_does_not_cost_the_others(tmp_path):
    _job(tmp_path, _page())
    (tmp_path / "p1s1.jpg").unlink()
    got = places.printed_measures(tmp_path)
    assert [m["page"] for m in got] == [None] * 3 + [1] * 3


def test_a_key_that_is_already_in_force_is_not_written_again(tmp_path):
    out = tmp_path / "p.musicxml"
    scoretext.to_musicxml("PARTS: S=Soprano\nm1 key=-2 time=4/4 | S: C5/1\nm2 | S: C5/1\nm3 key=-2 | S: C5/1\nm4 key=1 | S: C5/1\n", out)
    import xml.etree.ElementTree as ET
    ms = ET.fromstring(sung.sing(out.read_text())[0]).find("part").findall("measure")
    assert [m.get("number") for m in ms if m.find("attributes/key") is not None] == ["1", "4"]
    assert ms[0].find("attributes/divisions") is not None


def test_a_stem_in_every_voice_is_not_taken_for_a_barline(tmp_path):
    """All voices on one chord: their stems stand as tall and dark as a barline, the real one next to them is faint."""
    page = _page()
    for top in (200, 700):
        for staff in (0, 180):
            low = top + staff + 4 * SPACE
            for v in range(top + staff + 3, low, 5):  # print with gaps
                if (v - top - staff) % SPACE > 3:
                    page[v:v + 1, 1000:1003] = 255
            cv2.ellipse(page, (1040, low), (9, 7), 0, 0, 360, 0, -1)
            page[top + staff:low, 1048:1051] = 0
            for x in (300, 450, 700, 850, 1100, 1300):  # the drawn page's own notes: gone, only the chords stay
                page[top + staff + 1 * SPACE - 20:low - SPACE - 2, x - 12:x + 13] = 255
                for i in range(1, 3):
                    page[top + staff + i * SPACE:top + staff + i * SPACE + 2, x - 12:x + 13] = 0
    _job(tmp_path, page)
    log = json.loads((tmp_path / "log.json").read_text())
    log["overview"]["parts"] = [{"id": "S", "clef": "treble"}, {"id": "A", "clef": "treble"}]
    for u in log["units"]:
        first = u["first"]
        u["text"] = "\n".join([f"m{first} time=4/4 | S: R | A: R", f"m{first + 1} | S: R | A: R",
                               f"m{first + 2} | S: E4/4 r/2. | A: E4/4 r/2."])
    (tmp_path / "log.json").write_text(json.dumps(log))
    for m in (1, 4):  # the second measure of both systems ends at its barline, before the chord
        assert abs(places.printed_measures(tmp_path)[m]["shape"][2][0] * W - 1000) < 9


def test_a_staff_lost_on_the_wavy_page_is_found_on_the_flattened_one(monkeypatch):
    page = _page(0.0, 25.0)
    systems = [{"top": t / H, "bottom": (t + 180 + 64) / H, "staves": 2} for t in (200, 700)]
    trace, seen = places.sw.trace_staves, []

    def first_time_blind(gray, hints=None):
        staves, space = trace(gray, hints)
        seen.append(len(staves))
        return (staves[1:] if len(seen) == 1 else staves), space

    monkeypatch.setattr(places.sw, "trace_staves", first_time_blind)
    _, own = places._traces(page, systems)
    assert len(seen) == 2 and [len(q) for q in own] == [2, 2]
    for q, top in zip(own[0], (200, 380)):  # back on the page: along the bent middle line
        for x in (200, 800, 1400):
            assert abs(q.y(x) - (top + 2 * SPACE + 25 * ((x - 800) / 700) ** 2)) < 4
