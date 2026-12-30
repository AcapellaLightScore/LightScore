# Design system

`src/design-system/tokens.css` is the authored design-value source. It defines primitive
pigments, shared theme-independent roles (the type among them), a complete semantic mapping for
`night-paper` and Tailwind's semantic adapter.
AICAP-28 owner decisions now unify the foundation families; the decision contract below supersedes historical parity guidance for those roles.

```mermaid
flowchart LR
  T[tokens.css: primitives → semantic roles] --> U["@theme inline: tw: utilities"]
  U --> R[Pure typed recipes]
  R --> C[React and DOM adapters]
  C --> S[Screens]
  T --> A[Immutable theme snapshot]
  A --> D[Canvas / SVG / PDF inputs]
```

## Add a token

1. Reuse the role for the same purpose and rendered value. Names describe a purpose:
   `--ds-space-control`, `--ds-radius-card`, `--ds-control-height-touch`, `--ds-stroke-focus`,
   `--ds-layer-dialog`. Rule numbers, selector indices, and values in names are forbidden.
   Equal values serving the same role are one token. Preserve different values under distinct
   names while an owner decision is pending; never normalize appearance as part of a rename.
2. Component tokens compose spacing, radius, size/type, leading, tracking and stroke scales.
   A raw length is forbidden when an equal scale step exists (including inside shorthands,
   shadows, transforms and theme paints). Preserve units: rem/em roles retain their relative
   behavior. Equal element metrics with the same purpose share a role; zero geometry uses
   `space-none` / `flush`, while zero line height uses unitless `leading-none`.
   Custom-property names are at most 48 characters including `--` and never contain another
   `--`. Short role names replace selector paths; numeric ordinals are not component roles.
   `design-token-policy.mjs` and the guard enforce these constraints.
   Standalone unitless zero in geometric shorthands also composes `space-none` or
   `radius-none`. Unitless arithmetic inputs (such as normalized card tilt at rest),
   opacity and color channels retain their numeric grammar instead of taking a length role.

   The core spacing scale is `none`, `hairline`, `micro`, `compact`, `snug`, `small`, `control`,
   `content`, `section`, `panel`, `page`, `stage`. Existing density roles such as `tight`,
   `inline`, `row`, `action`, and `heading` compose that scale. Zero-spacing utilities use
   `flush` (`tw:p-flush`), leaving native `max-w-none` / `max-h-none` limits intact.
   Position roles such as `center` do not reuse a radius merely because the values match. Radii use `field`, `track`,
   `control-dense`, `media`, `indicator`, `tile-dense`, `menu`, `control`, `icon`, `segment`,
   `card`, `tile`, `card-roomy`, `dialog`, `dialog-roomy`, `pill`, and `round`.
   D08/D10 retain distinct control/card densities; D12 uses centered dialog geometry; active compatibility names retain their own content widths.
3. Define shared dimensions, type metrics and motion once on `:root`. Define every display
   paint, including pigments mapped to renderer roles, gradients, glows, shadows and transparent
   materials, in **every theme block** with identical key sets. Equal values across themes are
   intentional parity mappings. Only `print-paper` and `print-ink` are theme-independent paint
   exceptions: D18 keeps exported engraving independent of the display theme. Private
   `--pigment-*` declarations are ingredients, not component APIs.
4. Expose an ordinary property through `@theme inline` and use complete semantic classes such
   as `tw:p-control tw:rounded-card tw:text-ink tw:border-rule tw:z-dialog`.
   `tw:p-control` uses the authored spacing role, not Tailwind's numeric default scale.
   The prefix precedes variants: `tw:hover:bg-surface-hover`. The default theme namespaces
   are reset. Full background/font/border/transition shorthands and raw authored shadow lists
   use the small semantic `surface-*`, `type-*`, `frame-all-*`, `motion-*`, and `elevation-*`
   helpers because those shorthands cannot be expressed by an ordinary theme namespace.
   Never create a selector-specific utility or a utility/variant numbered after a rule.
5. Renderer inputs stay in the snapshot contract even when no utility consumes them.
   `fontRoles`, spectrum families and dynamically selected material roles are public consumers;
   a text search alone cannot prove their tokens unused. Extend `colorRoles`/`fontRoles` in
   `theme/index.ts` when adding concrete renderer colors/fonts. `readTheme().roles` contains
   every authored role. Run the guard, typecheck and relevant unit/browser checks.

## Add a theme or preset

Add one complete varying-role block in `tokens.css` and one entry in
`theme/resolver.js`'s `themeRegistry` (ID, label, aliases, storage key, title start and menu
policy). Color scheme comes from the token block. Copy an existing block to retain the
complete key set, then change role values there: player disc, selected pills, voice materials,
library cover ground, sheens and renderer effects are included. Shared roles supply geometry
and typography; they do not hide an extra display palette. Existing translated labels remain;
`menuLabel: null` keeps an entry out of the main appearance choices. New entries can use their registry label.

Components never select a theme ID. CSS material recipes query `material-family` and
`color-scheme`; renderers consume the typed `material-strategy` role for paper kind and
ink/light compositing independently of the browser scheme. A new theme chooses those
roles in its block.

`npm run test:browser:theme-extension` injects one test-only block and registry entry, strongly
rotates all resolved display paints, and checks actual element paints and canvas pixels across
main screens and renderers. Keep this loud-theme check as well as the three-theme parity
matrix: complete token keys alone do not prove that a component consumes its theme roles.
No fourth theme ships in production. Print colors remain stable under D18.

The self-contained resolver's raw source, including its registry/helpers, is injected before
hydration; Vite uses the identical serializer for the offline shell. Do not serialize compiled
functions. JS literal inference supplies the public types; no hand-maintained theme union or
second declaration registry exists. The resolver remains safe to import on the server.

Use `setThemePreference('system' | 'night-paper')`. Existing device
URLs/storage (`papier`, `auto`) remain compatible; a stored `pergament` (D55) or `samt` (D63) means night paper.
There is no light look: `system` is night paper whatever the OS appearance. Only `data-theme` selects the theme;
there is one type (D64) and no title screen between signing in and the repertoire (D74).

`readTheme()` is client-only and returns a deeply frozen snapshot with a revision, concrete
sRGB colors, resolved font stacks, spectrum/fallback, material and print roles. Imports are
SSR-safe. It reads each role with `getPropertyValue` using `theme/roles.generated.ts`, generated
from `tokens.css` by the Vite build/watch plugin; the regression test checks exact equality.
It never relies on CSSStyleDeclaration custom-property enumeration. Load the eager CSS first.

Theme API:

- `subscribeTheme(fn, { immediate: true })` delivers the current snapshot and subsequent revisions;
  dispose the returned function. Without `immediate`, delivery starts on the next change.
- `getThemeRevision()` is a cheap key without allocating a snapshot or reading token styles.
- `memoizeByTheme(theme => resource)` returns a zero-argument getter caching one resource per
  revision. Keep one getter per resource; dispose external resources in the owning consumer.
- `theme.color('accent').rgba(alpha)` and `.withAlpha(alpha)` multiply the role's existing alpha;
  `.rgba()` returns a CSS string, `.withAlpha()` a frozen Color. Existing `theme.colors` remains.
- React imports `useTheme` from `design-system/theme/react`; it returns `undefined` during SSR
  and initial hydration, then the cached client snapshot through `useSyncExternalStore`.
- Runtime material writers update their distinct live input, then call
  `notifyThemeMaterialChange()` to invalidate the snapshot/revision and notify subscribers.
  The generated paper texture is a CSS output and does not publish a semantic revision.

Cached reads do not poll DOM attributes; the preference API invalidates synchronously and the
attribute observer handles external attribute edits at its next delivery. Subscriber errors
are isolated with `reportError`; nested invalidation continues the current pass with the
latest snapshot for remaining listeners. D05 queues preferences through the repertoire boundary described below.

Only apply preferences through the theme controller. Reuse one snapshot per drawing frame; never read computed styles per note. Renderer caches compare revisions; see `renderer-themes.md`. Verify actual playback swaps as
well as the showcase.

Only width thresholds occupy `--breakpoint-*` in the static `@theme` block. The landscape height
is `--viewport-short-landscape-height`, consumed by `theme()` without creating a width variant.
JS uses `breakpoint()` (always a px string; rem converts using root font size) /
`matchBreakpoint()`; `below` preserves strict `<` and `max` inclusive `<=`.
Use `matchBreakpoint('panel', 'below')` / `tw:max-panel:`; there is no `panel-max` token.
Where a phone held sideways must count as a phone too, `matchHandheld()` / `tw:hand:` (its complement: `tw:roomy:`).
Read breakpoints lazily after CSS loads. Notation geometry and measured popup/drag positions
remain in their existing modules.

## Add a component

Start with an existing primitive (`Button`, `Field`, `Dialog`, `Card`, `Menu`, and their DOM
builders) when its semantics fit. Both adapters use the same pure recipe. Add a named variant
for an actual density, intent or focus difference; do not patch a completed class string.
For a domain composition, put typed named slots under `design-system/recipes/` and combine
those primitives. For example `transportRecipe`, `voiceRowRecipe`, `libraryDialogRecipe`,
`libraryHeaderRecipe`, `transcriptionJobRecipe` and `ensemblePanelRecipe` centralize their
component roles. Unknown slot/variant keys must fail typechecking.

Structural containers use `appShellRecipe().root` or a named header/stage slot explicitly at
construction. These native containers inherit their parent typography. Primitive controls
normalize their own slots with `ds-reset`; global Preflight is deliberately omitted. Keep
stable IDs, classes, `data-action` and `data-bind` hooks as behavior contracts, independently
of the selected recipe. Never interpret a bag of hook strings to discover appearance.

Recipes are framework-free TypeScript with complete literal semantic `tw:` strings. They may
import other recipes and type-only token/theme declarations. Runtime theme, React, DOM and
application imports are forbidden, including through re-exports. React and DOM builders own
native semantics and lifecycle; recipes own visual roles and explicit variants.

`app.css` is the CSS/font foundation: `theme → fonts → tokens → native → components → utilities`.
It contains imports and Tailwind directives/mappings, with no ordinary component selectors.
There is no legacy layer or legacy stylesheet. `recipes/shell.ts` supplies native route/domain
composition at construction; `dom/main-screen.ts` attaches ID/class slots without DOM scanning.
`native.css` retains global inheritance, generated grounds and native subparts; `stage.css`
retains canvas sizing/compositor hooks; `artwork.css` retains keyframes and the typed ink
interpolation registration. Every retained rule states its reason. Other component CSS is
limited to native/generated parts. Keep element-local inputs (`--written`, `--ded-wait`, voice
colors and measured positions) at their consumer: hoisting their expressions to root freezes
or invalidates them. Their authored dimensions/timings still come from `tokens.css`.

Production `design-css-split.mjs` restricts the foundation’s utility candidates to shared/auth/admin
recipes. `workspace.css` emits the app’s library/account/player/panel residue and ordered utilities
from that same source. `/app` SSR links it eagerly after the foundation, before hydration; the
offline shell links both in that order and the finalized service-worker manifest precaches both.
Common utilities repeat in the app output to retain Tailwind’s global ordering when primitive
and area classes compete. Development `app.css` remains the full catalog entry. See ADR 0005.
`recipes/print.ts` belongs to that foundation (D56): sign-in and administration are made of the paper too. The dev
server doesn't split, so check a new recipe on these pages in a build.

Base controls/display/overlay factories accept pure typed extensions. `app-*` recipe modules
compose those factories with the area recipes. React’s default adapter uses base recipes; DOM
and the development `react/app` adapter use app composition. Adapter implementations and part
contracts are shared factories, with no mutable registry. Do not import app recipes from the
base factories, auth adapter or behavior helpers (including indirect part imports).

Root SSR and the offline shell link the generated stylesheets before startup. The finalized
service-worker asset manifest includes CSS/fonts and the generated favicon. Browser-installed
SVG/manifest sources live under `design-system/assets`; `scripts/design-assets.mjs` resolves
their default-theme roles for development and builds because external icons cannot inherit
page CSS. Raster brand artwork remains fixed asset data.

The dev-only `/dev/design-system` route renders the palette, spectrum and fonts and offers
the switcher and shared React/DOM component comparisons. Its module/route are eliminated
from production.

## Guard: zero baseline

`npm run check:design-utilities` loads the full app.css entry through the pinned Tailwind
compiler and checks every authored `tw:` candidate in src TypeScript/TSX literals. A candidate
that emits no CSS fails, with source locations; `tw:peer` is the intentional selector marker.
This catches unsupported named scales, missing variants and dead utility aliases. Unit tests
also check emitted and computed focus offsets and include absent-utility negative controls.


`npm run check:design-tokens` uses TypeScript and PostCSS ASTs. It checks source CSS/TS/JS,
server presentation and authored public SVG/manifest assets. It flags literal colors
(including named colors, template RGB channels and local tuple/channel flow to visual
sinks), font stacks, default-palette/font utilities, arbitrary aesthetic utilities,
screen-context control selectors and forbidden recipe imports. Font/font-family declarations and canvas/style font sinks use an allowlist: a variable,
inherit/initial, or snapshot font (with tokenized sizing in shorthand). Named-color identifiers
are checked throughout CSS values and style/cssText/setProperty/canvas sinks, skipping url(),
var(), font-family, animation-name and content. Recipe dependencies use an allowlist. Outside the system, computed custom-property reads and direct viewport breakpoint comparisons
are rejected. Theme/type selectors belong only in tokens.css; attribute reads belong in the
canonical theme runtime. Raw media/custom-variant breakpoints are checked in system CSS too.
Every CSS import, including app.css imports, needs layer(); root's eager app.css?url link is
the explicit TypeScript boundary. Arbitrary utility values require semantic variables (including
Tailwind type hints and token-only expressions); use named adapter scales first. Native cascade
keywords and the documented local geometry/material inputs below are structural exceptions.
Numeric design-scale utilities require explicit authored token mappings. Rule-index and
value-encoding names are rejected for tokens, utilities and variants. Shared screen paint
belongs in complete theme blocks; only dedicated print paper/ink remain fixed (D18).

Geometry triples alone and measured popup/drag positioning are permitted. This is conservative
local AST/lexical analysis, **not a security boundary** or an interprocedural color-flow proof.
Color concatenation and numeric hex at local visual sinks, local theme-ID aliases, dataset
property/bracket/destructuring access, attribute selectors/writes, arbitrary min/max breakpoint
variants, container sizes, viewport-unit media sizes and dark variants are guarded. Cross-module
channels, reflective DOM access and arbitrary data flow are not exhaustively resolved. Snapshot-font recognition follows
local `.fonts` access and aliases, not a whole-program type proof. Review renderer inputs and
external SVG output. Do not interpret a green guard as proof of complete theme reactivity.

`scripts/design-token-baseline.json` must contain zero entries. Any non-empty baseline fails,
even when it exactly matches current source. Initialization and merge-new-rules switches are
retired. Fix a violation at its source. Design-system CSS outside `tokens.css` also rejects raw
length/duration literals (including px/rem/em/ms/s/%); zero and 100% are allowed. Token variables
and token-backed calculations are the normal representation. Legacy theme-attribute selectors
are forbidden. Named exceptions are structural rules with reasons, never baseline entries.

`files()` scans authored CSS/TS/JS under src/ and server/, plus public SVG/webmanifest assets.
It skips generated routeTree files and test files, and does not enter scripts/, node_modules/,
build outputs or repository-root index.html/vite.config.ts. These are tooling, generated/test
fixtures and bootstrap/build plumbing rather than product presentation; their emitted CSS /
SSR/offline delivery are covered by build and browser contracts. This scope is a real limit,
so review new presentation-producing tooling and root HTML explicitly.

Named narrow exceptions:

- Native cascade keywords (`inherit`, `revert`, `initial`, `unset`, `none`) select inheritance
  or structure rather than author a new design value. The typed font compiler utility reads
  `--type-*` mappings, whose authored source remains tokens.css.
- Token-backed material expressions may consume local `--c` (voice paint), `--rx`/`--ry`
  (pointer tilt), and `--written`/`--ded-delay`/`--ded-wait` (writing progress/delay).
  Generated table labels may use `content-[attr(data-label)]`.
- `paper-noise-geometry`: only formation/flocs/tooth noise tuples in `paper.ts`, interpreted as
  cell counts and amplitude; color tuples at other sinks still fail.
- `notation-stem-shape`: `black` in the existing filled/half stem-shape conditional, not paint.
- `document-white-flattening`: the exact Sharp background property in document preprocessing,
  before grayscale; unrelated to screen or PDF appearance.
- `ink-interpolation-registration`: `@property --written` requires a constant initial percentage;
  108% is completed writing geometry. Its syntax string is CSS registration metadata.

Bundled `@font-face` identities register assets rather than choose stacks. `safe-svg.ts`'s
expected Verovio cursor stylesheet remains exempt by its exact SHA-256; do not relax the sanitizer.
The guard is local AST analysis with the limitations above, not an interprocedural proof.

## Applied foundation decisions (AICAP-28)

| Decision | Contract |
| --- | --- |
| D01 | One accent family per theme: `accent`, `transcription-accent`, `accent-offline`, `accent-invitation` and domain gold all resolve to one accent. Main-app night gold `#d4ad65` is retained. Admin's independently authored palette supplies no design precedent. |
| D02 | One paper hierarchy, with intentional sunken/page/raised/overlay/hover shades. Admin uses `surface`, `ink`, `ink-secondary` and `rule-strong`; canvas elevations and stage stops consume the same hierarchy. Night layers retain the main app's warm dark paper. Texture, transmission, occlusion and glow remain distinct material inputs. |
| D03 | Default type is antique for named brand (`Baltimore Black Slope`) and piece-title (`Modern Antique`) roles. Atkinson Hyperlegible supplies body, controls, instructional headings, forms, lyrics and monospace information. (Until D64 this was the `revival` type preset.) Remington no longer overrides body/control/mono. Auth branding explicitly uses `font-brand`. |
| D04 | The supported main look is Night paper (Parchment until D55), with the current title. `theme/resolver.js` catalogues the alternate paper kinds in `experimentalPresets`; the earlier titles, ribbon, Bodoni and gel overrides are gone (D64). Legacy URLs/storage remain readable; active IDs are exposed as `data-experimental`, menus identify experimental appearance, and the paper menu is explicitly experimental in EN/DE. |
| D05 B | Hold every requested appearance change throughout the player, including stopped/paused playback. `setAppearanceRehearsing(true)` enters the hold; repertoire or landing entry calls `false`, including membership loss. `requestAppearanceChange(category, apply)` keeps the last request per category. Explicit theme choices, OS changes, cross-tab theme/type/title changes and paper switches use this boundary. A manual choice shows EN/DE deferred guidance. A queued explicit preference takes precedence over subsequent OS changes. Renderers still support immediate snapshot changes outside a rehearsal; no audio or session lifecycle is changed. |
| D07 | `gold-ink-deep`, `gold-ink`, `gold-ink-light` are the single ink family. Material/wordmark aliases share those stops. Quiet music marks end in the deep stop; the brand and decorative leaf can use the brighter highlight. Existing main-app material pigments are retained where legible; gradients/interpolation algorithms are unchanged. |
| D10 (tokens) | `control-height-touch` / `control-target-touch` = 44px, `control-height-compact` = 32px; `control-padding-inline/block` = 16/8px, `-compact` = 10/4px; `control-gap` / `control-gap-compact` = 8/6px. Matching spacing utilities exist. `tw:touch:` means width ≤ `panel` (900px) **or any coarse pointer**, including hybrid laptops. Standard/full-width controls use 44px; explicit compact variants restore ≥44px min-height AND min-width plus ordinary padding/gap under `touch`. Music-specific shapes remain distinct. |
| D18 | PDF stays dark-on-white through immutable print paper/ink and bundled print fonts, independent of display appearance. No engraving changes. Unit and rasterized mid-job print checks enforce that separation. |
| D19 | Supported browser floor: Safari 16.4+, Chrome 111+, Firefox 128+ ([Tailwind compatibility](https://tailwindcss.com/docs/compatibility)). The owner accepted this floor; actual choir-device inventory and floor-version/device testing remain rollout checks, not completed evidence. Affected singers should update the browser or iPad/iPhone OS, or use a device meeting the floor. Local Chromium coverage alone does not establish Safari/Firefox support or style-query support on every floor version. |
| D20 | Normal text roles meet ≥4.5:1 on every flat surface layer; accent/focus meets ≥3:1 as a control indicator. Muted text uses existing main-app secondary ink (`#b5aebb`). Parchment danger/success/warning are darkened to `#9a303a` / `#1c5c37` / `#853a2f`. This fixes DESK-06, TAB-08 and MOB-09 with margin on the darkest paper layer. Destructive buttons use dark `on-danger` on the night/velvet salmon fill and light `on-danger` on Parchment dark red, with ≥4.5:1 assertions for both danger and primary action lettering. Decorative rules and disabled states are not normal-text indicators. Textured/composited browser samples complement the flat-token regression. |
| D22 B | A01 transcription/invitation/lead ink canonicalizes to `#795315`; A02 browser chrome canonicalizes to page `#e8d8b6`. Other material/light/voice pigments are not merged merely because they are nearby. |

| D06 | Administration uses the same LightScore paper, accent, typography and shared controls in a deliberately compact work layout. Its former independent palette is retired; D49 confirms routed user, ensemble and piece detail pages. |
| D12 B | Settings, prompts and small-screen main menus use centered native dialogs with safe viewport margins and a shared fade; transcription score review alone remains full-screen. Historical Sheet names are centered compatibility aliases; drag handles and swipe/slide behavior are retired. D48 makes small desktop main menus the explicit anchored exception. |
| D13 B | Compact member and transcription-job row menus remain anchored popovers at every width, including phones. Shared placement bounds their geometry and keeps long menus internally scrollable; small main menus follow D48; forms and panels retain D12 centering. |
| D16 | People and membership tables use labeled records below the account breakpoint. Comparison and metric tables retain contained horizontal scrolling, while administration navigation scrolls horizontally. D49 confirms routed detail pages with member search. |
| D23 | The tablet library uses fixed 280px comfortable card columns between the compact and transport breakpoints, showing fewer, wider covers instead of squeezing extra columns. Below the compact breakpoint the existing single-column phone records remain. |
| D48 B | All small menus opened through `openLibraryMenu` follow D48: library/player main menus, mode badge, ensemble picker, song-card and voice-row ⋯ menus, sections, and settings submenus. At the `transport` breakpoint (1200px) or above, with a fine primary pointer and hover, `menuPresentation()` chooses the typed `anchored` dialog recipe through `createMenuOverlay()`. Other widths/input use the centered dialog with backdrop; anchored backdrops are transparent. Native dialog/menu roles, Escape/outside dismissal and focus trapping remain. D24 fixes presentation and DOM identity for each opening; rotation only re-bounds it, and the next open adapts. If refresh removes or hides the anchor, placement retains its last valid rectangle and focus stays in the menu; dismissal restores the opener or the first available control in its nearest surviving containing region. Forms, tempo/bar controls and real panels stay centered (D12). Member/transcription-job disclosure menus retain D13 popovers at every width. |
| D49 B | User, ensemble and piece details remain routed pages with direct links and Back navigation. Detail member tables reuse the shared admin toolbar, EN/DE search labels, filtered-empty state and Clear filters. Search uses the same 250ms-debounced, server-paginated memberships endpoint and combined email/name/ensemble matching as lists; no full cursor crawl or client cache. Search, sort, filters and page-size changes reset page/cursor before the new render commits. Page indices clamp to available cursors; deleting the final row of the final page retreats before displaying an empty state. |
| D24 | An open menu retains its chosen presentation and DOM identity through rotation. Shared viewport handling re-bounds and scrolls its contents; presentation is chosen again only for a later opening. |
| D25 | At narrow panel widths, score review switches between score and original with one toggle above the panes. Wide layouts retain the side-by-side comparison switch; narrow layouts show only the selected pane and keep the return control reachable. |
| D26 interim | Until room permissions are designed separately, the EN/DE introduction describes the current Together behavior: everyone controls shared playback on every device; volume, mute and solo remain personal. It promises no missing “take the lead” command and introduces no new session permissions. |
| D42 A (D21 approved) | Add the selected theme-specific colors 9–16. Keep the eight-role spectrum and ≤8 spacing; expose sixteen roles separately. Stable numbers stored by part ID in `formatDefaults.voiceNumbers` appear with names in rows/chips, staff labels, wide roll notes and a keyboard-accessible score key. Overview callouts avoid collisions; unison/short-note identities remain in the key. Existing imported pieces persist their initial import-order mapping on the next editable online opening. Renderers re-theme through the existing revision boundary. |
| D43 A, obsolete since D55 | Preserve Parchment voice 4 `#5A8A2A` until the owner reviews current/proposed `#527E26` 8-voice roll/staff/mixer images and all three Machado CVD simulations at 1440×900 and 390×844. PDF is dark-on-white. Comparison evidence is retained outside git in the owner-decision implementation report. |
| D44 A | Always verify the account-deletion password, including recent sign-in. Preserve wrong-password errors, the failure budget and ensemble confirmation. |
| D45 B | Retain complete wrapping library titles. Equal-height cards stretch their bodies and align details at the bottom of each row. Retain D23's 280px tablet cards and phone records. Song cards: replaced by D67. |
| D46 A | Retain the existing 2× canvas resolution cap for smooth playback; no resolution change. |
| D47 B | Library menu title: Settings / Einstellungen. Language stays an option inside it. |
| D50 (owner, supersedes D42's visible numbers) | Voices are known by name and colour again, as in the prototype: no number badges in voice rows, chips, the mixer, staff labels, roll notes or overview callouts, and no separate voice key. `formatDefaults.voiceNumbers` is still stored; it keeps the colours of voices 9–16 stable through rename, reorder and removal. On wide screens worked with a mouse alone (the `desk` variant, the complement of `touch`) a voice row is one line again: light, name, M, S, ⋯ (`voice-compact` / `voice-actions` columns, 14px · 1fr · 34px · 34px · 28px). Touch devices and widths ≤900px keep the two-line rows with 44px targets. |
| D51 (owner) | Druck & Papier: on the paper families the type, solids, fields and library cards are printed material lit from the upper left. Ink is worn by the paper's grain and pressed in. A solid shows pinholes and sits in a bed. Cards were deckle-edged sheets on a second sheet (since D59 one piece of thick card). Gold is foil with a moving sheen. Covers are gouache (night paper). The sheet view's music is printed into the paper. Velvet is unchanged. Values are `--ds-print-*` theme tokens; `printMaterial.ts` writes the live inputs; recipes in `recipes/print.ts`. |
| D52 (owner, amends D03) | The ensemble's name in the library heading is a named title, like the piece titles: `Baltimore Title 1832`, in capitals with heading tracking, as in the prototype. The ensemble switch inherits the heading's case and tracking. Instructional headings stay Atkinson. |
| D53 (owner) | Light and paper. What glows: the voices' colours as light (the sounding notes in the lantern, the voice lights in rows and chips, the solo glow), the reading-line lamp and the live dot. Paper, ink, gold and embossing never glow; they reflect the one lamp (upper left). Floating sheets (menus, dialogs, the zoom control) are thin paper: only what glows shimmers through (`--ds-print-float-*`: backdrop darkened, contrast raised, blurred). Controls lying on the card are blind-embossed out of it (no frame, soft shoulders, no cast shadow) and pressed in when on. Gold is stamped in. The roll and the sheet lie recessed in a box: they fade into its shadow toward the left and come into the light toward the right (`--ds-print-stage-*`). The bar ruler is its own layer above the music and below the sidebar and controls: masked apart (barely shaded at the sides, not from above), with a lit upper edge and a soft shadow cast onto the music (`--ds-print-ruler-*`; the sheet view publishes its height as `--ds-print-staff-ruler-live` on the stage). Edges are read against the lamp: level 1 (header, chips, voices) darkens its edges facing away and casts a soft shadow onto the stage; edges facing the lamp (transport, overview) catch it as a sharp hairline (no blur: they repaint while playing). The reading line starts on the note ground; its marker is a fold of paper, and the lamp softly lights the edges facing it at the line (the ruler's lower edge, and more faintly the edge of the level below the stage) (`drawPlayheadMarker`, sprites painted once per theme and scale). Tempo, key and the view/mode switchers sit in trays pressed into the card (`--ds-print-tray*`). In the sheet view only the clefs, keys and names lie on top; the music and the ruler run on under them to the stage's edge, faintly, in the box's shadow (never fully dark; the shadow is part of the cached margin, the mask only darkens the right). Cost: copying the music under the margin, ~0.3 ms per frame on the throttled phone. The ruler's labels and section boxes are printed (`RULER_WEAR`). Menu titles align with their items' icons. |
| D54 (owner, prototype) | The voice light. Practising alone, with headphones, the microphone shows the singer's own pitch on the piano roll in real time: the one light in front of the paper that the singer brings (D53). At the reading line a bead of light at the exact pitch sung (a hot core in a ring of the voice's colour, edged by a fine shadow so it reads on the lit note too), as bright as the voice is loud; behind it a trace that glows on for about two seconds and then stays as a thin line in the voice's colour; notes sung in tune are lit from the front. Roles `score-voice-light-*` per theme, composed as added light. Pitch on the audio thread (YIN, 5 ms), placed with the music's clock and the reported latencies, no calibration. Code: `src/voice/`. |
| D55 (owner) | One look, dark. Parchment, the light theme, is given up: it didn't fit the aesthetic, no light mode is needed, and carrying every design change over to it cost too much. Removed with it: following the OS light mode, the light-only variants (`material-light:`), the `ink` drawing strategy and `--ds-material-strategy`. With one look there is nothing to choose, so the menu shows "Appearance" only on a device with experimental Velvet, as the way back. |
| D56 (owner, amends D51, D53) | Thick card. What rises or falls in the card is real relief: a height along an outline, its slopes lit by the one lamp, its walls throwing shadows, worked out once per theme (`relief.ts`) and used as pictures, never per frame. **Slots** of the roll have depth: the wall is bare paper, no voice colour on it unless light shines through; the light stays nearly white. **Controls** stand on the card with a soft cast shadow and sink into pits when on; the chosen half of a switch is a slide in its tray; solo is a lamp in the voice's colour in its pit. **Ivory** marks the one thing to do (Play, the filled button) and the slider's disc, words engraved. **Areas**: the levels around the stage are one card, the stage a window cut into it by hand (`.stage::after`, border image), two levels meet in a scored line, the overview lies in a tray, the library's header ends in a dark cut edge. **Song cards**: rougher and a little darker, round worn corners, a window onto the painted lines, "…" below. **Paper** is felt in raking light. **Keys** are ivory and ebony (`pianoKeys.ts`). Type is unchanged (a stronger letterpress looked blurred). Over the library, menus are opaque; in the player the voices' light still shimmers through. **Windows and forms** (owner, 23 Dec: "align the edges there"): scan, confirmations and administration windows are the same card with its worn edge; ordinary buttons and the upload tiles are embossed, chosen ones pressed in; on paper the writing line of D09 becomes a hollow (`printStyles.hollow`), gold round its rim in focus, red when wrong; a dividing line is scored; a switch is an ivory disc in a groove. Sign-in, invitation and administration lay the same paper once the page stands (`lay-paper.ts`). Tokens `--ds-print-relief-*`, `--ds-print-window-*`, `--ds-print-ivory-*`, `--ds-score-key-*`, `--ds-score-hole-*`; Velvet: none. |
| D57 (owner, 24 Dec) | A scan's progress is drawn as voice lines growing through a window in its card (`src/scanGrowth.ts`): what is read lies there as paint, like on a song card; in front of it the lines are still the title screen's light and feel their way on. Paint never runs ahead of the pages really read (`growthOf` in `transcription-model.ts`); before the end four stand-in lines, then they settle into the piece's own (`coverDataFromScore`). A failed page is underlined in red, small marks show where pages begin. The clock stops when no such window is in sight (so also while a piece is open); without motion a still picture. Velvet: the same lines without a window. |
| D58 (owner, 24 Dec) | The light breathes with the dynamics, each voice by itself. **The lamp is always the same**; only the light coming through the notes tells soft from loud (owner: it is rarely a unison louder or softer, one voice may be the brighter one). In the piano roll the voices' light follows the printed dynamics and hairpins, from the curve the sound follows (`dynamics.ts` → `loudnessLight.ts`, -1 pp … 0 mf … 1 ff): soft notes glimmer in their own colour, loud ones go white and spill further onto the paper, notes to come already show it a little (the voice's colour dimmed, or raised toward its own full strength; never mixed with white, which looks milky). Very gently the surface follows too, by the mean of the voices shown and without steps: a veil over the canvas (`#roll-breath`) whose opacity alone changes and which leaves the lamp at the reading line clear. Where nothing is printed the picture is the same as before, pixel for pixel. Roles `material-lantern-hot-*`, `-halo-*`, `-glass-*`, `score-breath-*`. No hatching per voice (owner). (A line in memory of Mary Hallock-Greenewalt is kept for later, see `docs/DESIGN-HANDOFF.md`.) |
| D59 (owner, 24 Dec: "the edges of the song cards still look unintended") | One line per edge. A song's card is one piece of thick card with a worn, rounded edge; its outline (a mask), its lit and shaded slopes (a border image) and the shadow it casts all come from one relief (`printMaterial.ts` CARDS), so they never run apart. Dropped: the deckle cut along straight sides, the bevel that followed the box instead of the cut, and the second sheet lying askew underneath, which read as a slipped line. The focus ring lies around the card. Song cards: replaced by D67. |
| D61 (owner, 24 Dec: "I quite like the soft running into each other; with many voices you get something like a rainbow") | One pitch, one hole. Voices singing the same pitch at the same time share one hole in the roll, cut once; behind it their colours run softly into each other, the higher voice on top (`sharedHoles.ts`). Alone, a voice fills the hole; another joining widens into it from nothing, and a note struck again narrows and opens anew, so every beginning and end is seen without a line. The colours are added as light is (linear), so many voices make a rainbow, not mud. Velvet lays slim beads side by side. The same syllable sung together is one word in neutral paper white; with different ones the higher voice's word goes above the hole, the lower one's below (`rollWords.ts`). What is printed is what lights up; only words crowded by their own voice appear while sung. Dropped: panes with ribs of paper between them (restless), dots for who sings along, warm white light for "together" (nobody finds their own colour). |
| D63 (owner, 24 Dec, amends D04, D55) | Velvet, the earlier look (wave ground, glass panels), is removed; night paper is the only look. It could only be reached by `?design=samt`, and every design change had to be carried over to it. Removed with it: its token block and pigments, the wave backdrop, `theme.material.surface` and the drawing for a ground that is not paper. A device that kept it shows night paper. Checks that swap looks use the test-only theme of `tests/theme-extension-fixture.mjs`. |
| D64 (owner, 24 Dec, amends D04, D03, D63) | The other earlier variants are removed too, after the owner saw them beside today's look: the earlier title screen (`start=heute`) with its older line draft (`logo=1`), the title drafts "Die erste Zeile" and "Die Bühne" (`start=zeile`, `start=buehne`), the gel roll (`roll=gel`) and the Bodoni type (`schrift=bodoni`). Links and devices that kept one show the usual look. With them went `titleStaff.ts`, `titleStage.ts`, the attributes `data-type`, `data-start` and `data-title`, their tokens and the Bodoni font. The paper kinds (`papier=`, in the menu) stay. |
| D67 (owner, 24 Dec) | The repertoire: booklets of night paper on linen, or one printed index sheet (`#lib-view`, remembered per device, phones begin with the index). Linen (`src/linen.ts`, `--ds-library-linen*`) is the library's far ground only; nothing else is woven, and nothing on it is ivory paper. A booklet (`recipes/library.ts`, `--ds-booklet-*`) keeps the shape 1:1.4, names the composer above the title in the title face, and draws the voices from `src/strands.ts` with `src/booklet.ts`: painted at rest, lit on one piece only (hover or focus, else the last one opened). The sheets behind the cover show the length in four steps. No windows, frames, dots, counts or badges on it; the offline mark stands at the foot. The index (`--ds-index-*`) drops columns, never words, as it narrows. Facts come from `src/pieceFacts.ts`: a voicing is shown only if every part is a choir voice. |
| D68 (owner's wish, 24 Dec; the pages 25 Dec) | Opening a booklet (`src/opening.ts`, `--ds-opening-*`). The page behind the cover is the real `#player` (`is-turning`), moved and scaled, never a picture of something else and never a cross-fade; only its left half on a wide screen is a likeness (a clone with its canvases), on the inside of the cover, taken once the piece is laid out. Until then the booklet is held in the hand, and the repertoire stays in sight (`is-staying`). The player and its likeness are layers painted once in their last size, and only their transforms move. How the booklet itself is drawn: D72. Anything that fails lays the booklet back. Only booklets open: from the index a piece comes by a plain change. |
| D69 (owner, 25 Dec) | Piano or singing is chosen at the voices, not in the menu: a tray with a slide (`createSoundSwitch`, parts `sound-group`, `sound-group-chips`) at the head of the voices panel, first and fixed in the phone's chip row (only the chosen half says its name) and in the voices sheet. Nothing is shown while a piece is being sung: the piano stands in (the owner found the line for it in the way). A change of tempo or key goes back to the piano without a word. The player's menu keeps what is about the piece; languages and the introduction are in its settings. |
| D70 (owner, 25 Dec, adds to D56) | The keyboard (`src/pianoKeys.ts`, `#roll-keys`, `--ds-score-key-*`) stands at the left edge of the roll, above the notes and their fading, one key a row, on beyond the piece's range. It is a canvas of its own, drawn again only when the rows move or a key does: never paint it with the scrolling music. A key pressed by hand goes down in 55 ms and comes back in 150. The music never moves them (owner, 25 Dec: shown, declined). |
| D72 (owner, 25 Dec, replaces the drawing of D68) | The booklet is a model in space (`src/booklet3d.ts`, WebGL without a library, colors `--ds-booklet-*`; the movement is in `src/opening.ts`). One canvas over the page draws cover, leaves, edges, shadows and the dusk; where the player lies on a page it stays open and only lays light and shade over it, and `draw()` returns where `#player` and its likeness must stand (`matrix3d` from the same camera). Flat before the eye the light is exactly 1 and the fold 0, so nothing changes when the canvas goes: keep it so. The page keeps the booklet's shape, the player stands on it with a margin; never stretch one to the other. The cover is one picture (`RepertoirePictures.cover`), type and all. The drawing tools are made once, while nothing moves; frames slower than 120 ms on the way into the hand mean no opening on that device. Reading a piece waits until its booklet is in the hand (`Opening.inHand`). |
| D74 (owner, 25 Dec, amends D64) | A page comes as a whole or not at all. Until then it is the even `--ds-material-paper-ground`; there is no stand-in texture (`--ds-material-fibre` falls back to `none`). The lamp and the fibre (`body::after`) appear when `paper.ts` has made them (`--ds-paper-lit-live`). Sign-in, invitation and error page (`account-stage.tsx`): `is-lit` once paper, faces (`src/faces.ts`), name and ribbons are there; without script or on a failure after 4 s (`--ds-light-late`). The app (`routes/app.tsx`): `#app.entering` until its faces and the list have come, at most 1.2 s after it runs; meanwhile, from 0.7 s on, `WaitingLight`. That the list is loading is said once, where the pieces will lie. `#landing` is only for who is in no ensemble. |
| D75 (owner, 25 Dec, amends D74, D56, D73) | The mark has one geometry, `src/mark.ts` (`markPaths`, `MARK_LIGHT`): `drawMark` in the header, `WaitingLight`, and `scripts/app-icons.mjs`, which writes `favicon.svg` and the PNG icons; run that script again after changing the shape, a voice color or the ground. One look for one kind of control: choose one of a few = `Button variant="segment"` (or a `segmented` ToggleGroup) inside a container with `printStyles.tray`, the chosen one gets `printStyles.part`; `transcription-language` and `domain-language` are that same shape. On/off = the groove and disc (`switchTrack`, `switchThumb`, `switchOne`), its words left, itself right. Tick = `printStyles.tick`, gold or `--c`. Every form field, `domain` and `panel-*` too, is a `hollow`. Checking a scan: `scan-key` is an ordinary raised button with less room, pressed = sunk and gold; `scan-choice` raised, chosen = sunk with a gold rim (`chosen`); cards and system sheets are `slip` paper, what lies in them is a `tray`. Its notes lie in the player's window: `.tx-check::after` in `artwork.css` draws the frame over `.tx-stage`, which has the window's ground (`--ds-print-stage-shadow`); the tape has none of its own. No flat gray area is a button any more, and no white one is "chosen": ivory is kept for the one thing to do. |
| D76 (owner, 25 Dec) | A stepper's field has the room of the longest it can show (`--ds-panel-tempo-room`, `--ds-panel-key-room`, in `ch` of the mono face), so minus and plus never move; a new stepper does the same (check: `scripts/browser-owner-decisions.mjs`). Checking a scan has three layouts: large; in the hand (`tw:hand:`, `matchHandheld()`: narrower than the panel breakpoint, or a phone held sideways however wide), one below the other; sideways (`tw:sideways:`, wins over `hand`), beside each other like the large one, clear of the notch (`--ds-scan-check-*-sideways`). Below the transport breakpoint the tempo folds into its value and the bar uses the short names. The dialog itself never scrolls there: only the notes and the side do. |
| D78 (owner, 26 Dec, amends D51, D53, D56, D58, D67, D70) | Structure only shows in the light. One light direction: straight above. What one works with is smooth (`--ds-house-ground`, `--ds-material-vellum`, `--ds-print-card-surface`), with one edge and one short shadow; fibre comes out where a lamp grazes it (upper part of `--ds-print-sheet-surface`, the lit booklet, the music's paper). Ivory for the one most important thing on a screen. Mute and solo flat while off. The desk lamp is `deskLamp.ts` (repertoire) and `--ds-player-head-surface` / `--ds-player-side-surface` (player). While music plays the house light is down (`houseLight.ts`, `house-light.css`): a new control on a level of the player with a relief of its own joins the list of shades there. Never add a highlight or shadow with a sideways offset. |
| D79 (owner, 26 Dec, amends D78) | No light and no fibre ends on a line. Every level, window, card and booklet keeps about a sixth of its fibre away from the light: a new surface lays a veil of its own colour (as `--ds-house-veil`) over `--ds-material-fibre-rough-live` instead of being plain. Light and veil run out together in several steps over a long way. Buttons, trays and fields stay smooth; small grey words keep 4.5:1. |
| D80 (owner, 27 Dec) | From roll to staves the notes move, sheets do not cross-fade. A new thing drawn in either view must also know its `bare` state (`Showing` in `src/viewChange.ts`): paper, lamp and staves stay, music goes. If where a bar or head lies changes, `placeOf` changes with it. |
| D81 (owner, 27 Dec, confirms D80) | Function before magic: what is used again and again while working stays quick. The change between roll and staves takes 0.9 s; the slow one with the voices' threads was taken back for now (commit acc57ab). |
| D84 (owner, 29 Dec) | The chosen half of a switch is one slide that glides and can be pulled: `slideTray` (`behavior/slide.ts`), built into `createSoundSwitch`, `mode-group`, `view-group` and `presets`; it reads the buttons' `aria-pressed`. A new switch of this kind gets it too, never a transition of its own. Halfway between piano and singing both sound (hand only, not hinted at). |
| D86 (owner, 29 Dec) | Choosing the singing only switches: finished singing is fetched ahead, the switch answers at once, and no gap in the music. No progress on or in the switch (the owner turned down a filling word), no spinner. |
| D87 (owner, 30 Dec, amends D57) | A scan's progress is drawn with the title screen's lights (`src/scanGrowth.ts`; how they live: `src/scanLights.ts`): they fly from a golden point to a golden point, always the same way where the music has been read (it lies there as paint), each with momentum and a mind of its own beyond it. The simulation is separate from the drawing and follows from a seed; it runs only while its window is in sight. |
| D88 (owner, 30 Dec, amends D57, D87) | What a scan has read is found, not firm: each reported stretch is drawn by one light a voice, as swaying lines of light; they sway on while it is checked and until someone takes it over. Then they draw taut, gold runs along them and leaves paint (`ScanGrowth.confirm`), and the piece opens. Paint in that window always means: confirmed. |

Retained compatibility role names preserve consumer APIs, not independently authored palettes.
Category feedback colors remain pending their separate owner review. Material
strategies (`light`/`ink`, lantern/gel) retain their renderer algorithms. `paper.ts` writes the
procedural output to `--ds-material-fibre-live`; output completion is not a new preference.
Other component decisions are owned by their recipes; see [design-primitives.md](design-primitives.md).

### Applied component decisions (COMPONENTS handoff)

- D08/D10: Button `size="standard" | "compact" | "full-width" | "touch"`, with ordinary
  primary/secondary/quiet/danger intents. Retired appearance aliases: cta → full-width;
  pill/tour/job-action → standard; dense/compact → compact size; dense-sort/link/tour-link/
  hint-link/transcription-link → quiet + compact; hint → standard secondary. Specialized
  music/domain compositions retain semantic hooks.
- D09/D10: normal Field uses writing-line `ruled` (on paper a hollow, D56, for every purpose since D75). Generic boxed is replaced by explicit
  `purpose="search" | "numeric" | "repeated-name"`. Fields, checkboxes and switches expose
  standard/compact/touch density.
- D11: switches express immediate settings; checkboxes express choices saved with a form.
- D15: each field error is adjacent to its field, with a danger writing line.
- D17: EmptyState landing-actions/library-text → standard, admin-text → compact; jobs-hidden
  remains hidden. Tour/power-hint cards use surface + ink, retaining the spotlight.


## Verification

Run `npm run typecheck`, `npm test`, `npm run build`, `npm run check:design-tokens`,
`npm run check:design-utilities`,
`npm run test:browser:design-system`, `npm run test:browser:theme-extension`,
`npm run test:browser:renderer-themes`, and the isolated authentication/admin browser suites.
Set `BROWSER_EVIDENCE` to an external evidence directory when collecting captures. CI runs the
reusable contracts. `npm run test:design-mutants` proves the regression checks reject the
review mutations without editing checkout files. Production-built browser checks cover auth, library, roll, staff, ensemble
and account sheets, transcription and admin; renderer checks also compare live token edits
against fresh instances. The repository currently has no ladder `docs/agents/verify.md` or
`check:fast`/`check:full`/`verify:app` contract; these commands do not claim those rungs.

Primitives, parity decisions, adapter examples and browser-check APIs:
[design-primitives.md](design-primitives.md).

### Administration link

`account-link` preserves Chromium’s former dark native link color (`rgb(158,158,255)`)
for Night paper.
The color is a complete theme role, so added themes can choose their own link paint.

### Print layer

D51 adds the print layer. Each theme authors the strengths
(`--ds-print-type-wear`, `-solid-voids`, `-foil-crinkle`, `-music-wear`, `-gouache-*`) and the
print paints (`--ds-print-type-shadow`, `-card-filter`, `-solid-bed`, `-field-*`, ...). From
these, `printMaterial.ts` generates one seeded wear tile per theme and publishes
`--ds-print-{wear-display,wear-fine,voids,crinkle}-live` and the reliefs (`--ds-print-relief-*-live`,
the song cards' with their mask `-cut-live`) as root inputs, in the same way
`paper.ts` writes `--ds-material-fibre-live`. When the surface is not paper, or every strength is 0,
they are removed and all `material-paper:` print utilities resolve to `none`. Canvas:
`InkLayer`/`printInPlace` print the sheet view's music once per pre-painted slice (and the live
stretch and the cached margin). `gouache()` paints the paper covers once. The playback profile
before and after is in the D51 pull request.

SVG fill/stroke and style paint are scanned, including named colors. `currentColor` and native
non-paints are allowed. Fixed brand SVG artwork needs a reviewed path/SHA-256 entry in
`brandArtworkHashes`, with its reason documented here; no current SVG requires an exception.

### Loud-theme paint matrix

The probe visits every element, including hidden nodes and `::before` / `::after`, and
records all color, background, physical border, outline, column-rule, shadow, SVG fill/stroke,
filter, caret, accent, text-decoration and WebKit text/filter paints. Full matrices are
compressed JSON artifacts; no element limit or selector sample is used. Unchanged nontransparent
paints fail except these property/element-specific Chromium defaults in `theme-paint-probe.mjs`:

- Transparent grounds, `none`/`auto`, and pseudos with no generated box.
- Initial dark text on empty generated decorations, and currentColor on absent strokes.
- Dark native fieldset groove borders and native select/option palettes.
- Initial SVG fill on non-painting containers, filter defaults on unrelated elements,
  definition/mask coverage, and straight open subpaths with zero fill area.

Literal fill/stroke on visible SVG geometry and colors in shadows/gradients remain subject
to both the guard and loud-theme test. The hardcoded-paint mutant must still fail.

The pre-decision cross-revision parity comparison is retired; see
[the parity decision](../out-of-scope/pre-decision-parity.md).
The offline browser flow verifies the precached area sheet has rules, its library stays a
grid, and card geometry matches the online render.

## Retired pre-decision administration APIs

D06/D16 integration removed the unused workspace/navigation adapters and the old admin card,
badge, field, checkbox, switch, toggle, menu and confirmation variants after checking product
consumers. `Status variant="admin"` and `Dialog variant="admin-detail"` remain in active use.
Admin layout roles remain; the retired admin paint aliases no longer form a second public palette.
The historic cross-revision pixel-parity script is retired; see
[the parity decision](../out-of-scope/pre-decision-parity.md). Current React/DOM adapter parity,
keyboard, theme-extension, renderer and admin browser journeys remain the regression contracts.


### Review regression journeys

`DESIGN_BROWSER_SCRIPT=scripts/browser-overlays.mjs node scripts/browser-design-dev.mjs`
checks dialog/menu geometry and persistent actionable toasts at 1440, 768, 390, 360 and 844px
widths in both supported themes, including no overlap with the real player controls.
`node scripts/browser-review-visuals.mjs` captures the actual player tour, the landing appearance
release; set `BROWSER_EVIDENCE` to an external directory. Its optional
`REVIEW_BASELINE_REF` reads tracked source through a test-only Vite transform for comparison,
without changing the checkout. The standard isolated `npm run test:browser` also runs
`browser-review-routes.mjs`: localized 404 language/recovery and revoked-sysadmin in-app
navigation, against a disposable database only.
