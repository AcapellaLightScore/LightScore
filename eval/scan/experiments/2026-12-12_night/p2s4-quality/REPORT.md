# Chilly p2s4: is quality() right, or the eye? (2026-12-12 night)

**Answer: the check is right.** The straightened p2s4 only looks straight at thumbnail size. In the
left 40 % the bass staff sits 1.3-2.0 staff spaces too low and waves (trace offsets along x, in
staff spaces: +1.6 +2.0 +1.6 +1.3 +0.8 0 0 0 ...). The trace quality() uses lies exactly on the five
real lines there (`trace_chilly_p2s4.jpg`, `crop_chilly_p2s4_bass_left.jpg`), it does not follow
lyrics, a strip cut or the border. A tracker-free check (five-line comb searched only +-1 space
around the staff's median row) agrees: the bass lines are at the expected row in only 63 % of strips.

**Cause** (`page_chilly_p2s4_flat.jpg`): on the flattened page (stage 2) the bass staff is not traced
in its left 36 % (cover 0.64, blue dots). `_fill_from_neighbours` continues it with the tenor's shape,
but the bass dips ~2 spaces further there. `rectify_system` then cuts the bass strip 2 spaces too
high: staff too low in the output, and the tenor lyric line appears twice ("Chi-li con car-ne").

## All systems straighten() reports as not normal (current code, staffwarp-v5)

Measured with `survey.py` (straighten on all 51 systems) and `overlay_fail.py`.
Normal now: Chilly 17/24, Butterfly 13/14, I Sing 10/13.

| system | how | bend / tilt / cover | verdict | image |
|---|---|---|---|---|
| chilly p2s1 | two-stage | 1.70 / 1.66 / 0.50 | image bad: S1, S2, T, B displaced 0.7-1.6 sp in the right 30 % (crease) | trace_chilly_p2s1.jpg |
| chilly p2s4 | two-stage | 1.70 / 2.80 / 0.95 | image bad: bass left 40 % (see above) | trace_chilly_p2s4.jpg |
| chilly p3s1 | one-stage | 0.89 / 1.58 / 0.58 | image bad: bass left 45 % is 0.9 sp off | trace_chilly_p3s1.jpg |
| chilly p4s1 | two-stage | 5.90 / 3.84 / 0.93 | image bad: right 25 % of S1-T waves by 2-5 sp | trace_chilly_p4s1.jpg |
| chilly p4s3 | one-stage | 2.24 / 2.33 / 0.98 | image bad: bass right 20 % is 2 sp too high | trace_chilly_p4s3.jpg |
| chilly p4s4 | two-stage | 4.19 / 5.81 / 0.49 | image bad: A, T, B broken by 2-3.7 sp | trace_chilly_p4s4.jpg |
| chilly p6s1 | one-stage | 5.20 / 12.59 / 0.57 | image bad: right 40 % of S1, S2, B | trace_chilly_p6s1.jpg |
| butterfly p1s4 | one-stage | 0.81 / 1.89 / 0.95 | image bad: S1 sinks 1.5 sp over the right 45 % (bars of rests) | trace_butterfly_p1s4.jpg |
| i-sing p1s3 | none | - | no image at all (`_mine` fails in both stages); not investigated | - |
| i-sing p2s4 | one-stage | 0.28 / 0.10 / **0.47** | **check fooled**, image is straight | trace_i-sing-you-sing_p2s4.jpg |
| i-sing p2s5 | one-stage | 0.28 / 0.16 / **0.48** | **check fooled**, image is straight | trace_i-sing-you-sing_p2s5.jpg |

So in Chilly the check is never too strict: all 7 failures are real, and in all 7 the trace lies on
the real lines (or is marked "not found" where it does not). Not a single trace followed lyrics,
doubled text, a strip cut or the border.

The two I Sing failures are the only false alarms. Both fail on `cover` alone, on the top staff: an
ink blot wipes out ~10 strips (> LINK_GAP 6 / 8 misses), the staff breaks into two tracks, one half is
dropped and refilled from the neighbours with `found = False`. The refilled trace is still on the
lines: `cover_diag.py` shows the comb answering >= 0.25 on the trace in nearly all "not found" strips;
tracker-free check: 97 % / 99 % of strips in row. In the stored run i-sing p2s4 read with 8 errors in
165 notes, none of them a pitch-step error.

## Recommendation 1 - quality(): count lines that are visibly on the trace (fixes the false alarms)

Keep everything, change only the cover term:

    seen  = found OR max comb(profile, s*(0.94, 1, 1.06)) within +-0.15 staff space of the trace >= 0.25
    cover_ok = min(found.mean()) > 0.6  or  min(seen.mean()) >= 0.85

(`seen_cover()` in `variants.py`; needs `_profiles(_line_mask(gray))` once more.) It only adds an
alternative, so no system that is normal today can become not normal.
Measured: i-sing p2s4 seen 0.93, p2s5 seen 0.90 -> normal. Truly bad systems reach at most 0.66
(chilly p2s1), 0.60, 0.57, 0.50.
Do **not** use "seen > 0.6" alone: a wavy staff crossing a refilled trace counts as seen where it
crosses (chilly p2s1 after polishing: 0.66 although the bass visibly waves).

Status changes: **Chilly 0/24, Butterfly 0/14, I Sing +2 (10 -> 12 of 13).**

## Recommendation 2 - straighten(): polish pass (fixes p2s4-type failures)

When the best candidate is not normal but quality() traced exactly n staves on it, rectify that
image once more along those traces and keep the result only if quality() calls it normal:

    img2 = rectify_system(img, traces_from_quality, pad=10**6)   # pad: keep the full width
    if quality(img2, n)["ok"]: use img2, how += " + polish"

It works because on the 48 px/space image the tracer finds the lines it lost on the 15 px/space
page. Measured with `polish.py` (accepted by the ORIGINAL quality(), independent of rec. 1):

| system | before bend/tilt | after bend/tilt/cover | accepted | image |
|---|---|---|---|---|
| chilly p2s4 | 1.70 / 2.80 | 0.09 / 0.02 / 0.95 | yes | polish_chilly_p2s4.jpg |
| chilly p4s1 | 5.90 / 3.84 | 0.23 / 0.05 / 0.93 | yes | polish_chilly_p4s1.jpg |
| chilly p4s3 | 2.24 / 2.33 | 0.12 / 0.02 / 0.98 | yes | polish_chilly_p4s3.jpg |
| butterfly p1s4 | 0.81 / 1.89 | 0.30 / 0.08 / 0.93 | yes | polish_butterfly_p1s4.jpg |
| chilly p2s1 | 1.70 / 1.66 | 1.62 / 2.06 / 0.50 | no (correct, still wavy) | polish_chilly_p2s1.jpg |
| chilly p3s1 | 0.89 / 1.58 | 0.08 / 0.04 / 0.58 | no (correct: new kink in the bass) | polish_chilly_p3s1.jpg |
| chilly p4s4 | 4.19 / 5.81 | 1.30 / 1.55 / 0.47 | no | - |
| chilly p6s1 | 5.20 / 12.59 | 1.70 / 3.24 / 0.61 | no | - |

I looked at the four accepted images: staves are straight, notes intact. Tracker-free check on p2s4
bass: in row 95 % -> 100 %, lines seen 63 % -> 91 % of strips.

Status changes: **Chilly +3 (17 -> 20 of 24), Butterfly +1 (13 -> 14 of 14), I Sing 0.**
Both together: Chilly 20/24, Butterfly 14/14, I Sing 12/13 (6 of 51 systems change, all to normal).

Risks / limits of the polish pass:
- Second resampling: slightly softer image; the lyric line at a strip cut stays doubled or smeared
  (p2s4 "Chi-li con car-ne", p4s1 top right). Notes are not affected in the four images.
- Up to ~2 staff spaces below the lowest staff can be lost where it was displaced (border replicate).
- The p3s1 case shows it can also make an image worse; the quality() gate caught it only through
  `cover` (0.58). With rec. 1 as specified (>= 0.85) it is still rejected (seen 0.63).

## Side observations (not changed, not needed for the above)
- On rectified images `estimate_space` returns 44.9, not 48 (search range ends at 45), so `tilt` is
  reported ~7 % too high. Widening the range to 60 made butterfly p3s2 lose a trace (normal -> not
  normal), so leave it alone.
- chilly p4s3 was normal in the stored run image (bend 0.31, 6 errors / 246 notes) but is not normal
  from the current straighten() (bass, right 20 %). Looks like a regression of the page-level trace;
  not investigated. The polish pass repairs it.
- The root cause in p2s4 is `_fill_from_neighbours` extrapolating an untraced stretch; a fix there
  (or merging two track halves of one staff instead of dropping one) would be cleaner, but touches
  the tracer every run depends on.

## Not verified
- No model reading: whether the 4 polished and 2 re-labelled systems actually read at the "normal"
  rate is untested (no paid calls allowed here).
- Variants were evaluated on the straightened images saved by `survey.py`, not inside straighten();
  rec. 1 would also change which candidate straighten() picks (one-stage is kept earlier), not re-run.
- Threshold 0.85 rests on 2 good (0.90, 0.93) and 4 bad (<= 0.66) examples only.
- i-sing p1s3 (no image) not investigated.

## Files
survey.py (all 51 systems), overlay_fail.py (trace overlays + tracker-free check), page_diag.py
(page-level traces of one system), cover_diag.py, variants.py (rec. 1 + first polish test),
polish.py (full-width polish), polish_view.py, crop.py.
Images: trace_*.jpg (10), crop_chilly_p2s4_bass_left.jpg, page_chilly_p2s4_orig.jpg / _flat.jpg,
polish_*.jpg (6). Intermediate PNGs are in the session scratchpad only.
