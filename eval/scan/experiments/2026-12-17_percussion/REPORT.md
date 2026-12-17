# Percussion: a standard, a reading job, a soft score (harness-v32, 2026-12-17)

Owner's request: standardize percussion. Clap and stomp become a track of their own where they occur;
every other percussion becomes vocal percussion. Work out how the scan can recognize such staves and
how their notes (positions, cross noteheads) map to beatbox sounds.

Pieces with percussion so far:

| piece | staves | notation |
|---|---|---|
| Daft Punk Medley (new, dev) | Vocal Percussion | five-line drum-kit staff, 12 kit sounds (MuseScore instruments), no legend, no syllables |
| Dance With Somebody (test) | Hand Clap, VP | clap on a one-line staff; VP kick and snare on five lines |

## Is there a standard?

- **Notation:** for vocal percussion there is none. Arrangers write it as a drum kit (kick in the
  bottom space, snare in the third space, hi-hat as a cross above the staff), sometimes with a
  legend. Software maps places a little differently (MuseScore vs. others).
- **Beatbox sounds:** Standard Beatbox Notation (SBN, Splinter and Tyte 2006) writes them as letters:
  b kick, pf snare, k rimshot, t closed hi-hat, tss open hi-hat.
- **LightScore app** (`src/percussion.ts`, `src/musicxml.ts`): it reads a MusicXML percussion note
  as a place on the staff plus a notehead (`<unpitched>`, x), and plays it by its height:
  - low (F4, bass drum or stamp): a thump;
  - high (E5 and up, clap or hi-hat): a noise burst.

  Its places: F4 kick/stomp, A4 pat/low tom, C5 snare, D5 toms, E5x clap, F5x ride, G5x hi-hat/snap,
  A5x crash.

## The standard (`scaneval/percussion.py`)

**Tracks:** at most two parts.
- **Vocal Percussion:** every percussion staff that is not body percussion (VP, Beatbox, Drums,
  Perc., ...).
- **Body Percussion:** staves whose name says clap, stomp, snap or pat (also in German).

The name "Body Percussion" was chosen by the owner (2026-12-17); a "Clap" in the name would make the app
draw every hit as a cross, a stomp too (`percussionByName`).

**Sound classes:** place and notehead follow the app's places.

| class | place | head | GM | SBN | group |
|---|---|---|---|---|---|
| kick | F4 | normal | 36 | b | low |
| snare | C5 | normal | 38 | pf | mid |
| rim (cross-stick) | C5 | x | 37 | k | mid |
| hi-hat closed | G5 | x | 42 | t | high |
| hi-hat open | G5 | x | 46 | tss | high |
| hi-hat pedal | D4 | x | 44 | ts | low |
| tom low / mid / high | A4 / D5 / F5 | normal | 41 / 47 / 50 | dm | low / mid / mid |
| ride | F5 | x | 51 | t | high |
| crash / cymbal | A5 | x | 49 | kss | high |
| stomp (body) | F4 | normal | 36 | | low |
| pat (body) | A4 | normal | | | mid |
| clap (body) | E5 | x | 39 | | mid |
| snap (body) | G5 | x | | | high |

**Classification order:** a hit gets its class from the first of these that applies:
1. the file's instrument (General MIDI key), where there is one;
2. the staff's name, for body percussion ("Hand Clap" makes every hit a clap, also on a one-line staff);
3. its place and notehead, as drum-kit notation prints them.

Check of step 3 against step 1 on the Daft Punk GT: the class from place and notehead alone matches
the instrument for **99.8 %** of 1447 hits, and the group for **100 %**. So the meaning can be decided
in code from what is printed. The model only has to read where a notehead sits and whether it is a
cross.

## Recognizing and reading: the scan job

1. **Recognize.** The overview (one call, as before) now lists percussion staves separately and not
   as parts. It looks for the percussion clef, a one-line staff, cross noteheads, and labels such as
   VP, Beatbox, Drums, Hand Clap or Stomp.
2. **Read.** A job of its own: one call per system with the system image, only for the percussion
   staves, in **PercText**:
   - one line per measure, e.g. `m12 | VP: F4/8 [F4 G5x]/8 r/8 G5x/8 C5/4 r/4 | CL: B4x/4 r/4 B4x/4 r/4`;
   - a hit is its place named as on a treble staff, then `x` for a cross head, then a ScoreText
     duration;
   - one-line staves are written as B4;
   - two voices are joined with ` & `.

   The model never names sounds, so a misread meaning cannot come from it.
3. **Mean and write.** Code classifies each hit (with the staff's name) and writes the two parts in
   the standard: percussion clef, `<unpitched>`, cross heads, one GM instrument per class, measures
   aligned with the voices. Triplet brackets are marked, and rests and lengths are split into
   notated values (MuseScore refuses the file otherwise).
4. The **sung version** gives percussion no syllables. The **evaluation** keeps percussion out of
   note_accuracy.

`HARNESS_PERC=0` switches the job off. Cost: one call per system that has percussion staves
(about 1-1.5 ct each with Terra).

### Why not homr

A free test (`homr_vp.py`, Daft Punk pages read whole by homr):
- homr finds the VP staff (135 of 135 measures).
- It reads a percussion clef as treble or bass. Taken back to staff places, it gets the onset of
  71 % of the hits, and the place of 69 % of those.
- It cannot see cross noteheads.

So homr can check rhythm and measure counts, but it cannot read percussion.

## Scoring (`percussion.soft`, in `evaluate_files`)

Per track kind (body, vp), hits are matched per aligned measure by onset:
- `hit_f1`: onsets;
- `group_f1`: onset and group (low / mid / high);
- `class_f1`: onset and class.

None of this enters note_accuracy.

**Free round trip** (`roundtrip.py`: GT percussion → PercText → parser → writer → score):

| piece | hit F1 | group F1 | class F1 | voices |
|---|---|---|---|---|
| Daft Punk | 98.2 % | 98.0 % | 97.7 % | 100 % |
| Dance (clap + VP) | 100 % | 100 % | 100 % | 100 % |

Daft Punk's loss: hits struck together that the standard puts on one place (open + closed hi-hat,
two cymbals) become one hit.

## Data

- **Daft Punk:** new piece, split **dev** (the standard was set up with its GT).
  - The GT copy has 13 microtonal alters (MuseScore tuning, 0.05 to 1.2) rounded to semitones,
    because music21 cannot read them.
  - Voices: S, A, T, B (the part names carry singer names in brackets).
- **Dance With Somebody:** Hand Clap and VP are back in the GT copy. They are scored softly now; the
  voices' numbers are unchanged.

## Open

- Owner: a paid run of Daft Punk and Dance With Somebody with v32 (commands in the PLAN).
- Later: homr as a check of rhythm and measure count for five-line percussion staves; a legend
  printed in the score (e.g. "B = kick") into the classification.

## Paid run 2026-12-17_v32-perc (owner)

| piece | percussion read | hit F1 | group F1 | class F1 | notes (voices) |
|---|---|---|---|---|---|
| Dance With Somebody, body (29 claps) | yes | 1.000 | 1.000 | 1.000 | 98.86 % (62 errors, as before) |
| Dance With Somebody, VP (28 hits) | yes | 1.000 | 1.000 | 1.000 | |
| Daft Punk, VP (1447 hits) | yes | 0.962 | 0.956 | 0.943 | 88.6 % (636 errors) |

Both pieces' percussion staves were found by the overview and read in the job of their own; the
classes come from place and notehead as in the round trip. Daft Punk's voices lost 555 notes to
the alto's clef change (experiments/2026-12-17_clefs, harness-v33). Cost 0.58 $ and 0.65 $.
