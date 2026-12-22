# A plain treble clef inside a treble8 part (harness-v37), 2026-12-22

## Finding

Human Heart (E6e): the lead has a treble clef with an 8 below, a plain treble clef in m23-m30 (it comes back before the
last note of m30). The overview names one clef per part, so these 39 notes came out an octave low (78 of the
94 errors with split lines). harness-v33 handles only treble -> treble8. The other direction was left out because homr
often misses the small 8 on photos: moving on homr's word alone broke 7 of 61 stored readings.

## What the stored readings show (`count.py`, free)

- PDFs: homr never reads a plain treble where the overview says treble8.
- Photos: in 9 of the stored pieces. In seven homr missed the 8 in single systems, Everybody has none (next point); only
  Human Heart is a real change.
- Everybody Wants to Be a Cat prints its men's voices without any 8 and means them an octave lower. homr and any model
  looking at the clef are right there, and moving the notes would still be wrong. So the clef alone is no proof.
- homr misses both small clefs inside the lead's staves (m23, m30). Moving the whole system p2s2 would have made m31
  and the end of m30 wrong and left m23 wrong.
- homr's note positions are rough on this photo, single ones are hundreds of pixels off.

## Rule (`_plain_clefs_from_second_reading`)

A clef change is always printed: inside the staff or at the end of the staff before. A run of systems is moved an
octave up only if

1. homr reads the 8 in at least as many of the part's systems as not (leaves Everybody alone, no question asked);
2. homr reads a plain treble there and the part's notes an octave higher (at least 4 notes, 80 %);
3. the model sees no 8 in the clef at the start of each system of the run (the crop and question of v33);
4. the model finds the plain treble clef in the staff before the run and the clef with an 8 in the last staff of the
   run. It gets the whole staff enlarged with a ruler above it (`clef_strip`) and names the ruler number over the clef;
   the number is matched to homr's notes so that single wrong positions do not matter (`_items_left_of`).

Anything missing or unreadable leaves the text as it is. Notes move from clef to clef, also inside a measure. The output
shows the clef per measure (a change inside a measure appears at the next one; the pitches are right). A part whose clef
changes there and back inside one staff is not found (nothing at a system start gives it away).
`HARNESS_SYSTEM_CLEFS=0` switches both directions off.

The second call (`escalate`) now tells the stronger model where a part has another clef; it was told the clef of the whole
piece only. Prompts of readings without a clef change are the same, so their stored answers stay valid (Daft Punk's
do not).

## Free replay (`replay_v37.py`, answers from a stub)

| reading | note errors before | after |
|---|---|---|
| Human Heart, right answers | 94 | 16 (octave 78 -> 0) |
| Human Heart, with the second call's stored Bass m35 | 78 | 0 of 2665 |
| all other stored readings (v27 dev, held-back v26/v36, v29 new PDF, v30, v34 Daft Punk) with the worst opening answer ("no 8" every time) and no clef found inside a staff | | unchanged |

Questions: none for PDFs; on photos 13 opening questions in 8 pieces, plus at most as many searches.
With `--trust` (the search always finds a clef at the edge of the staff) Butterfly 0 -> 53, We Will Rock You 0 -> 100,
Hymn 22 -> 79, Radio 15 -> 33, Crucifixus 2 -> 13: step 4 is what protects these.

## Paid check (owner, 2026-12-22, 16 questions, 0.025 $)

Terra, effort low, 1.5-7 s per answer:

    uv run python experiments/2026-12-22_clef-up/replay_v37.py 2026-12-22_e6e,2026-12-15_v27-dev,2026-12-21_v36-heldout --ask

- Human Heart 94 -> 16 errors: opening clef right, both printed changes found, each at the ruler number read off by eye (52).
- Everything else unchanged.
- 12 of 13 opening answers right. The wrong one: Crucifixus p4s1 (very noisy photo), "treble" where an 8 is printed.
  The search in the staff before found no clef, so nothing was moved: step 4 caught a real wrong answer.

Limits: one piece with a real change of this kind, and it led to the rule. The whole harness has not been run with v37 yet;
the step was measured on stored readings.
