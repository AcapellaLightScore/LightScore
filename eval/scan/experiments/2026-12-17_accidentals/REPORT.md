# Accidental disputes and the grace-note rule (2026-12-17)

Two candidate rules from the error review of 2026-12-16. Both were measured for free on stored runs
(no model calls).

## 1. Grace note the second reading does not have → cell marked (built: harness-v29)

The case: Hymn of Axciom photo m94. Terra read a speck as a grace note (`gF4/8`). homr read nothing
there, and copisteria read nothing either. homr confirmed the cell's notes, so the cell counted as
confirmed and escalation never looked at it.

Measured with `measure.py`, at the MusicXML level:

| run | grace notes Terra wrote | homr has them too | GT has them |
|---|---|---|---|
| v27 dev | 5 | 4 | 4, all 4 confirmed by homr |
| step 3 + held-back | 3 | 2 | 2, both confirmed by homr |

Every grace note homr did not have was a misreading. Every grace note homr also had was printed.

The rule: a cell that homr confirms note by note gets status `grace` if Terra wrote more grace notes
there than homr. The cell itself is not changed. It counts as uncertain, so escalation looks at it.
`ARBITER_GRACE=0` switches the rule off.

`homr.parse_staff` now counts grace notes per measure (`Staff.graces`; a grace chord counts once).

Free replay (`replay_grace.py`) on v27-dev, step 3 and held-back: **2 cells marked, both Hymn photo
m94**, where the GT has no grace note. Nothing else is touched. The rule only marks and never
rewrites, so it cannot add a note error. The worst case is one extra escalated system.

Where could it misfire? Where homr misses a printed grace note. That has not happened on the dev
pieces: homr found all 6 printed ones. It would then cost one escalation, not a wrong note.

## 2. Accidental disputes (built, OFF by default: `ARBITER_SIGNS=1`)

The case: Chilly photo m63. homr had the naturals right, Terra had flats. The arbiter only compares
staff positions, so a cell where the readings differ in the accidental alone counted as confirmed.

**Finding about homr:** the alteration in homr's log is the SOUNDING one (key signature and earlier
signs applied), and it has no naturals. `None` means natural, not "no sign printed".

- All dev logs contain 0 naturals among about 45,000 notes.
- A key's flat is repeated on every note it applies to.

Read as printed signs, homr disagreed with Terra in 598 cells, almost all of them a natural Terra
wrote against homr's `None`. Read as sounding alterations, 127 disputes remain on the v27 dev run.

`sign_differences` compares sounding alterations: Terra's from its printed signs, key and carry, homr's
as logged. It derives the sign homr's reading implies on each differing note. `sign_questions` asks
one question per note on the note crop ("which accidental is printed directly in front of it?").

Free replay (`replay_signs.py 2026-12-15_v27-dev`), with every sign dispute decided for homr (the
most homr can give):

| | |
|---|---|
| sign disputes | 127 (50 croppable with note positions, 76 questions) |
| note errors, all 31 piece runs, signs off → all homr | **+123** |
| pieces where homr helps | Chilly photo −1 (m63 A; not croppable), Walking in the Air photo −2 |

`measure.py`, at the MusicXML level, agrees. Where Terra and homr put a note on the same staff
position with another alteration and the GT has the same positions:

| run | Terra right | homr right |
|---|---|---|
| v27 dev | 37 | 7 |
| step 3 + held-back | 38 | 24 (16 of them Chilly photo before harness-v24's accidental fix) |

**Conclusion:** with v27 output, homr is right in only a handful of sign differences. Even a perfect
arbiter would gain at most about 5 notes over 31 piece runs. Every wrong verdict for homr costs
1–3 notes, and on the pitch disputes the arbiter was right 95–96 % of the time. On roughly 76
questions that means about 3–4 wrong verdicts, so the expected net is zero or worse, for about 8 ct
in calls. The code stays in, switched off:

- the helpers `cell_signs`, `sounding`, `sign_differences`, `resign_cell`;
- the question `sign_questions` / `_decide_signs`;
- `ARBITER_SIGNS=1` turns it on.

If a later reader makes more sign errors (for example on photos with weak contrast), a paid accuracy
check on these 76 questions is the next step before switching it on.

Chilly m63 itself stays open: the note frame finds no notehead there, so neither the sign question nor
the note question is asked.

## Side finding (not changed)

`arbiter._pitch_token` treats homr's `None` as "nothing printed, the key applies". By the finding
above it means natural. Where homr moves a note onto a letter the key alters, and homr hears it
natural, the rewrite writes the key's alteration. No such case was found in the replays. It is noted
here in case one shows up.
