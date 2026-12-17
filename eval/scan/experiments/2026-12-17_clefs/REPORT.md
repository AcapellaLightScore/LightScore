# Clef changes inside a part (harness-v33), 2026-12-17

## Finding

Paid run `2026-12-17_v32-perc` (owner): Daft Punk 88.6 % notes, 636 errors, 555 of them octave
errors, all in the alto. The alto changes to a treble clef with an 8 below at m25 (courtesy clef at
the end of m24), back to a plain treble at m71, once more for m91 only. The overview gives one clef
per part for the whole piece (alto: treble), every system prompt repeats it, and the alto of
m25-m70 came out an octave high. The second channel did not see it: it compares at written pitch.

homr reads the clef of every staff, also inside a system (per staff and measure in its MusicXML),
and writes the notes as they sound under it.

## Rule (harness-v33, `_system_clefs_from_second_reading`)

After the second channel: where the overview says treble, homr reads treble8 in a measure, and the
part's notes there are homr's exactly an octave higher (in staff steps, at least 4 notes, 80 %), the
measures are moved an octave down and the output gets the clef change (`CLEFS: A@25=treble8`, new in
ScoreText; display only). The part's staff in homr's reading is the one whose notes match (percussion
staves may stand above or below the voices). One direction only. `HARNESS_SYSTEM_CLEFS=0` off.

## Free replays

`replay_clefs.py` (first version, homr's clef alone) and `replay_v33.py` (the harness function):

| reading | note errors before | after |
|---|---|---|
| Daft Punk v32 | 636 (555 octave) | 137 (57 octave) |
| 53 other stored readings (v27 dev, held-back, v29 new PDF, v30 rerun; PDF and photo) | | unchanged, no measure moved |

The other direction (overview treble8, homr plain treble: move up) was tried in `replay_clefs.py`
and broke 7 photo readings (Everybody Wants to Be a Cat +549, We Will Rock You +100, ...): on photos
homr often misses the small 8 of a tenor clef. Not built.

## Left

- m21-m24 (system p3s2): homr reads the alto's opening clef as treble8, but it is a plain treble;
  the 8 belongs to the courtesy clef at the end of that system. Those 4 measures are now an octave
  low (the replay's 137 errors include them). A clef question to the arbiter (a crop of the staff's
  start: is there an 8 under the clef?) would settle such cases; not built.
- m91: homr reads that clef as treble with an 8 above; not taken.
