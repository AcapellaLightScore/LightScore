import numpy as np

from scaneval import staffwarp as sw


def _page(staves, h=700, w=1600):
    """White page with five-line staves: (middle-line y, staff space)."""
    img = np.full((h, w), 255, np.uint8)
    for y, s in staves:
        for k in (-2, -1, 0, 1, 2):
            r = int(round(y + k * s))
            img[r:r + 2, 60:w - 60] = 0
    return img


def test_staves_with_a_much_smaller_staff_space_are_found():
    # perspective: the far end of a photographed page is printed smaller than the rest
    img = _page([(120, 9.5), (300, 13.0), (480, 14.0), (600, 14.0)])
    staves, s0 = sw.trace_staves(img)
    assert [round(float(np.median(st.ys)) / 10) for st in staves] == [12, 30, 48, 60]
    assert abs(float(np.median(staves[0].ss)) - 9.5) < 0.6 and abs(float(np.median(staves[-1].ss)) - 14) < 0.6
    assert not any(st.guided for st in staves)


def test_guided_search_finds_a_staff_from_rough_points():
    img = _page([(200, 12.0), (420, 12.0)])
    xs, p = sw._profiles(sw._line_mask(img))
    pts = np.array([(x, 200 + d) for x, d in zip(range(100, 1500, 100), [14, -20, 8, 0, -12, 22, 5, -8, 16, -4, 0, 9, -18, 3])], float)
    st = sw._trace_near(xs, p, 12.0, pts)
    assert st is not None and st.guided
    assert abs(float(np.median(st.ys)) - 201) < 1.5 and abs(float(np.median(st.ss)) - 12) < 0.6


def test_hints_for_staves_already_found_change_nothing():
    img = _page([(200, 12.0), (420, 12.0)])
    plain, _ = sw.trace_staves(img)
    hinted, _ = sw.trace_staves(img, [np.array([(400.0, 210.0), (900.0, 190.0)]), np.array([(500.0, 430.0)]), np.zeros((0, 2))])
    assert len(plain) == len(hinted) == 2 and not any(st.guided for st in hinted)
    assert all(np.allclose(a.ys, b.ys) for a, b in zip(plain, hinted))


def test_steeply_tilted_staff_is_still_traced():
    import cv2
    import numpy as np
    from scaneval import staffwarp as sw
    img = np.full((600, 1600), 235, np.uint8)
    for k in range(5):  # one staff, space 14 px, rising 15 % from left to right
        y0 = 400 + 14 * k
        cv2.line(img, (50, y0), (1550, int(y0 - 0.15 * 1500)), 30, 2)
    staves, s0 = sw.trace_staves(img)
    assert len(staves) == 1 and abs(s0 - 14) < 1.5


def _staves(slope, n=2, w=1600):
    import cv2
    import numpy as np
    img = np.full((200 + 130 * n + int(abs(slope) * w), w), 235, np.uint8)
    for j in range(n):
        for k in range(5):
            y0 = 100 + 130 * j + 14 * k + (int(abs(slope) * w) if slope < 0 else 0)
            cv2.line(img, (50, y0), (w - 50, int(y0 + slope * (w - 100))), 30, 2)
    return img


def test_quality_passes_straight_staves_and_fails_tilted_or_missing_ones():
    from scaneval import staffwarp as sw
    assert sw.quality(_staves(0.0), 2)["ok"]
    assert not sw.quality(_staves(0.0), 3)["ok"]  # a staff missing
    q = sw.quality(_staves(0.15), 2)
    assert not q["ok"] and q["tilt"] > 1


def test_straighten_keeps_one_stage_for_straight_staves():
    from scaneval import staffwarp as sw
    img = _staves(0.0)
    h = img.shape[0]
    res = sw.straighten(img, [{"top": 60 / h, "bottom": 320 / h, "staves": 2}])
    assert res[0][1] == "one-stage" and res[0][2]["ok"]


def test_slices_of_a_straight_staff_join_without_seam():
    from scaneval import staffwarp as sw
    img = _staves(0.0, n=1)
    seg = sw.rectify_segments(img, 60, 200, 1, 3)
    assert seg is not None and sw.quality(seg, 1)["ok"]


def test_trace_follows_a_short_dip_instead_of_bridging_it():
    import cv2
    import numpy as np
    from scaneval import staffwarp as sw
    w = 1600
    img = np.full((420, w), 235, np.uint8)
    x = np.arange(50, w - 50)
    dip = 1.2 * 14 * np.exp(-((x - 800) / 110.0) ** 2)  # 1.2 staff spaces deep, ~250 px wide
    for k in range(5):
        pts = np.stack([x, 180 + 14 * k + dip], axis=1).astype(np.int32)
        cv2.polylines(img, [pts], False, 30, 2)
    cv2.line(img, (700, 180 - 14), (900, 180 - 14), 30, 3)  # a beam one space above the flat course
    (st,), s0 = sw.trace_staves(img)
    assert abs(float(st.y(800)) - (208 + 1.2 * 14)) < 0.3 * s0  # middle line at the bottom of the dip
    assert abs(float(st.y(300)) - 208) < 0.2 * s0


# ---------------------------------------------------------------- v6


def _rect(n=2, w=3000, sp=48, thick=5, shift=None, x_end=None):
    """Image like a rectified system: n staves 12 staff spaces apart; shift(x) = y offset in px
    of the top staff along x."""
    import numpy as np
    img = np.full((int((16 + 12 * (n - 1)) * sp), w), 235, np.uint8)
    x = np.arange(100, x_end or w - 100)
    for j in range(n):
        dy = shift(x) if (shift is not None and j == 0) else np.zeros(len(x))
        for k in range(-2, 3):
            y = (7 + 12 * j + k) * sp + dy
            for t in range(thick):
                img[(y + t - thick // 2).astype(int), x] = 30
    return img


def _folded(w=1600):
    """Two staves; the upper one is broken by two folds into three pieces (each under MIN_TRACK
    of the width), 1.5 staff spaces apart in height, with a few strips of nothing at each fold."""
    import numpy as np
    img = _page([(420, 12.0)], h=600, w=w)
    for a, b, dy in ((60, 520, 0), (590, 1010, 18), (1080, 1540, 0)):
        for k in (-2, -1, 0, 1, 2):
            r = 150 + dy + k * 12
            img[r:r + 2, a:b] = 0
    return img


def test_track_pieces_of_one_staff_are_joined_across_folds():
    import numpy as np
    from scaneval import staffwarp as sw
    img = _folded()
    old, *_ = sw._trace(img, chain=False)
    assert len(old) == 1  # v5: every piece is under MIN_TRACK, the staff is lost
    staves, s0 = sw.trace_staves(img)
    assert len(staves) == 2
    top = staves[0]
    assert abs(float(top.y(300)) - 150) < 0.3 * s0 and abs(float(top.y(800)) - 168) < 0.3 * s0
    assert abs(float(top.y(1300)) - 150) < 0.3 * s0


def test_chain_does_not_join_pieces_of_neighbouring_staves():
    from scaneval import staffwarp as sw
    a = [(i, 100.0, 12.0) for i in range(0, 10)]
    b = [(i, 100.0 + 8 * 12, 12.0) for i in range(12, 22)]  # the staff below, 8 staff spaces down
    c = [(i, 118.0, 12.0) for i in range(13, 23)]  # the same staff after a fold
    out = sw._chain([a, b, c], 40, 12.0)
    assert sorted(len(t) for t in out) == [10, 20] and a + c in out


def test_quality_knows_the_staff_space_of_rectified_images():
    from scaneval import staffwarp as sw
    # estimate_space searches up to 45 px only: thin clean lines 48 px apart gave 7.5 and no staff
    for thick in (2, 5):
        q = sw.quality(_rect(thick=thick), 2)
        assert q["ok"] and q["traced"] == 2, (thick, q)


def test_quality_fails_a_staff_that_jumps_by_one_line():
    import numpy as np
    from scaneval import staffwarp as sw
    for xj in (300, 1500, 2700):  # near an edge the bend stays just under 1 and the tilt small
        q = sw.quality(_rect(shift=lambda x: 48.0 * (x >= xj)), 2)
        assert not q["ok"] and q["step"] >= sw.STEP, (xj, q)
    q = sw.quality(_rect(shift=lambda x: 48.0 * np.clip((x - 2700) / 128, 0, 1)), 2)
    assert not q["ok"]


def test_quality_fails_staves_on_part_of_the_width_only():
    from scaneval import staffwarp as sw
    q = sw.quality(_rect(x_end=1350), 2)
    assert not q["ok"] and q["cover"] <= 0.6


def test_off_trace_counts_strips_with_the_lines_beside_the_trace():
    import numpy as np
    from scaneval import staffwarp as sw
    # the top staff runs one and a half staff spaces lower on 200 px; a trace bridging that level
    img = _rect(shift=lambda x: 72.0 * ((x >= 1400) & (x < 1600)))
    xs, p = sw._profiles(sw._line_mask(img))
    flat = lambda y: sw.StaffTrace(xs, np.full(len(xs), float(y)), np.full(len(xs), 48.0), np.ones(len(xs), bool), 0, 3000)
    assert sw._off_trace(flat(7 * 48), p) >= sw.OFF_RUN
    assert sw._off_trace(flat(19 * 48), p) == 0  # the straight staff below


def test_seen_counts_lines_on_the_trace_the_tracer_did_not_find():
    import numpy as np
    from scaneval import staffwarp as sw
    img = _rect(n=1, x_end=2000)
    xs, p = sw._profiles(sw._line_mask(img))
    found = xs < 1000
    t = sw.StaffTrace(xs, np.full(len(xs), 7 * 48.0), np.full(len(xs), 48.0), found, 0, 3000)
    assert abs(sw._seen(t, p) - 2000 / 3000) < 0.08  # lines up to x = 2000, found only up to 1000
    assert abs(float(found.mean()) - 1000 / 3000) < 0.05


def test_polish_straightens_what_the_check_traced():
    import numpy as np
    from scaneval import staffwarp as sw
    img = _rect(shift=lambda x: 1.6 * 48 * np.exp(-((x - 1500) / 500.0) ** 2))  # a wave of 1.6 staff spaces
    q, traces = sw._quality(img, 2)
    assert not q["ok"] and q["bend"] > 1 and len(traces) == 2
    q2 = sw.quality(sw._polish(img, traces, 2), 2)
    assert q2["ok"] and q2["bend"] < 0.3
    assert sw._polish(img, traces, 3) is None  # only where exactly the expected staves were traced


def test_straighten_reports_json_serialisable_quality():
    import json
    from scaneval import staffwarp as sw
    img = _staves(0.0)
    h = img.shape[0]
    (im, how, q), = sw.straighten(img, [{"top": 60 / h, "bottom": 320 / h, "staves": 2}])
    assert {"ok", "traced", "bend", "tilt", "cover"} <= set(q) and json.loads(json.dumps(q)) == q


def test_slices_with_different_staff_counts_give_no_image():
    from scaneval import staffwarp as sw
    img = _page([(200, 14.0), (420, 14.0), (640, 14.0), (860, 14.0)], h=1040, w=2400)
    img[800:920, 1000:] = 255  # the bottom staff ends at x = 1000
    assert sw.rectify_segments(img, 100, 940, None, 3) is None  # was an IndexError


def test_straighten_assigns_staves_by_order_when_located_bounds_overlap():
    from scaneval import staffwarp as sw
    img = _staves(0.0, n=4)
    h = img.shape[0]
    # two systems of two staves; the first system's bounds reach down into the second one
    systems = [{"top": 0.0, "bottom": 400 / h, "staves": 2}, {"top": 300 / h, "bottom": 1.0, "staves": 2}]
    res = sw.straighten(img, systems)
    assert [r[0] is not None and r[2]["ok"] for r in res] == [True, True]


def test_draw_lines_puts_dark_lines_on_the_trace():
    import numpy as np
    from scaneval import staffwarp as sw
    img = _staves(0.0, n=1)
    (st,), _ = sw.trace_staves(img)
    blank = np.full_like(img, 230)
    out = sw.draw_lines(blank, [st])
    x = img.shape[1] // 2
    rows = [int(round(float(st.y(x) + k * st.s(x)))) for k in (-2, -1, 0, 1, 2)]
    assert all(out[r - 1:r + 2, x].min() < 80 for r in rows)
    assert out[int((rows[0] + rows[1]) / 2), x] > 200 and blank.min() == 230  # between lines untouched, input not modified


def test_perspective_fan_is_undone():
    import cv2
    import numpy as np
    from scaneval import perspective
    flat = _staves(0.0, n=4)
    h, w = flat.shape
    for x in range(200, w - 100, 300):   # barlines, so that the vertical family is known too
        cv2.line(flat, (x, 60), (x, h - 60), 30, 3)
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[0, 0], [w, 0.12 * h], [w, 0.88 * h], [0, h]])   # the right edge is further away
    photo = cv2.warpPerspective(flat, cv2.getPerspectiveTransform(src, dst), (w, h), borderValue=235)
    out, H, info = perspective.rectify(photo)
    assert info["applied"] != "none" and abs(perspective.vanishing(out)["h"][1]) < 0.25 * abs(info["h"][1])


def test_layout_hints_place_the_missing_staves_of_a_system():
    from types import SimpleNamespace
    import numpy as np
    from scaneval import perspective
    st = lambda y: SimpleNamespace(ys=np.array([y, y]))
    found = [st(y) for y in (100, 200, 310, 700, 800, 900, 1010, 1110)]   # first system: second of four missing... its third found at 310
    found = [st(y) for y in (100, 310, 410, 700, 800, 910, 1010)]
    hints = perspective.layout_hints(found + [st(1300), st(1400), st(1510), st(1610)], [4, 4, 4], 2000)
    ys = [int(h[0, 1]) for h in hints]
    assert ys[:4] == [100, 200, 310, 410] and ys[4:8] == [700, 800, 910, 1010] and len(ys) == 12



def test_photo_gate_accepts_a_sharp_page_and_rejects_small_or_blurred_ones():
    import cv2
    from scaneval import gate
    page = _staves(0.0, n=4)                     # staff space 14 px, sharp
    ok = gate.check(page)
    assert ok["ok"] and ok["staves"] == 4 and ok["staff_space_px"] >= gate.MIN_SPACE_PX
    small = cv2.resize(page, None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA)   # as with two pages on one photo
    r = gate.check(small)
    assert not r["ok"] and "too_small" in r["reasons"] and "one page per photo" in r["message"]
    blurred = cv2.GaussianBlur(page, (0, 0), 4)
    r = gate.check(blurred)
    assert not r["ok"] and r["reasons"]          # blurred, or so blurred that no staff is found
    assert not gate.check(page[:40])["ok"]       # nothing to read
