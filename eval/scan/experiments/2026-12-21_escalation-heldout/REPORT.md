# Escalation on the held-back pieces (E5)

Run `2026-12-21_v36-heldout` (owner, 1.30 $): `harness-v36` at commit b57094d, recommended setting
`+structure+escalate` (`gpt-6.2-sol`, effort high, cap 15 ct per piece), all inputs of the four held-back
pieces. The reading before the escalation is stored by the step itself, so before and after come from the same
run (`before_after.py`, free). No rule was changed because of these pieces.

| | note errors before -> after | note accuracy | marked cells | escalation | whole job | time (slowest escalated system) |
|---|---|---|---|---|---|---|
| Wie kann es sein, PDF | 0 -> 0 | 100 % | 0 -> 0 | 0 ct | 9.6 ct | 154 s |
| Wie kann es sein, photo | 0 -> 0 | 100 % | 7 -> 0 | 12.1 ct (5 systems) | 22.6 ct | 204 s (33 s) |
| Words, PDF | 1 -> 0 | 100 % | 1 -> 1 | 2.0 ct (1) | 38.3 ct | 144 s (8 s) |
| Words, photo | 3 -> 1 | 99.95 % | 6 -> 2 | 3.0 ct (1) | 37.7 ct | 364 s (25 s) |
| If Music, PDF | 0 -> 0 | 100 % | 4 -> 4 | 1.7 ct (1) | 16.1 ct | 77 s (8 s) |
| Come Again, PDF | 0 -> 0 | 100 % | 0 -> 0 | 0 ct | 5.8 ct | 54 s |
| **all** | **4 -> 1** | | **18 -> 7** | **18.8 ct** | **130 ct** | |

- **The escalation did no harm:** 3 of 4 errors fixed, none added. Ties and rests are 100 % wherever they are
  scored.
- **Marks:** all 11 cells read the same way are right, so losing their mark was right. The 3 changed cells are
  right too and stay marked. The 4 rejected ones (If Music m22) are the known place where the print leaves out
  a rest: the stronger model read three quarters as printed, the rule kept the full measure, which is right.
  The one error left (Words photo, m60 T1, a pitch) carried no mark before the escalation either, so it was
  never asked about.
- **Cost:** 1.41 ct per system with the escalation, 1.21 without. The cap was never reached (highest estimate
  14.4 ct). Estimated and real cost: 20.6 and 18.8 ct in all. 12.1 of the 18.8 ct went into one piece without errors.
- **Text:** Words PDF has 23 syllable errors (3 in the run of 2026-12-14). Not the escalation (23 before it
  too): in m38 one word came out with a syllable too few, which shifts the rest of the measure, and the line is
  copied to five voices. Seen for the report only.
- **Time:** the PDFs took about two to three times as long as on 2026-12-14 with the same number of output
  tokens. By the file times the second reader was done after 7 to 44 s and the escalation took 7 to 33 s; the
  rest is waiting for the reading model's answers (that run went through another provider).

## The spots looked at (for the report only, no rule changed)

- **The one error left is not a scan error.** Words photo, T1 m59/60: the print on the photo has an arc from the
  A natural at the end of the line, so the whole note after it is A natural, which is what we read. The ground
  truth has no tie there and A flat, and the PDF, made from it, prints it that way. At the four similar spots
  (m51, 53, 55, 61) the ground truth does have the tie. The owner confirmed on 2026-12-22 that
  the tie is missing in the ground truth. The ground truth is unchanged so far, so the scoring still counts one error.
- **Half notes without heads.** On the printed page of the photo the heads of all ten half notes in m57 and
  m58 are missing (stems and stray dots only; the PDF has them). The run's reading had eight of ten right, the
  marks named six of the seven cells concerned (the seventh was right), and the escalation corrected both wrong
  ones, although the picture shows only stems and accidentals.
- **Words PDF, B m53:** a clearly printed whole note (A flat 2) read as C2, marked, corrected.
- **Words PDF, text m38:** two syllables of one word are printed without a gap or hyphen and were read as one.

## What this shows and what not

The pieces have so few errors that the test says more about safety than about gain: 4 errors before are too few
to confirm the rate on the development pieces (two thirds of the errors fixed on photos with the cap). It is one
run per piece. Within that, nothing speaks against the escalation as the default with the 15 ct cap.
