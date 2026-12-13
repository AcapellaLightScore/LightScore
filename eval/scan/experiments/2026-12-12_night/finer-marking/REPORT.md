# Finer "uncertain" marking: per cell, by homr confirmation (2026-12-12 night)

## Result in one paragraph

Mark a cell (measure x part) unless homr independently confirms it, instead of marking whole
not-normal systems. "Confirms" = homr read the cell with the same note/rest sequence, the same
durations and the same staff positions as the LLM. On Chilly v10 this marks 27.1 % of the notes
instead of 41.6 %, catches 295 of 296 errors instead of 282, and leaves 1 error outside the marks
(accuracy outside 99.97 % instead of 99.46 %). On Butterfly (homr-run2) it marks 18.6 % and catches
all 45 note errors (accuracy outside 100 %); the current rule marks 5.5 % there and catches 3 of 45.
The image signals (per-staff straightness, local waviness, line visibility) add nothing useful
once homr confirmation is known. No paid calls were made.

## What was measured

- Table per cell: `cells.py` -> `cells_chilly.json` (485 cells), `cells_butterfly.json` (552 cells), plus two
  further stored runs as extra checks (`cells_chilly_v8.json` = first Chilly run 2026-12-11_chilly,
  `cells_butterfly_run1.json` = 2026-12-11_homr-run).
- Truth: note errors (pitch/duration/missing/extra) from `evaluate.compare`, counted per (GT part, GT measure),
  notes = GT pitched notes, exactly as `scaneval/marking.py`. The table reproduces the stored totals
  (Chilly 296 errors / 4434 notes, Butterfly 45 / 2005) and the known baseline (41.6 % marked, 14 errors outside).
  `crosscheck.py` feeds the rules' cells as `uncertain_spots` into `marking.marked_metrics`: identical numbers.
- homr status per cell, rebuilt with the logic of `arbiter.second_channel` from the cached homr outputs
  (`homr.read`), verdicts taken from the stored `disputes.json`:

| status (Chilly v10) | notes | errors |
|---|---|---|
| agree (same shape, same positions), normal systems | 2366 | 0 |
| agree, not-normal systems | 969 | 1 |
| arbiter chose homr, normal systems | 109 | 0 |
| arbiter chose homr, not-normal systems | 218 | 15 |
| arbiter chose LLM | 78 | 20 |
| arbiter undecided (neither / nocrop) | 231 | 108 |
| homr has no comparable reading (not read, other shape, dispute dropped) | 463 | 152 |

  So 75 % of all notes sit in "agree" cells with 1 error in total; almost all errors sit in the 25 % without agreement.
- Butterfly shows the second half of the rule: all 19 errors inside "agree" cells are in cells where homr's
  durations differ from the LLM's (188 notes, 19 errors; they are rhythm errors). Agree + same durations: 1601 notes, 0 errors.
  On Chilly the same group (agree, durations differ) has 203 notes and 0 errors, so this part costs 5 points of marked share there.

## Rules compared (full list in `rules_output.txt`, definitions in `rules.py`)

| rule | Chilly v10: marked / errors inside / errors outside / acc. outside | Butterfly run2: same |
|---|---|---|
| R0 today: not-normal system + undecided disputes | 41.6 % / 95.3 % / 14 / 99.46 % | 5.5 % / 6.7 % / 42 / 97.78 % |
| R1 not-normal system and not agree; + undecided | 19.8 % / 94.9 % / 15 / 99.58 % | 0.1 % / 6.7 % / 42 / 97.90 % |
| R3 any system: not agree (arbiter->homr on a normal system counts as confirmed) | 22.3 % / 99.7 % / 1 / 99.97 % | 8.6 % / 44.4 % / 25 / 98.64 % |
| **R8 = R3 + durations must agree too** | **27.1 % / 99.7 % / 1 / 99.97 %** | **18.6 % / 100 % / 0 / 100 %** |
| R9 = R8 without any image check (arbiter->homr always marked) | 29.4 % / 99.7 % / 1 / 99.97 % | 20.1 % / 100 % / 0 / 100 % |
| R6 only undecided disputes | 5.2 % / 36.5 % / 188 / 95.53 % | 0.1 % / 6.7 % / 42 / 97.90 % |

Extra checks with R8: first Chilly run (1036 errors): 48.5 % marked, 99.7 % of errors inside, 3 outside
(R0: 60.1 %, 6 outside). Butterfly run 1 (36 errors): 19.6 % marked, 35 of 36 inside (R0: 14.7 %, 12 of 36).

Recommendation: R8. R3 is the choice if only pitch marks are wanted (Chilly has only pitch errors).
R1 is the minimal change (keep the system gate, drop confirmed cells): it halves the marks on Chilly at the
price of 1 more error outside, but does nothing for normal systems.

Images: `marks_chilly.jpg`, `marks_butterfly.jpg` (cell maps for R0 / R3 / R8: orange = marked with errors,
grey = marked without error, red = error not marked).

## Image signals: negative result

Computed per cell on the unit image (current staffwarp-v5 tracer): per-staff bend / tilt / cover (the
`quality` thresholds applied per staff), and inside the measure's x range local waviness, distance from
the staff's straight line, max slope, share of strips with traced lines, mean comb response, share of strips
where the trace is > 1/2 space off the strongest comb (as trace_error.py). Output: `signals_output.txt`.

- Per-staff instead of per-system quality: 25.3 % marked but 38 errors outside (87 % inside). Worse than R0 on recall:
  56 errors sit on staves that pass the check inside not-normal systems.
- Inside the cells R3 marks, no signal separates good from bad cells: the best single threshold frees
  1.0 % of the notes (local waviness <= 0.1 space) without releasing errors; medians of good and bad cells
  nearly coincide (e.g. staff cover 0.80 vs 0.82).
- Measure x ranges came from homr note positions where available, else barlines, else an equal split; not checked by eye.

## Rule as pseudo-code for harness._uncertain_spots

`second_channel` already computes everything; it only has to hand it back. In its first loop every
(unit, line, part) gets a status, and in the dispute loop "confirmed" is the `llm_ == hom` branch:

```python
# arbiter.second_channel: additionally return cell_status: dict[(unit label, line idx, part idx)] -> str
#   "confirmed"  same_shape and llm_ == hom and same_rhythm(cell, meas)      (the `continue` after llm_ == hom)
#   "rhythm"     same_shape and llm_ == hom, but not same_rhythm             (homr's durations differ)
#   "homr" / "llm" / "neither" / "nocrop"   the dispute's verdict; keep d.extra["rhythm"]
#   "unread"     everything else that has pitched notes: no homr result for the unit, no staff assigned,
#                shape differs, empty measure after resegment, divisi ("&"), and the two `continue`s
#                that drop a dispute (regrouped and mostly different; median distance > 4)
#   cells without pitched notes (bar rest, rests only) get no entry

def _uncertain_spots(units, disputes, cell_status):
    out = []
    for u in units:
        ms = [_num(ln) for ln in _measure_lines(u.text)]
        normal = not u.normal or u.normal.get("ok")
        if cell_status is None or u.index < 0:              # no homr channel / whole-page unit: old rule
            if not normal and ms:
                out.append({"first": min(ms), "last": max(ms), "part": None, "why": f"{u.label} not normal"})
            continue
        for li, m in enumerate(ms):
            for pi in range(n_parts):
                st = cell_status.get((u.label, li, pi))
                if st is None or st == "confirmed":
                    continue                                 # no pitched notes, or homr confirms pitch and rhythm
                if st == "homr" and normal and dispute_rhythm_same(u.label, li, pi):
                    continue                                 # arbiter took homr's pitches on a clean image
                why = {"rhythm": "rhythm uncertain (homr reads other durations)",
                       "homr": "pitches replaced by second reading, image not normal or rhythm differs",
                       "llm": "two readings disagree, arbiter kept the first",
                       "neither": "neither", "nocrop": "nocrop",
                       "unread": "no second reading"}[st]
                out.append({"first": m, "last": m, "part": pi, "why": why})
    return out
```

Notes for the implementation:
- `part` is the prediction part index, as `marking.marked_metrics` expects.
- The status must be taken before the arbiter rewrites the text (it is, in `second_channel`'s own loops).
- `_uncertain` (the text list) should be built from the same spots; merging neighbouring cells of one part into
  ranges keeps it short (Chilly: 124 cells).
- The "why" separates pitch marks from rhythm marks; a consumer can show them differently.

## Not verified / limits

- Two pieces, four runs, all Terra medium + homr. I Sing has no stored homr output, so the rule is untested there;
  its 182 rhythm errors in one system (shifted measure) are the obvious stress test.
- R8 was chosen after looking at both pieces (the duration condition comes from Butterfly). It has no tuned
  threshold, but it is not an out-of-sample result.
- Statuses were rebuilt from the final (post-arbiter) text with today's arbiter code; stored verdicts were used for
  all disputes (all 67 / 11 stored disputes were found again). A cell whose agreement only exists after a rewrite
  cannot occur, since rewritten cells carry their verdict.
- Butterfly homr-run2 is harness-v8 and has no stored "normal"; it was computed now with staffwarp-v5 `quality`
  (1 of 14 systems not normal). For Chilly the stored values were used (p6s2 is not-normal in the log, normal with v5).
- homr compares staff positions only, not accidentals: an accidental error inside a confirmed cell stays unmarked.
  The 1 remaining Chilly error (m81 Alto, agree) was not inspected.
- The rule makes the marked share depend on homr's coverage: where homr fails on a whole page (Chilly first run,
  page 5) everything there is marked, which is honest but coarse.
- Marked share stays high in absolute terms (19-27 %); precision inside the marks is 24.5 % on Chilly
  (295 errors / 1203 notes) and 12 % on Butterfly.
