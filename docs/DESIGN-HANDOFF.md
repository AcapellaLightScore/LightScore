# Design chat: start here

Written 2026-12-22 by the singing chat, for a separate chat that works only on how LightScore looks and draws:
piano roll, staff view, print/PDF look, library, menus, themes, voice light. Update this file at the end of a
piece of work: what changed, what the owner decided, what is open.

## Read first
1. `AGENTS.md` (guardrails, binding), then `docs/agents/design-system.md`, `design-primitives.md`,
   `renderer-themes.md`, `playback-performance.md`.
2. `docs/adr/0004-shared-design-system.md`, D50 to D59, D61, D63, D64, D66 to D68, D70, D72, **D78**, D80 and D81: the owner's latest design decisions.
3. The design section of `docs/CHANGES-2026-12.md`: what changed and why, and what was tried and dropped.
   It is on another branch: `git show origin/design-scan:docs/CHANGES-2026-12.md`.
4. `docs/PLAN.md` is a long log: search it, do not read it whole.

## The owner's design language (details in D50 to D59, D61, D63, D64, D66 to D68, D70, D72 and D78)
- Voices by name and colour, no number badges. Structure only shows in the light (D78): the music shines from behind the paper, one warm
  desk lamp from above a screen, everything one works with stands smooth in the even house light. One light direction: from above.
- Only the voices' light, the reading-line lamp and the live dot glow; everything else reflects the lamp.
- The repertoire is a table (D67): linen is only the ground there, paper is only music, one booklet at a time is lit.
- Menus are the same card as the sheets, its upper edge in the light (D78); roll and sheet lie in a window cut into thick card.
- The edges of the areas make it real (owner, D56): cut by hand, a little uneven, rounded; the wall toward the lamp
  lit, the others dark with a soft shadow. Relief comes from `src/relief.ts`, never from hand-made box-shadows.
- One look, dark (night paper). No light mode: parchment was given up on 22 Dec (D55), don't design for it.
- Tried and dropped: hairline lips at controls, a stronger letterpress on type (looks blurred), voice colour on the
  walls of the slots, much calmer light in the notes (the owner wants it nearly white), grained edges on floating sheets, printing the
  sounding stretch every frame, a blurred inner light on the ruler (the last two for the frame rate).
- Not verified: Safari, Firefox, a real phone, the voice light with a real microphone.

## Branches
- Since 25 Dec 2026 each chat has a branch of its own, for design **`arbeit-design`**; finished work goes on to `gesang`, the common
  state that the owner's desktop icon "LightScore Gesang" pulls and starts (app on http://localhost:3000). How: `docs/agents/parallel-chats.md`.
- The scan engine is off by default (`TRANSCRIPTION_ENGINE=pages`).
- Leave alone: `design-scan` and `singing-draft` (heads of the pull requests open with Daniel), `unsere-version`,
  `scan` (scan chat's own), `stimme-training` (voice model and render service). Never touch Emanorick/AI-Capella.
  No pull requests unless the owner asks.

## Who does what
- Design chat: `src/pianoRoll.ts`, `staffView.ts`, `paper.ts`, `printMaterial.ts`, `theme.ts`, `artwork.ts`,
  `title*.ts`, `library.ts`, `exportPdf.ts` (look), recipes, tokens and stylesheets, `docs/agents/design-*`.
- Singing chat: `src/singing.ts`, `singing-setup.ts`, `audioEngine.ts`, and everything on `stimme-training`.
- Shared, so keep changes small: `src/main.ts`, `src/i18n.ts`, `docs/PLAN.md`, `package.json`.
- If one needs something from the other, write it under "Open" below and tell the owner.

## Before each push
`npm test`, `npm run check:design-tokens`, `npx tsc --noEmit -p .`. After changes to the roll, the sheet or the
render loop, also `scripts/perf-playback.mjs` before and after. Look at the result in the browser (Playwright)
in night paper, wide and phone size, and show the owner screenshots before larger changes.

## Working with the owner
German, casual "du", short answers without jargon. Not at home in the terminal: the desktop icon is the way to
see a change, otherwise one command per block. Design questions with pictures, not descriptions.

## Open
- The sung word is not coloured while it sounds (needs a design-system extension).
- Imported lyrics without hyphens ("re gar ded"): fixed at import, not in the drawing; see PLAN.md, "Open".
- The menu "Stimmen und Klang" (`openSingingSetup` in `src/main.ts`) has not had a design pass.
- Playback judder (22 Dec), two causes: the picture's clock jumped (`src/pictureClock.ts`, called from `visualBeat`
  in `audioEngine.ts`; singing chat: only the picture reads it), and steps were rounded to whole pixels (`moving` in
  both views). Owner: "clearly better". Not covered: playing together, on the raw audio clock.
- Roll, wide window: the second slice of each stretch painted ahead takes about 30 ms (measured without a GPU).
- Notes went dark abruptly (owner): their light now fades over 0.6 beats, `--ds-score-note-release`. Owner's check pending.
- Owner, 23 Dec: strong hitch about once a bar on the Mac after the fade. Not reproduced here (drawing costs the same as
  before). Fixed one possible cause, the picture's clock following single odd readings; waiting for the `?fps=1` numbers. After it: still a slight stutter.
- D56 (23 Dec) is built; the owner's look at the real app is pending. Chromium only: border images, masks and the
  windows are not checked in Safari; the cover over a password manager's own colour (`:autofill`) only by imitation.
- The browser checks follow D55 and D56 since 24 Dec (`browser-design.mjs`, `browser-design-system.mjs`). One measured weakness:
  a switch that is on shows its ivory disc on gold at about 1.6:1, below the 3:1 asked for before. The check now asks for 3:1
  between the floors on and off instead; the owner may still want the disc set off more clearly.
- D57 (scan progress as growing lines) gets real progress from the scan engine since 24 Dec (`TRANSCRIPTION_ENGINE=scaneval`):
  `read` on a job is the share of systems read, the model's reading and the second reader's counting alike; `growthOf` uses it
  as `found`: each step is a stretch drawn as light, and nothing is firm (paint) before someone takes the scan over (D88). Before the first system is read (finding the
  systems, one model call) the lines only search. With all pages read at once the card says "Alle n Seiten werden gelesen".
- Checking a scan: decided as D60 and built (24 Dec). Next there: settling a place (choice, small edits), then the lines on the
  scan's card that waver until it is checked (owner's wish, not built).
- D58 (the light breathes with the dynamics): the owner likes the surface; since 24 Dec the
  lamp stays constant and only the notes' own light varies, voice by voice. Owner's look at that is pending.
- Sound, for the singing chat to know (owner agreed, 24 Dec): `dynamics.ts` ignored a hairpin that ends right on a printed
  dynamic (most do): the level stayed put and jumped at its end. It now glides, for the light and the sound alike.
- D67 (repertoire as booklets or index): approved as pictures and built on 24 Dec; the owner's look at the real app is pending.
  Not built yet: adding a missing composer when renaming a piece (`music_pieces` has no field for it; needs a migration).
- D68 and D72 (a booklet opens into the player, `src/opening.ts` and `src/booklet3d.ts`, check: `scripts/browser-opening.mjs`): the
  way it opens was approved on 25 Dec, for the booklets only, never from the index; its look in 3D (D72) awaits the owner's eye.
  Not checked: Safari, a real phone, a real graphics card (here everything is drawn in software). Tempo: `OPEN_MS`, `LIFT_MS`;
  when each leaf turns and how far it bends: `SHEETS`; the light: `lit` and `through` in the shader.
- D70 (the keyboard stands at the left of the roll, `src/pianoKeys.ts`, check: `scripts/browser-keys.mjs`): built on 25 Dec as the
  owner described it. The keys stay still while the music plays (owner, 25 Dec).
- D74 (straight into the repertoire; pages come as a whole): built on 25 Dec, the owner's look is pending. Not checked: Safari
  (the soft change of page needs 18.2) and the scripts that need a database (`browser-phase2b`, `-sync`, `-sync-acceptance`,
  `-auth-p4a-flows`, `-phase5a`, `-final-offline`, `-design`, `-transcription`), which were adapted to the new start but not run.
- D75 (the new mark; one look for buttons, trays, switches, fields and cards in every window and in the check view): built on 25 Dec, the
  owner's look is pending. This settles the scan note's request about `scan-key`, `scan-quiet` and the arrows; new buttons there: pick
  `segment` inside a tray for "one of a few", `scan-key` for everything one presses. The voices sheet (menu "Stimmen und Klang") was
  left as it is, the owner wants to rework it. A phone that has the app on its home screen shows the new symbol only once it is added again.
- D78 (light as in a concert hall: notes, one light from above, desk lamp, house light): built on 26 Dec after the owner agreed to the
  concept and its three questions (dark while playing, "Add" without ivory, M and S flat while off). The owner has not yet seen it in the app;
  not tried on Safari or a real phone. Decided (owner, 26 Dec): the house light comes back 4.5 s after a pause (`REST` in `src/houseLight.ts`).
  Decided (owner, 29 Dec, after seeing it dimmed): the ivory Play button stays fully bright while music plays.
- D79 (light and fibre fade together, the fibre never ends): built on 26 Dec because the owner found the edge of the light in the menus
  too hard and the faces too plain; made a touch quieter on 27 Dec as asked. How quiet the rest is: `--ds-house-veil` and the veils beside it.
- D84 (29 Dec): switches slide and can be pulled; piano | singing halfway = both. This touched `src/audioEngine.ts` (Sound `'both'`), the
  singing chat's file; D86 then made the change to singing instant and
  changed `src/singing.ts` and the laying of phrases too: the singing chat should read D86 before its next merge.
  `scripts/browser-playback-schedule.mjs` has failed since the full grand piano (356 sources for 330 notes), not since this.
- The staves' height by hand (29 Dec, asked for by the owner): Cmd or Alt + pinch or wheel in both views; see `docs/CLIENT.md`,
  "Height by hand". Not yet tried on a real trackpad or phone.
- Tuplets in the sheet view (29 Dec, the owner: "32stel noten werden noch merkwürdig dargestellt"; they were triplets of eighths,
  cut into sixteenths and tied thirty-seconds): engraved with their real values, number and bracket; see `docs/CLIENT.md`, "Tuplets".
- D80 (roll to staves: the notes themselves move): built on 27 Dec, chosen by the owner from three moving drafts; answers their question
  about zoom (25 % to 300 % in both views). A slower one (D81) was taken back for now after
  feedback from people: function before magic. Not seen on Safari or a real phone yet.
- D76 (minus and plus of key and tempo stand still; checking a scan on a phone held sideways): built on 25 Dec, tried here at 667x375,
  844x390 and 932x430 only; the room beside the notch is computed, not seen on a device.
- Decided, not open (owner, 24 Dec): the list of running scans in the library ("In Arbeit") stays wider than the song cards.

## Kept for later
- **The slow change between roll and staves** (owner, 27 Dec: "wirklich schön", but function first for now): each length becomes a thread,
  the voices part, 2.7 s. Commit acc57ab, described in D81. Perhaps for a place where nobody waits: the website, the tour, a first visit.
- **In memory of Mary Hallock-Greenewalt** (owner, 24 Dec: leave it out of the app for now, but remember it, also for the
  website). It stood at the foot of the library for a day (commit 1170abd) and was taken out again. Wording:
  - DE: „Im Andenken an Mary Hallock-Greenewalt, die 1919 zur Mondscheinsonate eine „Light Score“ schrieb.“
  - EN: "In memory of Mary Hallock-Greenewalt, who in 1919 wrote a “Light Score” for the Moonlight Sonata."
  - Checked: 1871 to 1950; the light score for the first movement of the Moonlight Sonata is copyright 1919 (Library of
    Congress, blogs.loc.gov/music/2019/05/mary-hallock-greenewalt-rembrandt-of-the-piano/); US patent 1,385,944, "Notation
    for indicating lighting effects", 26 July 1921. Birthplace: sources differ (Beirut or Bhamdoun).
  - Don't write "the first": that is her own claim, and Scriabin's Prometheus was printed with a light part in 1911.
