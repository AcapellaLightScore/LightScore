# MusicXML output v2: clefs, pickup bars, syllables (13 Dec 2026)

Follow-up to [the two-metric comparison](../2026-12-13_two-metrics/REPORT.md), which found four
gaps in the MusicXML that `scaneval` writes. Free: stored readings written again, no model call.

## What changed (`scaneval/scoretext.py`, recorded as `"output": "musicxml-v2"` in the run config)

1. **Clefs.** Every part now gets a clef in its first measure. The harness writes the clefs of its
   overview call (`treble`, `treble8`, `bass`) as a header line `CLEFS:` into the final ScoreText;
   no prompt sees that line. Parts without an entry get the clef that suits their notes
   (`bestClef`). Pitches stay sounding pitches; `treble8` is written as G clef with octave change −1,
   as in the ground truth.
2. **Pickup bars keep their length.** If every part with notes fills the first measure to the same
   length short of the bar, it is a pickup: no hidden rest pads it any more, and parts that rest
   there shrink to the same length. The same for the last measure. Short measures elsewhere, or a
   first measure on which the parts disagree, are padded as before. The checks still see the
   short measure (the parse report is unchanged), so the pipeline's repair calls are not affected.
3. **Syllables `begin`, `middle`, `end`, `single`.** The syllable after one that ends with "-"
   continues the word, across barlines, per part and voice. Before, only `begin` and `single`
   were written.
4. **Key mode: not changed.** Only 2 of the 19 ground truths state major or minor; writing
   "major" everywhere would be wrong for the other 17, and nothing tells major from minor in the
   reading. The gap is in the strictness of the app's comparison (it compares `<mode>` literally),
   not in our output.

## Measured

All 31 stored harness results that keep their ScoreText (complete runs `2026-12-13_v16` and
`2026-12-13_v20`, PDF test `2026-12-13_pdf-smoke`), written again with `tools/rerender.py`.
Numbers per result in [rerender.csv](rerender.csv).

![before and after](output_v2.png)

| Mean over 31 results | before | v2 |
|---|---|---|
| scaneval note accuracy | 99.06 % | 99.06 % (identical in every result) |
| scaneval lyric and tie accuracy | 96.70 / 98.43 % | unchanged |
| app: clef F1 | 0 | 100 % |
| app: lyrics F1 | 77.4 % | 89.4 % |
| app: rests F1 | 98.7 % | 99.0 % |
| app: note F1 | 99.02 % | 99.03 % |
| app: part-measures needing edits | 4972 of 11 612 | 2819 |

- **Nothing the notes depend on moved:** `scaneval`'s numbers are the same to the last digit in
  all 31 results.
- **Nachtigall** (PDF): lyrics F1 63 → 100 %, measures needing edits 133 → 5.
  **Love of my Life** (photo): note F1 99.79 → 100 %, rests 97.8 → 100 % (the pickup).
- **Crucifixus** goes the other way: lyrics F1 79 → 43 %. Its ground truth encodes the syllables
  oddly (*Cru* begin, *ci* begin, *fi* end, *xus* single, MuseScore 4.7.6); the new output is the
  linguistically right one (begin, middle, middle, end). The text of the syllables is right in both.

## Left open

- **Pickup written as a full bar with rests in front.** In the PDF of Love of my Life the model
  read the pickup as a full bar (`r/2` before the notes). That is a reading, not an output
  question; from the text alone it cannot be told from a full first bar that starts with rests.
  `scaneval` aligns pickups and does not count it.
- **The remaining "measures needing edits"** (24 %) are mostly real differences: wrong notes,
  ties, lyrics, divided voices written as chords against two voices in the ground truth. Not
  looked into one by one.
- **The app's comparison counts `<mode>` and the ground truth's syllable encoding.** Question for
  Daniel: compare keys by fifths only, and syllables by text and word boundaries only?
