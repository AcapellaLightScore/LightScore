# Our reading drawn over the page (2026-12-20)

Question (owner): could something like <https://overlay.johnhboyer.com> (a book's transcription set over
its scan, differences in red and blue) work for sheet music, and on photos too?

**Answer: as a picture for correcting by eye, yes, on PDFs and photos. As an automatic check, not yet:
it finds no error the uncertainty marks do not already cover, and it raises false alarms.**

No model was called; everything runs on stored runs. `overlay.py` draws, `measure.py` counts.

## How it works

Overlay's own tool is for printed text (it learns a book's letters). Here only our notes are drawn:

1. y comes from our pitch, our clef and the traced staff lines, so curved photo lines are followed.
2. x starts from homr's note positions (all staves of a system share their onsets).
3. Noteheads are looked for in the image with two simple patterns (filled, hollow), no learning.
4. Notes and heads are paired staff by staff, in order.

Black = our note lies on a printed head; red = the head is on another line or space (shown in blue);
amber = no head found for our note; blue ring = a head without a note of ours.

## Numbers

Runs `2026-12-15_v27-dev`, `2026-12-17_v30-rerun` (two pieces), `2026-12-18_v34-daft`: 502 systems placed,
3 not placed (staves not traced). Development pieces only. The thresholds were set while looking at two
of these pages, so this is not a held-back result.

| | PDF | photo |
|---|---|---|
| right notes shown black | 26,946 of 28,161 (95.7 %) | 18,896 of 21,546 (87.7 %) |
| right notes shown red / amber | 480 / 735 | 578 / 2,072 |
| planted error, one step off: flagged (red or amber) | 2,411 of 2,465 (97.8 %) | 1,567 of 1,917 (81.7 %) |
| the same, shown red | 93.8 % | 57.9 % |
| real errors on a wrong line or space: flagged | 2 of 7 | 44 of 64 |

Planted errors were put only on notes the overlay had shown black before, so that row is an upper bound.

- All 71 real errors of this kind lie in measures the harness marks as uncertain anyway. Outside the
  marks the overlay flags 3,571 right notes and none of the 71.
- Inside the marked measures: 46 of 71 wrong notes flagged, 294 of 1,924 right ones.

## What it cannot show

- Rhythm errors: all heads are there (Feeling Good, solo m19).
- Accidentals, ties and lyrics: not drawn.
- A wrong clef with the pitches to match, and errors where a head is mistaken for a neighbour's.

Most false alarms come from the pairing (homr's x off by a note, then a whole measure slips), dots of
16th rests and letters of the lyrics taken for heads. These can probably be reduced; not tried.

## Suggestion

Use it in the app's review: show the marked measure on the user's own page with our notes on top. Red and
amber only inside marked measures, never as a verdict. Not built.
