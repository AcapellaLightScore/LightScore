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
   Session 2026-12-07 (`Emanorick93/Bass`, `Sing.wav`): 405 song takes (72.9 min) + 40 scat takes (6.9 min).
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
