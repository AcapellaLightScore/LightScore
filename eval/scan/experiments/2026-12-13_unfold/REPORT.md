# Repeats and verses: measured (B) and written out as sung (C) (13 Dec 2026)

Steps B and C of the plan "repeats, endings, jumps and verses as sung" (`docs/PLAN.md`). Free, no
model call. The reading does not capture repeats or verses yet (step D), so both work on the
ground truths today and change nothing on a prediction.

## C. Unfolding (`scaneval/unfold.py`, `structure.play_order`, `structure.bars_xml`)

`sung.sing` unfolds before the syllable rules (`sung-v3`; `sing(..., unfold=False)` keeps the
printed order, as `sung_check` and `sung_runs` do to keep measuring the rules note by note).

- **Order:** a repeat goes back to the last start sign, or to the measure after the last completed
  repeat, or to the beginning; `repeat-end=n` = n passes; a measure under an ending is sung in the
  passes its numbers name; a start sign with no end sign repeats nothing. D.C. / D.S. jump once;
  after a jump no repeat is taken again and only the last bracket of a set is sung; "al Fine" stops
  after the measure marked fine, "al Coda" goes from to-coda to coda.
- **Measures:** copied in that order and renumbered; repeat barlines, brackets and jump marks
  dropped. After a jump the copy gets the divisions, key, time and clefs that hold there, where they
  differ from where the jump came from and the measure does not set them itself.
- **Verses:** in the n-th pass through a measure each voice sings verse n where it has text of verse
  n in that measure, else the lowest verse it has there. The chosen line becomes line 1, the others
  go. This also gives the text of a lower voice printed as a second line (Butterfly, Radio,
  Scarborough Fair) to that voice.

On the 17 ground truths:

| | |
|---|---|
| measures printed → sung | Love of my Life 60 → 71, Misty 44 → 51, held-back Sandman 124 → 128, the others unchanged |
| Everybody Wants to be a Cat | 40 → 40: its start sign at m9 has no end sign in the print |
| sung measures with the length, time and key of the measure they copy | all, in every piece |
| repeat signs, brackets, lyric lines other than 1 left | none |
| sung notes / without a syllable after the rules | 21 483 → 21 874 / 6 → 6 |

The order and the texts of Misty around the jump were checked in a rendering (soprano and tenor,
sung measures 16–20: end of ending 1 with the lead-in, then the second pass of m10 with verse 2);
the picture is kept in the private data folder (`runs/2026-12-13_unfold-images/`), not here.

Jump marks: no ground truth has one; made-up scores in `tests/test_unfold.py` cover D.C. al Fine
and D.S. al Coda with endings, three passes, shared endings, an end sign without a start sign.

## B. Measuring (`evaluate.structure_metrics`)

Added to every comparison (`evaluate_files(...).summary()`, so to every run log):

- `verse_accuracy`: syllables of verse 2 and up under a note that also has a first-verse syllable
  (the lowest line on a note is its first-verse text, as the note comparison already reads it),
  1 − (wrong + missing + extra) / syllables in the ground truth.
- `structure_accuracy`: items "repeat start at m", "repeat end with n passes at m", "measure m under
  ending k", "mark at m"; 1 − (missing + extra) / items in the ground truth.
- `order_accuracy`: the sung measure order of the ground truth against the prediction's, mapped onto
  ground-truth measure numbers as the note comparison aligned them; None where both are sung
  straight through.

Each is None where the ground truth has nothing to count. Ground truth against itself: 100 % in
every piece. Baseline on the stored runs of 13 Dec:

| piece, input | notes | verses | structure | order |
|---|---|---|---|---|
| Love of my Life, photo | 100 % | 0 % (68 syllables) | 0 % (8 items) | 84.5 % (60 of 71 measures) |
| Love of my Life, PDF | 100 % | 0 % | 0 % | 84.5 % |
| Everybody Wants to be a Cat, photo | 100 % | – | 0 % (1 item) | – |
| Scarborough Fair, photo | 98.7 % | 0 % (2 syllables) | – | – |

## Next

D: the reading prompt gets `SPEC_STRUCTURE`, paid, started by the owner; measured with these three
numbers on Love of my Life, Everybody Wants to be a Cat, Scarborough Fair, Misty (PDF) and three
pieces without repeats (notes must not get worse).
