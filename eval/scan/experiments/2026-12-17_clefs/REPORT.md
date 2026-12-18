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

## Clef question (added to v33)

Where a run of homr's treble8 measures begins (a system start or a change inside a system), the
arbiter model (Terra, effort low) gets a crop of that place (`clef_crop`: the staff's start with
bracket, clef and key signature, or the gap between two measures; height halfway to the neighbouring
staves, from homr's note positions) and is asked which clef it sees. The run is taken only if the
answer is treble8; a crop that cannot be made or an unreadable answer keeps homr's reading.
Daft Punk: about 15 questions (one per system from p3s2 to p9s1), well under 1 ct.

The crops of p3s2 (plain treble, homr: treble8) and p4s1 (treble with an 8) are clear by eye. Not
yet asked for real: the owner's command below. Free without `--ask`: 636 -> 137 as above.

    uv run python experiments/2026-12-17_clefs/replay_v33.py 2026-12-17_v32-perc daft-punk --ask

Expected with right answers: m21-m24 back to a plain treble, about 40 fewer errors.

### First paid check (owner, 2026-12-17, 13 questions, 0.0074 $)

Terra answered treble for p3s2 (right) but also for p5s2, p6s1 and p6s2 (wrong): 636 -> 240 errors,
worse than without the question (137). The crops showed why: the crop was placed by the median
height of homr's notes, and in p5s1-p6s2 the alto sings high above its lines, so the crop was shifted
up and cut off the small 8 below the clef. Terra answered what it was shown.

Fix: `clef_crop` takes the staff's lines from the image (`preprocess.find_staves`, by place when the
count matches homr's staves, else the staff nearest to the notes) and crops 3.5 spaces above and below
them, at most halfway to the neighbouring staves; the notes' heights only as fallback. All eight
system-start crops p3s2-p7s1 now show the whole clef (p3s2 without an 8, the others with it).
Test: `test_the_clef_crop_follows_the_staff_lines_not_the_notes` (fails on the old crop).

Free replay with right answers given by a stub (treble for p3s2, treble8 for the other 12):
636 -> 116 errors (octave 555 -> 36), changes A@25 treble8, A@71 treble, as in the GT. A second
paid check of Terra on the new crops: the owner's command above.

### Second paid check (owner, 2026-12-17, 13 questions, 0.0069 $)

All 13 answers right: treble for p3s2, treble8 for p4s1-p9s1. Daft Punk 636 -> 116 note errors
(octave 555 -> 36), changes A@25 treble8 and A@71 treble as in the GT, the same as with the stub's
right answers. Without the question (homr alone) 137.

Time: single answers took 10-25 minutes (the process ran about an hour for 13 small questions). The
OpenAI stream stayed open without an answer until the call's 30-minute cap. A short time limit for
such small questions: built 2026-12-18 (120 s per attempt, asked again; see
experiments/2026-12-18_small-models).

## Paid run 2026-12-18_v33-daft (owner, 0.65 $, 139 s)

Daft Punk 97.24 % notes (154 errors of 5578; v32: 88.6 %, 636), lyrics 97.2 %. Vocal percussion
hit/group/class F1 0.963 / 0.959 / 0.948 (v32: 0.962 / 0.956 / 0.943). No hang: 139 s for the piece.
The clef step moved the alto down in p4s1-p8s2 (m25-m68) and the clef question kept p3s2 plain
(no note there). CLEFS: A@25=treble8, A@69=treble.

Why not 116: in this reading Terra wrote all of system p9s1 an octave high, also m71-m72 where the
plain treble is back (homr: plain treble there, an octave lower, right by the GT). The rule counted
those two measures against the change and dropped the whole system, so m69-m72 stayed an octave high
(about 30 errors with the split lines).

**harness-v34:** plain-treble measures of the same system that the part wrote an octave above homr
count for the change when most of the system's plain-treble notes are an octave high (share 0.8),
and move down with it (no clef written there). Only when homr's treble8 stays after the clef question.
Test: `test_measures_after_the_clef_change_follow_when_the_part_wrote_them_an_octave_high_too`
(fails on v33).

Free replays: this run 154 -> 112 with right clef answers given by a stub (octave 72 -> 30); v32-perc
636 -> 116 as before; the other 54 stored readings unchanged (v27-dev 33, heldout 10, v29-newpdf 8,
v30-rerun 2, Dance 1).

## Left: m91 (looked at 2026-12-18, closed)

The alto's treble clef with an 8 stands in the middle of m91 (after "O-ur work is", before "nev-er
ov-er"), and a plain treble clef at the end of the measure takes it back for m92. homr reads the
system from m91 on as a treble clef with an 8 above (G1), which is wrong and not taken (one direction
only). Terra read the measure right: D4 E4 B3 B3 A3 D4 before the clef as written, B3 A3 B2 B2 after it
an octave lower, exactly the GT's pitches; m88-m93 have no note error. What is missing is only the
display: ScoreText writes clef changes per measure (`A@91=treble8`), not in the middle of one, so the
output shows the last four notes in a plain treble clef with ledger lines below. They sound right.
Not built: one measure in one piece, no note error.
