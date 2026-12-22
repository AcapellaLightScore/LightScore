# I Sing You Sing: where the rhythm errors come from (run 2026-12-10_isys-v6)

All numbers are free local re-computations on the stored run (no model call). Scripts: `analyze.py`,
`replay_v7.py`, `rhythm_cells.py`, `simulate.py`. GT as ScoreText: `gt_scoretext.txt`.

## Short answer

- The rhythm errors are **real misreadings by the model, not evaluation or numbering artefacts**.
  `align_measures` pairs all 96 measures 1:1 in all 5 parts (no missing/extra measure), `normalize_pickup`
  is a no-op (first bar is full), and `_renumber` produced the correct numbers m52..m96 for pages 3-4.
  Errors caused by alignment / pickup / renumbering: **0**.
- The premise mixes two states. The stored v6 output scores **80.4 % (288 note errors)**, not 92 %.
  The 92.2 % is the same run after the code rule `_fix_rhythm_scale` (harness-v7, already in the code),
  which I replayed for free: **114 errors**. The "182 errors in p4s1" exist only in the stored v6 output
  (I count 175 note errors there); after v7 p4s1 has **1** error (a pitch).
  FEHLERLISTE.md's guess "vermutlich ein verschobener Takt" for p4s1 is wrong: it is halved note values.

## Causes, stored v6 output (288 note errors, 1470 GT notes)

| cause | measures | errors | kind |
|---|---|---|---|
| p4s1 read with all note values halved (r/8 A4/4. instead of r/4 A4/2.), every bar 2 instead of 4 quarters; the image shows normal values (`p4s1_m81-83_crop.jpg`) | m81-87 | 174 (of 175 in the unit) | real misreading; already fixed by v7 |
| missed 2/4 bar: eighths read as quarters so the bar fills 4/4; beams and the 2/4 are visible but blurred (`p1s3_m19-20_crop.jpg`) | m19 | 35 | real misreading |
| bar after it: dotted quarter + eighth rest read as quarter + quarter rest | m20 | 8 (+2 pitch) | real misreading |
| dots/ties at a system start (dot put on the wrong one of two tied notes) | m52 | 10 | real, partly sounds the same |
| single dot / tie / rest slips | m3 (2), m50 (2), m51 (1), m60 (2), m78 (3), m95 (2) | 12 | real, small |
| pitch errors (not the subject here) | mostly p1s3, p1s1, p4s2 | 49 | - |
| measure alignment, pickup, renumbering | - | 0 | - |

Rhythm total after v7: 65 (duration 17, missing 25, extra 23); pitch 49.
No repeat signs, voltas, divisi, cue notes or pickup are involved. The only time-signature issue is m19
(m72, the same passage on page 3, was read correctly as 2/4).

## Double counting in the metric

A note with the right position in the bar order but a wrong onset is counted as missing + extra = 2 errors.
m19 has 20 GT notes and produces 35 errors. Missing/extra pairs inside one measure x part cell:
91 of the 288 (v6), 23 of the 114 (v7). Other stored runs have few such pairs (Butterfly 5-15, Chilly v10 0).

## What-if simulations (free)

| variant | errors | accuracy |
|---|---|---|
| stored v6 output | 288 | 80.41 % |
| v7 replay (`_fix_rhythm_scale`, in code) | 114 | 92.24 % |
| v7 + m19 read as 2/4 with halved values, pitches as read (H1) | 84 | 94.29 % |
| v7, missing+extra pair counted once (E1) | 91 | 93.81 % |
| v7, tied notes inside a bar merged on both sides (E2) | 110 of 1421 | 92.26 % |
| v7 + H1 + E1 | 76 | 94.83 % |

## Recommendations, ranked by errors removed

Harness:
1. Keep `_fix_rhythm_scale` (v7): -174. Legitimate, it repairs the output, not the metric. Risk: a real
   2/4 passage whose time signature was missed would be doubled. Not tested on such a piece.
2. Catch the missed 2/4 bar (m19, plus m20's consequence): up to -30 (measured with H1). Code alone cannot
   see it because the misread bar sums to 4/4. Candidates, both untested: (a) parallel-passage check -
   m19 and m72 have the same lyrics and pitches in all parts with durations in ratio 2:1, flag and re-read
   that bar; (b) ask per system "is there a time signature inside this system?" on a zoomed crop.
3. Dot/tie slips (m3, m20, m50-52, m60, m78, m95): about 30 errors, no code rule; bar sums are valid.

Evaluation:
1. E1, count a mistimed note once instead of twice: -23 here (-91 on v6). Legitimate if applied to all
   pieces and runs and reported next to the old number: every wrong note still costs one error, it only
   removes the double count. It must not be introduced only for this piece.
2. E2, tie-merge: -4. Not recommended for the headline: it hides a notation difference and gains little.
3. No change to `align_measures` / `normalize_pickup`: they cause no error here.

## Not verified

- No model call: whether a re-read or the two proposed checks actually fix m19/m20 is untested.
- I looked at three images only (p4s1, p1s3 around m19-20, p3s1 start). The other rhythm cells are
  classified from GT vs prediction text, assuming the GT is correct (user statement).
- The 49 pitch errors were not analysed.
- E1 on other runs was estimated from their errors.json, not by re-evaluating.
