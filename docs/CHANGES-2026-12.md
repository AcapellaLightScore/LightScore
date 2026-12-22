# Design, scan and singing: what changed in the fork, and how to check it

Written 2026-12-22 for Daniel and his coding agent. It covers the work in the fork
`AcapellaLightScore/LightScore` since `bd00aa7`, in three categories. Decisions marked "owner" were
made by the fork's owner; the reasons come from the working chats.

| | Design | Scan | Singing |
|---|---|---|---|
| Fork branch | `unsere-version` | `scan` | `gesang` |
| In this pull request | yes | yes | no, separate draft for cross-checking |
| Visible to users after merge | **yes, at once** | no, switched off | a third sound in the menu; needs a render service on the user's own computer |
| New dependency for the app | none | none while switched off | none |
| Database migration | none | none | none |
| Sent to third parties | nothing | nothing while switched off; page images to OpenAI when on, as today | nothing (local service) |
| Section | [Design](#design) | [Scan](#scan) | [Singing](#singing) |

Reading order for a review: this file, then `docs/adr/0004-shared-design-system.md` (D50 to D54),
then `docs/PLAN.md`, sections "Scan: new evaluation and integration" and, in the singing draft,
"Singing". Compare with three dots (`main...branch`); with two dots, newer commits on `main` show up
as if this work had reverted them.

## Design

16 commits, 48 files, +2731 / −229. The history contains drafts that were later reverted, so read
the end state, not commit by commit.

| Decision | What a user sees | Why | Main files |
|---|---|---|---|
| **D50** Voices by name and colour | No number badges in rows, chips, mixer, staff labels, roll or overview, and no separate voice key. With a mouse on a wide screen a voice row is one line. Touch devices and widths up to 900 px keep the two-line rows with 44 px targets. | The owner wants the prototype's look back. **Supersedes D42's visible numbers.** | `voiceIdentity.ts`, `recipes/player.ts`, `dom/player.ts` |
| **D51** Druck & Papier | The paper themes look printed: worn type, solids with pinholes, deckle-edged cards, gold foil, gouache covers, music printed into the sheet. Velvet is unchanged. | The owner's physical design language: one warm lamp, upper left. | `printMaterial.ts` (new), `recipes/print.ts` (new), `tokens.css`, `paper.ts`, `staffView.ts` |
| **D52** Ensemble name | The library heading is set in Baltimore Title, in capitals. Amends D03. | It is a name, like a piece title. | `library.css`, `recipes/library.ts` |
| **D53** Light and paper | Only the voices' light, the reading-line lamp and the live dot glow; everything else reflects the lamp. Menus are thin paper, controls are blind-embossed, roll and sheet lie in a recessed box. Music and ruler run on faintly under the clefs. | The owner reported hard edges and a double line at controls. | `tokens.css`, `stage.css`, `pianoRoll.ts`, `staffView.ts` |
| **D54** Voice light (prototype) | Practising alone, the microphone draws the singer's own pitch on the piano roll as a light; notes sung in tune (±50 cents) light up. Off until switched on. | Immediate pitch feedback without a score or a grade. | `src/voice/*` (new), `audioEngine.ts` (three read-only helpers) |

**Unchanged on purpose:** `formatDefaults.voiceNumbers` is still stored, because it keeps the colours
of voices 9 to 16 stable. All new values are theme tokens (`--ds-print-*`, `score-voice-light-*`).

**Tests whose expectations changed**, because the design changed and not to make them pass:
`browser-owner-decisions`, `browser-player-regressions` and `browser-power-hint` count voice rows and
chips instead of the removed number key; `browser-responsive` expects three rehearsal switches
instead of two; `foundation-decisions` no longer expects "2 · Basso"; one CI step title.

**Tried and dropped, so nobody repeats it:** printing the sounding stretch every frame (fell to 13
to 14 fps); hairline lips and cast shadows at controls; grained edges on floating sheets; a blurred
inner light on the ruler (about 1.5 fps); a calibration step for the voice light.

**Not verified:** the voice light with a real microphone or Bluetooth headphones (the demo uses a
synthetic singer), Safari and Firefox, a real phone.

**The voice light and privacy:** the microphone is opened only after the user switches it on, and only
when practising alone. Pitch is computed in the browser; nothing is recorded, stored or sent.

## Scan

Everything outside `eval/scan/` is 16 files, about +1040 lines. `eval/scan/` is a Python package with
its documentation.

### What it is

Two things:

1. **`eval/scan/`: an evaluation on real scores and the recognition that was built against it.** Real
   choir pieces as PDFs and phone photos with checked MusicXML. The scores are copyrighted and not in
   the repository; without them the tests that need them skip.
2. **An engine for the app's transcription worker, switched off.** `TRANSCRIPTION_ENGINE=pages` (the
   default) is today's path. `scaneval` starts the new recognition as a process of its own.

### How the recognition works

1. A free check rejects photos that are too small or blurred.
2. Every staff is straightened, and the page is cut into systems.
3. GPT-6.1 Terra reads one system at a time into a compact text format. Code turns that into MusicXML.
4. homr, an open-source reader, reads the same systems locally. Where the two disagree, a small model
   call looks at the image crop and decides.
5. Measure counts, keys, clefs and octaves are checked. What stays unsure is reported per measure
   and voice.
6. The output is the score **as sung**: repeats and verses written out, one line per voice.

### Measured

"Notes right" is 1 − (wrong pitch + wrong duration + missing + extra) / notes of the reference.

| Run | Pieces | Input | Notes right |
|---|---|---|---|
| Last complete run, 15 Dec, harness-v27 | 16 development pieces | PDF | 99.87 % of 28,806 |
| same | 15 development pieces | phone photo | 99.61 % of 27,554 (weakest piece 98.78 %) |
| Held-back pieces, 21 Dec, harness-v36 with the second look | 4 | PDF | 100 % of 4,737 |
| same | 2 | phone photo | 99.97 % of 3,641 |
| Pages rendered by the app, 22 Dec, harness-v37 | 3 development pieces, 4 inputs | PDF and photo | 5 errors in 2,898, the same number as with the engine's own rendering |

About 1.2 US cents per system, typically 14 to 15 cents per piece, up to about 40 for long ones. A
piece takes about 1 to 9 minutes.

**Read these figures with care:**

- The first two rows leave out one piece with two voices per staff (98.1 % as PDF, 81.0 % as photo).
- The rules were tuned on the development pieces. The held-back set is small and mostly easy.
- The current version, harness-v37, has had **no complete run**.
- The app's present path was never measured on these scores, so there is **no before/after
  comparison** with it.
- With app-rendered pages, 7 of 2,551 syllables were wrong, against none with the engine's own
  rendering. To be watched in the complete run.

### What changed in the app's code

| File | Change | Effect while switched off |
|---|---|---|
| `server/transcription-engine.server.ts`, `transcription-engine-worker.server.ts` | New. Starts the process with a short list of environment variables, limits its time, validates the report and the MusicXML. One lease per job, at most two attempts, one `provider_calls` row per run. | none |
| `server/env.server.ts`, `.env.example` | `TRANSCRIPTION_ENGINE`, `TRANSCRIPTION_ENGINE_TIMEOUT_MS`, `SCANEVAL_BIN` | default `pages` |
| `server/transcription.server.ts` | Job identity depends on the engine; concurrency counts distinct leases | the same result for page jobs, which hold one lease per page |
| `server/page-renderer.server.ts`, `page-render.mjs` | The longest edge is a parameter | still 3500 px |
| `server/assembly-worker.server.ts`, `validation-worker.mjs` | MusicXML validation can run off the main thread | not used |

### Not built yet

Order and details are in `docs/PLAN.md`, steps 5 to 8.

- The worker image contains neither Python nor homr, so **switching the engine on in today's image
  does not work**. The variable is for development until step 5.
- Unsure places are stored but not shown. They name printed measures and voices, while the app stores
  the version as sung; a mapping is needed first.
- The second look (`gpt-6.2-sol` re-reads only the unsure places, capped at an estimated 15 cents)
  exists in the engine but not in the app. It needs the work folder, which the worker deletes after
  each run.
- The app has no message yet for photos rejected in step 1.

## Singing

16 commits on top of the design branch, 16 files, +1654 / −17. **For cross-checking, not for merging
yet**: it depends on a service that runs only on the owner's computer.

### What it does

The Sound menu gets a third entry next to Piano and Voice: **Singing**. Each part is sung with its
lyrics by a trained voice, and plays through that part's own channel, so solo, mute, pan and the
printed dynamics work as before.

- The first time, a dialog names the expected time; then the voices arrive phrase by phrase.
- A recording plays only at exactly the tempo and key it was made for, and not in a rehearsal across
  devices. Everywhere else the existing "oo" stands in.
- Per piece, the user can choose the language, who sings which part, and how it sounds (breath,
  tension, tone and so on). This is stored on the device, not on the server.
- Percussion parts can play recorded beatbox hits. None are recorded yet, so the synthesized taps
  still play.

### How it is built

The app sends the played score to a **render service** and fetches audio back (`src/singing.ts`).
The service itself is not in this branch or in any pull request.

| Call | Purpose |
|---|---|
| `GET /v1/health`, `GET /v1/voices` | Is it there, and which voices does it offer |
| `POST /v1/jobs` | Start a job, or with `dryRun` only ask for the estimate and whether it is cached |
| `GET /v1/jobs`, `GET /v1/jobs/{id}` | Pending jobs; progress and the phrases finished so far (asked once a second) |
| `POST /v1/jobs/{id}/listen` | Where the listener is, so that place is sung first |
| `DELETE /v1/jobs/{id}` | Cancel |

The score goes out as notes in quarter beats with lyrics, repeats written out, swing applied and one
tempo. The default address is `http://127.0.0.1:8765`.

### What changes for everybody, even without the service

1. **The Content-Security-Policy allows `http://127.0.0.1:8765` and `http://localhost:8765`** in
   `connect-src`, in production too (`server/http.server.ts`). This is a security setting and needs
   your decision.
2. The menu entry is always visible. Without the service, choosing it shows "not available on this
   device" and nothing changes.
3. The service worker also stores the small, empty beatbox manifest, and opening the player menu
   prepares the score for the service even if Singing is never used.
4. `audioEngine.ts` gains about 180 lines. Existing paths are kept: percussion goes through a small
   wrapper that plays the same tap unless Singing is chosen, and a part with a recording skips its
   notes. Please check this against the rule "move, do not rewrite".

### Running it online

The render service on the owner's Mac is the development set-up. **The goal is singing that is made
online**, so that every singer hears it without installing anything. Nothing of this is built. This is
a proposal for discussion.

**Proposed shape: the same pattern as transcription.** The browser talks only to the app's own server.
The server checks membership and files a job in Postgres. A separate worker without a public address
renders it and puts the audio into the private bucket, and the app hands out short-lived links. Each
rendering is made once per ensemble, piece version, tempo, key and voice, and shared by all members.

- The app would no longer need the localhost exception in production.
- Today's service lacks what this needs: it has no sign-in, keeps its queue in memory and its results
  on the local disk, and renders one piece at a time.
- The app side changes little: it already asks for progress and plays phrase by phrase.

**Where the worker could run.** Example: a four-minute piece for five voices, each singing three
quarters of the time, so 15 minutes of singing.

| | Processor only, on Railway | Rented graphics card, billed by the second (Modal, RunPod and others) |
|---|---|---|
| Time for the example | about 9 minutes with 4 cores | not measured; the owner's Mac needs about 1 minute |
| Computing cost | about 2 to 3 US cents | about 1 to 4 US cents, if it is as fast as the Mac or three times slower |
| Fits today's set-up | yes, a third service next to web and worker | a second provider; we found no sign that Railway offers graphics cards |
| Work needed | container image | container image, and Nvidia support, which the renderer does not have yet |
| Cost while idle | none if the service sleeps; about 40 US dollars a month if 4 GB stay loaded | none, but the first request waits for the start |

How the figures were made: 4 processor cores in a cloud container took 19 seconds for 25 seconds of
singing at 20 steps; the present 10 steps halve one part of that, which gives about 0.6 seconds per
second sung. The Mac took 3.0 seconds for 50. Both were measured with an earlier model. The cost uses
list prices looked up on 2026-12-22 and assumes 4 GB of memory, which was not measured.

**What this suggests:** computing is cheap either way, so waiting time decides, not cost. A processor
worker on Railway is the simplest start if singing is prepared in advance, for example when a piece is
added. Singing on demand needs the graphics card. If the worker is one container that takes a job and
writes files, it can move from one to the other without a change in the app.

**What may cost more than computing:**

- **Data.** The example is about 105 MB as WAV, for one tempo and one key. Compressed it is roughly
  15 MB. Compression should come first.
- **Every new tempo or key is a new rendering.** Small tempo changes could be stretched in the browser
  instead. That is planned, not built.

**To settle before anything goes online:** a vocoder that may be used commercially, if the app ever
earns money; written consent of the singers, because their voice models would then lie on a rented
server; and how long renderings are kept.

**Suggested first step:** measure the current model in a container, once on 4 cores and once on a small
graphics card. That costs well under a dollar and replaces the estimates above.

### Not verified and not solved

- A hosted HTTPS app talking to a service on localhost was never tried, nor was a real phone.
- The playback profile has no scenario for sung voices.
- There is no authentication and no shared service yet; see "Running it online" above.
- The neural vocoder in use (OpenVPI NSF-HiFiGAN) is licensed CC BY-NC-SA 4.0: **non-commercial**,
  with attribution, which the app does not show yet. Rights and consent for the voices must be settled before anybody but the owner's
  own circle uses them. The owner will discuss this with you directly.
- Known weak spots in the sound: very fast syllables, and imported lyrics that mark every syllable as
  a word of its own.

## How it was checked

Checked on 2026-12-22 with `main` at `aa2c287` merged in, locally. **CI has not run yet.**

| Check | Design + scan | with singing |
|---|---|---|
| Typecheck, build, secret check, both design guards | pass | pass |
| `npm test` (Linux) | 666 of 666 | 690 of 690 |
| Transcription integration tests (Linux) | 56 of 56 | 56 of 56 |
| Domain integration tests | 59 of 59 | 59 of 59 |
| `eval:transcription -- --dry-run` | pass | pass |
| The 17 browser suites that CI runs (Chromium) | not run separately | 17 pass |

The upload sandbox needs Linux. On a Mac, some transcription tests and that browser suite fail with or
without these changes, so they were run in a Linux container.

**Playback profile** (`scripts/perf-playback.mjs`, CPU ×4, 12 s, median of three runs, sides measured in
turn on an Apple Silicon Mac):

| Scenario | | `main` | Design + scan | with singing |
|---|---|---|---|---|
| Dense piano roll | frames per second | 53.4 | 51.3 | 51.7 |
| | draw time, median | 5.5 ms | 6.3 ms | 6.3 ms |
| Same, sung "oo" | frames per second | 53.1 | 50.3 | 50.9 |
| Same, switching voices | frames per second | 47.3 | 45.3 | 45.2 |
| | slowest 1 % of frames | 117 ms | 133 ms | 133 ms |
| Dense sheet view | frames per second | 56.3 | 56.5 | 56.6 |

The new design costs about 2 frames per second in the piano roll and nothing measurable in the sheet
view. Singing adds nothing while it is not used; one of its twelve measurements had a single audio
stall of 59 ms, against about 5 ms in all others. The machine is fast, so a slow phone may feel the
difference more. The voice light and sung voices were not part of this profile.

Not run: migration and backup checks and the production images, because nothing here touches the
database, and the scan engine is not in the images yet.

## Questions for Daniel

**Design**

1. D50 takes back the visible voice numbers of D42. Is that all right for you?
2. D54 is a prototype. Should it be merged as it is, or wait for a test with real microphones?

**Scan**

3. May the production worker contain Python with OpenCV, music21 and homr (about 430 MB of models, CPU
   only)? A job runs for minutes with up to 8 model calls and 3 homr processes at once.
4. The engine gets pages rendered by the existing sandboxed renderer, never the upload itself. It runs
   outside the sandbox. Is that enough?
5. Is one lease and one cost row per job right for the usage report (AICAP-19)?
6. How long may the work folder with score images be kept, so that the second look is possible? Is a
   stronger second model acceptable, and where should its cap live?
7. Licences: homr is AGPL-3.0 with an additional permission for closed-source apps, its weights are
   CC BY-SA 4.0, and PyMuPDF is AGPL-3.0. No lawyer has looked at this. Who decides?

**Singing**

8. Should the Singing entry appear only when a service answers, or sit behind a switch?
9. Online, the app would not need localhost in the Content-Security-Policy. Should the exception be
   limited to development right away?
10. Singing is meant to run online. Does the proposed shape fit (job in Postgres, private worker,
    audio in the bucket)? Processor worker on Railway first, or a graphics card at a second provider?
11. Who may start a rendering, who pays for it, and how long is the audio kept?

More detail on the scan questions: `docs/PLAN.md`, "Open questions", "For Daniel".
