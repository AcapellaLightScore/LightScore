# Escalation: what stays marked (E2) and a cost cap (E3)

2026-12-21, free: only the stored `gpt-6.2-sol` (effort high) answers of five runs, applied with the
escalate-v3 rules exactly as the harness step `+escalate` applies them (harness-v35). 36 escalated jobs:
dev pieces of `2026-12-15_v27-dev` (13 PDF, 12 photo, In the Bleak apart), the new PDF pieces of
`2026-12-17_v29-newpdf`, `v30-rerun`, `v32-perc`, `v34-daft` (9). Jobs without marks are left out
(nothing to escalate). The new PDF pieces were chosen as test pieces; here they are a check only, no rule
below was chosen on them.

`collect.py` writes per job and escalated system the marked cells (measure x part), how the answer treated
each cell, the cost, and the note errors per cell for several selections of systems; `analyse.py` makes the
tables. An error is placed in a cell by the evaluation's part alignment and the prediction's measure.

## E2: what stays marked

Every marked cell falls into one of three kinds after the escalation: **changed** (the stronger model gave
another reading, it passed the rules and was taken), **same** (the model read it as the run did) or
**rejected** (its reading did not fill the measure, the old one stays). Cells with at least one note error
after the escalation:

| | changed | same | rejected | not marked |
|---|---|---|---|---|
| dev PDF | 1 / 27 (3.7 %) | 0 / 47 | 1 / 6 | 4 / 5267 (0.1 %) |
| dev photo | 2 / 56 (3.6 %) | 0 / 172 | 1 / 2 | 7 / 4833 (0.1 %) |
| In the Bleak, PDF + photo | 1 / 9 | 1 / 8 | 6 / 6 | 2 / 89 |
| new PDF pieces (check) | 2 / 15 (13 %) | 0 / 186 | 0 / 1 | 11 / 2868 (0.4 %) |
| all | 6 / 107 (5.6 %) | **1 / 413 (0.2 %)** | 8 / 15 (53 %) | 24 / 13057 (0.2 %) |

- A cell the stronger model reads **the same** way is as safe as an unmarked cell: 1 error cell in 413 (In
  the Bleak, whose divided staves the run misreads as a whole). These marks were false alarms; 77 % of all
  marks are of this kind.
- A **changed** cell is right most of the time but still about 30 times as likely to be wrong as an unmarked
  one (5.6 %).
- A **rejected** cell is wrong half of the time: the run's reading stays and so does the doubt.

Proposal (not built): after the escalation, a cell read the same way loses its mark; changed and rejected
cells keep it, the changed ones with the reason "re-read by a second model". Marked cells per job would
drop from 535 to 122 (-77 %), with 1 error cell among those unmarked.

## E3: a cost cap

The escalation asks about the systems in the order of their number of marked cells. Policies: the first k
systems (`top k`), a cap in cents per piece (systems in that order while the sum of their cost stays under
the cap), or only systems with at least n marked cells (`min n`). Note errors after, escalation cost per
piece (mean and maximum), and pieces at 99 % or more:

| | dev PDF (13) | dev photo (12) | new PDF (9, check) |
|---|---|---|---|
| no escalation | 38 / 0 ct / 13 | 106 / 0 ct / 11 | 141 / 0 ct / 8 |
| cap 5 ct | 37 / 3.1 ct / 13 | 88 / 3.3 ct / 11 | 131 / 3.8 ct / 8 |
| cap 10 ct | 30 / 5.5 ct / 13 | 50 / 7.7 ct / 12 | 128 / 7.1 ct / 8 |
| cap 15 ct | 10 / 6.8 ct / 13 | 38 / 11.2 ct / 12 | 125 / 9.7 ct / 8 |
| cap 20 ct | 9 / 7.2 ct / 13 | 34 / 13.0 ct / 12 | 129 / 12.6 ct / 8 |
| no cap | **9 / 8.8 ct (max 38.5)** / 13 | **21 / 20.4 ct (max 52.2)** / 12 | **101 / 14.4 ct (max 29.0)** / 8 |
| min 3 cells | 36 / 2.0 ct / 13 | 38 / 8.2 ct / 12 | 131 / 7.4 ct / 8 |

(cap rows: where the cap ends between two scored selections, the smaller one is counted, so errors are an
upper bound; this concerns 1 to 3 jobs per row. Non-monotone steps, e.g. the new PDFs at 15 vs 20 ct, come
from systems whose answer adds errors, Daft Punk's last one.)

- The reading itself costs 17.5 ct (dev PDF), 18.9 ct (dev photo) and 26.3 ct (new PDF) per piece on
  average. The 20 ct target per piece is used up by the reading; escalation is an extra on top of it.
- **For the 99 % per piece target** a cap of 10 ct is enough on the dev pieces: every dev photo piece is at
  99 % or more from 10 ct on (without escalation one is below).
- **For as few errors as possible** there is no good cap: the last systems still bring a lot (dev photo
  38 -> 21 from 15 ct to no cap; new PDFs 125 -> 101). On Feeling Good the fixes sit in the two systems
  with a single marked cell, ranked last (35 -> 34 after 7 systems, 6 after all 10).
- Ranking by the reason of the mark does not help: the share of marked cells with an error is 13 % for
  "no second reading", 6 % for "other rhythm", 19 % for "readings disagree", too close to sort by.
- `min n` (only crowded systems) is worse than a cap of the same cost on photos.

## Built: `harness-v36` (owner's choice, 2026-12-21: unmark, cap 15 ct)

- **Marks** (`escalate.remark`): read the same way -> mark gone; changed -> mark stays with code `escalated`
  and the old code under `was`; rejected, not asked or not answered -> mark as it was. The marks before are
  kept in `log.json` as `uncertain_spots_before_escalation`.
- **Cap** (`+esccap=<ct>`, default 15, 0 = every marked system): the cost of a call is known only afterwards, so
  it is estimated from the length of the prompt (0.48 + 0.000886 ct per character, fitted on 194 stored answers,
  off by 0.6 ct sd per system). The cap holds for the estimate; the real cost can pass it.

Replay of the 36 stored escalations through the step, no model call (`../2026-12-15_escalation/replay_step.py`,
with `--cap 15` for the second block). "Unmarked error cells" = cells with a note error that carry no mark:

| | errors | systems asked | ct per piece (max) | marked cells | unmarked error cells |
|---|---|---|---|---|---|
| **no cap** (text identical 36 / 36) | | | | | |
| dev PDF | 38 -> 9 | 45 / 45 | 8.8 (38.5) | 80 -> 33 | 4 -> 4 |
| dev photo | 106 -> 21 | 87 / 87 | 20.4 (52.2) | 230 -> 58 | 8 -> 7 |
| In the Bleak, PDF + photo | 44 -> 27 | 5 / 5 | 7.1 (9.9) | 23 -> 15 | 2 -> 3 |
| new PDF pieces | 141 -> 101 | 57 / 57 | 14.4 (29.0) | 202 -> 16 | 12 -> 11 |
| **cap 15 ct** | | | | | |
| dev PDF | 38 -> 10 | 35 / 45 | 6.8 (14.9) | 80 -> 41 | 4 -> 4 |
| dev photo | 106 -> 34 | 51 / 87 | 12.2 (17.8) | 230 -> 96 | 8 -> 7 |
| In the Bleak, PDF + photo | 44 -> 27 | 5 / 5 | 7.1 (9.9) | 23 -> 15 | 2 -> 3 |
| new PDF pieces | 141 -> 129 | 43 / 57 | 11.3 (19.2) | 202 -> 35 | 12 -> 12 |

With the cap the marks drop from 535 to 187 (-65 %), without it to 122. Some pieces go past 15 ct in real cost
(19.2 ct at most). The estimate was fitted on the same answers it is tested on here; the held-back run (E5) is
its first independent check.

## Questions put to the owner (answered: unmark, cap 15 ct)

1. E2: unmark the cells the stronger model read the same way (built as a small harness change, the step's
   replay must stay identical in its text; only the marks change)?
2. E3: default for `+escalate`: no cap (best result, photos about +20 ct per piece, at most about 50 ct),
   or a cap of 10 or 15 ct per piece (99 % per piece on all dev pieces, about half the extra cost, 2 to 3
   times the remaining errors on dev photos)?
