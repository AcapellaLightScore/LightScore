# The reading with repeats, endings and verses: first paid run (13 Dec 2026)

Step D of the plan "repeats, endings, jumps and verses as sung" (`docs/PLAN.md`). Run
`2026-12-13_structure`, started by the owner: the recommended setting plus the option
`+structure` (`harness:openrouter:openai/gpt-6.1-terra:none+aux=low+tight+crop=2576+warp+homr+structure`),
7 pieces from photos and Misty from the PDF. 1.59 $ in all. Compared with the latest earlier run
of each piece (`2026-12-13_v20`, `_v21`, `_pdf-smoke`; Misty had none), both scored with the
current comparison (`tools/structure_runs.py`, [structure_runs.csv](structure_runs.csv)).

## Results

| piece, input | notes before → now | first-verse lyrics | verses 2+ | repeat signs, endings | sung order | $ before → now |
|---|---|---|---|---|---|---|
| Love of my Life, photo | 100 → 100 % | 99.85 → 99.85 % | 0 → **100 %** (68) | 0 → **87.5 %** (8 items) | 84.5 → **100 %** (71 measures) | 0.11 → 0.12 |
| Misty, PDF | – → 99.87 % | – → 100 % | – → **100 %** (188) | – → **100 %** (5) | – → **100 %** (51) | – → 0.17 |
| Everybody Wants to be a Cat, photo | 100 → 100 % | 98.9 → 98.9 % | – | 0 → **100 %** (1) | – | 0.12 → 0.12 |
| Scarborough Fair, photo | 98.96 → 99.55 % | 92.8 → 93.2 % | 0 → 0 % (2) | – | – | 0.47 → 0.52 |
| Radio, photo | 99.41 → 99.20 % | 99.76 → 99.29 % | – | – | – | 0.24 → 0.26 |
| Nachtigall, photo | 100 → 100 % | 100 → 100 % | – | – | – | 0.08 → 0.10 |
| Hymn of Axciom, photo | 98.87 → 98.12 % | 96.1 → 96.8 % | – | – | – | 0.12 → 0.15 |
| Walking in the Air, photo | 100 → 100 % | 100 → 100 % | – | – | – | 0.17 → 0.17 |

- **Notes:** 84 → 76 errors on the 8 pieces (13 823 notes; Misty counted only now). Hymn's 28
  errors (19 before) lie at the same spots as before (m65-72, m85): run-to-run spread at a known
  weak place, not something the option added. No piece got a repeat sign, ending, jump mark or verse
  that its print does not have (0 extra items, 0 extra verse syllables in all 8).
- **Love of my Life:** the one structure item missed is the bracket of ending 2 (m24); the order
  comes out right anyway (after ending 1 the piece goes on there). The reading numbers the
  measures from 1 where the ground truth counts the pickup as m0; the comparison aligns them.
- **Scarborough Fair:** its 2 verse-2 syllables were not read.
- **Radio:** the first-verse lyrics lost 0.5 points, mostly in one divided spot (Alto 1, m65: the
  text sits on the other line) and a misread in the tenor; the lower voice's own text line was
  not turned into a verse.
- **Cost:** +10 % on the photos (1.30 → 1.43 $), from the longer prompt.

## The output for the app (`prediction.sung.musicxml`)

Written again from the readings of this run with the current code (no model call) and compared
with the ground truths unfolded and sung by the same rules:

| piece | sung measures, reading / ground truth | notes | lyrics | notes without a syllable |
|---|---|---|---|---|
| Love of my Life | 71 / 71 | 100 % | 99.88 % | 0 |
| Misty | 51 / 51 | 99.90 % | 100 % | 0 |
| Everybody Wants to be a Cat | 40 / 40 | 100 % | 98.91 % | 0 |
| the other five | as printed | 98.1–100 % | 98.9–100 % | 0 |

**Bug found and fixed on the way:** the sung file the run itself wrote for Misty had 53 measures,
not 51. Every part of Misty has a divided spot, so every part went through the divisi split, which
removed all spanners (slurs would point at removed notes) and with them the ending brackets; the
unfolding then sang ending 1 twice. `divisi._line_of` now keeps ending brackets; a test with every
part divided covers it. The table above is written with the fix.

## What it says

With `+structure` the reading captured the repeats, endings and second verses of the pieces that
have them, and the app's file is then sung in the right order with the right verse, at about 10 %
more cost and with no sign of worse notes. Only two pieces carry the evidence (one photo, one
PDF); no piece with D.C./D.S. or stacked verses on photos yet.
