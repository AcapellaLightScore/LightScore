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
