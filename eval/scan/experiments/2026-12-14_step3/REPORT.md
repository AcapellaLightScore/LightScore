# Step 3: an independent number (14 Dec 2026)

Run `2026-12-14_step3`, started by the owner: recommended setting
(`harness:openrouter:openai/gpt-6.1-terra:none+aux=low+tight+crop=2576+warp+homr+structure`,
harness-v22), all 16 photo sets and the PDFs of the two held-back pieces. 3.38 $ in all, no job
failed. Summary: `tools/full_run.py --run 2026-12-14_step3` ([full_run.csv](full_run.csv),
[full_run.json](full_run.json)). Target (owner, 14 Dec): every piece above 99 % of notes.

## Held-back pieces (never seen by the pipeline before)

| piece | input | notes | lyrics | repeats, sung order | marked | cost |
|---|---|---|---|---|---|---|
| Wie kann es sein (easy) | photo | 99.63 % (6 of 1605) | 99.5 % | – | 2.7 % | 0.12 $ |
| Wie kann es sein | PDF | 99.88 % (2) | 99.5 % | – | 0.2 % | 0.11 $ |
| Sandman (medium) | photo | 99.91 % (1 of 1166) | 99.7 % | 100 %, 100 % | 0.7 % | 0.19 $ |
| Sandman | PDF | 99.91 % (1) | 99.9 % | 100 %, 100 % | 0.1 % | 0.19 $ |

All four above 99 %. Photos 99.75 % pooled (95 %: 99.48-99.88 %), 1.31 ct per system. The held-back
set has no hard piece (the owner has none with poor photos at the moment), so this number says
nothing about hard pieces.

## Development pieces, photos

| piece | notes now | last full run (`v20`, 13 Dec) | lyrics | cost |
|---|---|---|---|---|
| Butterfly | 99.93 % | 100 % | 98.6 % | 0.23 $ |
| Chilly | **98.51 %** (66 of 4434) | 96.05 % | 99.3 % | 0.36 $ |
| Crucifixus | 99.73 % | 98.91 % | 100 % | 0.13 $ |
| Everybody Wants to be a Cat | 100 % | 100 % | 98.9 % | 0.12 $ |
| Hymn of Axciom | 99.46 % | 98.87 % | 97.1 % | 0.13 $ |
| I Sing You Sing | 99.86 % | 99.93 % | 98.9 % | 0.20 $ |
| Love of my Life | 100 % | 100 % | 99.9 % | 0.11 $ |
| Mondlicht | 99.44 % | 99.55 % | 74.9 % (see below) | 0.23 $ |
| Nachtigall | 100 % | 100 % | 100 % | 0.10 $ |
| Radio | 99.82 % | 98.74 % | 99.3 % | 0.23 $ |
| Scarborough Fair | 99.75 % | 98.69 % | 93.4 % | 0.48 $ |
| Space Oddity | 99.47 % | 99.55 % | 99.0 % | 0.16 $ |
| Walking in the Air | 99.91 % | 100 % | 100 % | 0.17 $ |
| We Will Rock You | 100 % | 100 % | 99.8 % | 0.10 $ |

Pooled 99.56 % (116 errors in 26 254 notes; `v20`: 316), 13 of 14 above 99 %. Outside the
places marked as unsure 99.88 % (31 errors), 4.9 % of the notes marked. 2.77 $, 1.40 ct per
system, 289 s per piece. All 16 photo sets together: 99.58 %, 15 of 16 above 99 %, 1.39 ct per
system (target 1.3 ct).

- **Chilly** is the one piece below 99 %: 66 errors, 50 of them in five places (alto m72, soprano 1
  m33 and m36, bass m94-96); 16 outside the marks. Development piece, so it may be worked on.
- **Run-to-run spread** remains: these are single runs; earlier runs of one state differed by
  0.1 points over all pieces and by more on single pieces (Hymn 98.1-99.5 % in the last three).

## Mondlicht's lyrics (74.9 %) are not a reading problem

138 of its 141 lyric "errors" are syllables the reading has where the ground truth has none:
- **The print gives the text once for two voices** (m49-51: under soprano and tenor, alto and bass
  sing the same rhythm without text below them). The reading writes it for alto and bass too, which
  is what they sing; the ground truth, true to the print, leaves them empty. That is a question of
  convention, not a misreading.
- **11 syllables of the ground truth sit on rests** (e.g. m5 "und", m49 "komm": the syllable is on the
  eighth rest before its note). The comparison ignores rests, so the right reading counts as wrong.
  No other ground truth has this (checked all 17).
Proposal for the owner: move the 11 syllables onto the following note in the ground truth, and
decide whether text a voice sings without it being printed below it counts as right.

## What it says

The pipeline is above the target on both held-back pieces, photo and PDF, at about the cost
target (1.31 ct per system on the held-back photos, 1.26 on their PDFs). On the development photos
13 of 14 pieces are above 99 %, Chilly is not. Before step 8 the number needs a hard held-back
piece and a second run, so that single-run luck is not mistaken for the level.
