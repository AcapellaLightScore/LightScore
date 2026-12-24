# Can we find the likely errors without a GT? (2026-12-15, free)

Question (owner): without a ground truth, can we tell which systems, measures or notes are most likely
misread, and send only those to a stronger model (e.g. `gpt-6.3-astra` or `gpt-6.2-sol`)?

Checked on the stored v27 dev run (`2026-12-15_v27-dev`, 31 jobs without In the Bleak, 437 systems,
146 note errors) with `risk.py <run dir> <out.json>` and `risk_eval.py <out.json>`. Nothing paid.

## The errors are concentrated

39 of 437 systems (9 %) hold all 146 errors; the 10 worst systems hold 60 % of them. So re-reading a
small part of a piece could in principle fix most of what is left.

## Signals the harness already has, per cell (measure x part)

The second channel (homr) gives every cell a status (`cell_status` in the log): `confirmed`, or why
not (`unread` = homr has no reading there, `rhythm`, `llm` / `llm~` / `homr` = the arbiter decided a
dispute, `unchecked`, `crossing`). The cells that are not vouched for are the existing "marks"
(`uncertain_spots`, `scaneval.marking`).

| | marked share of the notes | note errors inside the marks |
|---|---|---|
| PDF | 1.7 % | 31 / 38 (82 %) |
| photo | 4.9 % | 93 / 108 (86 %) |

Per system (a system with at least one marked cell, or an image that is not normal):

| | systems with a mark | per piece | errors in those systems |
|---|---|---|---|
| PDF | 45 / 224 (20 %) | 2.8 (1 to 14) | 33 / 38 |
| photo | 88 / 213 (41 %) | 5.9 (1 to 18) | 102 / 108 |

The remaining errors at system level: Space Oddity p3s3 (4 + 4, cells where the arbiter took homr on
a normal image, which counts as vouched for; the system was changed by the arbiter), Walking in the Air
photo p2s3 (2), Sandman PDF p5s1 (1). Taking "arbiter changed the system" in as a signal leaves 3 of
146 errors in systems with no signal at all.

## A-priori complexity is a weak signal

Ranking systems by what is known before reading (notes per system, page bend) and taking the top
20 %: PDF 4 / 38 and 1 / 38 errors, photo 46 / 108 and 44 / 108, little better than chance. The
disagreement of two independent readings is the signal; how hard a system looks is not.

## Ranking: fixed budget per piece

| re-read per piece | the 1 riskiest system | 2 | 3 |
|---|---|---|---|
| errors in them (of 146) | 33-55 | 80-85 | 91-103 |

(Ranges over three scores: count of unconfirmed cells, their share, a weighted count.) A fixed
budget of 1-2 systems catches about half; re-reading all marked systems catches about 93 %.

## Proposal: a third reader for the marked cells (needs a paid test)

1. For each marked system, send the system image, the current reading and the list of marked cells
   to the stronger model; it re-reads those measures of those parts only.
2. Only marked cells may change; confirmed cells stay as they are.
3. Measured on the stored v27 work folders (system images and logs are there), so no new full run:
   errors fixed, errors introduced, cost and time per escalated system, for Astra and Sol.

Open: whether the stronger model reads these cells better at all (the Hymn photo m65-72 soprano
passage, one line too high, is such a cell: homr had no reading there). Cost of Astra / Sol per
system is not known yet; one system first gives the figure.

## The tool: `scaneval escalate` (escalate-v1, built 2026-12-15)

`scaneval/escalate.py`, command `scaneval escalate`. It works on a stored run's work folders.

- **Cells:** the run's marks (`uncertain_spots`); `--with-homr` adds the cells where the arbiter took
  the second reading on a normal image (Space Oddity p3s3).
- **Per marked system one call:** the system image, the run's reading of the system, the list of
  marked cells per part; the system prompt is the harness's (`SYSTEM_STRUCTURE`).
- **What is taken:** only the marked cells. A new cell is rejected (the old one stays) if a voice no
  longer fills the measure (the longest voice of the line as it was, or the time signature where the
  line is all bar rests), if the measure is missing from the answer, or if the escalated text does
  not parse.
- **Answers stored** per system under `<run>/escalate/<model>-<effort>/<piece>__<input>/`, keyed by
  model, effort, prompt and image: running the same command again pays nothing for systems already
  answered (so `--limit 1` first, then the full run, pays the first system once).
- **Scoring:** the run's text and the escalated text both through `scoretext.to_musicxml` and
  `evaluate_files` against the GT: errors before / after, fixed, introduced, lyric errors, cost,
  slowest system. `changes.json` lists every changed and rejected cell.

Free checks done: with a stub model that answers with the run's own reading, all 33 jobs keep their
text and the scores equal the stored run (PDF 38, photo 108 note errors; In the Bleak photo scores
40 here vs. 27 stored entries, same before and after). Tests: `tests/test_escalate.py` (stub model,
no data folder).

**Scope in the v27 dev run (dry run):** 137 systems with 333 marked cells (132 / 310 without In the
Bleak). 4 jobs have no marked cell.

**Expected cost (estimate):** a Terra transcription call costs 0.8 ct per system (about 5,000 input
and 840 output tokens). At the same token counts: `gpt-6.2-sol` about 2 ct per system (about 2.7 $
for all 137), `gpt-6.2-astra` about 7.5 ct (about 10 $). Stronger models may think longer; the
`--limit 1` run gives the real figure. `gpt-6.3-astra` has no price in `llm.PRICES` yet: its cost
would be logged as 0.

Commands (paid ones started by the owner):

    uv run scaneval escalate --run 2026-12-15_v27-dev --model openai:gpt-6.2-sol --dry-run
    uv run scaneval escalate --run 2026-12-15_v27-dev --model openai:gpt-6.2-sol --limit 1
    uv run scaneval escalate --run 2026-12-15_v27-dev --model openai:gpt-6.2-sol
    uv run scaneval escalate --run 2026-12-15_v27-dev --model openai:gpt-6.2-astra

## First paid run: `gpt-6.2-sol`, effort high, on the v27 dev run (owner, 2026-12-15, 3.73 $)

All marked systems of the 33 jobs (137 systems, 333 cells). The figures below are escalate-v2: the
rules of v1 changed twice afterwards and were replayed on the stored answers (free,
`replay_rules.py`), see below. Without In the Bleak:

| | note errors before -> after | fixed / new | lyric errors | pieces below 99 % | Sol cost | slowest system |
|---|---|---|---|---|---|---|
| PDF (16 jobs) | 38 -> **9** (99.87 -> **99.97 %**) | 30 / 1 | 128 -> 113 | 0 -> 0 | 1.14 $ (7 ct per piece) | 49 s |
| photo (15 jobs) | 108 -> **24** (99.61 -> **99.91 %**) | 88 / 4 | 146 -> 140 | 1 -> 0 | 2.45 $ (16 ct per piece) | 74 s |

- Largest gains: Chilly photo 28 -> 3, Radio PDF 26 -> 0, Hymn photo 22 -> 2 (the soprano passage a
  line too high), Scarborough photo 20 -> 0, Radio photo 15 -> 1. In the Bleak photo 40 -> 23.
- New errors (5): Space Oddity T m33 (both inputs, E4 read as G4), Chilly photo B m94 and 2 more.
- Left (33): mostly where no mark is (Space Oddity p3s3 5 + 5, Walking 2, Sandman 1), Mondlicht photo 8,
  Misty 2, Nachtigall 1 + 1 (the new cell was rejected: a split measure, 3/4 in a 3/2 line).
- Cost: about 2.7 ct per escalated system (7,000 input, 2,000 output tokens). Added to the run's
  1.2 ct per system that is well above the 20 ct per piece target for long photo pieces.
- Time: one call per system, 5 to 74 s. With all systems of a piece in parallel, the piece takes about
  as long as its slowest system longer (here systems ran 4 at a time, pieces one after the other).

### Rule changes after the run (escalate-v2, replayed for free)

1. **Measure length from the other parts.** v1 compared a new cell with the longest voice of the
   line *including the old cell*. Where the old cell was too long (Radio PDF m11 T and m55 A2: 17/4
   quarters in 4/4, the doubled spot), the right new cell was turned away. Now: the most common voice
   length of the other parts, else the time signature, else the old cell. Radio PDF 25 -> 0.
2. **Syllables kept.** Re-reading a cell, Sol at times divides a part into two voices and puts the
   syllables on one of them only (Scarborough photo T m45-48, Hymn PDF T m26-29). The evaluation's
   main line is the lower voice, so the syllables went missing. Now a voice without syllables gets
   them note by note from a voice with the same number of notes (the other voice, else the old cell).
   Lyric errors 128 -> 113 (PDF) and 146 -> 140 (photo) instead of 132 and 145.
   Tried and dropped: rejecting any cell whose number of voices changes. Lyrics were better (112 / 137),
   but Scarborough's divisi was real: photo note errors 24 -> 28.

Both rules were found on this run's answers, so they are fitted to it; a run on other pieces checks them.

### The new errors, looked at (escalate-v3)

Of the 5 "new" errors, 3 are real; 2 in Chilly photo are bookkeeping: Sol divided S1 in m33, so the
divided lines are numbered differently and the same errors count once as fixed and once as new.

- **Space Oddity T1 m33 (PDF and photo): a notehead the print does not show.** Beat 2-3 is a half note
  of which only the stem is printed (lyric "a", between two E4). The run read a rest (a missing note),
  Sol wrote G4, at the top end of the stem; the GT has E4, from the context. One error fixed, one new;
  no reading of the image can get it right.
- **Chilly photo B m94: a note both readings agreed on.** The cell was marked because the two readings
  differed on later notes; for the first note both had G2 (Gb2 in the key). The photo bends the bass
  staff there, and Sol, re-reading the whole cell, wrote F2. Rule (escalate-v3): where old and new
  cell have the same events, a note the first and the second reading gave the same pitch keeps it
  (from the run's disputes; `ESCALATE_LOCK=0` switches it off). Replayed for free: Chilly photo 3 -> 2,
  nothing lost; photos 108 -> 23 note errors.

The thread cannot be asked again: calls go out with `store=False` (no sheet music stored at OpenAI), so
nothing of the conversation or the model's reasoning stays there. Prompt, image and answer are stored
here, so the conversation can be rebuilt and a question added (a new paid call; a model's account of
its own reasoning is not reliable evidence). Asking the same system two or three times and taking only
what the answers agree on would be a measurable variant.

## Fresh pieces: the new PDF test pieces (owner, 2026-12-18, `gpt-6.2-sol` high, escalate-v3, 1.30 $)

Every marked cell of the newest reading of each piece escalated (Brahms, Down to the River, Let It
Snow, Overjoyed, The Rose from 2026-12-17_v29-newpdf; Feeling Good, Lot Like Christmas from
2026-12-17_v30-rerun; Daft Punk from 2026-12-18_v34-daft; Dance With Somebody from 2026-12-17_v32-perc).
No rule was changed for these pieces.

| piece | systems | errors before -> after | fixed / new | cost |
|---|---|---|---|---|
| Brahms | 13 of 36 | 0 -> 0 | 0 / 0 | 24.0 ct |
| Down to the River | 4 of 4 | 0 -> 0 | 0 / 0 | 6.4 ct |
| Let It Snow | 3 of 8 | 2 -> 0 | 2 / 0 | 5.9 ct |
| Overjoyed | 4 of 23 | 14 -> 6 | 10 / 2 | 15.9 ct |
| The Rose | 1 of 12 | 0 -> 0 | 0 / 0 | 1.7 ct |
| Feeling Good | 10 of 13 | 35 -> 6 | 29 / 0 | 29.0 ct |
| Lot Like Christmas | 11 of 13 | 4 -> 1 | 3 / 0 | 18.5 ct |
| Daft Punk | 7 of 34 | 24 -> 28 | 4 / 8 | 19.2 ct |
| Dance With Somebody | 4 of 32 | 62 -> 60 | 2 / 0 | 9.2 ct |
| **all** | **57** | **141 -> 101** | **50 / 10** | **1.30 $** |

Without Dance With Somebody (its errors are the intro-line convention, not misreadings): 79 -> 41.
About 14 ct per PDF piece on top, twice the dev run's 7 ct; slowest system 58.5 s.

- **Feeling Good** carries most of the gain (35 -> 6).
- **The pieces without errors** (Brahms, Down to the River, The Rose): 18 systems, 32 ct, nothing broken.
  The marks there cost money for nothing; cheaper marks would pay off most on such pieces.
- **New errors, Daft Punk A m91** (4 per line): the measure where a treble8 clef starts in the middle
  (see 2026-12-17_clefs, m91). Sol wrote the notes after it an octave higher; the old reading was right.
  The same kind of cell, A m71 (plain treble again after treble8), Sol fixed. The request does not say
  which clef is in force where; an octave-only change of a run of notes is suspect.
- **New errors, Overjoyed Solo m62:** the note tied over from m61 became E-flat and lost its tie; the
  same cell's three misread grace notes were fixed.

## Octave-only changes and homr (2026-12-20, free, stored answers)

Idea: take a change that only moves notes by octaves only if homr confirms it. In all stored escalations there
are three such cells: I Sing You Sing photo S2 m60 (2 errors fixed, homr agrees), Daft Punk A m71 (4 fixed;
homr agrees once its treble8 clef is counted) and Daft Punk A m91 (8 new errors; homr has the same staff
positions but reads the clef with the 8 above instead of below, so its pitches fit neither reading). The rule
would decide all three correctly, the last one only thanks to a misreading by homr. homr's clef has to be
counted: compared by staff position alone, homr would confirm the wrong change in m91. Three cells are no proof.
If homr is wrong, the rule as a rule only loses a fix; it lets an error in only where homr errs the same way.
Not built.

## Effort medium against high (2026-12-21, owner, 2.14 $)

Until now every escalation ran at effort high; the choice came from the first paid run and was never
compared. Same 90 marked systems of the v27 dev photos (16 jobs), `gpt-6.2-sol`, effort medium, answers in
`escalate/gpt-6.2-sol-medium`, scored with escalate-v3 like the stored high answers.

| | high | medium |
|---|---|---|
| note errors, 15 dev photo jobs (108 before) | **23** | 31 |
| In the Bleak photo (40 before) | **23** | 49 |
| new errors | 4 | 22 |
| cost, 15 jobs | 2.45 $ | **2.07 $** (-15 %) |
| output tokens per system | 1675 | 1223 |
| seconds per system, median / p90 / max | 21 / 43 / 74 | **16 / 24 / 37** |

Medium is not better anywhere: in the four jobs where the counts differ, every error of the high answers is also in the medium ones. The extra ones
are wrong pitches (Chilly A m28/m31, Scarborough m87/m160, I Sing S2 m60) and answers whose voices no longer fill
the measure (13 cells rejected against 0-1 at high; In the Bleak's divided cells worst). Decision proposal:
effort stays high; low not tried. Medium halves the slowest system (74 -> 37 s), which may matter later for
the app's waiting time, at 8 more errors per 108.
