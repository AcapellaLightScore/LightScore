# Pages from the app's renderer against the harness's own preparation

Question (plan, step 4): the app opens uploads in its sandbox and hands us rendered pages (gray, normalised contrast,
at most 4400 px, PDFs through Poppler). Do they read as well as the originals our numbers were measured with?

Paid run by the owner, 2026-12-22, harness-v37, `compare.py run`, 85 ct for eight readings:

| piece | pages | note errors | lyric errors | marked | cost |
|---|---|---|---|---|---|
| We will rock you, photo | own | 0 of 1290 | 0 of 1177 | 22 | 12.5 ct |
| | app | 0 of 1290 | 6 of 1177 | 23 | 9.5 ct |
| Nachtigall, photo | own | 0 of 438 | 0 of 409 | 1 | 9.7 ct |
| | app | 1 of 438 | 0 of 409 | 1 | 9.6 ct |
| Crucifixus, photo | own | 5 of 732 | 0 of 556 | 25 | 12.9 ct |
| | app | 3 of 732 | 1 of 556 | 27 | 12.1 ct |
| Nachtigall, PDF | own | 0 of 438 | 0 of 409 | 1 | 8.8 ct |
| | app | 1 of 438 | 0 of 409 | 1 | 9.6 ct |
| **all** | **own** | **5 of 2898 (99.83 %)** | **0 of 2551** | | **44.0 ct** |
| | **app** | **5 of 2898 (99.83 %)** | **7 of 2551** | | **40.9 ct** |

- **Notes: no difference.** Nachtigall's error is the same spot both times (alto m17, a note value) and is wrong in the
  stored v27 run on the original pages too: a spot that flips from run to run. It is the one place marked as unsure.
- **Lyrics: seven errors, three places.** We will rock you m7 (one syllable a note late) and m29 (one letter missing),
  each counted for two or more lines because the voices divide; Crucifixus m9 (one syllable missing). None on the own
  pages. Small, but all on one side: look at it again in the complete run (step 8).
- Every photo passed the gate both ways; the second reading ran in all eight.

Limits: one reading per way, four inputs, good photos. The run shows there is no large loss; it cannot show a difference
of a few tenths of a point. Not covered: photos over 4400 px (these are 4032), poor photos.

Decision: the app's pages stay as they are.
