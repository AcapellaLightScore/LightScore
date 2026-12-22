# Are the special rules tuned to our own pieces? (2026-12-15)

Owner's question: have the many special rules been tuned to the pieces we test on and only look
good there? This report answers it in two ways. First, does the evaluation forgive errors (free
check, done)? Second, do the reading rules hold on music they were not made for (plan below; needs
runs)?

## 1. Evaluation: re-scored strictly (free)

`strict_rescore.py` re-scores the stored predictions with every leniency of the evaluation switched
off:

- split measures are not merged;
- text copied to another voice counts as invented;
- ties, rests and spelling count as errors together with the notes (the denominator is notes plus
  rests).

Runs: `2026-12-14_step3` (dev, v22), `2026-12-14_heldout` (v24), `2026-12-14_v26-bleak`.

| finding | effect |
|---|---|
| Merging split measures | changes only In the Bleak |
| Spelling (F# vs Gb) | 0 cases anywhere |
| Ties and rests | not part of the note score by design. Counting them pushes several pieces below 99 %: Space Oddity 99.47 -> 97.77 % (25 tie errors), Mondlicht 99.44 -> 98.66 % (16 rests, 6 ties), Chilly 98.5 -> 98.8 %, I Sing You Sing 99.86 -> 99.03 % (15 rests). Some rest "errors" are only notation (two eighth rests vs a quarter rest); tie errors are real for singing |
| Copied text not scored (owner decision 2026-12-14) | lyrics: Mondlicht 95.0 -> 74.9 %, Scarborough 99.4 -> 93.4 %, Hymn 98.8 -> 97.1 %, Butterfly 99.8 -> 98.6 % |
| Later verses not counted as invented (`other_lyrics`) | only In the Bleak (five verses): strictly far below 0 % |

Verdict on the evaluation: there are no hidden tricks in the note score; the leniencies act where
they were put in, on one piece each. Two points are scope, not tricks, and should be shown next to
the headline number:

- ties and rests are outside "note accuracy";
- copied text (a decision that is still open) is left out of the lyric score.

## 2. Reading rules and the pieces that triggered them

| version | rule | triggered by | gate |
|---|---|---|---|
| v8 | homr as second reading, arbiter on disputes | general | always |
| v9/v10, staffwarp v4-v7 | straightening photos, normal-check | Chilly, Crucifixus (v7) | quality of the staff image |
| v11 | marks per cell | general | always |
| v12 | a voice an octave off in a whole system | We Will Rock You B, Space Oddity T | >= 80 % of the notes exactly one octave from homr |
| v13 | system off by a constant: arbiter vote | several | constant offset, homr's usual clef |
| v14 | divided voices as lines | owner's requirement | divisi present |
| v15/v22 | fresh reading of divided cells | Scarborough (m163) | unconfirmed divided cells |
| v17 | opening key from homr | Love of my Life | >= 70 % of >= 10 staves |
| v18 | measures per system from homr's barline count | Butterfly, Hymn | all staves agree, >= 3 staves |
| (12-13) | arbiter keeps the LLM's accidentals | Hymn m66-69 | homr taken |
| v21 | key change inside a system | Chilly (v20 run) | change followed by two systems |
| v23 | no-crop disputes take homr unchecked | Chilly | same rhythm, stays marked |
| v24 | implausible printed accidentals | Chilly | flat on a sharp note, double signs |
| v25/v26 | two voices per staff | In the Bleak | fewer staves than parts / two staves |
| v27 | keep a natural when homr moves the note | Sandman (moved to dev) | homr taken |

Most rules are gated on two independent readings agreeing (homr and the model), not on anything
specific to one piece. Even so, each one was made after looking at one or two pieces, and on those
pieces it was checked mostly by **replay** (stored readings run through the new rule).

**Warning sign already seen:** the logbook (13.12., second full run) shows that the 99.6 %
assembled from replays did not hold up: two full runs scored 99.2 % and 98.7 %. A replay only fixes
the errors that were already known, while a fresh run brings new slips. The step-3 figures (v23/v24
replayed: all dev photos above 99 %) are replays of this kind and are optimistic until the v27 dev
run confirms them.

**Evidence for generalisation:** the held-back run of 2026-12-14 (v24 frozen, pieces never looked at
before):

- Wie kann es sein: 100 / 100 %
- Words: 99.90 / 99.71 %
- If Music: 100 %
- Come Again: 100 %
- Sandman: 99.57 / 99.91 %

Strictly scored these stay at or above 99.5 %. Only In the Bleak, with an unusual layout, failed.
That is a gap in coverage, not tuning. The set is small, though (six pieces, mostly easy).

## 3. Plan to measure overfitting properly

1. **Fresh held-back set (the real test).** Ten or more pieces never seen, photographed the way
   users would (several phones and kinds of light), mixed difficulty. GT is made by the owner,
   e.g. from MuseScore files the choir already has. Freeze a version, run once, only report.
   Changes made because of these pieces move the piece to dev (rule as before).
2. **Full dev run with v27** instead of replays (`2026-12-15_v27-dev`, about 5-7 $, OpenAI
   credit). It shows whether the replay gains are real. The run stores the first reading, so later
   second-channel rules can be replayed for free on fresh errors as well.
3. **Ablation.** One switch per rule group (v12, v13, v17, v18, v21, v23, v24, v25/26, v27). Run dev
   and held-back once with each group off. A rule that helps only the piece that triggered it, and
   nothing else, is a candidate for removal. About 8 configurations x 5-7 $; the run-to-run spread
   (about ±3 points per page, logbook 12-12) has to be measured alongside, i.e. the full
   configuration run twice.
4. **Report strict and lenient side by side** in every run summary: notes, notes + ties + rests,
   lyrics with and without copied text.

## 4. Full dev run with v27 (`2026-12-15_v27-dev`, owner, direct OpenAI)

33 jobs: 17 pieces as PDF, 16 as photos. Measured 5.36 $ (own price table), 1.2 ct per system.

| | PDF | photo |
|---|---|---|
| note accuracy, pooled (without In the Bleak) | 99.87 % (38 / 28 806) | 99.61 % (108 / 27 554) |
| pieces >= 99 % | 16 / 16 | 14 / 15 (Hymn 98.78 %) |
| strict (ties + rests), pooled | 99.53 % | 99.26 % |
| pieces >= 99 % strict | 14 / 16 | 11 / 15 |
| errors outside marks | 7 | 15 |
| In the Bleak | 98.10 % | 81.04 % (v26: 95.7 %) |

**Replay vs. real run:** on the 16 photo jobs that step 3 also had, errors go from 119 (v22 run) to
109, i.e. 99.59 -> 99.62 %. The step-3 replay claim, "all dev photos above 99 %", holds except Hymn.
Hymn 99.46 -> 98.78 %: wrong lines in Soprano m65-72 this time, a slip of this run.

Per piece:

- **Better:** Chilly 98.51 -> 99.37 %.
- **Worse:** Nachtigall 100 -> 99.77 %, Radio 99.82 -> 99.54 %, Scarborough 99.75 -> 99.55 %,
  Walking 99.91 -> 99.81 %.

These differences are within the run-to-run spread. In the Bleak's photo swings between 95.7 % and
81.0 % from one run to the next: not stable.

**Remaining errors:** mostly wrong lines (one step), not accidentals. Pitch errors that are only an
accidental are 0-3 per piece, so v27's effect cannot be seen separately in this run. Errors in
divided passages count twice, once in the extra line and once in the main line (Radio m55,
Hymn m65); that makes the score stricter, not more lenient.

**Duration** (`latency_s` excludes time the Mac slept; the two photo jobs during clamshell sleep,
Love of my Life and Space Oddity, are left out; the run had 2 jobs in parallel):

| | median per piece | slowest | per system, median / max |
|---|---|---|---|
| PDF | 57 s | 204 s (Scarborough, 28 systems) | 5.4 s / 7.5 s |
| photo | 240 s | 525 s (Chilly, 24 systems) | 16.6 s / 30 s (Hymn) |

**Cost per piece:** median 14-15 ct. More than 20 ct for long pieces: Scarborough 38-41 ct,
Chilly 31-33 ct, Butterfly 21-23 ct (PDF and photo), and the photos of Radio and Mondlicht. Per
system it is 1.2 ct, so the target of about 1.3 ct per system holds.

**Verdict on overfitting:** the full run confirms the level the replays gave (photos 99.6 %, PDF
99.9 %, without In the Bleak), so the rules are not just tuned to the stored readings. Whether they
carry to new music is still open: that needs the fresh held-back set (section 3, point 1).
