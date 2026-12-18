# Daft Punk: the errors left after the clef fix (run 2026-12-18_v33-daft)

154 note errors in the run (97.24 %). Counted below on the main part lines (the split lines
"... 1" repeat the same spots): 120.

| group | errors | where | cause | state |
|---|---|---|---|---|
| alto octave after the clef change | 22 | A m69-m72 (system p9s1) | Terra wrote the whole system an octave high, also the two plain-treble measures after homr's change, and v33 dropped the system | fixed in harness-v34 |
| grace notes not moved | 6 | A m42, m43, m46, m47, m60, m65 | `arbiter.shift_octave` skipped grace notes (gD4: the g hid the pitch) | fixed in harness-v34 (grace to the octave nearer its main note) |
| falls in the bass | about 40 | B m32, m40, m84, m85, m87, m95, m123, m131, m135 | the print has a fall (a short curved stroke down after the note; m32 with the text "fall immediately, ascend on beat 4"); the GT writes it out as small notes after a shortened main note. The reading keeps the printed note at its full length, so the main note's duration and the written-out notes count as errors | owner: how should falls be written for the app? |
| GT and print differ? | 21 | B m9-m12 (GT an octave below the print, E1/G1 against E2/G2 on and above the first ledger line); A m13-m14 (print D4, GT B3) | the reading follows the print | owner to check the GT |
| ties and single durations | about 25 | lost ties (S m58, m104-105; T m99-100; B m96-101; A m21, m73), S/T m55 (a dotted half tied to a sixteenth read as a half) | reading | open, no pattern |
| small rhythm slips | 8 | S m102, A m20, A m91, A m112 | reading | open |

Free replays with harness-v34 (right clef answers given by a stub): v32-perc 636 -> 102, this run
154 -> 112 (its stored grace notes in m25-m68 were already moved without them; a new run would move
them too, about 6 fewer). The 53 other stored readings unchanged.

Without the falls (about 40) and the two GT doubts (21), a v34 reading would be at about 40-50
errors (99.1-99.3 %).
