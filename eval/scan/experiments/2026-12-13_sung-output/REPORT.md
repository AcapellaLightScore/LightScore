# The score as sung: a syllable on every sung note, slurs, extender lines (13 Dec 2026)

The app needs the score **as sung** (display, playback, singing voice), while the evaluation compares
the score **as printed** with the ground truth. `scaneval/sung.py` (version `sung-v2`) derives the
sung version from the printed one; the harness now writes it as `prediction.sung.musicxml` next to
the other two files, and `recognize()` returns it as `sung_musicxml`. Free: no model call, nothing in
the reading changes. Developed and checked on the 14 development pieces only; the held-back test
pieces were not opened.

Owner's requirements (see `docs/PLAN.md`, "What the app needs from the output"): every voice one
line (done before: the divisi split); every sung note a syllable (printed, else from a parallel
voice, else from the context); words split over notes with hyphens (done in `musicxml-v2`); a
syllable held over several notes with a slur and an extender line; repeats and verses written out
as sung (not done: the reading does not capture them yet).

## Rules

See the module docstring. In short, for notes without a syllable, in this order:

1. text of a line that sings the same rhythm there (at least half of the onsets of the measures
   around shared, best match first, same printed part first); where the line goes on with its own
   text right after, only if that text follows the copied words (else the line holds its syllable);
2. held on the line's own syllable before (melisma), if no rest lies between;
3. a measure that repeats the rhythm of an earlier measure of the line with text takes that text
   (an ostinato printed with its text once);
4. the vocable (doo, la, ba ...) the line or a neighbouring line is singing;
5. else unresolved, counted.

Rules 3 and 4 guess: their syllables are grey (`color="#808080"`) for review. Then every syllable
held beyond its note gets a slur over the notes it is held on and, if it ends its word, an extender
line, as MuseScore writes it.

## Checked against the ground truths (`tools/sung_check.py`, [sung_check.json](sung_check.json))

**Melismas:** every slur and extender line removed from the 14 ground truths, then put back by the rules.

| | in the print | put back | written in all |
|---|---|---|---|
| extender lines on printed syllables | 1212 | 1153 (95 %) | 1450 |
| melisma slurs (from a syllable over notes without one) | 342 | 315 (92 %) | 562 |

The extra ones are mostly places the print leaves unmarked: tied syllables without an extender
line (the ground truths do it both ways), and pieces that print no melisma slurs at all
(Hymn of Axciom, Chilly).

**Text from parallel lines:** the text of one line at a time removed (every line with at least 10
syllables), then filled in by the rules. Per removed syllable:

| | same text back | other text | held as melisma | nothing |
|---|---|---|---|---|
| another line sings the same syllable at the same time (10 908) | 86.0 % | 6.0 % | 6.5 % | 1.5 % |
| the line's own words (4445) | 13.2 % | 65.6 % | 17.1 % | 4.0 % |

The first row is the case the rules are for: text printed once for several voices. Its misses are
mostly imitative passages (Crucifixus), where the voices sing the same words at different times and
the same syllable at the same time only by chance. The second row is the risk: a line whose own
words are missing from the file gets other words. In a real file that happens only where the
reading lost the text of a line.

## On the stored runs (`tools/sung_runs.py`, [sung_runs.csv](sung_runs.csv))

The 14 photo results of the complete run `2026-12-13_v20` and the 3 results of `2026-12-13_pdf-smoke`,
written again with the current code, split, then sung. The ground truths the same way.

| | photos (14) | PDFs (3) |
|---|---|---|
| sung notes | 24 116 | 2551 |
| without a printed syllable before | 15.6 % | 7.9 % |
| syllable from a parallel line | 1317 | 60 |
| from a repeated measure (grey) | 541 | 0 |
| vocable (grey) | 281 | 0 |
| held in a melisma | 1607 | 141 |
| **left without a syllable** | **6 (0.02 %)** | **0** |
| lyric accuracy, printed against printed | 96.88 % | 98.34 % |
| lyric accuracy, sung against sung | 98.38 % | 99.21 % |
| note accuracy | unchanged in every result | unchanged |

- The 6 notes left are the same 6 notes in the ground truth (Chilly 2, Mondlicht 4): nothing in
  the print to take a syllable from.
- "Sung against sung" compares the prediction with a ground truth sung by the same rules, so it
  measures the reading of the text that ends up in the app, not the rules themselves (those are
  checked above).
- Up: Hymn of Axciom 96.0 → 99.6 %, Scarborough Fair 91.8 → 98.4 %, Mondlicht 69.8 → 86.8 %.
- Down: Space Oddity 98.9 → 98.7 %, Chilly 99.2 → 99.1 % (a few syllables each).
- `sung-v1` (the first version of this day) lost 9 syllables in Love of my Life (99.9 → 98.7 %):
  the second tenor holds "love" over two notes (an extender line in the print, which the reading
  cannot write) while the first tenor sings "of my"; v1 copied "my" onto the held note because
  both voices sang "love" just before. v2 copies onto a held note only if the line's own text right
  after it follows the copied words; here the second tenor sings "of my life" itself next, so the
  note stays held. Love of my Life is back at 99.85 %.

Before/after pictures of four places (Hymn of Axciom, Mondlicht, Butterfly, Chilly) are kept in the
private data folder (`runs/2026-12-13_sung-output-images/`), not here: they show copyrighted music.

## Left open

- **Repeats and verses** as sung: needs the reading to capture repeat signs, endings and the
  verses under a bar (prompt change, paid to measure), then written out by code.
- **Text inferred from context** is a guess: grey, and counted (`filled_repeat`, `filled_vocable`
  in the log). Whether the app shows grey syllables for review is open.
- **Melisma slurs where the print has none:** written anyway (the singing voice needs them); a
  display that should look like the print could leave out the slurs `sung` added.
