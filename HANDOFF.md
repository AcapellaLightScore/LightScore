# Handoff: where we stand (written for the next Claude session)

Owner: choir director, develops LightScore; Daniel (dasomji/AI-Capella) manages the final version.
Talk to the owner in German, casually ("du"). Night paper is the base theme; dark mode first.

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

## Next steps
1. Owner tests the voice light live; fix what they report.
2. With the token: `hf download Emanorick93/Bass --repo-type dataset`, run check_recordings.py,
   send the traffic-light report, then prepare.py, coverage, review list.
3. Set up and start training on HF Jobs.
