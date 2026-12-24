# ScoreText v2: repeats, endings, jumps and verses in the intermediate format (13 Dec 2026)

Step A of the plan "repeats, endings, jumps and verses as sung" (`docs/PLAN.md`). The intermediate
format can now carry what a performance follows; nothing reads or unfolds it yet, and the model is
not asked for it (its prompt is unchanged). Free: no model call.

## Format

Words in the measure head, after `key=` / `time=`:

| word | meaning |
|---|---|
| `repeat-start` | the measure begins with a start-repeat sign |
| `ending=1` / `ending=1,2` | the measure lies under the bracket of ending 1 (1 and 2); in every measure under it |
| `repeat-end` / `repeat-end=3` | the measure ends with an end-repeat sign (played 3 times in all) |
| `segno`, `coda` | sign at the start of the measure (coda: the coda begins here) |
| `to-coda`, `fine`, `dc`, `dc-al-fine`, `dc-al-coda`, `ds`, `ds-al-fine`, `ds-al-coda` | at the end of the measure |

Verses: one quoted syllable per verse, top line first, no space: `C4/4"Sing""Hum"`;
`""` for a verse without a syllable on that note. Hyphens per verse as before.

```
m17 ending=1 | S: ...
m18 ending=1 repeat-end | S: ...
m19 ending=2 | S: ...
```

Code: `scaneval/structure.py` (what a score prints, per measure: `Bar`; verses per note; writing
it into music21), `scaneval/scoretext.py` (parser reads the words and verses always;
`from_score(..., structure=True)` writes them; `SPEC_STRUCTURE`, the addendum for the model,
is not in any prompt yet). Plain v1 text reads exactly as before; `from_score` without
`structure=True` writes exactly what it wrote before.

## Round trip on every ground truth (`tools/structure_check.py`, [structure_check.json](structure_check.json))

Ground truth → ScoreText v2 → MusicXML → read again, all 17 pieces (16 before + Misty):

| | in the ground truths | the same after the round trip |
|---|---|---|
| measure heads (repeat signs, brackets, marks) | 1343 measures: 4 repeat starts, 4 repeat ends, 15 under brackets, 0 jump marks | 1343 |
| syllable text on notes | 17 893 | 17 893 |
| syllables of verse 2 and later | 297 (Misty 188, Love of my Life 68, Radio 23, Scarborough Fair 15, Butterfly 3) | 297 |
| notes and first-verse lyrics (scaneval comparison) | | 100 % in every piece |

- Syllable *types* differ on 324 notes, all in the ground truths' own inconsistencies (a `begin`
  after an unfinished `begin` in Crucifixus, "ty" of "mis-ty" marked as a word of its own in
  Misty): ScoreText derives the type from the hyphens, as v1 did.
- **Jump marks** (D.C., D.S., Coda, Fine) are in none of the ground truths. Covered by made-up
  scores in `tests/test_structure.py` (writing, reading, round trip, words as engravers write
  them).
- The second lyric line in Butterfly, Radio and Scarborough Fair is the text of the lower voice on
  a staff with two voices, not a verse. It comes back as verse 2 like any other; giving it to the
  lower voice is step C.
- Everybody Wants to be a Cat prints a start-repeat sign at m9 and no end sign anywhere (checked
  in the PDF). The ground truth is right; the unfolding (step C) has to treat it as no repeat.

## Misty joins the development pieces

The owner's own transcription (MuseScore file, PDF printed from it; no photos yet): repeat
m10–m18 with endings (m17–18, m19) and a second verse m10–m16 in all five voices, a change from
4/4 to 12/8. In `$SCANEVAL_DATA/mittel/Misty/`, `split: dev`. One correction in the copy (the
original stays as it was): outside the repeat, text that MuseScore had in lyric line 2 (Tenor 67,
Baritone 42 notes) moved to line 1, since it is the only text
there; with it in line 2 the first-verse evaluation would have missed it.

## Next

B (evaluation of verses and structure) and C (unfolding in the sung output) are free and measured
on the ground truths. D (the model reads the structure) needs `SPEC_STRUCTURE` in the prompt and a
paid run started by the owner.
