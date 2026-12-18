# Daft Punk: the errors left after the clef fix (run 2026-12-18_v33-daft)

154 note errors in the run (97.24 %). Counted below on the main part lines (the split lines
"... 1" repeat the same spots): 120.

| group | errors | where | cause | state |
|---|---|---|---|---|
| alto octave after the clef change | 22 | A m69-m72 (system p9s1) | Terra wrote the whole system an octave high, also the two plain-treble measures after homr's change, and v33 dropped the system | fixed in harness-v34 |
| grace notes not moved | 6 | A m42, m43, m46, m47, m60, m65 | `arbiter.shift_octave` skipped grace notes (gD4: the g hid the pitch) | fixed in harness-v34 (grace to the octave nearer its main note) |
| falls in the bass | about 40 | B m32, m40, m84, m85, m87, m95, m123, m131, m135 | see below: unprinted playback notes in the GT | fixed in the evaluation |
| GT and print differ? | 21 | B m9-m12, A m13-m14 | see below: unprinted playback notes in the GT | fixed in the evaluation |
| ties and single durations | about 25 | lost ties (S m58, m104-105; T m99-100; B m96-101; A m21, m73), S/T m55 (a dotted half tied to a sixteenth read as a half) | reading | open, no pattern |
| small rhythm slips | 8 | S m102, A m20, A m91, A m112 | reading | open |

Free replays with harness-v34 (right clef answers given by a stub): v32-perc 636 -> 102, this run
154 -> 112 (its stored grace notes in m25-m68 were already moved without them; a new run would move
them too, about 6 fewer). The 53 other stored readings unchanged.

Without the falls (about 40) and the two GT doubts (21), a v34 reading would be at about 40-50
errors (99.1-99.3 %).

## Update 2026-12-18: the falls and the "GT doubts" were unprinted notes

The owner made the PDF from the GT, so the two could not differ. They did not: the GT carries 84
notes the page does not show (`<notehead>none</notehead>`, cue size), for playback only. The falls are
printed notes with a fall sign (`<falloff/>`) plus a hidden second voice that plays the fall; the bass
in m9-m12 has a hidden octave below; the alto in m13-m14 a hidden B3 in a chord under the printed D4
(the divided-voice split took the lower, hidden note as the main line). No other GT has such notes.

The evaluation now removes them when it reads a score (`events.drop_unprinted`, notehead none or
print-object="no"), before the note comparison, the divided-voice lines and the piano part. Test:
`test_notes_the_page_does_not_show_are_not_compared` (fails without it). Evaluator selftest 59/60 as
before (the one case is in In the Bleak, which has no unprinted notes).

Daft Punk scored again (GT now 4893 notes on the compared lines, was 5519):

| run | before | now |
|---|---|---|
| 2026-12-17_v32-perc | 88.60 % (636) | 88.60 % (558) |
| 2026-12-18_v33-daft | 97.24 % (154) | **98.45 % (76)** |

Of the 76 (53 on the main lines): alto m69-m72 22 and grace notes 6 are fixed in harness-v34; bass
m131 9 (Terra read the quarter with a fall as dotted and shifted the rest of the measure); ties and
small slips about 16. A v34 reading should be at about 40-50 errors (99.0-99.2 %).

Owner's decision on falls (2026-12-18): in the app a fall is a sign on its note, not written-out
notes; that is how the GT prints it. Writing the sign into the output (`<falloff/>`) is not built yet;
it is not scored.

Owner's decision (2026-12-18): what is printed counts. Bass m9-m12 is E2/G2 as printed; the hidden
E1/G1 (Kontra E/G) under it are not part of the truth, so the evaluation stays as changed above.

## Paid run 2026-12-18_v34-daft (owner, 0.65 $)

Daft Punk **99.51 % notes (24 errors of 4893)**, lyrics 98.2 %; vocal percussion hit/group/class F1
0.961 / 0.957 / 0.954. Clef changes A@25 treble8 and A@71 treble as in the GT; p3s2 kept plain by the
clef question; p4s1-p9s1 moved down.

Left (25 on the main lines): bass m131 9 (quarter with a fall read as dotted, rest of the measure
shifted); alto m71 3 (the C#4 tied over from m70, under the plain treble again, written an octave
high like before the shift: a tied note could follow the note it is tied from); ties lost about 12
(S m58, m104-105; T m99-100, m114-115; B m95, m100-101; A m72-73); single slips.
