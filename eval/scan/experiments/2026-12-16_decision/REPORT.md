# A decision model for the arbiter? (2026-12-16)

Idea (owner): Gemini Decision 2 (`gemini-decision-2`, announced 2026-12-15) answers a fixed question
about an image with a probability per option, without writing text; $0.10 per million input tokens,
no output cost, about 150 ms (Google's figures). Our arbiter asks exactly such a question: one staff,
one measure, two readings (the LLM's and homr's) that differ in staff positions, "which one matches?".
On OpenRouter as `google/gemini-decision-2` (not in the chat model list: it answers with decisions,
not text; endpoint `POST /api/v1/decisions`). The tool goes there by default, routed to Google Vertex
only, without fallback and with `data_collection: "deny"`. A Google key (`--provider google`) must
belong to a paid project: on the free tier Google may use the input to improve its products.

## The set (free): `build_set.py`

All stored harness runs, 1,314 disputes. For each, the GT says which reading is right: the prediction
is aligned to the GT (parts, measures) and every note where the readings differ is looked up at its
offset. 1,264 get a clear answer (homr right 1,048, LLM right 216), 33 neither, 17 unknown. 1,122 of
the clear ones have the crop the arbiter saw; 733 different questions (the same dispute recurs across
runs). The set lives in the data folder (`experiments/2026-12-16_decision/disputes_all.jsonl`), not here.

## The arbiter today (Terra, free from the stored verdicts)

| disputes | arbiter right / wrong / undecided | right where it decided | "always homr" |
|---|---|---|---|
| all runs (1,264) | 1,066 / 60 / 138 | 94.7 % | 82.9 % |
| PDF (83) | 78 / 1 / 4 | 98.7 % | 83.1 % |
| photo (1,181) | 988 / 59 / 134 | 94.4 % | 82.9 % |
| runs since v20 (393) | 354 / 16 / 23 | 95.7 % | 82.2 % |
| v27 dev run (142) | 136 / 6 / 0 | 95.8 % | 85.2 % |

Its errors lean one way: of 932 disputes where homr is right it took the LLM 48 times; of 194 where
the LLM is right it took homr 12 times. Undecided ("nocrop", "neither") are 138, nearly all photos.

## The test: `decide_eval.py`

Per dispute one request: the same crop and description the arbiter gets, a choice question with the
options "1" / "2" (the readings, in the arbiter's drawn order) and "neither". Answers are stored per
question; `score` gives accuracy, the comparison with the arbiter (where it is wrong, where it is
right), calibration (stated probability against share right) and the tokens. Checked with a stub
(random answers give about 50 %, as they should); nothing sent yet.

What would make it worth building in: right more often than the arbiter's 95-96 %, or as often but
with probabilities that hold (e.g. above 0.97 nearly always right), so that unsure cells can be marked
and escalated and sure ones need no Terra call. Expected cost for all 733 questions: well under 1 $.

    uv run python experiments/2026-12-16_decision/decide_eval.py ask <set> <answers dir> --dry-run
    OPENROUTER_API_KEY=... uv run python experiments/2026-12-16_decision/decide_eval.py ask <set> <answers dir> --limit 1
    uv run python experiments/2026-12-16_decision/decide_eval.py score <set> <answers dir>

## Result 1: whole measures (owner's run via OpenRouter, 0.11 $)

| | right | arbiter (Terra) on the same questions | always homr |
|---|---|---|---|
| all 733 questions | **70.4 %** | 95.2 % (of the 722 it decided) | 91.3 % |
| PDF (70) / photo (663) | 78.6 % / 69.5 % | | |
| runs since v20 (258) | 74.8 % | 97.3 % | |

Calibration: stated 0.60-0.80 -> 63 % right, 0.80-0.90 -> 70 %, 0.90-0.97 -> 82 %, above 0.97 -> 100 %
(but only 50 questions). Of the arbiter's 35 wrong verdicts it gets 19 right, of its 687 right ones
it gets 197 wrong. 1,480 input tokens per question. As a replacement for the arbiter it is far off;
only its answers above 0.97 could serve as a second opinion, and those are rare.

The older runs' crops (before v20) labelled treble8 staves an octave too low; the readings in the
question were right. That may cost the model (and did cost the arbiter then); since v20 it is 74.8 %.

## Smaller units: one note per question (`decide_notes.py`, owner's idea)

The measure question asks the model to match two sequences of 5 to 12 notes against the image. Most
disputes are about one note (552 of 1,122) or a few. Per differing note: a narrow window around it
(the filled notehead found near homr's x; homr's x lies at times on the stem, a notehead off), the
staff-line labels from the left edge, the note framed in red, all at the same height; the two options
named by pitch and place ("C4, on the first ledger line below the staff" / "B3, just below the first
ledger line below the staff"). A dispute's answer: the side with the larger product over its notes.
Only runs since v20 (right labels); notes without a found filled notehead (half notes, crowded spots)
are left out: 761 note questions from 254 disputes (511 unique). Checked by eye on samples.

## Result 2: one note per question (owner's run, 0.10 $)

| | decision model | arbiter (Terra, measure crop) | always homr |
|---|---|---|---|
| per note (761) | 85.7 % | | |
| per dispute (187 with every note asked) | **87.7 %** | 96.2 % (177/184) | 84.5 % |

Smaller units lift the decision model from 70 % to 88 %, but it stays well below the arbiter. Its
probabilities now mean more: above 0.995 it is right on 98.8 % (84 disputes), 0.97-0.995 90.5 %,
below that about 70 %. As a second opinion it adds nothing on this set: the arbiter's 7 wrong
verdicts are 3 distinct spots (repeated across runs); the decision model is right on 2 of them, but
not confidently (0.99 and 0.62), and overriding the arbiter above 0.97 turns 4 right and 5 wrong
(above 0.99: 1 override, wrong). Not followed further.

What carries over: the per-note crop helped this model by 17 points. Whether it helps the arbiter
itself (Terra, or a stronger model) is open; the stored disputes allow that comparison without a
harness run.

## The arbiter itself, other model and/or per note (`arbiter_eval.py`)

The owner's two questions together: does a stronger model help the arbiter, and do per-note crops
help it as they helped the decision model? `arbiter_eval.py ask --mode measure|note --model
provider:model` asks the stored disputes since v20 again: `measure` is the harness's own question
(arbiter.prompt, same option order, stored crop), `note` one question per differing note on the
decide_notes crop, same JSON answer; a dispute is decided when its notes agree. Effort low and 4000
output tokens as in the harness. `score` compares every model/mode found with the stored verdict and
"always homr" on the disputes all of them answered. Checked with stubs (an oracle scores 100 %,
"always 1" 52 %, the stored verdict 96.2 % on the 187 disputes of the note set). 259 measure questions,
511 note questions. Rough cost: Terra 0.4 $ + 0.5 $, Sol twice that, Astra eight times.

The upside is bounded: since v20 the arbiter is wrong 7 times in 184 (3 distinct spots). A gain shows
mainly as fewer "neither" and as the same accuracy with a cheaper crop; the run also shows how much
Terra's verdicts vary from one ask to the next (measure mode against the stored verdict).

### Result (owner's run, Terra and Sol, effort low, 2.04 $)

On the 187 disputes with every note asked (runs since v20; repeated spots count each time):

| | right | wrong | undecided | cost per question |
|---|---|---|---|---|
| stored harness verdict (Terra, measure) | 177 | 7 | 3 | |
| Terra measure, asked again | 177 | 8 | 2 | 0.133 ct |
| **Terra per note** | **175** | **0** | 12 | 0.088 ct per note |
| Sol measure | 173 | 9 | 5 | 0.212 ct |
| Sol per note | 166 | 2 | 19 | 0.136 ct per note |

- Per note Terra is right on 736 of 761 notes, wrong on 5, says "neither" on 20; no dispute ends wrong
  (a wrong note makes its dispute split, so undecided).
- Sol at effort low is not better than Terra: it answers with 9 output tokens (no reasoning), Terra
  with about 50. A stronger model is not what is missing here; Astra not run.
- Terra measure asked twice differs on 8 of 275 disputes (4 better, 2 worse, 2 wrong both times):
  that is the noise of one verdict.
- Over all 359 disputes since v20 (the note crop needs a found filled notehead, so 172 have no note
  questions): per note where possible, else the measure verdict: stored 340 right / 15 wrong / 4
  undecided -> 350 / 8 / 1 with the stored measure verdicts, 352 / 3 / 4 with the asked-again ones.
  Distinct wrong spots 9 -> 6.
- Cost: a dispute has about 4 differing notes, so per note costs about 0.35 ct per dispute instead of
  0.13 ct; for a photo piece (about 6 disputes) about 1.3 ct more. Time per question 5.6 s instead of 10 s.

### Built: arbiter-v2 / harness-v28

`arbiter.decide` asks per note where `arbiter.note_questions` finds every differing notehead in the
measure crop (the crop helpers moved from `decide_notes.py` into `scaneval/arbiter.py`; same pixels,
same prompt, so the stored answers are hits). A side wins when every note is answered for it; when
the notes disagree (or one fits neither), the measure question decides, as before; without note
questions only the measure question. `ARBITER_NOTES=0` switches it off.

Free replay of the harness's own `decide` on the 359 stored disputes since v20 with the answers of
the owner's run (Terra, effort low): arbiter-v1 342 right / 11 wrong / 6 undecided, 359 calls,
0.48 $; **arbiter-v2 352 / 3 / 4**, 686 calls, 0.70 $ (175 per note, 12 notes then measure, 172 per
measure only). Asked per measure after split notes, all 12 came out right; leaving them undecided
only marked them. The arbiter's share of a run's cost rises by about half (0.13 -> 0.19 ct per dispute
on average, about 0.4 ct more per photo piece). Next measured in a real run (PDF test pieces).
