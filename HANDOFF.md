# Handoff: where we stand (written for the next Claude session)

Owner: choir director, develops LightScore; Daniel (dasomji/AI-Capella) manages the final version.
Talk to the owner in German, casually ("du"). Night paper is the base theme; dark mode first.

**Working chat for LightScore Gesang (singing in the app, render service, syllable glossary):** the
Claude Code session "LightScore Gesang" (https://claude.ai/code/session_01YMtX6fs6jEwmDcrcNFSYyg),
from 2026-12-14. Earlier singing work happened in "Acapella App Stimmtraining" (voice training,
model, first app version) and "Set up local voice rendering on this Mac" (setup_mac.sh, done); their
results are in this file and in docs/PLAN.md ("Singing voice in the app").

## Repos and branches (fork: github.com/AcapellaLightScore/lightscore)
- `unsere-version`: everything for the one big PR to Daniel later this week (only when the owner says).
  It contains D50–D54 (voice display, Druck & Papier, ensemble heading, light and paper, voice light).
- `stimmlicht`: voice light prototype (D54), merged into `unsere-version` on 2026-12-07.
- `stimme-training`: own DiffSinger voice pipeline (`voice-training/`), NOT for the PR.
- Never touch the prototype repo Emanorick/AI-Capella or its Firebase. No PRs unless asked.
  Daniel's rules: design system tokens and guards; profile playback before/after (scripts/perf-playback.mjs).
- Commit trailers: Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>, Claude-Session line.
- The owner opens the local app with the desktop icon "LightScore lokal" (it fast-forwards `unsere-version`).

## Voice light (D54), in `unsere-version`
Practising alone (device mode "solo"), with headphones: mic button in the transport (phones: switch
in "Tempo & Tonart"). Code: src/voice/ (pitch.ts YIN in an AudioWorklet, trace.ts one-euro + hits,
voiceLight.ts, voiceLightRender.ts), tokens score-voice-light-* in all three themes.
Sung voice = the soloed part (else only audible part, else only muted part). No calibration
(reported input/output latency). Not yet: "Ganzes Lied üben" evaluation (score + passages),
staff view, headphone check. Owner wants no saved sessions for now; post-run line in voice colour.
Waiting for: the owner's live test with a real mic (does the trace sit on the notes?).
Side finding: Solo / only-this-voice already doubles roll draw time in dense pieces (pre-existing).

## Own singing voice (DiffSinger)
- Community voices (Chiaki, TIGER, Lem) sounded wrong to the owner: inauthentic timbre, choppy phrasing.
- Owner sings bass (chest A1–g′), baritone, tenor; falsetto c–g#″. Uvular R, American English.
  Plan: one model, speaker id per voice colour (bass first, then tenor, falsetto later), DE+EN together.
- Recordings: about 1 h 40 min, German and English mixed, sung to the original recordings
  (owner takes responsibility for the songs). Private HF dataset: **Emanorick93/Bass**
  (audio + lyrics per song in texte/, as sung).
- HF token: the owner adds it in the environment settings (Network secrets, host huggingface.co,
  Authorization: Bearer). Then: download the dataset and run the check first.
- Pipeline (voice-training/README.md): check_recordings.py -> prepare.py -> build_job.py -> train.sh.
  Verified end to end on CPU at DiffSinger 17d8140 (binarize, train steps, ONNX export with onnxsim 0.6.5).
  Aligner: wav2vec2-xlsr-53-espeak-cv-ft (Apache-2.0), 40 ms lag correction, median error 18 ms.
- Training plan: Hugging Face Jobs (needs HF Pro), dataset mounted read-only, a storage bucket mounted
  read-write for outputs (so no token is needed inside the job) - to verify once the account works.
  Then: vocoder fine-tune on the owner's voice, new renderer (breaths, legato), render Evening Rise bass.
- Reserve texts for gap filling: voice-training/texts/{de,en}.txt.

## Session 2026-12-07 (Sing.wav) – status
- Dataset Emanorick93/Bass holds one long take (Sing.wav, 48 kHz/24 bit, 96 min) + Sing.mp3; ElevenLabs
  Scribe transcript came as an upload (Sing_deu.json, not in the repo; ask the owner for it again or
  re-download if a new session needs it). HF token is a network secret on the Default environment.
- Pipeline now: split_session.py (songs.tsv, fixes.tsv; lyrics files for passages Scribe missed) +
  vocalise.py (scat/bass lines read by the phone recogniser; hums as mm) -> check_recordings.py ->
  prepare.py. Session files: voice-training/sessions/2026-12-07/. Lyrics files outside the repo
  (Enten verses: data dir texte-extra/enten-strophen.txt; text is in songs.tsv comment history).
- Result: 576 segments, 75.5 min (incl. 47 scat/hum segments). Recording check all green.
- Owner says texts are ~99 % right (sang partly from memory, Scribe text = what was sung); pitch is
  one continuous register (bass + tenor in one voice, high notes real).
- Owner identified the rest: improvised bass parts (Space Oddity, Pentatonix Carol of the Bells), Lady
  Marlene (Katzenjammer), falsetto ja-dah-da: all in vocalises.tsv with 'all' (kept as heard).
- Owner does not sing to A=440 (measured -40..+40 cents, varies per note): notes now carry cents.
  Owner wants questions settled before training.
- Aligner fixes: German R heard as r/ɾ (SAME_SOUND), end frames; notes smoothed over vibrato + hysteresis.

## Session 2026-12-21: Matteo (speaker `matteo`, low tenor)
- Voice plan (owner): owner = high bass, Jonas (hopefully) = low bass, Matteo = low tenor, a high tenor
  still to find; the women's voices likewise each with their own timbre (one speaker id per voice).
- Matteo: the owner's former a cappella colleague (Vienna, sang tenor). Recorded 2026-12-20 for this
  purpose; saw the app and consented. No compensation agreed yet (app only private); the owner will
  make a contract with Matteo if it goes further.
- "Matteo Singstimme.wav" 51:54, 48 kHz/24 bit mono, mostly improvised scat, songs, vocalises.
  Transcript by Gemini (word times, language per word; median onset error 13 ms, no drift).
- split_session.py --keep-breaths (Gemini marks every breath) + vocalise.py for hums/falsetto;
  session files voice-training/sessions/2026-12-21-matteo/ (incl. owner's takes-corrected.tsv).
- prepare.py --voice matteo: 460 segments, 41.8 min (de 29, en 14), range mostly A2-D4.
  241 flagged (mostly fast scat the recogniser reads badly); owner listened to the 23 worst:
  16 right, 7 corrected and re-prepared.
- Private HF dataset **Emanorick93/Matteo**: session/ (wav, transcript, sections), session-files/,
  prepared/. Not trained yet: training costs GPU money, start only on the owner's word.
- g2p: a doubled vowel collapses to one (de: d eː eː, duub); VERSION 2026.12.25.

## Alto 1 session (2026-12-28, speaker `alt1`)
- The owner's upload: a mastered session (EQ, de-reverb, takes levelled, joined with 0.6 s of room tone), 44.1 kHz / 24 bit
  mono, with take lists and a Gemini transcript. The first master (59:21) cut more than half of its takes while the voice
  still sounded; the second (62:12, 219 takes) has whole endings: takes above -45 dBFS just before their end 205 -> 17,
  partly words the singer broke off. For every new voice ask for 0.3 s before and 0.6 s after each take.
- Files: voice-training/sessions/2026-12-28-alt1/ (cut list, fixes, checked.txt with the owner's listening and the few
  steps by hand). Slips of the tongue stay as sung: never correct a transcript to the known lyrics without the audio.
- prepare.py --voice alt1: 501 segments, 53.9 min (en 23.3), F3-C5 well covered, 320 breaths, 20 notes over 2 s (goal 50),
  15.4 min at 4+ syllables/s (goal 10). The most unsure segments are vowels and fast repeated syllables; the owner checked
  28 of them: 23 were right.
- Consent: the owner's relative, recorded for this purpose (owner, 2026-12-28). Uploaded privately: dataset
  Emanorick93/Alt1 (session/, prepared/).
- prepare.py in parts: OMP_NUM_THREADS=1, four processes on a quarter of the files each, then join the CSVs (8 min
  instead of over 30: two processes with four threads each slowed each other down).
- **voices-v3 STARTED 2026-12-28 10:58 UTC on the owner's word** (job 6b3240ca16600d2fc6ecc4a7): continues from voices-v2 with alt1 as the third voice
  (build_job.py --from-acoustic/--from-variance --like 1: her embedding starts as a copy of matteo's; same phone table,
  same data for bass and matteo; rate 1.5e-4, 30k + 20k steps). Job folder: jobs-artifacts/job-voices-v3 (uploaded).
  Tried on the CPU with a few segments: loads, trains, exports three voices. voices-v2 took 0.42 s and 0.24 s a step, so
  about 5.3 h, about $8 (a10g-large, $1.50/h); the 8 h timeout caps it at $12.
  Started with: `python launch_job.py <job dir> voices-v3 --timeout 8h --go`
- voices-v3 DONE 2026-12-28. ONNX: lightscore-stimme/voices-v3/onnx (here: .local/models-v3/onnx). Held-out takes sung by
  v2 and v3: bass and matteo measure the same (spectrum, level, pitch). Listening samples sent to the owner. The stock vocoder is about 7 % closer than vocoder-v1 for alt1 and 4 % for
  matteo (mel error); not decided by ear.
- Owner (2026-12-28): on the Mac. model.sh fetches voices-v3 (falls back to voices-v2). Casting: soprano and alto Alt 1,
  tenor Matteo, bass and baritone Frederick; other parts by range (high melodies now go to Alt 1).
- `style` per voice in VOICES: how a voice always sings, under what the app asks for. The owner wants alt1 steadier if she
  is not stable: expression -0.3. Held notes over 0.4 s, wobble (median std): alt1 recorded 37 cents, model 34, with
  expr 0.6 (= expression -0.5) 25; matteo 29, frederick 41. Level wobble and roughness as recorded. Four voices sung
  together through the service: levels within 3 dB, 2-4 kHz within 2 dB, so no `sound` for her.
- Owner's listening at the edges (2026-12-28, "Amazing Grace" F4-F5 and C3-C4, styles at the ends): low she sounds very
  much like Matteo (her embedding started as his copy, hardly any recordings below F3), except with full breath; high with
  full breath or full tension is not good, with overdrive-like artefacts on the top notes; the middle is good, but a mezzo,
  not a true alto. Stock and fine-tuned vocoder measure the same there and nothing clips, so it is not the vocoder: the
  extreme styles ask for what she never sang. The app does not use them. Do not offer the full range of breath/tension high.
- PLAN (owner): two more voices will be recorded, one a true low alto; then decide whether alt1 becomes soprano 2. Add both
  in one run; start a new woman's voice from alt1 (--like 2), not from matteo. For soprano 2 alt1 needs more above D#5
  (only 1 % of her singing time is there).
- Which section a voice suits (measured on the recordings per semitone, vowels only: time sung, H1-H2, harmonicity,
  share of 2.3-3.5 kHz, formants 3 and 4): `bass` core F2-D4, brightest E3-D4, lighter register from about F#4-G4,
  below D2 soft, below C2 fry: baritone / bass 1. `matteo` core D3-D4, softer and less bright, lighter from about F4:
  tenor 2. `alt1` core A3-G4, fades below G3, clean but hardly recorded above C#5: soprano 2 / alto 1, not alto 2.
  Recordings show what was sung, not what a singer can do; microphones and mastering differ.

## Bass session again with Gemini (2026-12-21)
- Gemini transcript of Sing.wav (songs-gemini.tsv, fixes-gemini.tsv, vocalises-gemini.tsv), split with
  --keep-breaths. Owner's review of the 34 worst segments showed text shifted by a phrase at take cuts
  (Gemini's times off at some cuts) -> repair_takes.py (forced-alignment score per shift across each
  cut; 25 moves found, nearly all the owner's; 3 that contradicted confirmed segments left out).
  Remaining: a few scat syllables at segment ends; 14 unconfirmed segments worse than -8 dropped.
- Result 669 segments, 84.9 min (v1: 612 segments, 81.7 min, scat as read by the recogniser, breaths
  only at segment starts). HF dataset Emanorick93/Bass, folder gemini-v2/. Matteo: repair found two
  small scat moves only (not applied).
- Training plan (owner): one model, speakers bass + matteo; later voices added by fine-tuning the
  model with a new speaker id (old data replayed), a full run now and then. Cost estimate for the
  first joint run: about $35-45 (bass-v1 was ~$28 for 16.8 h a10g-large, vocoder ~$5).
- Prepared, not started (2026-12-21): job folder built with build_job.py (--voice bass=.local/bass-gemini/prepared
  --voice matteo=.local/matteo/prepared; num_spk 2, acoustic 100k / variance 80k updates) and uploaded to
  hf://buckets/Emanorick93/jobs-artifacts/job-voices-v1 (1138 files, 671 MB). CPU smoke test passed:
  binarize, a few train steps of both models, ONNX export with bass.emb / matteo.emb.
  Start (GPU money, owner's go only): `python launch_job.py <job dir> voices-v1 --go`; outputs land in
  hf://buckets/Emanorick93/lightscore-stimme/voices-v1. After it: speaker support in render.py /
  render_service (pick the speaker .emb), then a listening test.
- voices-v1 was started (job 6b298115b24e6835cb5e1f35) and stopped after ~25 min on the owner's word: no
  controls for breathiness, voicing, tension. Never use its output folder.
- **voices-v2 (2026-12-21 20:20 UTC, job 6b2989d0b24e6835cb5e2b7b)**: the same data, built with
  `--vr .local/vr-model` (harmonic-noise separator hnsep_240512 from yxlllc/vocal-remover; config + model.pt
  in the job folder): use_/predict_ breathiness, voicing, tension. Smoke-tested on 48 segments: binarize, train,
  export (adds NAME.variance.onnx). Outputs: lightscore-stimme/voices-v2.
- voices-v2 DONE 2026-12-22 13:51 UTC (17.5 h). ONNX: lightscore-stimme/voices-v2/onnx (here: .local/models-v2/onnx).
  Held-out Matteo takes sung by the model: mean spectrum 0.12 from the recording as matteo, 0.35 as bass.
  Vocoder on real held-out spectrograms (mel error): bass fine-tuned 0.244 / stock 0.249, matteo 0.263 /
  0.253: no fine-tune on both voices needed for now. Samples sent; the owner's verdict decides the switch on the Mac.
- Owner (2026-12-22): voices-v2 "klingt sehr gut", goes on the Mac. model.sh (sourced by serve.sh, sing.sh,
  setup_mac.sh) fetches it once into .local/models/voices-v2, falling back to the old .local/models/onnx.
  Casting by part name is the default (render_service.py CAST): bass/baritone/soprano Frederick, tenor and alto Matteo,
  the rest (melody) by range. Not yet confirmed on the Mac.
- Owner (2026-12-22), LATER, not now: sounds good, but Matteo is clearly breathier than Frederick and mostly gets
  lost next to him. Idea: a fixed basic setting per voice (VOICES in render_service.py), for Matteo a little more
  power and tension, perhaps less breath, with the piece's and part's styles added on top. Measure first how much is
  plain loudness: levelling the voices against each other may already do part of it.
- DONE for the part above (owner, 2026-12-22, chose "leicht"): `sound` per voice in VOICES (sound.py: presence
  bell at 2.9 kHz, gentle compressor, make-up gain), Matteo only, applied per phrase before the score's dynamics.
  On the same notes he had about 9 dB less than Frederick at 2-4 kHz (his recording too); plain loudness was nearly
  equal in Evening Rise. "Stark" was +7 dB, ratio 2.5, +2 dB. Use the same field to match later voices' microphones.
- Starting tones for the app ("du" per semitone, Frederick, voices-v2): `voice-training/du.py`; private bucket
  `starttones-v1`; `serve.sh` puts them into `~/LightScore-gesang/public/samples/du`. The app repository is PUBLIC:
  never commit voice recordings or renderings there. render.py needs several GB: one process at a time here.
- Memory (2026-12-23): the vocoder on the CPU grew by about 0.3 GB per phrase (oneDNN keeps compiled kernels for
  every new length) until Linux killed it at 15 GB. Now without oneDNN: levels off at 2 GB over 18 phrases, about
  three times faster, same sound (difference 101 dB down). Concerns CPU rendering (this container, a CPU server, the
  Mac's fallback); on the Mac's GPU and on a rented NVIDIA GPU NOT measured: each phrase logs its worker's peak
  ("memory at most", `.local/cache/worker-N.log`), it should level off there too.
- Speed (owner, 2026-12-25: Crucifixus seemed much slower, voices one after another): nothing in the service changed since
  2e573e4; still two workers, phrase by phrase in the order of the music. In this container voices-v2 takes about 10 %
  longer than bass-v1 (one more model, `curves`). Not explained yet: `voice-training/check_speed.sh` measures on the Mac
  the workers. First run there (load 48 on 18 cores, a Docker VM and probably the service itself singing beside it):
  1 worker 0.25 s per sung second, 2 0.41, 3 0.43, 4 1.0; in use 2.5 (Dec 15: 0.06 for the whole). The service's two
  workers alone took 6-12 cores: ONNX Runtime's idle threads spin. Off now (`cpu_options`): here, two workers' voice
  models 8.2 -> 4.3 s, beside other load 11.8 -> 6.9 s, CPU time halved.
  Owner's Mac, less busy (load 10, 2026-12-25), 54 s of singing: 2 workers spinning 4.7 s, sleeping 4.4 s; 8 cores each
  5.7 s, 4 cores each 7.9 s; 1 worker 8.7 s; 3 with 4 cores 6.5 s; bass-v1 4.8 s. In use 0.167 per phrase (was 2.516).
  So: 2 workers, all cores, no spinning stay as they are; most of the slowness was the overloaded Mac.
- "IndexError: list index out of range" in the app (owner, 2026-12-25): a lyric without a letter ("2.", "…", a dash) stopped
  the piece. Such a note is now sung on like one without text. Accents are read as their letter (é was dropped), and
  phones the voices never sang (short i e o u of Latin words, the g of Orange) become the nearest one (`NEAREST`):
  they stopped a piece too. A failed phrase now names its voice and words. VERSION 2026.12.26: pieces are sung anew once.
  The owner's own piece was not seen; the cause was found by feeding such lyrics.
- Fast scat is "etwas unsauber geschliffen" (owner). One held-out scat take: vocoder on the real spectrogram keeps
  0.99 of the frame-to-frame change, the acoustic model's own spectrogram 0.90 (0.89 with its own timing, which is
  5 ms off on average). So the acoustic model smooths, not the vocoder or timing; more sampling steps (10 vs 20)
  changed nothing. Remedy to try: more clean fast scat recordings in the next training.
- Styles in the renderer: render.py `--style JSON`, service `style` (piece) and `styles` {partId: ...}, each value
  -1..1: breath, power, tension (voices-v2 only), tone, consonants, expression (every model). The ranges in
  CURVES are a first guess: tune by ear with the trained model. No mixing of voices (owner: keep them original).
- Several voices in the renderer (2026-12-21): render.py takes any run's file names and `--speaker`
  (spk_embed for dur, pitch, acoustic; one-voice models unchanged). render_service: voices = the
  model's speakers (VOICES: frederick = bass, matteo); POST /v1/jobs `voices` {partId: id} or `voice`;
  without either the voice whose recorded range suits the part's notes. Each part has its own cache
  key: a change in one part renders only that part. Checked with the smoke-test model (shapes, not
  sound). --acoustic torch: one-voice models only.
  (Done 2026-12-22: the Mac scripts fetch voices-v2, see above; before, the plan was: switch once
  the owner has listened); the app has the menu "Stimmen und Klang" (branch gesang); the vocoder was
  fine-tuned on the bass alone (compare with the stock one for matteo).

- Owner's listening (2026-12-22; Evening Rise, bass, v2 acoustic at 88k steps, curves measured from a bass-v1
  render, each style at -1/0/+1): the differences are minimal. LATER, not now (owner): perhaps just one fixed
  setting per voice, or styles set automatically from: lead (Mel.) vs backing voices, the score's dynamics,
  vocalises/scat vs sung text. To try then: wider ranges (render.py CURVES, tone 0.4) with the finished model.

## Recording programme for the six voices to come (2026-12-22)
- For the owner and the singers, as a doc: https://claude.ai/artifact/YHwxP3AHVevDjXgApJvk6D (private; the owner may
  edit it, read it before relying on this summary). Lines: voice-training/texts/programm-{de,en}.txt.
- Recommendation: ONE model for men and women, separate speaker ids; the gate is a listening test after Bass 2 and
  Alt 1 were added by fine-tuning (estimate $5-10). If women suffer, or the men do, the women get their own.
- Lines are easy to sing, no tongue twisters (owner, 2026-12-22: too hard to learn; my first set was).
- 60 min of singing per voice in 8 blocks (texts de/en, long notes, 4+4 songs, scat at 2/4/6 syllables per second,
  rhythm, free field). Targets from the gaps measured in the sets: singing at 4+ syllables/s bass 12.7 min, Matteo
  3.5 min (goal 10); notes over 2 s bass 34, Matteo 5 (goal 50).
- The singers sing from the sheet in its order, so the text is known: no transcription, align to the sheet directly.
  To build then: splitting a block's file at its lines (repeats and retakes included).

## Training bass-v1 (done 2026-12-10)
- HF Jobs, a10g-large, job 6b1923216c8590431153adf1 (attempt 2; attempt 1 was canceled when the prepaid
  credit ran out, resumed from checkpoint 8000). 16.8 h, about $28 in total incl. smoke test.
- Data: 612 segments, 81.7 min (de 310, en 302), 185 breaths, notes in cents, f0_min 40 Hz.
- Outputs in bucket Emanorick93/lightscore-stimme/bass-v1: checkpoints (acoustic 100k, variance 80k),
  onnx/acoustic and onnx/variance (dsconfig.yaml must be edited before use, e.g. for OpenUtau).
- Acoustic val mel_loss is noisy (random diffusion time); aux_mel_loss steady 0.029-0.031.

- Listening notes (owner): sounds good; some wobble on long notes, a bit metallic (generic vocoder);
  full expressiveness (expr 1) preferred. Breath after a sung phone came out as "ah": all 185 training
  breaths sit at segment starts after SP (segments are cut in pauses), never mid-phrase. render.py now
  puts a short SP before AP; for v2 the data should keep some breaths inside segments.

## Vocoder fine-tune and Evening Rise (2026-12-10)
- train_vocoder.sh on HF Jobs (a10g-large, 30k steps, 3.5 h, ~$5.30): bucket lightscore-stimme/vocoder-v1/vocoder.
  Owner: better, but only a little, mostly in the low register. Owner wonders whether a real tenor voice
  is needed long-term. Licence CC BY-NC-SA (fine: choirs get it free for feedback; credit OpenVPI).
- musicxml_score.py + render.py (melismas): Evening Rise bass, tenor and duet rendered (scores/).
- Total HF spend so far about $34 of $80 loaded.

## Real pieces (2026-12-10)
- Der Affe (TTBB, de, tempo change 133->114) and Everybody Wants To Be A Cat (barbershop, en, 90 bpm,
  swing 0.667) rendered with practice_tracks.py --tutti-only (scores in the data dir, not in the repo).
- Fixed on the way: R glide only after a vowel, ä open, Zoo, hum attack before the beat, tempo map
  from all parts, notes after rests kept, scat syllables kept apart, English contractions, swing.
- Owner's notes still open: model slurs fast syllables (alle Tiere), weak R in 'erste', d-m without a
  vowel is new to the model (it may insert one).

- Cat owner notes (after fixes): 'time' sung as 'dime' (initial t unaspirated: model), 'welcome' still
  breaks in two (60 ms stop cap did not help; look at group/note boundary between l and k), 'obsolete'
  rushed and choppy (check syllable-to-note mapping and short-note durations). No new render wanted.

## App integration: owner's decisions (2026-12-11)
- Klang: Klavier | Stimme | Gesang (proposal): the synth "Stimme" stays as instant fallback while singing
  is rendered; prompt "Gesang erzeugen?" with time estimate; progress fill on the word, per voice.
- Key ±3 (limit by each voice's trained range), tempo: small changes stretched, slow practice re-rendered.
- Voices: later several speakers chosen per part; voices provided centrally by the owner (consenting
  friends + contract). Attribution "Vocoder: OpenVPI, CC BY-NC-SA 4.0" required somewhere in the app.
- Pronunciation fixes: never by choirs; central lexicon maintained by us; idea: internal pre-check per
  new piece listing words the dictionary does not know.
- Render the whole piece (no phrase-wise rendering). No expressiveness/vibrato control. No beta label.
- Dynamics from the score (pp..ff, hairpins) as gain on the stems: yes.
- Breaths only from breath marks / caesuras in the MusicXML (no punctuation fallback: owner said it
  caused problems). Done in musicxml_score.py, as are dynamics (ppp..fff, hairpins) -> 'dyn' lines ->
  gain curve in render.py.
- Dynamics kept flat (owner): pp -4.5 dB, p -3, mp -1.5, mf 0, f +1.5, ff +3 (1.5 dB per hairpin step);
  every rendered voice is scaled to the same peak (it stayed quiet before: Der Affe starts pp).
- Tempo words (rit., accel.) are ignored, as in the app. Tempo CHANGES (sound tempo / metronome marks)
  must follow the user's base tempo in % (renderer: --tempo already scales the whole map). The app
  plays one tempo for the whole piece today (audioEngine secPerBeat; musicxml.ts only shows tempo
  marks): to be added in the app (playback, cursor, voice light, metronome, count-in, seek; profile
  playback before/after). Time signature and key changes the app already handles.
- Spec for the app integration: docs/PLAN.md, "Singing voice in the app" (on stimme-training).
- Local render service done: voice-training/render_service.py (+ serve.sh), API /v1 as in the spec,
  cache per request key in .local/cache, test_render_service.py (5 tests, renders Evening Rise bass,
  ~30 s). Service also takes the app's own timeline (timeline_score.py) and dryRun estimates.
- App side on fork branch `gesang` (from unsere-version, owner's choice; not in the big PR): Klang
  Gesang, prompt with estimate, progress in the menu, stems per part through the mixer, "oo"
  fallback at other tempo/key; 663 tests + design guards pass; playback profile unchanged; end to
  end in the real player (fixture) against the service: 6 Evening Rise voices in 195 s, 6 stems
  start at beat 0 on Play. Owner tests locally via a third worktree ~/LightScore-gesang (task card).
  Not done: colour fill of the word (design-system extension), singing in rehearsals across devices,
  tempo changes in the app's local playback, breath marks in the app's parser.
- Render from the app's own timeline (repeats, voltas, fermatas, tempo words like "rit.") so the
  singing stays with cursor and voice light. Mac first via a local render service with the same API
  the cloud will have later; stems, not a mix; cache by piece version, part, voice, key, tempo, swing.

## Gesang: state on the Mac and in the app (2026-12-14)
- Mac folders (worktrees of the fork): `~/LightScore` (`unsere-version`, desktop icon "LightScore lokal"),
  `~/LightScore-stimme` (`stimme-training`, render service, models in voice-training/.local),
  `~/LightScore-gesang` (`gesang`, the app with Gesang; `.env` copied from ~/LightScore, never committed).
  Both use the same Docker services (compose project `lightscore-foundation`, started from ~/LightScore).
- Desktop icon "LightScore Gesang" (~/Desktop/LightScore Gesang.command, made by the owner from a pasted
  heredoc): pulls stimme-training and gesang, npm ci, docker compose up from ~/LightScore, frees ports
  3000 and 8765, starts ./serve.sh (log /tmp/lightscore-gesang-service.log) and npm run dev, opens
  http://localhost:3000. Closing its Terminal window stops both. Back to normal: "LightScore lokal".
- The owner is not at home in the terminal: one command per block, prefer the icon. Cloud sessions
  cannot reach the Mac (Remote Control lists the folders, but "Cloud-Sitzungen hier Befehle im
  Auto-Modus ausführen lassen" is off; the owner chose the desktop icon instead).
- Mac renders about 3x faster than the 4-core Linux box (Evening Rise, 6 voices: 53 s).
- Fixed since the first test (gesang): CSP connect-src allows http://127.0.0.1:8765 and
  http://localhost:8765 (the app said "nicht verfügbar"); a gate per sung voice silences its rests
  (opens 0.15 s early before a consonant, 0.04 s before a vowel, closes 0.07 s after) and dips 50 ms
  before each new vowel syllable ("oh oh oh" was slurred; owner: much better; dips before consonants
  were tried and reverted: "dm" became "deh ehm"); singing already rendered loads quietly after a
  reload; "Gesangssprache: Automatisch | Deutsch | Englisch" per piece (the guess sang a Daft Punk
  medley in German).
- Fixed in the service (stimme-training): language guessed from words, not syllables; vowelless
  scat with m/n sung as "dum" (owner: "dam"/"doom" closest; VERSION 2026.12.13); lyrics of
  punctuation only or named rest/breath/dyn no longer break a voice ("could not convert 'A#4'");
  __pycache__ untracked (it blocked git pull on the Mac).
- Syllable glossary and listening lab (owner's request): voice-training/glossary.json (191 de,
  199 en: bass, hums, vowels, accompaniment syllables, doo-wop, variants) and http://127.0.0.1:8765/lab
  (try a spelling as 4 rising / 4 bound / 8 fast / 2 long notes in three ranges, tick when right).
  Ticks live in voice-training/.local/glossary-local.json on the Mac; only ticked entries respell a
  piece's whole words. The owner worked through the whole list (2026-12-14): their spellings and ticks
  (191 de, 199 en) are now in glossary.json ("ok": true); the Mac's .local file still wins over it.
  Soft g: the owner listened to the variants and keeps g as written (de rows ticked as they are,
  2026-12-14); "nga"/"ngga" stay available as spellings. No rule change for g.
  Latin: planned via pronunciation rules onto the existing phones (no retraining first).
- The owner uses the lab (2026-12-14). Hardest: a soft g (always sounds like k) and humming ("mmmm"
  came out as "em eme me me"). Hums: espeak spelt any hum but "mm"/"nn" out letter by letter, and the
  dictionaries read "m" as the letter; now every m+/n+/ng/hm(m) is one held nasal, de and en
  (VERSION 2026.12.14). Soft g, cause: vocalise.py wrote every k the recogniser heard in the scat
  takes as g, so the voice learned de/ɡ as k. To try in the lab: "nga" (ŋ onset), "ngga" (ŋ then g,
  voiced from the start), the English g (lab on EN, "gah"), bound notes ("gleich"). New lab groups
  "Weiches g" / "Soft g". If the English g is softer: map German scat g onto en/ɡ by rule. Root fix
  for a v2 dataset: keep k as k (and p as p) in vocalise.py's ONSET.
- Owner's listening, Carol of the Bells (2026-12-14): "a-way" a far too early, "Christ-mas" mas a bar
  late. Cause: English singing borrows the German schwa (bass-v1 has no en/ax) and render.build read
  it by English rules, so it was no vowel: the syllable merged into its neighbour. Fixed (vowel by
  the phone's own language tag; VERSION 2026.12.15). Affected every English word with an unstressed
  syllable sung on its own note (away, Christmas, together, about).
  With the owner's score (Pentatonix transcription, .mxl) and the bass-v1 ONNX from the bucket the
  passages were measured here (durations, pitch, mel loudness; no listening): "ding, dong": the
  duration model gave the ng 0.6 s of each 1 s note, 4 dB quieter (the "breath"; also n in "one",
  "dun"): n/ng after the vowel now at most 0.15 s, the vowel takes the rest (m untouched; a nasal
  written double, dünn/bomm, stays held). "da (dum) bom": the pitch slid down the octave on the
  vowel 0.2 s before the b: leaps of a fifth or more now hold the old note until the consonant and
  move across it. VERSION 2026.12.16. The tenor/soprano "ah" after "way." (4 notes on one vowel)
  measured continuous; the owner's "chopped" not reproduced, to be re-heard (the app's short break
  before a vowel-initial syllable sits at its start).
- Glossary never touches part of a word (whole words by the app's join flags only). A syllable that is
  also a dictionary word (en I, a, do, no; de du, da, ja) is respelt only when the words before and
  after it in that voice are scat too ("du du du", not "du bist"); the lab marks them "auch ein Wort".
- Owner (2026-12-14): after a reload a piece still rendering vanished from the app while the service
  kept singing it, unseen and not cancellable, and a new piece waited behind it. Now (service
  086b103, app 702137e): asking again for a piece still rendering returns that job (no second one); a
  dry run names it (active) and GET /v1/jobs lists what is still to finish, with the piece's title.
  The app follows such a job again after a reload, offers "Gesang abbrechen" in the menu while it
  renders (sung voices stay cached), and when another piece is started names the ones before it:
  its own wait their turn, those left from before a reload are cancelled for it (said in the prompt).
- Owner's listening 2026-12-14 (Daft Punk medley, Hymn of Axiom, Lullaby, Spatz), measured here with
  the bass-v1 ONNX (phone timings, mel loudness; no listening) and fixed in VERSION 2026.12.17:
  word onsets after a rest were drawn out to 0.4 s and cut by the app's gate (opens 0.15 s early):
  now within 0.13 s (Spatz, Lächeln); a word-initial l/m after a vowel at most 0.1 s (how life);
  after the short R glide of "vor" a consonant gets 0.05 s (vor Tod, vor Katzen); after a short note
  the voice sang through a word's stop (zu Daube, dm dm as one hum): the mel is now silent just before
  it (and through half of t/k/p) -- an SP phone there was sung through, measured as loud as the vowel.
  English: wind/winds/tears as nouns; the reading with as many syllables as written notes
  (be-lov-ed); bare dm/bn as "dum" (espeak spelt "dee-em"). German: 'ner/'nen/'nem with schwa,
  ´ ` ’ as apostrophes. Open: "candlelight beams" (second note of the melisma not heard; score
  needed: two same-pitch notes under a slur?), "reg-los" sung with a short ä (eː is in the phones:
  the voice), Taube still unaspirated (the closure helps the t start; aspiration is the voice),
  "sah'n" (n is 0.14 s before the rest, phones right; not reproduced).
- Second round the same day (VERSION 2026.12.18; app 0225a3b): the silence before a stop now takes its
  time from the vowel, so an r or m before it keeps its length (12.17 cut the r of "Labor, klettert");
  also inside a word for t/k/p (Au-to; after a long vowel only briefly: "später" must not sound like
  "spetter"). Coda l capped like n/ng (Ziel: 0.73 s of l). A word's final s/f/sch at least 0.06 s
  (fürs: 0.035 s); f/s/sch/ch between vowels at most 0.09 s (Käfig: "Käffich"). Scat closed by m
  (düm, the glossary's dm) on a long note: vowel at most 0.25 s, the m holds (a 1 s ü broke in two:
  "Dmm dm"). Rests are silent in the mel (the voice hummed on into them: "dm-h"). App: the gate's
  break before a vowel syllable only after a syllable ending on a vowel (it cut the s of "fürs | er").
  Not changed: "später" vowel quality (ɛː is 0.21 s), "Städt-isch-e" (timing is Städ-ti-sche; if
  the score has them as separate words, not hyphenated, the e is read "eh": check the score).
- 2026.12.18 sounded choppy in fast passages, with a snap at word ends (owner, German song): the
  silence inside words and at their ends (a final t released after silence) and the hard silence
  from the first frame of each rest. Both taken out (VERSION 2026.12.19); the silence stays only before
  a word's first stop, as in 12.17, now taken from the vowel (the r of "Labor" kept). Lesson: changes
  to the spectrogram cannot be judged from measurements here; keep them small and ask for a listen.
- Rendering in a cloud session works (owner's wish: listen to passages in the chat instead of
  restarting the app): pip install torch --index-url https://download.pytorch.org/whl/cpu, matplotlib,
  onnxruntime, soundfile, cmudict; apt espeak-ng; git clone --depth 1 openvpi/DiffSinger; with a dummy
  HF_TOKEN `hf buckets sync hf://buckets/Emanorick93/lightscore-stimme/bass-v1/onnx` and
  `.../vocoder-v1/vocoder` (model.ckpt 57 MB). Then render.py SCORE.txt OUT.wav --model onnx --vocoder
  vocoder --diffsinger DiffSinger: about 3 s per second of singing. Samples go to the owner as files
  (the raw voice, without the app's gate). Uses glossary.json as committed, not the Mac's .local ticks.

## Faster rendering on the Mac (2026-12-14)

Measured on a 4-core cloud container for 25 s of singing: variance models ~3 s, acoustic model 8 s
(20 diffusion steps), vocoder 8 s; steps 10 halves the acoustic part (sound not yet judged by ear).
Two render processes side by side on the CPU were *slower* (46 s against 2 x 19 s).

- `render.py --device auto` (default): the vocoder runs on the Apple GPU (MPS) when there is one, and
  again on the CPU if that fails or gives non-finite audio. Untested on a Mac so far.
- `render.py --onnx coreml`: opt-in, the voice models through ONNX Runtime's CoreML provider.
- `render_service.py --parallel N` (default 1): N voices of a piece side by side; a failing voice stops
  the others and reports its error, cancelling stops all. Tests: `SideBySide`.
- `./speed_test.sh`: renders Evening Rise bass+tenor in each variant and prints the times.

Owner's MacBook Pro (2026-12-15), 50 s of singing: CPU only 15.9 s; vocoder on GPU 12.1 s; plus two
voices at once 7.2 s (so `--parallel` defaults to 2 on Apple silicon); CoreML failed (dynamic-shape
slice with zero elements in the encoder's attention: not supported by the CoreML EP). Fixed by
`coreml_patch.py`: the rotary embedding covers the whole head, so the appended "rest" slice is empty;
the copies NAME.coreml.onnx drop it (8 per model: acoustic, linguistic, pitch), checked identical on
the CPU with seeded noise; excluded from model_id (cache keys unchanged). `render.py --onnx coreml` uses
them and falls back to the CPU per model. speed_test.sh patches and measures it; not yet run on the Mac; steps 10 4.5 s,
awaiting the owner's ear (samples schritte-20/10 sent) before it becomes the default.

### Owner's Mac, loaded workers (2026-12-15, `speed_test.sh --warm`, M5 Pro, 50 s of singing)
- Vocoder on the GPU, rest on the CPU, two workers: 5.4 s (0.11 s per sung second); one worker 8.6 s;
  CPU only 8.9 s; half the steps (10) 3.0 s. Loading a worker: about 2 s.
- PyTorch acoustic on the GPU: 5.4 s, no gain -> `--acoustic` defaults to onnx again (auto/torch kept
  as options); setup_mac.sh no longer fetches the checkpoint. CoreML (patched) runs but was slower
  cold (14.8 s vs 8.7 s) and only partly placed on the Neural Engine: not pursued.
- Cold runs (each render.py started anew) overstate loading: 8.7 s for the same two voices.
- Steps 10 is the default now (render.py --steps): measured against a second 20-step render, 10 vs 20
  differs no more than 20 vs 20 (random noise) in every band; the highs 0.2-0.3 dB quieter. Owner
  heard no difference on laptop speakers. VERSION 2026.12.21 (new cache keys). speed_test.py
  passes --steps 20 to its other trials.
- Voices that don't rest are cut too (phrases.py): at a written breath once a phrase has 2 s; else
  after the word whose last note is the longest within the next few seconds, once a phrase has 8 s
  (the first: 4 s); after any word at 12 s. Evening Rise bass without its breaths: one cut, its
  envelope at the join like the whole render's (samples sent to the owner).
- Owner heard a dull extra syllable after "down" at that cut: the phrase after it starts with a
  voiced stop (day), and the voice hummed through the lead-in rest before it (0.15 s, -15 dB, all
  below 400 Hz). render.py now keeps the lead-in rest silent up to the first word (not before a
  breath). First made silent with the lead-in's own level: that is a faint buzz (-44 dB, ~1.6 kHz),
  heard as an electronic "zzz" at the start once it lasted the whole lead-in. Now the spectrogram's
  quietest value per bin: -80 dB. VERSION 2026.12.23.
- Sung from where the listener is (owner, 2026-12-17): POST /v1/jobs takes `from` and
  POST /v1/jobs/{id}/listen {at} (seconds of music) moves it; each worker picks the next phrase still
  to come from there (`next_task`), the phrases in hand finish first, the earlier ones come last. The
  app sends it with the job and on every jump or Play while the piece is being sung (gesang).
- Voiced stops (b, d, g) at a word's start are no longer silenced before (owner chose by ear,
  Carol of the Bells "da ba da ba": the 60 ms hole before every syllable sounded chopped). Voiceless
  t, k, p keep their silence (zu Taube). `--voiced-dip DB` dips them instead. VERSION 2026.12.24.

### Acoustic model on the Apple GPU (2026-12-15)
- `torch_acoustic.py`: the acoustic network from the training checkpoint (bucket bass-v1/checkpoints/
  bass_acoustic, step 100k) built like DiffSinger's exporter (DiffSingerAcousticONNX), run with
  PyTorch. Same noise in -> same spectrogram as bass_acoustic.onnx (max diff 6e-5; test
  TorchAcousticParity replaces the ONNX RandomNormalLike by an input). `prepare` fetches the 550 MB
  checkpoint and keeps the weights (.local/models/torch/acoustic/model.ckpt, 277 MB).
- Needs lightning and librosa<0.10 in the venv (DiffSinger's utils import them); parselmouth/pyworld
  are stubbed. setup_mac.sh installs and prepares; speed_test.sh does both if missing.
- `render.py --acoustic auto` (default): PyTorch on MPS when prepared, else ONNX (on the CPU ONNX is
  faster: 5.9 s against 11 s for schnell-de). A failure or non-finite output falls back to ONNX.
- Not yet measured on the Mac; the pitch model (variance) is still ONNX on the CPU.

### Phrase by phrase, workers that stay loaded (2026-12-15)
- `render.py --serve`: Singer (models, dictionaries, vocoder) loaded once (5.5 s on the cloud box),
  then one score per JSON line on stdin; raw float wav out. render_service keeps `--parallel` such
  workers (2 on Apple silicon), started with the service (logs: cache/worker-N.log).
- `phrases.py`: each voice cut at rests >= 0.5 s (>= 0.2 s once a phrase passed 8 s); never inside
  a legato (Evening Rise has no rest at all: one phrase per voice). Phrases of all voices are sung in
  the order of the music; each is offered at once (status parts[id].segments [{start, url}]), the
  whole part file is kept as before once all its phrases are. Segments are kept in the cache too: a
  cancelled or interrupted piece asked again only sings what is missing.
- Levels: fixed SCALE 2.0 (raw peaks 0.25-0.46 across scores/*.txt) with a soft limit above 0.9,
  instead of each voice scaled to its own peak (VERSION 2026.12.20). Dynamics over the whole voice.
- Checked: bass.txt sung whole and in two phrases: second phrase starts in the same 50 ms window,
  envelope correlation 0.94. Real service, 2 voices x 4 phrases: first phrase served after 7.4 s
  (incl. worker start), all after 22 s on the 4-core box.
- App (gesang): Stems carry segments per part; the engine lays phrases as they arrive without
  restarting playback (a voice joining for the first time still re-lays, so its stand-in notes stop).
  Profile before/after (roll-dense-voice, staff-demo, x4, 3 runs): same within noise, no audio stalls;
  the profile has no sung scenario, so the new path is covered by tests/stems.test.ts only.

## Held vowels fell silent (2026-12-29)
The owner heard it in "sweet love doth now invite" (Dowland, trailer): "now" not sung through, in all voices. Durations were right
(1.3 s of en/aw); the variance model let the voicing drop from -24 to about -80 dB inside the vowel and kept it there, and the
acoustic model followed. By chance (its noise), so other takes break elsewhere. Of 36 vowels held 1.4 s (12 words, three voices), 12 had a
gap: mostly en/iy, en/uw, de/aw, de/iː, de/uː; alt1 least.
- **Renderer:** `held_voice()` in `render.py` carries voicing, breathiness and tension across such a gap. After: 0 of 36, and "now" sung
  through in all four voices of the Dowland. VERSION raised, so pieces already sung are sung again.
- **Training, for the next run:** the likely cause is in the data. en/aw is rare (149 in all three voices, 20 longer than 0.8 s), and 2 to 3 %
  of the time labelled as a vowel is silence (alt1's exercises: up to 1.3 s in one iː; Matteo's vowel sheets), so silence inside a long vowel
  was taught as singing. Before training: turn silences over 0.12 s inside a vowel into SP (split the label) in `prepare.py`, and have new
  singers hold au, i, u, ei, eu for 2 s and longer.

## Next steps
0. Owner wants a setup script to run the rendering on their Mac (setup_mac.sh: brew espeak-ng ffmpeg,
   Python deps, hf download of bucket lightscore-stimme bass-v1/onnx + vocoder-v1/vocoder, DiffSinger
   clone, test phrase). Not now; when they ask.
1. Owner tests the voice light live; fix what they report.
2. Owner's verdict on Evening Rise; then: a real tenor recording session (speaker 2)? v2 data with
   breaths inside segments; render all six voices of a piece for practice tracks.
3. Gesang (working chat above): glossary ticked and committed, soft g left as is; next: Latin rules. Open from listening: fast "dm dm" hummed through (renderer side), fast
   syllables slurred, 't' unaspirated ("dime"), 'welcome' breaks, weak R. App: colour fill of the word,
   tempo changes in local playback, breath marks in the app's parser, singing in rehearsals across
   devices, attribution "Vocoder: OpenVPI, CC BY-NC-SA 4.0". Later: cloud render service.

## The interpreter (2026-12-29)
- `voice-training/interpret.py`: the app (setting "Gesang mit Ausdruck", on) tells per note how it is to be sung (`sing`: lead, weight, loud, ends; its
  `src/interpreter.ts` reads it from the score). Made of it: curves of breath, power, tension, consonants and pitch expression for the worker, and a level
  (all voices brought near -20.5 dB by what they really sing, high notes being loud by themselves; plus phrase shape). The app sets the melody apart at playback.
- Notes without `sing` are sung and cached as before. `INTERPRETER` in render_service.py: bump when interpret.py changes the result. `bears` per voice (Alt 1: 0.6).
- Tuned by measurement on one pop piece; the owner could hardly tell the versions apart in a first listening and judges it in the app. Colour is deliberately slight.
- Open: a comparison with everything else equal (same timing, pitch and noise) would show the colour alone.
