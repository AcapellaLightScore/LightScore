# In the Bleak: why 91.9 % (PDF) and 88.6 % (photo)

Analysis of run `2026-12-14_heldout` (harness-v24). The piece moved to the development pieces
after that run. No model calls were made for this analysis.

The piece has 4 voices on 2 staves (S/A, T/B, two voices per staff), a pickup, and measures 4, 8
and 12 written in two pieces: 3 beats at the end of a line, and the 4th beat at the start of the
next line, before the printed number.

## Cause 1: the reading is told one measure too few per system

The locate call gives the printed first measure number of each system (1, 5, 9, 13). The system's
range is taken from these numbers, so the transcription is told "measures 1 to 4" and "5 to 8".
Each system actually holds 5 barred segments: system 1 has the pickup plus measures 1-4, and
systems 2-4 each have the 1-beat rest of the previous measure plus four measures. The model
complies with the range and drops a segment:

- In system 1 it drops measure 4 (the end of the line). The pickup becomes "m1".
- In systems 2-4 it drops the 1-beat piece or merges it into a neighbour.

All 17 PDF note errors are in measures 4, 8 and 12 (10 in m4, 4 in m8, 3 in m12). The duration check
noticed the pickup ("m1: 1 vs 4 quarter notes"), but repair could not fix the count.

harness-v18 corrects exactly this from homr's barline count. homr counted 5 measures on both
staves of every system, on the PDF and on the photo. The correction only applies when at least 3
staves agree, though, and these systems have 2.

## Cause 2: the second reading is not used at all

homr reads each staff with two voices. `arbiter.assign_staves` pairs each staff with at most one
part, so with 2 staves for 4 parts no cell ever gets a second reading. Every measure of the piece
is marked "no second reading", and there are no disputes and no confirmations.

On its own, homr's reading scores 100 % on the PDF (211 of 211 notes) and 82 % on the photo. Most
of the photo's errors are in m9-m10 and at the split measures.

## Scope

Of the 20 pieces with logs from step 3 and the held-back run, In the Bleak is the only one whose
systems have fewer staves than parts. A change that applies only when staves < parts leaves every
other piece as it is.

## Built as harness-v25 (owner, 2026-12-14)

1. **Barline count with 2 staves:** take homr's measure count per system when all its staves agree,
   also when there are only 2, but only where a system has fewer staves than parts. The reading is
   then told "5 measures" and keeps the pickup and the split pieces. The evaluation already merges
   the two pieces of a split measure.
2. **Second reading for two voices per staff:** where a system has fewer staves than parts, split
   each homr staff into an upper and a lower line (the top and bottom note of every chord), and
   assign those lines to the parts. Confirmations, disputes and marks then work as on open scores.

In addition, on such scores a pickup or a measure split over two lines (all parts the same short
length; the first measure, or two neighbours that together fill one bar) is no longer reported as a
duration problem, so the repair does not push the pieces back together.

Where homr read only one note of a two-note chord, both voice lines get that note, so one of them
is certainly wrong. Disputes on voice lines are therefore never taken unchecked (the v23 rule): they
go to the arbiter with a crop, or stay marked.

Everything is gated on the page's own staff count (`Unit.staves` from the locate call) being lower
than the number of parts, with homr finding exactly that many staves. A homr reading that misses
staves on an open score does not trigger it.

## Free replay (`replay_voices.py`)

The stored reading (4 measures per system, no second reading), sent through the second channel
again with homr's stored readings and no model call:

| input | cells confirmed by homr | unconfirmed | disputes | errors in confirmed cells |
|---|---|---|---|---|
| PDF, v24 | 0 of 64 | 64 | 0 | - |
| PDF, v25 | 51 of 64 | 13 | 0 | 0 |
| photo, v24 | 0 of 64 | 64 | 0 | - |
| photo, v25 | 41 of 64 | 21 + 2 marked disputes | 2 | 0 |

So the marks shrink from the whole piece to the measures around the split measures, and every
error stays marked. The note errors themselves come from the measure count, which changes the
reading. Only a paid re-run of In the Bleak (PDF and photo, about 16 ct) can measure that.
