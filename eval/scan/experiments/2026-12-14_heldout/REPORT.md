# Held-back run with harness-v24 (2026-12-14)

Run `2026-12-14_heldout`, method `harness:openrouter:openai/gpt-6.1-terra:none+aux=low+tight+crop=2576+warp+homr+structure`
(harness-v24), split `test`, started by the owner. Ten jobs, 1.87 $ in all. This is the first run on
the four pieces added on 14 Dec. None of them was looked at while the method was being built.

Scored with the evaluation as fixed the same day (see below). In `results.jsonl`, the numbers for
In the Bleak (0 %) and the lyric numbers for If Music are from before the fix.

| piece | input | notes | errors | lyrics v1 | verses 2+ | marked spots | cost per system |
|---|---|---|---|---|---|---|---|
| Wie kann es sein | PDF | 100.00 % | 0 / 1605 | 99.5 % | - | 0 | 1.34 ct |
| Wie kann es sein | photo | 100.00 % | 0 / 1605 | 99.1 % | - | 7 | 1.50 ct |
| Sandman | PDF | 99.57 % | 5 / 1166 | 99.9 % | - | 2 | 1.17 ct |
| Sandman | photo | 99.91 % | 1 / 1166 | 99.9 % | - | 5 | 1.18 ct |
| Words (new) | PDF | 99.90 % | 2 / 2036 | 99.8 % | - | 0 | 1.53 ct |
| Words (new) | photo, 14 pages | 99.71 % | 6 / 2036 | 99.5 % | - | 4 | 1.55 ct |
| If Music (new) | PDF | 100.00 % | 0 / 818 | 100 % | - | 4 | 1.16 ct |
| Come Again (new) | PDF | 100.00 % | 0 / 278 | 100 % | - | 0 | 1.37 ct |
| In the Bleak (new) | PDF | 91.94 % | 17 / 211 | 97.8 % | 85 % | all | 2.07 ct |
| In the Bleak (new) | photo | 88.63 % | 24 / 211 | 84.4 % | 82 % | all | 2.04 ct |

If Music and Come Again have no photo job. Their photos show other editions than the PDF and the
ground truth, so the owner decided they run as PDF only.

## Where the errors are

- **Sandman PDF, 4 of 5 errors in T1 m29-30:** a printed natural in a key of two flats. The model
  read it, homr did not. m29 comes from harness-v23's rule: a dispute without a crop, homr taken
  unchecked, marked. In m30 the arbiter chose homr on a crop.
  Looked at again (2026-12-14): the two readings do not differ only by an accidental. The model put
  the whole passage m25-30 a step too high; homr had the right lines, and m25-28 came out right
  through homr. The natural was lost in the merge: a sign the model wrote is moved to homr's note,
  but a natural on a letter the key leaves natural (here presumably "Cn4", C being natural in two
  flats) was dropped as "restating the key". harness-v27 keeps such a natural. The same loss
  (GT natural, output with the key's flat or sharp in a cell where homr was taken) shows in the dev
  pieces too: in `2026-12-14_step3` Walking in the Air m46, Hymn m66 and Chilly m63-64/m95, about
  13 errors. The first reading was not stored, so whether the model had written the natural there
  cannot be replayed; from v27 on the log keeps it (`units[].first_text`). Sandman moved to dev
  (owner, 2026-12-14).
- **Words photo, 6 errors:** 5 of them are in m58-60, a marked spot; the sixth is a missed flat.
  Words PDF has 2 errors, a natural missed in the bass in m72 (unmarked).
- **In the Bleak:** the piece has two voices per staff (S/A, T/B), five verses, and measures written
  in two pieces: three beats at the line end, with the fourth as the next section's pickup. homr gave
  no usable reading for these staves, so the whole piece is marked "no second reading". The errors
  sit at the split measures:
  - m4 is lost entirely at the end of the first line (PDF and photo).
  - In m8, the pickup beat is merged into a longer note.
  - In m12, the pickup pitch is wrong.
  - On the photo, two notes are also missing in m13.

Held-back rule: these errors are reported, not acted on. A change made because of them moves the
piece to the development set. The owner moved In the Bleak to the development pieces right after
this run (2026-12-14), so it can be worked on; Words, If Music and Come Again stay held back.

## Evaluation fixes found with this run (no change to the reading)

- **Two voices on one staff against one part per voice.** In the Bleak's ground truth writes S/A and
  T/B on two staves; the reading writes S, A, T and B as four parts. When the part counts differ but
  both sides come to the same number of voice lines, the lines are now matched directly. Before the
  fix the parts were paired wrongly and the piece scored 0 %; now it is 91.9 % (PDF) and 88.6 %
  (photo). The verse score uses the same pairing.
- **Later-verse syllables where verse 1 has none.** In the Bleak's pickup has no verse-1 syllable.
  A later verse's syllable there no longer counts as an invented first-verse syllable; the verse
  score judges it instead. Copied text (the owner's decision) is now also left out of the verse
  score.
- **Apostrophes typed as `´`, `` ` `` or `ʼ`** now count as punctuation. If Music lyrics go from
  95.8 % to 100 %; I Sing You Sing and Love of my Life each change by one syllable.
- Step-3 predictions re-scored: notes unchanged everywhere.
