# 0004: Shared design system with one CSS-variable source

Status: accepted for AICAP-28, including the applied AICAP-28 foundation and component decisions below.

## Context

Production has independently authored CSS, canvas palettes, fonts and scoped admin/auth/
transcription values. CSS import order differs between the SSR root and lazy client, and
three appearance bootstraps can disagree. The owner wants Tailwind and reusable components
with one theme source, with explicit owner decisions governing normalization of the foundation families.

## Decision

Pin Tailwind and `@tailwindcss/vite` to 4.3.5. Use prefix `tw:` to avoid legacy class
collisions and omit global Preflight. The single eager `src/design-system/app.css` orders
fonts, tokens and named native/component residue behind layers: theme, fonts, tokens, native,
components, utilities. The legacy layer and its five stylesheets are removed. SSR and the offline shell link the generated CSS before startup;
the existing finalized service-worker manifest continues to cover CSS and fonts.

`tokens.css` owns primitives, complete semantic mappings for all retained themes, type
presets, breakpoint definitions and the inline Tailwind adapter.
Reset the default Tailwind token namespaces; utilities expose semantic names. Retain role APIs, but collapse decided accent, paper and gold aliases into their shared families. The guard baseline is zero and cannot grow.

A self-contained JavaScript resolver is used by pre-paint SSR, offline startup, and the
client controller. Inject the same raw source rather than serializing compiled functions.
Imports are SSR-safe; the client accessor returns immutable revisioned snapshots of
concrete colors, fonts, spectrum, material and print inputs. Components depend on pure typed
recipes through React/DOM adapters; renderers depend on the accessor, never Tailwind or UI
components. Renderer subscriptions and caches follow snapshot revisions without changing playback state.

An AST-based token guard rejects raw colors/fonts, palette/arbitrary aesthetic utilities,
scoped control selectors, forbidden recipe imports and raw component CSS dimensions/durations.
Any non-empty baseline fails; migration switches cannot revive it. Structural exceptions name
non-theme data and explain their scope in code. The operating guide records the AST limits.

## Consequences and open decisions

Adding a theme requires one varying-role mapping block and one `themeRegistry` entry;
shared roles are authored once on `:root`, and the registry derives types, aliases and switching.
There are no legacy theme attributes or alias block. Revival remains an orthogonal token
preset. Shell utilities preserve behavior hooks; named CSS residue covers native parts,
canvas sizing/compositor hooks, global inheritance, keyframes and typed ink interpolation.
Element-local artwork inputs remain at consumers because root custom-property expressions
resolve at the root rather than at their eventual use site.

Material utilities retain distinct paper/waves and light-material recipes through CSS style
queries of `material-family` and `color-scheme` roles. This preserves current compound effects
and voice-local values without selecting a theme ID in component code. Each new theme defines
those strategy roles in its block. Device verification must include these style queries;
Tailwind's compiler floor alone is not evidence of their support.

Browser-installed SVG/manifest values are generated from default-theme roles at the Vite
boundary. Their source templates contain no parallel palette. Fixed raster artwork remains
asset data. The test-only fourth theme exercises screens/renderers with a new block and one
registry entry; no extra theme ships.

D19 adopts Safari 16.4+, Chrome 111+ and Firefox 128+
([official compatibility documentation](https://tailwindcss.com/docs/compatibility)). Inventorying
actual choir devices and checking floor-version material/style-query behavior remain rollout
requirements; the development Chromium checks do not prove them.

## Owner foundation decisions

D01/D02/D07 replace independent admin/transcription/offline palette entries with the main
application's accent, paper-layer and gold-ink families. Existing main values win over admin
colors, which were never designed. Intentional sunken/raised/overlay paper shades and material
occlusion, transmission and lighting remain separate. Gold marks use quiet shared ink stops;
branding can use the bright stop. D22 merges A01 to `#795315` and A02 to `#e8d8b6`.

D03 uses antique brand/piece titles and modern Atkinson instructional/body/control/lyric text.
D04 supports two main themes and the current title; legacy Velvet/title/ribbon/paper/Bodoni/gel
looks survive only as named experimental presets. Keeping legacy URLs avoids breaking device
preferences while making their support status explicit. (Only the paper kinds are left: D63, D64.)

D05 B chooses rehearsal stability over immediate appearance feedback. All explicit, OS and
cross-tab theme requests, type/title requests and paper choices queue throughout the player,
including pause/stop; repertoire or landing entry applies them, including membership-loss exits. Last request per category wins.
Renderers remain revision-aware so queued choices paint correctly at that boundary. Audio,
score parsing, timing and session protocol are untouched.

D18 retains immutable dark-on-white print roles and bundled engraving fonts. D20 strengthens
normal text to ≥4.5:1 and focus/control accent to ≥3:1; main secondary ink replaces faint muted
ink, and status inks are darkened where the sunken Parchment layer requires it. The contrast
contract covers flat layers; rendered texture/compositing also needs browser evidence.

See [the operating guide](../agents/design-system.md) for role additions, boundaries,
retained parity variants, guard exceptions and verification limitations.


## Additional applied owner decisions

**D06.** Administration uses the same LightScore paper, accent, typography and shared controls in a deliberately compact work layout. Its former independent palette is retired; D49 confirms routed user, ensemble and piece detail pages.

**D12 B.** Settings, prompts and small-screen main menus use centered native dialogs with safe viewport margins and a shared fade; transcription score review alone remains full-screen. Historical Sheet names are centered compatibility aliases; drag handles and swipe/slide behavior are retired. D48 makes small desktop main menus the explicit anchored exception.

**D13 B.** Compact member and transcription-job row menus remain anchored popovers at every width, including phones. Shared placement bounds their geometry and keeps long menus internally scrollable; small main menus follow D48; forms and panels retain D12 centering.

**D16.** People and membership tables use labeled records below the account breakpoint. Comparison and metric tables retain contained horizontal scrolling, while administration navigation scrolls horizontally. D49 confirms routed detail pages with member search.

**D23.** The tablet library uses fixed 280px comfortable card columns between the compact and transport breakpoints, showing fewer, wider covers instead of squeezing extra columns. Below the compact breakpoint the existing single-column phone records remain.

**D48 B.** All small menus opened through `openLibraryMenu` follow D48: library/player main menus, mode badge, ensemble picker, song-card and voice-row ⋯ menus, sections, and settings submenus. At the `transport` breakpoint (1200px) or above, with a fine primary pointer and hover, `menuPresentation()` chooses the typed `anchored` dialog recipe through `createMenuOverlay()`. Other widths/input use the centered dialog with backdrop; anchored backdrops are transparent. Native dialog/menu roles, Escape/outside dismissal and focus trapping remain. D24 fixes presentation and DOM identity for each opening; rotation only re-bounds it, and the next open adapts. If refresh removes or hides the anchor, placement retains its last valid rectangle and focus stays in the menu; dismissal restores the opener or the first available control in its nearest surviving containing region. Forms, tempo/bar controls and real panels stay centered (D12). Member/transcription-job disclosure menus retain D13 popovers at every width.

**D49 B.** User, ensemble and piece details remain routed pages with direct links and Back navigation. Detail member tables reuse the shared admin toolbar, EN/DE search labels, filtered-empty state and Clear filters. Search uses the same 250ms-debounced, server-paginated memberships endpoint and combined email/name/ensemble matching as lists; no full cursor crawl or client cache. Search, sort, filters and page-size changes reset page/cursor before the new render commits. Page indices clamp to available cursors; deleting the final row of the final page retreats before displaying an empty state.

**D24.** An open menu retains its chosen presentation and DOM identity through rotation. Shared viewport handling re-bounds and scrolls its contents; presentation is chosen again only for a later opening.

**D25.** At narrow panel widths, score review switches between score and original with one toggle above the panes. Wide layouts retain the side-by-side comparison switch; narrow layouts show only the selected pane and keep the return control reachable.

**D26 interim.** Until room permissions are designed separately, the EN/DE introduction describes the current Together behavior: everyone controls shared playback on every device; volume, mute and solo remain personal. It promises no missing “take the lead” command and introduces no new session permissions.

**D42 A (D21 approved).** Voices 9–16 use the approved theme-specific extension in `tokens.css`; `spectrum` retains eight entries for unchanged ≤8 spacing and `extendedSpectrum` exposes sixteen. Larger counts keep the existing fallback. Neutral number badges retain complete names in rows/chips and the always-available score key; pinned staff names and sufficiently wide roll notes carry the same number. Overview first-event callouts avoid collisions, deferring crowded/unison identities to the keyboard-accessible key with solo/inspect. Piece defaults store the mapping by part ID (`formatDefaults.voiceNumbers`), allocated from import order before display filtering; rename, reorder, removal/restoration and split allocation preserve identity. Existing imported pieces initialize their mapping on the next editable online opening; read-only/offline openings derive the same initial import order until persisted. Renderers and DOM pigments still follow live snapshot revisions (appearance requests remain held through rehearsal under D05).

**D43 A, obsolete since D55.** Keep Parchment voice 4 at `#5A8A2A`. The proposed `#527E26` may only be applied after the owner reviews real 8-voice roll/staff/mixer comparisons at 1440×900 and 390×844 plus linear-light Machado protanopia/deuteranopia/tritanopia simulations. Comparison evidence is retained outside git in the owner-decision implementation report. PDFs remain dark-on-white and do not consume voice pigments.

**D44 A.** Every account-deletion request verifies the confirmation password, including fresh sessions. Existing inline wrong-password handling, confirmation checks and password failure budget remain.

**D45 B.** Library cards retain complete wrapping titles. Cards stretch to their row height and their flex bodies place metadata at the bottom. D23's fixed 280px tablet width and phone records remain.

**D46 A.** Keep the existing 2× canvas backing resolution cap for playback performance; no renderer resolution change.

**D47 B.** The library menu title is “Settings” / “Einstellungen”; language remains one setting within it.

**D50 (owner, supersedes D42's visible numbers).** Voices are known by name and colour again, as in the prototype: no number badges in voice rows, chips, the mixer, staff labels, roll notes or overview callouts, and no separate voice key. `formatDefaults.voiceNumbers` is still stored; it keeps the colours of voices 9–16 stable through rename, reorder and removal. On wide screens worked with a mouse alone (the `desk` variant, the complement of `touch`) a voice row is one line again: light, name, M, S, ⋯ (`voice-compact` / `voice-actions` columns, 14px · 1fr · 34px · 34px · 28px). Touch devices and widths ≤900px keep the two-line rows with 44px targets.

**D51 (owner).** Druck & Papier: the paper families print their type, solids, fields and library cards as material under one lamp. Ink is worn and pressed, solids have pinholes in a bed, cards are deckle-edged sheets, gold is foil with a moving sheen, covers are gouache on night paper, and the sheet view's music is printed into the paper. All values are theme tokens (`--ds-print-*`); velvet is unchanged. Live inputs come from `printMaterial.ts`, recipes from `recipes/print.ts`.

**D52 (owner, amends D03).** The library heading names the ensemble and is a named title: Baltimore Title in capitals with heading tracking, as in the prototype; the ensemble switch inherits its case and tracking. Instructional headings remain Atkinson.

**D53 (owner).** Light and paper: only the voices' light, the reading-line lamp and the live dot glow; paper, ink, gold and embossing reflect the one lamp. Floating sheets are thin paper that lets only glows shimmer through; controls on the card are blind-embossed; gold is stamped in; the roll and the sheet lie recessed in a box.

**D54 (owner, prototype).** The voice light: practising alone, the microphone draws the singer's own pitch on the roll as a light in front of the paper -- a bead at the reading line, an afterglow that settles into a thin line in the voice's colour, notes sung in tune lit from the front. Theme roles `score-voice-light-*`; no calibration (the music's clock and the reported latencies).

**D55 (owner).** One look, dark: parchment, the light theme, is given up. It didn't fit the aesthetic, no light mode is needed, and every design change had to be carried over to it. Devices that had chosen it, or that follow a light OS, show night paper. The light-only styles and drawing branches are removed rather than kept unused; the history has them.

**D56 (owner, amends D51 and D53).** Thick card. Slots, controls, switches, windows and the edges of the areas are real relief: a height lit by the one lamp, worked out once per theme and used as pictures. The owner chose deep slots with a paper-coloured wall, a barely less white light, embossed controls with a cast shadow, ivory for Play, the filled button and the slider, song cards with a window, and piano keys; asked for a rougher, darker paper and rounder, softer edges on the cards; and named the edges of the areas as what makes it real. Type stays as it was. Velvet is unchanged. The owner then had the edges of "read sheet music" and of sign-in aligned with it: windows are the same card, tiles and ordinary buttons embossed, and on paper the writing line of D09 is a hollow to write in.

**D57 (owner, 24 Dec).** A scan's progress is voice lines growing through a window in its card: read pages are paint, the part
being read is light that feels its way on, and a finished scan shows the piece's own lines. It replaces the segmented bar;
pages stay as small marks. The lines may search ahead but never set ahead of what is really read.

**D58 (owner, 24 Dec).** The light breathes with the dynamics, each voice by itself: in the piano roll soft notes glimmer and
loud ones shine, while the lamp behind them always stays the same. The surface away from the lamp follows very gently. It reads the curve the sound follows, so eye and ear
agree. The surface is a veil whose opacity changes (the compositor's work), not another fill of the canvas per frame.

**D59 (owner, 24 Dec, amends D51).** A song's card is one piece of thick card: outline, light and shadow come from one relief.
The second sheet underneath is gone. Rule for every edge: one shape draws it, not several that nearly agree.

**D60 (owner, 24 Dec, amends D25).** Checking a scan is calm and practical. The score and the original stand beside each
other from the start where there is room, and the original moves along with the score. Uncertain places are only tinted, the
same place on both sides; no sign is drawn into the notes. The original is shown as its own printed signs in light on the dark
ground; "As photographed" shows the photo itself. While listening, a soft white bar runs through the score and the notes under it
turn white, never the voices' colours. In the original the measure being played comes forward: its real printed signs, cut along its
slanted barlines and curved staves, without a frame. The notes are not offered as a file, and there is no technical report:
what it said that helps is written in plain sentences.

**D61 (owner, 24 Dec).** Voices on one pitch share one hole in the roll, and their colours run softly into each other, the higher voice on
top; holes are never cut into holes, and no lines are drawn in one (a first draft with ribs of paper between panes looked restless).
Their words: one if they are the same, otherwise above and below the hole. A word that lights up is one that was printed.

**D62 (owner, 24 Dec, amends D60).** Checking a scan is optional: a finished scan can be taken over from its card at once, "Compare" is
the quiet button beside it, and the words never ask for checking. The scan stays: "Compare with the original" in the song's menu
leads back to it. The comparison is laid out line by line, so that nothing has to be searched for: every printed system is laid straight (the
photo's own colours, only the bends of the paper taken out) with our notes at the same scale, every measure as wide and every note
where it is printed. Three views: beside each other (from the start), one below the other (from the start on a narrow screen), and a
close-up of one measure, which stepping to an uncertain place opens by itself. One colour per printed staff, the voices' own; it
marks which line is which and says nothing about right or wrong. Uncertain places are framed with a dashed line on both sides.
Nothing stands between original and notes: all controls are at the side, below on a phone. Scans without this data keep the
earlier view, with the original always as photographed; the version drawn in light is gone.

**D63 (owner, 24 Dec, amends D04 and D55).** Velvet is removed; night paper is the only look. Its tokens, the wave
backdrop and all drawing for a ground that is not paper went with it; a device that kept it shows night paper.

**D64 (owner, 24 Dec, amends D04 and D63).** The other earlier variants are removed as well: the earlier title screen and its line
draft, the title drafts "Die erste Zeile" and "Die Bühne", the gel roll and the Bodoni type. What a device or a link still asks
for of them is ignored. The paper kinds in the menu stay.

**D65 (24 Dec, adds to D62).** The owner asked for single places to be settled and changed, without a full notation editor; the details
below were chosen while building. All of it stays optional. A press on a note, on our side or in the original, picks it; the controls
stand in the same column as the others, below on a phone. A place that is settled loses its dashed line. A second reading is offered
in plain words ("First", "Second"), only where there is one, and never as a judgement. What was changed carries no mark of its own:
the notes are simply the ones that count. Corrections are kept by themselves; the song they came from changes only on "Update the song".

**D66 (owner, 24 Dec, adds to D62 and D65).** Owner on the clickable draft: "Ansonsten großartig, würde ich so einbauen", with these
points added. Two levels: the overview (all lines, original and notes beside each other) and one voice as a band, the photo above our
notes. "Back to the overview" stands at the head of the band, always at the same place. What one presses is what one changes: a note
is dragged or moved with the arrows, a bow is pulled at its ends, a syllable is written where it stands (double press), with MuseScore's
keys: a hyphen, a space and an underscore each go on to the next note. Every change is said in words ("C is now D") and asks for one
clear answer, "Take it like this", with "Take back" beside it. A measure that does not add up can not be accepted and is not kept; the
panel says what is missing or too much and offers the ways out ("Put a note in"). A note that was not read is put in beside a
neighbour. Uncertain places are a row of strokes that fill; once all are seen, "Take over" is the one large button. Taking over
earlier stays possible at any time: looking is optional. A voice is turned off where its name stands; in the band one hears that voice
or all. Our choice, not the owner's words: the names of the buttons, and that accepting a change in an uncertain place settles it.

**D67 (owner, 24 Dec, replaces D59 and the song cards of D45 B, D51 and D56).** The repertoire is a table with music on it. The
ground is linen, only here; paper is only music. Every piece is a booklet in the shape of a printed choral edition: composer,
title, the voices' lines through the whole piece, and what it is written for. The fold is on the left, the sheets behind the cover
stand for its length. The window, the thick frame and the dots are gone. Only one booklet is lit: the one in hand, else the last
one opened. Beside the booklets stands a printed index (one row a piece, with the same lines as a strip); a switch chooses, each
device remembers, a phone begins with the index. Its numbers are the lead's order; "Title" and "By" sort it for oneself. The two
buttons for adding became one that asks. Covers in ivory were tried and dropped: the owner stays with night paper.

**D68 (asked for by the owner, 24 and 25 Dec, adds to D67).** A booklet opens into the player, and what lies behind its cover is the
player itself. The cover keeps the lines; the first version ran them on across empty pages and faded into the player, which the owner
found "sketchy": two different pictures of one piece at once. So nothing fades here. The booklet is taken in hand, waits there until the
piece is read, and only then opens: on a wide screen the player is a double page, on an upright one a single page, and it grows until
it is the screen. "Repertoire" closes it again, wherever in the piece one is and in either view. The movement is to say where one is
going and to fill the wait with something true, not to be watched: about a second, on the device that opened it only. The index is a
list, and nobody expects a list to open like a book (owner): from there a piece simply comes. So it does for someone who asked for
less motion.

**D70 (owner, 25 Dec, adds to D56).** The keyboard stays. It stands at the left edge of the roll as a layer of its own, between the
voices and the music, and the notes disappear beneath it: one always sees which row is which tone. A key that is touched goes down
and sounds at once, and sliding on plays the next one. Nothing moves there by itself: keys that also go down with the music were
shown to the owner, who chose the still ones.

**D71 (owner, 25 Dec, amends D66).** Listening while a scan is compared. A press on a voice's name gives that voice alone, another name
changes over, the same name again (or "All") brings everyone back; no choosing of several ("Machen wir es da nicht zu kompliziert").
The sentence that explained this is gone. The bar below is one row in which nothing moves its place: play and pause, the
measure, a line through the whole piece to go to a measure, the metronome, and the tempo as a slider (40 to 120 percent) in place
of "Slowly". Pausing leaves a mark where it stopped and goes on from there. One voice large has no line through the piece: it plays from
the measure one looks at. On a phone the tempo unfolds from its value. All of it is made of what the app's player already has.

**D72 (owner, 25 Dec, replaces how D68 looked, not what it says).** The first booklet that opened was a flat board on a hinge: "very
2D, early 2000s, flimsy". It is a thing in space now. Paper has a thickness, the cover and three leaves bend as they turn, each in its
own time; one lamp from the upper left lights them, shines warm through a leaf that stands before it, and lets them throw soft shadow
on each other, on the page and on the linen. One comes closer to the booklet instead of the booklet being stretched to the screen, so
the page keeps its shape and has a margin around the player, as a printed page has. What lies on the pages is still the player itself.
It is drawn with a small model of our own: a library such as three.js would bring much more to load and could not show the living page
either. Where a device is too slow for it, or has no graphics card, the piece simply comes.

**D73 (owner, 25 Dec, amends D62, D66 and D71).** The comparison, after the owner tried it. One below the other, every system lies on a
sheet of its own ("das ist ein Blatt, das ist ein Blatt"), because photo and notes alternate there over a whole screen and one could
not see where a system ends; the sheet says its page where a scan has several. The side is a card, a step lighter than the ground and with
a shadow, so that it does not lie on the same level as the music. Back at a measure that was changed, it says what was read there, in words
("F statt Es") and as notes; at a place that was looked at and left, why it was in question. The list of changes says the same.

**D74 (owner, 25 Dec, amends D64).** From signing in one comes straight into the repertoire. The title screen that asked for the
ensemble and for "alone" or "together" is gone: most people are in one ensemble, and both can be changed at the head of the
repertoire. A start after a while away is alone (nobody joins a rehearsal by opening the app); within half an hour, or after a
switch, it goes on as it was. Only who is in no ensemble yet still sees a page of its own, which says how one gets into one.
And no page shows itself half made any more: the old fibre ground, stand-in letters and the other language were to be seen for a
moment while the sign-in page loaded. Now there is an even dark ground, and once paper, letters and name are there the light goes
on. The app comes the same way, with its pieces already lying there; if it takes longer, five voices breathe in the middle.

**D75 (owner, 25 Dec, amends D74, D56 and D73).** The app's mark is what one waits with, instead of five voices, and it is drawn anew:
the same four voices that open like a singing mouth and meet again, but each in one swing of the pen, the lower two the upper two
turned round, their ends fine and running into light. While the app takes its time the mouth opens and closes slowly. The header, the
waiting picture and the symbols on a phone's home screen are made of one drawing.
And one kind of thing looks one way, in every window and while a scan is checked. What one presses stands out of the card. One of a few
to choose from lies in a dark tray, the chosen one a slide standing in it (tempo steps, languages, views, "only S" and "all"). What is
switched on or off is the ivory disc in its groove, at the right end of its line, gold when it is on. Where one writes is a hollow. A box
to tick is a small hollow with a gold tick, or one in the voice's colour. A note's length or sign that applies is pressed in, in gold.
The side of the check view and its sheets are the same paper card as everything else, and photo and notes lie in a window cut into it,
as the music does in the player; on a phone the window runs past both sides (owner: "Fenster einlassen").

**D76 (owner, 25 Dec).** Whoever changes key or tempo several times in a row presses the same spot: minus and plus stand still, because
the field between them always has the room of the longest reading. And a phone held sideways shows the notes while a scan is checked:
notes and player on the left, what is asked on the right over the whole height. That goes for every phone, also the large ones that are
wider than the breakpoint for large screens.

**D77 (owner, 25 Dec, amends D66 and D73).** Correcting a scan, after the owner went through a whole piece. Our notes show a sign only
where the print needs one: a barline ends every sign before it, so the reminders and the broken second beams that the library behind
the reading writes into its file are drawn anew from the pitches (the file itself stays as it is). Notes keep a least distance, and a
bow stands away from the stems. A sign that is pressed once more is taken away. Thirty-seconds are among the lengths. Several notes are picked with a frame, with
Shift, or by asking for the other end (the way for a finger), and go up, down, by octaves, to another length, to rests or away
together, as one change. The card has one order in every state: which place this is and the arrows to the one before and after it, also
back to one already looked at; what is asked or what one can do; and at the foot, always in view, the one thing to press when one is
through ("Fertig", "So übernehmen", "Ja, stimmt so"). With a note in hand only the arrows from note to note are shown.

**D78 (owner, 26 Dec, amends D51, D53, D56, D58, D67 and D70).** Structure only shows in the light. The owner found the app beautiful
but restless: no clear source of light, everything about equally bright, the grain and the edges speaking everywhere at once. The law
that came out of it: paper, edges and shadows may be as real as they like, but they are seen only where light falls, and light falls only
where attention belongs. It is the owner's own rule turned into light: "Reibung an den Stellen, wo Bewusstsein sein soll, und
Reibungslosigkeit dort, wo Handlung ermöglicht werden soll."
There are three lights, as in a concert hall. *The music* shines from behind the paper; it alone has colour, and its lamp is always the
same. *The desk lamp* is one warm light a screen, from above, on what comes next: there one sees fibres, edges and long shadows. *The
house light* is even and quiet, for everything one works with: smooth faces, clear type, one edge, one short shadow downward. It goes
down while music plays and comes back slowly after some seconds of rest. Ivory is kept for the one most important thing on a screen.
What one does answers at once and never waits for light; a slow moment can always be cut short.
- *The notes.* The wall and shadow of a slot lie inside the note; at the depth D56 gave them they took nearly half of a small note, and
  what was left looked thin and restless. They are shallow now, the notes have their height back, and the light is nearly white again.
- *One light, from above.* Every relief, shadow, bevel and highlight had its lamp at the upper left; it stands straight above now, as the
  eye expects it. Only the turning booklet keeps a side component, because a bending page needs one. A control has one edge and one short
  shadow downward, half as deep as before.
- *Smooth where one works.* The header, the voices, the transport, the cards and the index are an even ground (`--ds-house-ground`)
  without fibre. A sheet laid over the page shows its fibre along its upper edge, where the light grazes it, and is smooth where one
  reads and sets things; floating menus are the same card and opaque (before: thin paper, D53).
- *Quiet until it says something.* Mute and solo lie flat while they are off and rise under the hand; muted is a dark pit with a bright
  letter, solo a light in the voice's colour. The keyboard and the overview stand in the house light (`--ds-score-keys-light`,
  `--ds-overview-light`): they tell where one is, the music is brighter.
- *The desk lamp.* In the repertoire it hangs over the piece opened last, or over the first (`deskLamp.ts`, `.is-under-lamp`): only there
  the linen shows its weave, the paper its fibres, and the shadow is long; its neighbours catch a little of the light, the rest is smooth.
  It stays there while the hand is on other booklets: whose lines shine is told by the hand (D67), where one left off by the lamp. In the
  index the light lies in the row. In the player it hangs over the title, on the header and what is beneath it at the side.
- *Ivory.* "Add" is a raised handle now: in the repertoire the most important thing is a piece, not a button. In the player ivory is Play.
- *The house light goes down* (`houseLight.ts`, `house-light.css`, `data-house="down"` on `#player`). When music begins, faces and reliefs
  around the stage sink into the dark in 1.6 s; words and signs stay (5:1 at least), what is chosen or on keeps a pale tile, keyboard and
  overview grow dimmer, the zoom control is gone until the mouse moves. After 4.5 s of rest the light comes back, after a stop to the
  start sooner; stopping and starting again in rehearsal does not touch it. What the hand is on lies in the light at once. Nothing is
  painted anew: each level and each control has a shade over its paper and beneath its words, and only its opacity changes. Measured
  while playing: the same work a picture as before, a little more compositing during the change itself. Reduced motion: no transition.
- *Nobody has to wait.* A tap or a key hurries a booklet that opens, and one opened before on the same day opens faster (`opening.ts`).

## D79: Light and fibre fade together, and the fibre never ends

The owner found D78 too hard where the light stops (26 Dec): in every window the fibre ended on one straight line, below it the sheet was
quite plain, and so it read as two materials. This changes what D78 says under "Smooth where one works":
- *One material.* Header, voices, transport, cards, index, slips, windows and resting booklets keep their fibre everywhere, at about a
  sixth of its strength (a fifth was a touch too loud to the owner, 27 Dec; `--ds-house-veil` and the veils in the surface tokens; `--ds-booklet-grain-rest`). Toward a light it comes out.
- *No edge.* Where a light falls, its brightness and the veil over the fibre run out together and in several steps, over the whole height of
  a window and over a wider circle in the player and on the linen; the linen, too, keeps a little of its weave in the dark.
- What one presses, writes in or switches stays smooth: buttons, trays, fields. Small grey words keep 4.5:1 on the lit part of a window.
- The dark of the house light stays plain: there the stage alone has a surface.

## D80: From the roll to the staves, the notes themselves move

The owner asked for a transition between roll and staves and chose, of three moving drafts, the one in which the notes go
over ("1 ist großartig", 27 Dec). No cross-fade: each bar draws together into its notehead and moves to its voice's staff, each head
opens into its bar again (`src/viewChange.ts`). 0.9 s, a little faster while music plays. (A slower one was tried and taken back: D81.)
- *The light stands still.* The reading line is in the same place in both views at a desk, so the staves' one moved to where the roll has
  it; on a phone clef and key need the room, there it glides over. The lamp shines all the while. Everything starts at the light and
  spreads outward: one never loses one's place.
- *Any zoom.* Both views are drawn live, and a note's place is asked anew in both for every picture (`placeOf`): no zoom, row height,
  scrolling, transposition or tempo has to be known. A note far out of sight in one of the views does not fly in: it fades with its sheet.
- *No jump at either end.* The first picture is the old view, the last the new one, on the same pixels.
- *Nobody has to wait.* A second tap is there at once. Reduced motion: no movement. Where pictures come slower than 90 ms apart, the new
  view appears softly instead, from then on. Only the tap on the switch moves; code that sets a view sets it at once.
- What is hidden keeps what it has painted, so changing back and forth paints less than before; at rest and while playing nothing costs more.
Checked by `scripts/browser-view-change.mjs` (five corners of zoom, desk and phone, both ways) and `tests/view-change.test.ts`.

## D81: Function before magic: the change between roll and staves stays quick

The owner found D80 a little fast and asked for more of a moment of wonder. A slower one was built the same day (27 Dec): 2.7 s in four
readable steps (only tones; each length becomes a thread; the voices part; then the writing). They found it beautiful, but after feedback
from people decided for now: function before magic. D80 stands as it was, at 0.9 s.
For what comes: what one uses again and again while working stays quick; wonder belongs where nobody is waiting to go on.
The slow version is kept in the history: commit acc57ab (`PLANS` in `src/viewChange.ts`), taken back by the commit after 1676c0e. It had
passed every check, at every zoom; `git revert` of the taking back brings it again.

## D82: The space bar is always play and pause

A clicked button keeps the focus, and until now the space bar pressed it once more: after a click on M it muted again instead of
playing. The owner expects play and pause, whatever was clicked last (29 Dec 2026). So in the player the space bar no longer belongs
to focused buttons, links and sliders; Enter presses them, so everything stays within reach of the keyboard. Text fields, switches,
menus and open windows keep their space bar, and so do the pages outside the player (`src/player-shortcuts.ts`).

## D83: A full grand piano, played by rules

The owner asked for a livelier piano and compared by ear (28-29 Dec 2026): the single recording as it was, a physically modelled piano
(Open Grand), the full recorded grand, and each of them played by rules or by a small language model. By far the best was the full grand
played by rules; "rules definitely better than Haiku". So no model is asked, nothing is paid per piece, and every device plays the same.
- *The rules are tuned on what is sung here*: pop and jazz a cappella as well as choral pieces (lead over "doo", swing, backbeat, "Mel.").
- *The tempo is never bent.* A player would; the light and the shared rehearsals run on it.
- *Printed swing is played without asking*; the choice per song stays for scores that say nothing.
- *Practising comes before balance*: the voice on Solo is played as the leading one, even where it accompanies.
- Five of the 16 strengths, and only what a piece needs in memory: more was not worth 200 MB on a phone.
`src/pianist.ts`, `src/pianoSamples.ts`, `src/swing.ts`; `tests/pianist.test.ts`.

## D84: What moves, moves: the slide of a switch is one thing

The owner (29 Dec 2026): things that move should really move. The chosen half of a switch is a slide of its own that glides to the
new choice (280 ms) instead of appearing there, and it can be taken by the hand and pulled; let go, it settles on the nearest choice.
- *Piano | singing has a hidden third place*: laid to rest halfway, both sound at once, the piano a little under the voices. A click
  only ever leads to one of the two, and nothing on screen says so. It is remembered like the other two.
- *The buttons stay what they are* (`aria-pressed`, keyboard, screen readers); the slide goes by them (`src/design-system/behavior/slide.ts`)
  and is not there for anyone who has motion reduced beyond standing at its place.
- *Everywhere the choice changes in place*: also the invitation's language, the tempo steps, the scan's words and voices. Trays the scan
  review draws anew at every step (`scanFix.ts`, `scanPlayer.ts`) still jump.
- *Numbers do not roll*: not needed.
Checked by `scripts/browser-sound-switch.mjs` and `tests/stems.test.ts`.

## D85: Singing with expression, and one setting to leave it

After the piano (D83) the owner asked whether such a player could go over the singing too. They heard three versions of 35 seconds (as it was,
balance only, balance and colour), found the difference hard to tell in a first listening, and decided to judge it in the app: "build in
balance and colour for now; if it bothers me I take it out again" (29 Dec 2026).
- *Two halves.* The app reads the score (`src/interpreter.ts`: who has the melody, how a note is leant on, printed dynamics, ends of phrases) and
  tells the singing service per note; the service makes colour and level of it (`interpret.py`). How far the melody stands out is set at
  playback, so a voice on Solo leads at once, without being sung anew.
- *Careful.* Little breath, power and tension, less for the voice that doesn't bear it up high; the timing is never touched.
- *One switch*, in the settings once singing is chosen: "Gesang mit Ausdruck", on, per device. Off is exactly what was sung before, kept by the
  service. It is there to compare and to leave it; no regulators (as decided on 25 Dec).
- Where all voices sing the same words and nothing is printed, the melody is a guess: it comes forward only a little over half as far.
- *Revised the same day*: the owner listened in the app. The balance stays; the colour is out, it gets strange on some voices,
  Alt 1 most of all, and will on others too. The setting is now "Stimmen ausbalancieren" ("Balance the voices"), on. Without colour
  the singing itself is the same with and without it: the service lays the balance over what is kept, and nothing is sung anew
  (`src/balance.ts`, `balance.py`).

## D86: Choosing the singing only switches

The owner (29 Dec 2026): going from piano to singing should be instant where the piece has been sung before; waiting that points at
nothing beautiful is friction of the wrong kind.
- *Fetched ahead*: a piece opened with the piano on brings its finished singing along quietly (600 ms after it came to rest, once per
  piece as opened, only on a device whose switch has been used). It asks the service what it has, and never makes it sing. The two
  pieces before stay in memory, older ones are let go. A change of tempo or key still asks for nothing.
- *The switch answers at once*, while the service is still being asked; it goes back only if there is no singing to be had.
- *Nothing shows how far the singing has come*: a word filling with light was built and turned down by the owner. The switch is simply
  over; what is to be improved is the time it takes.
- *The music does not stumble*: the piano plays on unchanged until something sung is there; it stands in for each phrase not sung yet
  and makes way for it as it arrives, without the playback being laid anew (before, a voice was silent in its gaps, and every voice
  that joined started the music again).
- *Back to the piano* still stops the rendering, but what is in hand is kept for next time.
- *Both at once*: the piano louder, the voices softer (`ALONG`, `SUNG_ALONG`), after the owner's ear.
`src/singing.ts`, `src/audioEngine.ts`, `updateSinging` in `src/main.ts`; `scripts/browser-sound-switch.mjs`, `tests/stems.test.ts`.

## D87: A voice that divides is sung by two

The owner (29 Dec 2026): where two sing from one staff, or a staff divides for a while, only the upper note was sung; "can two singers be put into
one there?" Five of nine of their pieces have such places, up to a fifth of the notes.
- *In the same channel*: one voice to see, solo and mute, as printed. Nothing is to be split by hand, and nothing shows it.
- *Who sings what* is told by the score (`src/singers.ts`): stems up and down, else a chord from the top. The first singer sings the voice all the way
  through; the others only where it divides, with whole words, on the words printed for them or else on the first singer's.
- *The same person twice*: both sing with the voice of the part. The second is a little softer.

## D87: A scan finds its melody in the title screen's lights (amends D57)

The owner (30 Dec 2026): the lines feeling their way on looked like tentacles; what the picture is about is melodies being found and put
together. Three other pictures (loose notes, a sheet under a reading light, a constellation) were turned down: no new elements, the title
screen's own lights instead.
- *Out of a golden point, into a golden point.* Small lights fly across the window all the time, each trailing its voice's colour.
- *Where it is read, they always take the same way*; it lies there as paint. Beyond it each has a little life of its own (the owner liked best
  the one that seemed to say "what is this? ah no, here"): weight and momentum, something it notices, darts to, looks at and leaves again,
  another light it circles with for a while. Some give up, wind themselves up and end in nothing, some reach the golden point, which
  warms as they land. Trails stay 3.6 s.
- The more is read, the less they stray. As before, paint never runs ahead of what is really read, and a finished scan shows the piece's own
  lines, now gathered in the golden points at both ends like the title screen's.
- Waiting, the lights are fainter and calmer; stopped, they go out and what was read stays. Reduced motion: one still picture.
`src/scanLights.ts` (their life, no drawing), `src/scanGrowth.ts` (the picture); `growthOf` no longer says how far pages are being read, only how far they are.

## D88: What is read is found, not yet firm; firm is what someone said yes to (amends D57 and D87)

The owner (30 Dec 2026): the progress has to follow, roughly, what really happens in the background, stretch by stretch, with a picture for a
stretch becoming firm; and at the end it must not be quite firm, because it is still being checked. Firm is only what has been confirmed, and
that needs a moment of its own. Four states of the same lines, no new elements:
- *Looked for* (D87): the lights fly and search.
- *Found*, stretch by stretch: the reader reports every line of music it has read (`read` on a job). Then one light a voice is called to the
  edge, the others make room, and together they draw that stretch as a line of light. It glows for a moment, and sways.
- *Checked*: all is read (`checking`; the card says "Validating notation"). The lines reach from golden point to golden point, lights run along
  them, and they sway. Read and ready, they still do, more calmly, until someone says yes.
- *Firm*: "Add to repertoire". Once the service has said yes too, the lines draw taut like strings and ring out, gold runs along them and leaves
  the paint of a song card behind; then the piece opens. Just under two seconds; none where the card isn't in sight or motion is reduced. If
  it can't be taken over, nothing becomes firm.
A stretch's place is its share, not its place in the score: the readers finish lines of music out of order. The clock now also runs, about 30
pictures a second, while a scan that is ready is in sight.
`growthOf` in `src/transcription-model.ts`, `src/scanGrowth.ts`, `src/scanLights.ts`, `take` in `src/transcription.ts`;
`scripts/browser-scan-growth.mjs`, `tests/scan-lights.test.ts`, `tests/transcription-ui.test.ts`.
