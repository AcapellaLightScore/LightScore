# A decision model for the arbiter? (2026-12-16, set built free, model run pending)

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
