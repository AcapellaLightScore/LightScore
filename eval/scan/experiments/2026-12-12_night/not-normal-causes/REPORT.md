# Which photographed systems still cannot be straightened to "normal", and why

2026-12-12 (night). Free local code only, no model calls. Nothing under `scaneval/` or `tests/` was touched.

## Setup

- Input: the cached photo pages of Chilly (6 pages, 24 systems), Butterfly (3 pages, 14) and I Sing (2 pages, 13),
  located systems from the stored runs' `log.json` (same as `experiments/2026-12-11_triage/straighten_check.py`).
- Code under test: `staffwarp_snapshot.py`, a frozen copy of `scaneval/staffwarp.py` (staffwarp-v5,
  md5 `e76ed6ae…`). The live file still had the same md5 when I finished.
- Baseline (`baseline.py`, `baseline.json`): **40/51 normal** (Chilly 17/24, Butterfly 13/14, I Sing 10/13), the
  same numbers as in the README. No homr hints are used here (as in `straighten_check.py`); the harness does
  pass hints, so a real run can differ.
- Three ways of judging an image are reported:
  - **v5 check** = unchanged `quality()` of staffwarp-v5 (this is "normal").
  - **comb-only** (`prototypes.comb_scatter`): no tracking, no smoothing. Per 32 px strip of the image at 16 px
    staff space, all five-line comb peaks; `off` = share of peaks lying 0.5–2.5 staff spaces beside their staff
    row, `seen` = share of strips in which the worst staff is seen. It shares mask and comb with the tracer, so it
    is only partly independent. On the 40 baseline-normal systems: off ≤ 0.031, seen ≥ 0.64.
  - my eyes on the 1400 px images (only for the systems that change).

## The 11 not-normal systems and their cause

Overlays: `ov_<system>.jpg` = traced staves on the original region, on the two-stage flattened page, and the
check's own trace on the returned image. `tr_<system>.jpg` = comb candidates (yellow), kept tracks (green),
discarded short tracks (magenta), and the line mask.

| System | What the overlay shows | Cause |
|---|---|---|
| chilly p2s1 | one-stage: S1 missing (4 of 5). two-stage: 5 staves, but S1/S2/T run flat beside the lines right of the crease | A fold fragments |
| chilly p2s4 | one-stage: tenor missing. two-stage: bass wrong on the left third | A |
| chilly p4s1 | one-stage: S1 missing. two-stage: 4 staves wrong on the right third (fold) | A |
| chilly p4s3 | all 5 found, straight except the last measure of A/T/B (sharp kink) | A |
| chilly p4s4 | one-stage: 6 "staves" (tenor's two halves kept as two). two-stage: A/T/B wrong on the left half | A |
| chilly p6s1 | one-stage: S1/S2 bridged flat on the right 45 %. two-stage: S2 missing | A |
| chilly p3s1 | image is straight. Check: bass `cover` 0.58 (two-stage image: bend 0.23, tilt 0.05, cover 0.58) | B check false alarm |
| i-sing p2s4 | image is straight. Check: top staff `cover` 0.47, bend 0.28, tilt 0.10 | B |
| i-sing p2s5 | image is straight. Check: top staff `cover` 0.48, bend 0.28, tilt 0.16 | B |
| butterfly p1s4 | S1 (top staff, rests) lost on the right 45 %, filled from neighbours with the wrong shape | C page curl |
| i-sing p1s3 | the two top staves not found at all (3 of 5) → no image | D stain |

### Per cause

**A. A fold splits one staff into track pieces, and every piece is thrown away — 6 systems (all Chilly).**
- The line mask and the comb *do* see the staff on both sides of the fold (`tr_chilly_p6s1.jpg`: the mask is clean
  along the whole width). So it is not "mask empty" and not "comb too weak".
- The linking step breaks at the fold (jump > 0.6 staff spaces per strip, or 1–3 strips without a candidate). Each
  piece then covers less than `MIN_TRACK` = 35 % of the strips and is discarded. Examples (`tracks.py` output):
  p2s1 S1 = 21 % + 16 % + 28 %; p6s1 S1 = 39 % (kept) + 20 % + 6 %; p4s1 S1 = 12 % + 27 % + 7 % + 7 %;
  p2s4 tenor = 22 % + 32 %.
- Consequences seen: the staff is missing (p2s1 S1, p2s4 T, p4s1 S1 in one-stage; p6s1 S2 in two-stage), or
  only the long piece survives and the rest is bridged flat / copied from neighbours (blue dots in the overlays),
  or two halves of one staff both survive as two staves (p4s4: 6 of 5).
- The coarse surface of the two-stage path inherits the wrong bridges, so two-stage does not repair it.

**B. The check itself fails on a straight image — 3 systems (chilly p3s1, i-sing p2s4, p2s5).**
- `quality()` traces the rectified image (staff space 48 px) with page settings (32 px strips, 25 px line
  kernel, 51 px threshold block). On one staff it then "sees" the lines on under 60 % of the width.
- Same image, scaled to 24 or 16 px staff space (`q_scale_probe.py`): cover 0.92–0.99, bend ≤ 0.47, tilt ≤ 0.19,
  check passes, for all three. Comb-only: off 0.009–0.035.
- chilly p3s1 one-stage additionally reports tilt 1.58 for the bass at 48 px and 0.02 at 24 px; the two-stage image
  fails on cover alone.

**C. Page curl at the top edge — 1 system (butterfly p1s4).**
- The top staff is squeezed towards the right (lines converge, `tr_butterfly_p1s4.jpg`); the comb finds it on
  43 % of the width, then a gap of 13 strips, then an 11 % piece. The lost part is filled with the shape of the
  staves below, which is wrong there.

**D. Stain — 1 system (i-sing p1s3).**
- The stain fills the gaps between the lines in the line mask (`tr_i-sing-you-sing_p1s3.jpg`), so the comb
  (lines minus gaps) fires on only 27 % and 17 % of the width for the two top staves: below `MIN_TRACK`, no staff.

**Not a cause in any of the 11:** wrong system bounds (top/bottom never cut a staff), wrong staff count from the
locate step, photo border. Shadow is present in p2s1 and p4s4 but the mask is intact there.

## Prototypes (`prototypes.py`, applied to a staffwarp module object; `evalproto.py` runs all 51 systems)

In all runs the check inside `straighten()` uses the original tracer, so "normal" keeps its meaning.

| Run (`result_<name>.json`) | v5-normal | gained | lost |
|---|---|---|---|
| base | 40/51 | | |
| p1: check second opinion (cover only) | 40 by v5, **43 by its own check** | chilly p3s1, i-sing p2s4, p2s5 | none; no other system changes stage |
| p4: third flatten stage (`iterate`) | 42 | chilly p2s4, p4s3 | none |
| c: join track pieces (`chain`) | 42 | chilly p2s4, p4s3, p4s4 | chilly p5s4 (bend 0.98 → 1.27, see below) |
| ci: chain + iterate | **44** | chilly p2s4, p4s1, p4s3, p4s4 | **none** |
| ch: chain + pieces as hints (`fraghints`) | 44 | + butterfly p1s4, i-sing p1s3 | chilly p5s4 |
| chi: chain + fraghints + iterate | **46** | chilly p2s4, p4s1, p4s3, p4s4, butterfly p1s4, i-sing p1s3 | **none** |
| all: chi + p1 | 46 by v5, **49 by its own check** | the 6 above + the 3 of p1 | none |

Still not normal with everything on: chilly p2s1 and chilly p6s1.

### P2 `chain` — join the pieces of one staff before the `MIN_TRACK` test
- A piece may follow another if it starts 1–12 strips later and within 3 staff spaces of where the first ends or
  of where its last slope points; nearest pairs first. Staves are ≥ 8 staff spaces apart, so pieces of the
  neighbouring staff do not qualify. With 2 staff spaces p6s1 S1 did not join.
- Comb-only `off`, base → chain: p2s1 0.142 → 0.019, p2s4 0.085 → 0.007, p4s1 0.102 → 0.033, p4s3 0.047 → 0.007,
  p4s4 0.066 → 0.012, p6s1 0.046 → 0.032. All six images are visibly better (`ba_chilly_*.jpg`: base / chain /
  chain+fraghints+iterate); three pass the v5 check.
- What remains: p2s1 has a short wiggle directly at the crease; p4s1 and p6s1 are straight except the last
  measure at the right page edge (pieces of 6–7 strips beyond a second fold).
- chilly p5s4 flips from normal to not normal: its bass has a residual wave in every two-stage variant (bend
  1.37 baseline two-stage, 0.98 baseline 2 slices, 1.14 chained 2 slices). The image is not visibly worse
  (`ba_chilly_p5s4.jpg`); with `iterate` it passes again (three-stage, bend 0.76, comb-only off 0.000).

### P4 `iterate` — flatten the flattened page once more
- After stage two more staves are traced correctly, so a second surface is better. Tried only where one- and
  two-stage are not normal. Alone: +2, nothing lost. With chain: also chilly p4s1 and p5s4.

### P3 `fraghints` — leftover pieces become hints for the existing guided search
- Pieces of 12–35 % that belong to no traced staff are passed to `_trace_near`. Guided staves are kept out of
  the flatten surface (they bent the page wrongly for chilly p5s4 in the first version).
- i-sing p1s3: all 5 staves, image visibly straight (`ba_i-sing-you-sing_p1s3.jpg`). The v5 check passes;
  comb-only sees the worst staff on only 30 % of the width (stain), so the straightness of the two top staves
  rests on my eyes.
- butterfly p1s4: passes the v5 check (2 slices), **but S1 is still squeezed and slanted in its last two
  measures** (`ba_butterfly_p1s4.jpg`; comb-only seen 0.54). I count this as not recovered. The check lets it
  through, which is a second weakness of the check.
- Not measured: fraghints without chain.

### P1 — second opinion of the check at page scale
- Final form: only when the v5 check fails on `cover` alone (all staves traced, bend < 1, tilt < 1), repeat
  it at 16 px staff space and require comb-only off < 0.04 and seen > 0.6.
- Recovers exactly the 3 cause-B systems and changes nothing else.
- Two wider forms were tried and rejected (`result_old_*p1off*.json`): a second opinion for every rejected
  image also accepted images with a short kink — chilly p4s3 as 2 slices (`p1_wrong_pass_chilly_p4s3.jpg`),
  chilly p1s4 one-stage with a bent last bass measure instead of the straight two-stage image
  (`p1_wrong_pass_chilly_p1s4.jpg`), chilly p6s1 with a bent right edge. At 16 px the tracer loses the kink
  and bridges it, so bend stays small. The 48 px check is the one that catches short kinks.

## Recommendation, in order of effect

1. **Join track pieces across folds (`chain`) together with a third flatten stage (`iterate`)**: +4 by the
   unchanged v5 check (chilly p2s4, p4s1, p4s3, p4s4), none lost (run `ci`). Chain is the larger part visually;
   iterate adds p4s1 and removes the one marginal loss (p5s4). p4s1 keeps a small wave in the last ~6 % of
   the width although it passes (bend 0.9).
2. **Leftover pieces as hints (`fraghints`)**: +1 real (i-sing p1s3) and +1 that only the check believes
   (butterfly p1s4). It needs the "guided staves do not shape the surface" rule.
3. **Check: second opinion on `cover` only (`p1`)**: 3 systems that are already straight stop being flagged.

Together: 49/51 by the combined check, of which butterfly p1s4 is a false pass → 48 that I would call straight.

## Not verified

- No transcription was run: whether the recovered systems are read better is not measured.
- Visual checks were done on 1400 px wide reductions, for changed systems only. The 5 baseline-normal systems
  that change stage under chain (chilly p2s3, p5s1, p5s2, p5s4, p6s4) were judged by the v5 check and comb-only
  numbers, not by eye.
- All thresholds (3 staff spaces, 12 strips, 12 %, off < 0.04) were chosen on these 51 systems; no held-out pages.
- Runs without homr hints; the harness passes hints and may already find some staves that are missing here.
- Runtime of the prototypes was not measured separately (a full 51-system evaluation took about 2.5 minutes on
  5 processes in every configuration).

## Files

- `REPORT.md`, `prototypes.py` (P1–P4), `evalproto.py`, `compare.py`, `sheet.py`, `baseline.py`, `overlays.py`,
  `tracks.py`, `q_scale_probe.py`, `dbg_p5s4.py`, `common.py`, `table.py`, `staffwarp_snapshot.py`
- `baseline.json`, `result_{base,p1,p4,c,ci,ch,chi,all}.json`; `result_old_*.json` are superseded variants
  (chain with 2 staff spaces and a patched check; guided staves in the surface; the two wider P1 forms)
- `ov_*.jpg` (11), `tr_*.jpg` (11), `ba_*.jpg` (9), `p1_wrong_pass_*.jpg` (2)
