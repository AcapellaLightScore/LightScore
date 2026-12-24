# Scan evaluation (photos / PDF → MusicXML)

A second evaluation for the scan function, next to the synthetic fixtures in `eval/fixtures/`.
It measures recognition quality on **real a cappella scores** (phone photos and PDFs with verified
MusicXML ground truth) and contains the pipeline that was developed against that measurement.

| | `eval/fixtures/` + `npm run eval:transcription` | `eval/scan/` (this folder) |
|---|---|---|
| Material | synthetic CC0 exercises, engraved and degraded by script | about 30 real choir pieces: phone photos and PDFs |
| Question | does the app's pipeline run end to end, offline? | how many notes are right, at what cost, and which ones are unsure? |
| Language | TypeScript, the app's own worker code | Python package `scaneval` (the app's worker can start it, off by default) |
| In the repository | everything | code and documentation only, **no scores** |

No app code imports this folder. With `TRANSCRIPTION_ENGINE=scaneval` (default `pages`) the
transcription worker starts `scaneval recognize` as a process of its own. CI does not run the Python
code; `tests/transcription-engine.test.ts` only reads two files here to keep names in step. The plan for building it into the app is in `docs/PLAN.md`, section
"Scan: new evaluation and integration".

## What is where

| Path | Content |
|---|---|
| [LIGHTSCORE.md](LIGHTSCORE.md) | **Start here.** State of the system, numbers, the one call for integration, limits (German) |
| [LOGBUCH.md](LOGBUCH.md) | Development log with every experiment and dead end, chronological (German) |
| [BRIEFING.md](BRIEFING.md) | Review briefing of 9 Dec 2026, superseded, kept for the reasoning (German) |
| `scaneval/` | The package: metric (`evaluate.py`, `events.py`, `marking.py`), intermediate format (`scoretext.py`, `structure.py`), slurs from the second reading (`slurs.py`), other readings of uncertain places (`readings.py`), output as sung (`sung.py`, `unfold.py`), pipeline (`runners/harness.py`, `staffwarp.py`, `perspective.py`, `homr.py`, `arbiter.py`, `divisi.py`, `gate.py`), integration call (`api.py`), model access (`llm.py`), CLI (`cli.py`) |
| `tests/` | 298 tests without the private data (350 more with it), no network, no paid calls |
| `benchmark/manifest.yaml` | The pieces: ids, difficulty, input files, dev/test split (file names only) |
| `benchmark/gt_report.md` | Size of each ground truth (parts, measures, notes) |
| `results/results.jsonl` | All measured runs up to 21 Dec 2026 (379 rows: method, piece, metrics, cost, time) |
| `tools/two_metrics.py`, `tools/app-metric.ts` | Score every recorded prediction with `scaneval` and with the app's `compareMusicXML` side by side (free) |
| `tools/full_run.py` | One complete run summed up: held-back pieces apart from development pieces, photos apart from PDFs, against the targets (free) |
| `tools/structure_runs.py` | A run with `+structure` against the latest earlier run of the same pieces: notes, lyrics, verses, structure, order, cost (free) |
| `tools/structure_check.py` | Round trip of repeat signs, endings, jump marks and verses through ScoreText v2 on every ground truth (free) |
| `tools/rerender.py` | Write stored readings (`work/*/scoretext.txt`) again with the current output code and score old against new (free) |
| `tools/sung_check.py` | Check the sung output (`scaneval/sung.py`) against the development ground truths: slurs and extender lines put back, text of one line restored from the others (free) |
| `tools/slur_runs.py` | Slurs on stored runs: printed, read, right, and that notes and lyrics stay the same with them (free) |
| `tools/app_e2e/` | One photo and one PDF page through the whole app with stored model answers, compared with the Mac's result (free; needs the image of `npm run scan:local`) |
| `tools/sung_runs.py` | The sung output on stored runs: notes without a syllable, lyric accuracy printed vs sung (free) |
| `experiments/` | Written reports of single investigations and their one-off scripts, kept to read, not to run: they fit the code of their day, and `<SCANEVAL_DATA>` and `<SCRATCH>` stand for local folders. Images, readings and other data taken from scores stay in the private data folder; `2026-12-13_two-metrics/` is complete (report, table, chart without notes) |

Links in the German documents to images and to `runs/` point into the private data folder and are
dead in the repository.

## Setup

```bash
cd eval/scan
uv sync --extra dev --extra llm      # Python >= 3.12; creates .venv here (gitignored)
uv run --extra dev --extra llm pytest -q
```

Without the private data, 298 tests run and 350 skip (they read ground truth).

## Private data: `SCANEVAL_DATA`

Real score photos, PDFs and their MusicXML ground truth are copyrighted arrangements and are
**not** in this repository; neither are page caches and run outputs (about 9 GB). They live in a
private folder. Point the package to it:

```bash
export SCANEVAL_DATA="/path/to/private/scan-data"
```

Expected layout (this is the layout of the original development folder):

```
$SCANEVAL_DATA/
  leicht/ mittel/ schwer/      one folder per piece: PDF, photos, original ground truth
  benchmark/manifest.yaml      optional; without it the manifest of the repository is used
  benchmark/gt/                normalized ground truth, <piece-id>.musicxml
  benchmark/gt_split/          ground truth with divided voices as lines of their own
  benchmark/cache/             prepared pages (regenerable)
  runs/                        outputs of measured runs, runs/results.jsonl
  .homr.nosync/                optional: the homr environment (see below)
```

Without `SCANEVAL_DATA` the package looks for these folders next to the code, finds none, and
everything that needs a score fails or is skipped. Where the data is kept for people other than
the owner (for example a private dataset) is an open question in `docs/PLAN.md`.

## Rules

- **Routine tests never call a paid model.** Model responses are faked inside the tests; homr is
  not started. Keep it that way for every new test.
- **Runs that cost money are started only by the owner, explicitly.** That is every
  `scaneval run` with an `llm:` or `harness:` method, every `scaneval recognize`
  (about 10–35 US cents per piece) and every `scaneval escalate` without `--dry-run`. `scaneval eval`, `report`, `inspect` and `selftest` are free.
- **No keys in files.** `OPENAI_API_KEY` or `OPENROUTER_API_KEY` come from the shell environment
  of the one command that needs them.
- **No scores in the repository**: no photos, PDFs, ground truth, system crops or predictions.
  `.gitignore` here blocks the usual places; check `git status` before committing.
- **The test split is not for development.** Its pieces (`split: test` in the manifest) are only
  reported on; a piece that a change was made for moves to dev.

## Commands

```bash
uv run scaneval eval nachtigall pred.musicxml       # score one prediction against the ground truth
uv run scaneval report                              # table of all recorded runs (needs $SCANEVAL_DATA/runs)
uv run scaneval selftest --seeds 40                 # stress test of the metric with planted errors
uv run scaneval inspect                             # ground-truth report

# paid, owner only:
uv run scaneval run --method "harness:openai:gpt-6.1-terra:none+aux=low+tight+crop=2576+warp+homr+structure" \
    --pieces nachtigall --inputs photo --run-id my-run
# the same with the marked systems re-read by gpt-6.2-sol (harness-v35): append +escalate to the method
# (harness-v36: up to an estimated 15 ct per piece; +escalate+esccap=30 for another cap, +esccap=0 for none)
uv run scaneval recognize --photos page1.jpg page2.jpg --out jobs/4711
uv run scaneval escalate --run 2026-12-15_v27-dev --model openai:gpt-6.2-sol --limit 1   # one system first
uv run scaneval escalate --run 2026-12-15_v27-dev --model openai:gpt-6.2-sol
# free: which systems and cells a stronger model would re-read (experiments/2026-12-15_escalation)
uv run scaneval escalate --run 2026-12-15_v27-dev --model openai:gpt-6.2-sol --dry-run
# a closer look at one finished `recognize` job, as the app would ask for it (paid, estimated 15 ct at most, 19 ct seen)
uv run scaneval escalate-job <job folder>
# free: the harness step +escalate replayed on the stored answers of these runs (no model call)
PYTHONPATH=. uv run python experiments/2026-12-15_escalation/replay_step.py 2026-12-15_v27-dev 2026-12-17_v29-newpdf
```

## The headline number

**Note accuracy = 1 − (pitch + duration + missing + extra) / notes of the ground truth**,
counted per staff and measure after aligning the measures, independent of how voices and chords
are notated. Lyrics, ties, rests, measures and signatures are reported as accuracies of their own.
"Marked" is the share of notes the pipeline itself reports as unsure; accuracy outside the marked
places is reported separately. Details: [LIGHTSCORE.md](LIGHTSCORE.md), "Wie die Zahlen zu lesen
sind", and the docstring of `scaneval/evaluate.py`.

## External programs and licences

- **homr 1.0.0** (second reader) runs as a separate program in its own Python environment.
  Looked up in this order: `$SCANEVAL_HOMR`, `.homr.nosync/bin/homr` here,
  `$SCANEVAL_DATA/.homr.nosync/bin/homr`, `homr` on the path. AGPL-3.0 with an additional
  permission for closed-source apps; to be checked before shipping.
- **PyMuPDF** (renders PDF pages) is AGPL-3.0 or commercial. For the app, the worker's existing
  Poppler renderer can take its place.
- **Audiveris** is only a baseline method (`scaneval/runners/audiveris.py`) and is not needed.
