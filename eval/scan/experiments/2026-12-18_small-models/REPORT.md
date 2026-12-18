# Small models as arbiter and clef judge (2026-12-18, run by the owner)

## Why

The clef question of harness-v33 (experiments/2026-12-17_clefs) answered right 13 of 13 with Terra,
but single answers took 10-25 minutes. That was not thinking: 13 answers cost 0.69 ct in all, about an
image and a few words of output each. The same kind of question ran in seconds in the real runs
(Daft Punk 203 s for the whole piece, 770 arbiter questions on 2026-12-16 without a hang). The OpenAI
stream stayed open without an answer until the call's 30-minute cap, as on 2026-12-15 (two calls,
40 minutes).

Two separate answers:

1. **Time limit (built, harness-v33):** `llm.complete(..., time_limit=s)` gives up one attempt after
   `s` seconds of wall-clock time and asks again (a dropped-stream retry; the hung attempt is left in a
   daemon thread). The harness's arbiter and clef questions use 120 s and 2 retries
   (`HARNESS_ARBITER_TIME_LIMIT`). A faster model at the same provider could hang the same way, so
   this is needed whatever model answers.
2. **Smaller models (this experiment):** `gpt-6-luna` (OpenAI) and `claude-haiku-5.5` (Anthropic, via
   OpenRouter) cost about a tenth of Terra per token (0.10 / 0.50 $ per million in / out against
   1 / 5) and answer faster. Haiku is also another provider: a fallback when OpenAI hangs. Open: whether
   they see small print (the 8 under a clef, an accidental, a dot) as well as Terra.

## The measure

- **Arbiter set** (experiments/2026-12-16_decision): 761 note questions and 359 measure questions on
  stored disputes, with the GT's answer known. Terra at effort low: note mode 0 wrong of 187 decided
  disputes; cost 0.45 $ (note) + 0.35 $ (measure). `arbiter_eval.py score` prints right/wrong, cost and
  seconds per model, so speed is measured too.
- **Clef crops** (experiments/2026-12-17_clefs): the 13 Daft Punk clef questions (right answers:
  treble for p3s2, treble8 for the other 12). Too few on their own; a second look at the 8.

A small model replaces Terra as arbiter only if it is about as right as Terra on the arbiter set.
As an extra judge next to Terra it would add little: Terra is already almost free of wrong verdicts
there (the separate decision model gemini-decision-2 was dropped at 70 % per measure, 88 % per note).

## Commands (paid, owner; about 10-20 ct for both models together)

In `~/LightScore-scan/eval/scan`:

    export SCANEVAL_DATA="/Users/frederick/Desktop/Scan Eval"
    export OPENAI_API_KEY="$(security find-generic-password -s OPENAI_API_KEY -w)"
    export OPENROUTER_API_KEY="$(security find-generic-password -s OPENROUTER_API_KEY -w)"
    S="$SCANEVAL_DATA/experiments/2026-12-16_decision/disputes_all.jsonl"
    A="$SCANEVAL_DATA/experiments/2026-12-16_decision/arbiter_answers"
    for m in openai:gpt-6-luna openrouter:anthropic/claude-haiku-5.5; do
      for mode in note measure; do
        uv run python experiments/2026-12-16_decision/arbiter_eval.py ask "$S" "$A" --mode $mode --model $m
      done
      uv run python experiments/2026-12-17_clefs/replay_v33.py 2026-12-17_v32-perc daft-punk --ask --model $m
    done
    uv run python experiments/2026-12-16_decision/arbiter_eval.py score "$S" "$A"   # free

Checked free (2026-12-18): both model ids exist (preflight), `--dry-run` lists 511 note and 259
measure questions still to ask per model (the rest are duplicates of stored crops).

## Result (owner's run 2026-12-18, 0.46 $ for both models)

Arbiter, on the 187 disputes every model answered (right / wrong / undecided; undecided leaves the
cell as read, marked):

| model, mode | right | wrong | undecided | cost per question | seconds |
|---|---|---|---|---|---|
| Terra, note (harness) | 175 | **0** | 12 | 0.088 ct | 5.6 |
| Terra, measure | 177 | 8 | 2 | 0.133 ct | 10.2 |
| Sol, note | 166 | 2 | 19 | 0.136 ct | 5.5 |
| Haiku 5.5, note | 151 | 6 | 30 | 0.027 ct | 4.2 |
| Haiku 5.5, measure | 154 | 21 | 12 | 0.051 ct | 7.0 |
| Luna, note | 139 | 17 | 31 | 0.021 ct | 3.9 |
| Luna, measure | 160 | 21 | 6 | 0.030 ct | 5.7 |
| always homr | 158 | 29 | 0 | - | - |

Clef question (13 Daft Punk crops): Luna 13/13 right, 0.08 ct in all, 0.4-1.6 s each; Haiku 13/13,
0.12 ct, 1.4-2.1 s each; Terra 13/13, 0.69 ct (with the hangs of 2026-12-17).

Reading:
- As arbiter neither small model replaces Terra: a wrong verdict writes an error into a cell that may
  have been right, and Terra has none per note against 6 (Haiku) and 17 (Luna). Luna per note is
  barely better than always taking homr. The saving would be about 0.07 ct per question, a few cents
  per piece.
- They are not much faster either: they write longer answers (300-800 output tokens against Terra's
  50), so their seconds per question are close to Terra's. Terra's 5.6 s on average also shows that
  the hangs of 2026-12-17 were rare stalls, not slowness.
- The clef question is easy for all three. 13 crops from one piece are too few to switch it alone.

Decision (owner, 2026-12-18): Terra stays the arbiter and asks the clef question; the time limit covers the
hangs. Haiku (another provider, 6 wrong per note) is the candidate if a fallback for OpenAI stalls is
ever wanted: not built.
