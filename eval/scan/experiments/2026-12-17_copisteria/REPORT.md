# copisteria as a third reader? (2026-12-17, free)

Owner's question: could another OMR reader catch what homr and Terra both miss (Hymn photo m94),
and does copisteria (github.com/kobimusic/copisteria) read lyrics?

**What it is.** An OMR reader of its own (symbol detector, 28.7M parameters, plus a 2M-parameter
transformer that re-reads each system in context), trained on rendered pages; page image or PDF in,
MusicXML out. Code and weights Apache-2.0 (model card). It reads page text (titles, part names,
tempo) only from an external OCR file, **not the sung lyrics under the notes**. Installed outside
the repo (data folder, `.copisteria.nosync`, version 1.3.4, commit 9d7583f); runs on CPU/MPS in
about 9 s per system.

**How measured.** `compare.py read` ran it on the 427 straightened system images of the v27 dev run
(the same images homr read). `compare.py score` compares every cell (measure x staff) with the GT
measure as a multiset of (MIDI pitch, duration), rests and grace notes apart, for copisteria, homr
(same image) and Terra's final reading of the run; copisteria and homr get the best octave shift per
staff (treble8). This comparison is coarser than `scaneval evaluate` (no divisi split, first
occurrence of a measure number), so its absolute numbers are lower (Terra 97.6 % here vs 99.87 % in
the run); the readers are compared on the same footing.

| reader | input | layout miss (systems) | cells right | notes found | extra |
|---|---|---|---|---|---|
| copisteria | PDF | 5 of 204 | 92.8 % | 96.1 % | 0.7 % |
| homr | PDF | 3 | 97.1 % | 97.4 % | 0.7 % |
| Terra (final) | PDF | 0 | 97.2 % | 97.6 % | 0.4 % |
| copisteria | photo | 26 of 189 | 89.6 % | 94.1 % | 2.0 % |
| homr | photo | 17 | 95.0 % | 97.0 % | 1.4 % |
| Terra (final) | photo | 0 | 96.6 % | 97.2 % | 0.7 % |

**As a third voter.** On cells all three read (5,236 PDF, 4,114 photo): where Terra's cell is wrong
(150 / 144), homr has it right in 38 / 36, copisteria in 11 / 11. Where Terra and homr are both
wrong (112 / 108; many of them artefacts of this coarse comparison) copisteria is right in 1 / 3.
Where Terra and homr disagree (82 / 134), copisteria sides with the right one in about half: no
signal. It is wrong alone (Terra and homr right) in 214 / 245 cells. **Not followed further**: on
these pieces it reads worse than homr and adds almost nothing homr does not already have.

**The owner's three cases, looked at with the three readers:**
- Hymn photo m94 (a speck read as a grace note): homr and copisteria have no grace note there, only
  Terra. Grace notes are rare (4 in the GT of the cells compared; homr reads 7, Terra 5): the rule
  "a grace note homr does not have makes the cell uncertain" needs no third reader.
- Chilly photo A m63 (flats instead of naturals): homr has the right pitches (naturals). The arbiter
  compares staff positions only, so a difference in the sign alone never becomes a dispute. A dispute
  on the accidental where homr's sign differs is the lever (to be measured: how often homr's signs
  are right where the two differ).
- Mondlicht photo B m60 ("whole measure lost"): not lost. The reading has the bass line right plus a
  held low C2 (dotted whole, second voice) that **is printed** (second ledger line below the staff,
  under the whole measure) and that homr reads too. The GT has no such note; the evaluation's
  alignment then counts the overfull measure as 7 missing + 1 extra. Probably a GT gap (owner to
  check); Sol's escalation turned it into a C2+E-flat2 chord.
