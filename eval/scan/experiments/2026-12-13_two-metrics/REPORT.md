# Two metrics on the same predictions (13 Dec 2026)

Step 1 of the plan in `docs/PLAN.md` ("Scan: new evaluation and integration"). Free: files only,
no model call.

**Question:** the app measures a transcription with `compareMusicXML`
(`server/reference-comparison.ts`, headline note F1), `scaneval` with note accuracy. Do the two
say the same about the same file, and where not, why?

**Method:** every prediction file that still exists from the recorded runs (202 files: Audiveris,
single-call models, the harness from its first to its current version; photos and PDFs; from
0 to 100 % correct) was scored by both against the same ground truth.
`tools/two_metrics.py` runs both, `tools/app-metric.ts` wraps the app's comparison.
All numbers: [two_metrics.csv](two_metrics.csv).

![scatter](two_metrics.png)

## Result

- **The two headlines agree.** Correlation 0.991 over all 202 files. Among the 120 files at 95 %
  or better they differ by 0.29 points on average (median −0.03, extremes −1.44 and +1.04).
  Neither metric failed on any file.
- **They are not interchangeable at the last percent.** Of the 39 files in which `scaneval` finds
  no wrong note, the app's note F1 says 100 % for 19 and between 99.05 and 99.89 % for the rest.
- **The app's other numbers are dominated by how our MusicXML is written, not by reading errors**
  (lyrics F1 76 % against 96 % lyric accuracy; clef F1 0; 54 % of part-measures "need edits" in
  files whose notes are all right). These are gaps in our output, listed below.

## Why the note numbers differ

| Cause | Effect on the app's note F1 | Seen in |
|---|---|---|
| **Ties are part of the note.** The app merges tied notes into one long note before comparing. A tie the prediction lacks makes two wrong notes against one. `scaneval` counts the notes as right and the tie as a tie error, reported separately. | lower | Space Oddity photo, v20: 22 tie errors, F1 98.46 against 99.55 |
| **Padded pickup bars.** Our MusicXML fills a pickup bar to full length with a hidden rest behind the notes. For the app's comparison the tie from the pickup into the next bar no longer connects, and the hidden rest counts as a rest. `scaneval` normalizes pickups and does not see it. | lower, by one or two notes per part | Love of my Life, Nachtigall |
| **Missing and extra notes weigh half.** One missing note lowers recall only, so F1 drops by about half a note. `scaneval` counts one error. | higher | Scarborough Fair photo, v20: 63 missing, F1 96.69 against 96.04 |
| **Bad predictions.** F1 gives credit for everything that matches; note accuracy subtracts extra notes too and ends at 0. | higher | below 50 %: mean 21 against 14 |
| **Base.** The app counts a tied chain once (Butterfly: 1725 notes against 2005). | none by itself | all |
| **Enharmonic spelling** (F sharp for G flat) is an error for the app, none for `scaneval`. | lower | no case in the 120 good files |

One more difference is inside `scaneval`: its headline compares divided voices as lines of their
own, the app's comparison and the "plain" column here do not. Over the 120 good files the split
headline is 0.15 points higher on average, between −0.84 (Butterfly) and +2.66 (Scarborough Fair).

## What the app's metric shows about our output

Each of these is a property of the MusicXML that `scaneval` writes, found because the app's
comparison looks at things `scaneval`'s does not. They matter for the app whatever metric is used.

1. **No clefs.** `scoretext.py` never writes a `<clef>`. Clef F1 is 0 for every harness output;
   the app's validation reports `missing_clef`, and its sheet view needs the clef.
2. **Pickup bars padded with a hidden rest behind the notes** (see above). To check in the app:
   whether playback then waits between the pickup and bar 1.
3. **Syllables are written as `begin` or `single` only**, never `middle` or `end`. The words are
   right and the app's own import treats `begin` and `middle` alike, but its comparison counts
   every such syllable as wrong: lyrics F1 63 % for a Nachtigall whose lyrics are 100 % right.
4. **Key without `<mode>`**: counted as a key error where the ground truth has one (Nachtigall).

With 1 to 4 fixed, the app's lyrics F1 and its "measures needing edits" would say something
about reading errors. Today they do not.

## Proposal

- **Headline: `scaneval` note accuracy**, as now. It names the kind of each error, counts missing
  and extra notes fully, and is the number all measurements so far are in.
- **State next to it, always:** tie accuracy (the app's metric rightly treats a missing tie as
  audible) and whether divided voices were split.
- **Keep the app's comparison as the second opinion on the written file**: run it on every
  measured prediction (`tools/two_metrics.py`) and treat a gap of more than half a point between
  the two headlines as something to look at. It found items 1 to 4.
- **Fix items 1 to 4 in the output** before the results go into the app (plan step 6), measured by
  the app's clef, key, rests and lyrics F1 on the existing predictions, re-rendered without a
  model call.

## Side notes

- One Node process running `compareMusicXML` over many scores runs out of memory after about 75
  files (heap limit); the tool therefore starts a process per 12 files. Not relevant for the app,
  which compares one job at a time.
- The file list includes a complete run at harness-v20 from 13 Dec (14 pieces, photos): 98.80 %
  note accuracy over 26,254 notes, below the 99.22 % of v16, because Chilly has 175 pitch errors
  in that run (96.05 %). Not looked into here.
