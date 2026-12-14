# Voice training (DiffSinger)

Own singing voices for LightScore, trained from recordings of real songs (sung to the original
recordings, vocal track only) and their lyrics. German and English in one model.

0. **One long session instead of songs?** Split it first:
   `python split_session.py SESSION.wav TRANSCRIPT.json sessions/DATE/songs.tsv RECORDINGS_DIR --fixes sessions/DATE/fixes.tsv`
   (transcript with word times, e.g. ElevenLabs Scribe; `songs.tsv` places the songs and leaves out
   vocalises, `fixes.tsv` corrects misheard words and writes out numbers). Takes are cut at real pauses
   and at singing without words; `session-labels.txt` shows the cuts in Audacity.
   A song line may name a lyrics file instead (`TEXT[:FIRST-LAST]`) for stretches the transcript missed.
   **Bass lines and scat** (`vocalise.py SESSION.wav sessions/DATE/vocalises.tsv RECORDINGS_DIR`): the
   phone recogniser hears the syllables (bam, dum, di, tung, hummed mm) without any text; takes that read
   as syllables become takes with that text (g2p reads scat syllables by rule), takes that read as words
   are listed with what was heard, so their lyrics can be given in `songs.tsv`.
   A stretch marked `all` keeps every take as heard (improvised bass parts with bits of lyrics).
   Session 2026-12-07 (`Emanorick93/Bass`, `Sing.wav`): 405 song takes (72.9 min) + 73 scat takes (12.8 min).
   **Tuning:** the singer's reference need not be A = 440 Hz (measured: per segment anywhere from -40 to
   +40 cents, also from note to note). Notes are found with the take's tuning taken out and labelled
   where they were sung, in cents (`E2+23`; DiffSinger reads them as fractional MIDI). The acoustic
   model learns from the real pitch curve anyway; the pitch model learns only the movement around the
   notes, so a score on the 440 grid is rendered in tune.
1. **Check** the recordings: `python check_recordings.py RECORDINGS_DIR --out report.md`
   (format, level, clipping, noise, playback heard in the pauses, room reverb; a traffic light per file).
2. **Prepare** the dataset: `python prepare.py RECORDINGS_DIR OUT_DIR --voice bass`
   - Lyrics to phones (`g2p.py`: CMUdict, the MFA German dictionary with uvular R, espeak-ng fallback).
   - Phone alignment on the sung audio (`align.py`, CTC with wav2vec2-xlsr-53-espeak-cv-ft, Apache-2.0).
     On hand-labelled sung takes: median boundary error 18 ms, 94 % within 100 ms. The recogniser hears
     a German R as r/ɾ: the ʁ and ɐ tokens score as the sum of those (`SAME_SOUND` in align.py).
   - Cutting into 5-15 s segments at pauses, SP/AP for silences and breaths, word groups, notes
     read from the voice (Praat pitch).
   - Out: `wavs/`, `transcriptions.csv`, `review.csv`, `labels/` (Audacity label tracks per song),
     `coverage.md` (phones per language, seconds per pitch).
3. **Build the job**: `python build_job.py JOB_DIR --voice bass=OUT_DIR`
   (data split by language, dictionaries, acoustic and variance configs, `train.sh`).
4. **Train** on a GPU: run `JOB_DIR/train.sh` (binarize, train acoustic and variance, ONNX export,
   checkpoints to `$OUT`, resumable). Verified end to end on CPU with a tiny dataset
   (binarize, a few steps of each model, export) at DiffSinger 17d8140.

Expected layout of `RECORDINGS_DIR`: audio anywhere (a `de/` or `en/` folder is the language's hint),
lyrics in `texte/` (or `lyrics/`), one text file per song named like the audio, written as sung.
Section marks in square brackets (`[Refrain]`) are ignored; repeats must be written out.

Python: torch, torchaudio, transformers, soundfile, numpy, scipy, cmudict, praat-parselmouth,
huggingface_hub; system: espeak-ng, git.

5. **Listen**: `python render.py scores/leise.txt leise.wav --model ONNX_DIR --vocoder VOCODER_DIR --diffsinger DIFFSINGER_DIR`
   (a score: language and tempo, then one word per line with a note per syllable and its beats; the ONNX
   export of both models; OpenVPI's pc_nsf_hifigan_44.1k_hop512_128bin_2025.02 vocoder, CC BY-NC-SA 4.0,
   run with DiffSinger's model code). Test scores in `scores/` (own texts and scat only).

## Rendering on your own computer (Mac)

Once: `cd voice-training && ./setup_mac.sh` (Homebrew: espeak-ng, ffmpeg, Python 3.12; a Python
environment, DiffSinger's vocoder code and the models from the private Hugging Face bucket go into
`voice-training/.local`; asks for a Hugging Face login; renders a test phrase).
Then per piece: `./sing.sh STUECK.musicxml --lang de` (options: `--tempo 90`, `--swing 0.667`,
`--tutti-only`, `--fix alt=neu`). Out: `voice-training/ausgabe/STUECK/`.

## Render service for the app

`./serve.sh` starts `render_service.py` on http://127.0.0.1:8765 (after `./setup_mac.sh`). The app
posts a MusicXML with its settings (tempo, transpose, swing, parts) and fetches one WAV per part;
finished parts are cached in `.local/cache`. API and timing contract: `docs/PLAN.md`, "Singing voice
in the app". Test: `.local/venv/bin/python -m unittest test_render_service -v` (renders the bass of
Evening Rise, about half a minute).

## Silben-Labor (Glossar für Scat- und A-cappella-Silben)

Mit laufendem `./serve.sh`: <http://127.0.0.1:8765/lab>. Für Deutsch und Englisch eine Liste typischer
Silben (`glossary.json`: Bass, Summen, Vokale, Begleitsilben, Doo-wop, Varianten) mit einer
vorgeschlagenen Schreibweise fürs Modell. Jede Probe wird als kurzes Muster gerendert (4 Töne,
gebunden, schnelle Achtel oder lang) in tiefer, mittlerer oder hoher Lage. Wenn eine Schreibweise
richtig klingt: Haken setzen. Die Entscheidungen liegen in `.local/glossary-local.json` (nicht in
Git). Beim Rendern eines Stücks werden nur Silben mit Haken umgeschrieben, als ganzes Wort (eine
Silbe oder die verbundenen Silben eines Worts, z. B. „doo-wop“), nie Silben mitten in anderen Wörtern.
