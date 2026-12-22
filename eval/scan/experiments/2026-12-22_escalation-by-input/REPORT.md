# What the escalation brings: PDF, normal photo, photo made worse on purpose (2026-12-22)

Asked by the owner, to decide where the app should offer it. Free: stored answers, no model call. `by_input.py [cap]`.
All 48 jobs with a current run (30 pieces; 6 jobs are held-back), jobs without marks included.
The rules were built on most of these pieces. Groups of photos sorted by eye: "worse" = dirt, crumpling, tears or
thick scribbles on nearly every page (We Will Rock You, Wie kann es sein, Hymn, Chilly, Crucifixus, I Sing, Radio,
Scarborough Fair); the other ten are normal (some with a shadow or pencil notes).

As built (harness-v36, cap 15 ct per piece):

| | pieces | notes | wrong notes | fewer | accuracy | pieces below 99 % | cost per piece | per corrected note |
|---|---|---|---|---|---|---|---|---|
| PDF | 30 | 54,772 | 184 -> 143 | 22 % | 99.66 -> 99.74 % | 2 -> 2 | 6.6 ct | 4.8 ct |
| photo, normal | 10 | 12,379 | 62 -> 41 | 34 % | 99.50 -> 99.67 % | 1 -> 1 | 5.2 ct | 2.5 ct |
| photo, worse | 8 | 19,027 | 89 -> 19 | 79 % | 99.53 -> 99.90 % | 1 -> 0 | 15.0 ct | 1.7 ct |

Without the cap: PDF 184 -> 114 (8.4 ct per piece), normal photos the same, worse photos 89 -> 6 (27.3 ct per piece).
The reading itself costs 16 to 19 ct per piece in all three groups.

- **Normal photos:** 17 of the 21 corrected notes are in In the Bleak (two voices per staff, five verses, pencil notes;
  81 -> 89 %). The other nine go from 22 to 18 wrong notes.
- **PDFs:** 26 of the 41 are one piece (Radio), 8 another (Overjoyed); 21 of 30 PDFs do not change. Daft Punk gets four
  more errors (24 -> 28).
- **Worse photos:** six of eight get better, none worse; the other two had no error.
- The wrong note left in Words (photo) is a gap in the ground truth.
