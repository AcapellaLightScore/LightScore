# Piano from homr's reading (harness-v31, 2026-12-17)

Owner's decision: a piano part is worth having in a rehearsal app (rehearsal reduction or real
accompaniment). It is read by homr only, kept out of the note scoring, and scored softly
(`scaneval/piano.py`).

## How

Terra reads the sung parts only. homr reads every staff of a system, and it groups a braced pair of
staves into one part named "Piano". In the stored runs this happens in:

| piece | systems with such a part |
|---|---|
| Brahms (SATB + piano) | 35 / 36 |
| The Rose (SATB + piano) | 12 / 12 |
| Chilly, Crucifixus, I Sing You Sing, Scarborough Fair | at most 5 % (stray braces, closed scores) |

`piano.add_from_homr` adds homr's piano when at least half of a piece's systems have one: the lowest
two-staff part under at least one other part.
- It is added as part "Piano" (grand staff), measure by measure, index-aligned with the sung parts.
  Unfolding repeats in the sung version therefore carries it along.
- A system where homr's measure count differs from Terra's gets measure rests in the piano, and so
  does a system without a piano part.
- Key, time and clefs that homr restates at every system are dropped, so only real changes stay.
- The sung version gives the piano no syllables.
- `HARNESS_PIANO=0` switches it off.

## Result (free replay, `replay_piano.py`, run 2026-12-17_v29-newpdf)

| piece | piano measures read | coverage | plausible | note F1 | voices |
|---|---|---|---|---|---|
| The Rose | 57 / 57 | 100 % | 100 % | **100 %** (761 / 761 notes) | unchanged |
| Brahms | 179 / 180 | 99.4 % | 99.4 % | **99.3 %** | unchanged |

- Brahms: one system has no braced pair in homr's reading, so its measure is empty.
- On all 63 other stored readings (runs v27-dev, heldout, v30-rerun) no piano is added.
