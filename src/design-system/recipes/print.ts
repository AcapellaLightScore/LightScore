/**
 * D51 Druck & Papier: on the paper families the type, the solids, the fields and the cards are
 * printed material, seen by one lamp from above (D78). Every value is a theme token
 * (--ds-print-*, tokens.css), so a theme prints its own way. The live inputs (the ink's wear, the pinholes of a solid,
 * the crinkle of the foil, the reliefs) are generated per theme by printMaterial.ts.
 */
export const printStyles = {
  /** Display type: ink worn by the paper's grain, pressed into the card. */
  display: "tw:material-paper:[mask-image:var(--ds-print-type-mask)] tw:material-paper:[mask-size:var(--ds-print-type-mask-size)] tw:material-paper:[:root:root_&]:[text-shadow:var(--ds-print-type-shadow)]",
  /** Small type takes about half the wear, so it stays easy to read. */
  fine: "tw:material-paper:[mask-image:var(--ds-print-type-mask-fine)] tw:material-paper:[mask-size:var(--ds-print-type-mask-fine-size)] tw:material-paper:[:root:root_&]:[text-shadow:var(--ds-print-type-shadow-fine)]",
  /** The library heading (the h1 inside the head) is display type. */
  heading: "tw:material-paper:[&_h1]:[mask-image:var(--ds-print-type-mask)] tw:material-paper:[&_h1]:[mask-size:var(--ds-print-type-mask-size)] tw:material-paper:[:root:root_&]:[&_h1]:[text-shadow:var(--ds-print-type-shadow)]",
  /** The one thing to do here (the filled button, D56): a piece of ivory standing on the card, its word engraved. */
  solid: "tw:material-paper:[:root:root_&]:relief-ivory tw:material-paper:[:root:root_&]:[background:var(--ds-print-ivory-surface)] tw:material-paper:[:root:root_&]:[color:var(--ds-print-engraved-ink)] tw:material-paper:[:root:root_&]:[text-shadow:var(--ds-print-engraved-shadow)] tw:material-paper:[:root:root_&]:[&:hover]:[filter:var(--ds-print-ivory-hover)] tw:material-paper:[:root:root_&]:[&_.ic]:[filter:var(--ds-print-engraved-filter)] tw:material-paper:[:root:root_&]:[&_.ic]:[mask-image:none]",
  /** A field is a hollow in the paper: its upper wall in shade, its lower lip catching the lamp. */
  field: "tw:material-paper:[:root:root_&]:surface-print-field-surface tw:material-paper:[:root:root_&]:border-print-field-edge tw:material-paper:[:root:root_&]:shadow-print-field-bed tw:material-paper:[:root:root_&]:[backdrop-filter:var(--ds-print-field-filter)] tw:material-paper:[:root:root_&]:[-webkit-backdrop-filter:var(--ds-print-field-filter)] tw:material-paper:[:root:root_&]:[&:focus-within]:border-print-field-focus-edge tw:material-paper:[:root:root_&]:[&:focus-within]:shadow-print-field-focus",
  /** Mute and solo while they are off: flat, only a breath lighter than the ground; the hand over them raises them (D78). */
  mix: "tw:material-paper:[:root:root_&]:border-transparent tw:material-paper:[:root:root_&]:[&:not([aria-pressed='true'])]:surface-print-mix-surface tw:material-paper:[:root:root_&]:[&:not([aria-pressed='true']):hover]:relief-raised tw:material-paper:[:root:root_&]:[&:not([aria-pressed='true']):hover]:[background:var(--ds-print-raised-hover-surface)]",
  /** Muted, the tab lies pressed in, in its own shade, its letter bright: a shadow alone never says what is on (D78). */
  muteOn: "tw:material-paper:[:root:root_&]:[&[aria-pressed='true']]:surface-print-mute-on-surface tw:material-paper:[:root:root_&]:[&[aria-pressed='true']]:relief-pressed tw:material-paper:[:root:root_&]:[&[aria-pressed='true']]:[color:var(--ds-ink)]",
  /** Soloed, a lamp in the voice's colour burns in the pit; its letter stands dark before it. */
  soloOn: "tw:material-paper:[:root:root_&]:[&[aria-pressed='true']]:rounded-card tw:material-paper:[:root:root_&]:[&[aria-pressed='true']]:[background:radial-gradient(circle_at_var(--ds-print-solo-at),_color-mix(in_oklab,_var(--c)_var(--ds-print-solo-core),_var(--ds-print-dab-light))_0,_color-mix(in_oklab,_var(--c)_var(--ds-print-solo-body),_var(--ds-print-dab-dark))_var(--ds-print-solo-body),_color-mix(in_oklab,_var(--c)_var(--ds-print-solo-edge),_var(--ds-print-dab-dark))_100%)] tw:material-paper:[:root:root_&]:[&[aria-pressed='true']]:relief-tray tw:material-paper:[:root:root_&]:[&[aria-pressed='true']]:[color:var(--ds-print-engraved-ink)] tw:material-paper:[:root:root_&]:[&[aria-pressed='true']]:[text-shadow:var(--ds-print-engraved-shadow)]",
  /**
   * Controls lying on the card are embossed out of it (Hochpraegung): the same paper, no frame, lit
   * from above with a short shadow beneath. Pressed or switched on, they sink in. The
   * relief is worked out in relief.ts and laid on as a nine-slice border image (D56).
   */
  raised: "tw:material-paper:[:root:root_&]:relief-raised tw:material-paper:[:root:root_&]:[&:not([aria-pressed='true']):not(.is-solo)]:bg-transparent tw:material-paper:[:root:root_&]:[&:not([aria-pressed='true']):not(.is-solo)]:[background-image:var(--ds-print-raised-surface)] tw:material-paper:[:root:root_&]:[&:not([aria-pressed='true']):not(.is-solo):hover]:[background-image:var(--ds-print-raised-hover-surface)] tw:material-paper:[:root:root_&]:[&:active]:relief-pressed tw:material-paper:[:root:root_&]:[&:not(.is-solo):active]:[background-image:var(--ds-print-sunk-surface)] tw:material-paper:[:root:root_&]:[&[aria-pressed='true']]:relief-pressed tw:material-paper:[:root:root_&]:[&[aria-pressed='true']]:[background-image:var(--ds-print-sunk-surface)] tw:material-paper:[:root:root_&]:[&.is-solo]:relief-tray",
  /** A handle that stands on the dark ground beside the paper (the repertoire's "Add"): the slide's lighter card, raised. */
  handle: "tw:material-paper:[:root:root_&]:relief-raised tw:material-paper:[:root:root_&]:[background:var(--ds-print-slide-surface)] tw:material-paper:[:root:root_&]:[&:hover]:[background:var(--ds-print-handle-hover-surface)] tw:material-paper:[:root:root_&]:[&:active]:relief-pressed",
  /** The same for a control with round ends. */
  raisedPill: "tw:material-paper:[:root:root_&]:relief-pill tw:material-paper:[:root:root_&]:[&:hover]:[background-image:var(--ds-print-raised-hover-surface)] tw:material-paper:[:root:root_&]:[&:active]:relief-pill-pressed",
  /** The chosen half of a switch: a slide standing in its tray, moved over what is on. */
  slide: "tw:material-paper:[:root:root_&]:[&_.ds-player-seg-item[aria-pressed='true']]:[background:var(--ds-print-slide-surface)] tw:material-paper:[:root:root_&]:[&_.ds-player-seg-item[aria-pressed='true']]:relief-slide",
  /** The same for any choice of one among several (D75): the chosen button is the slide in the tray around it. */
  part: "tw:material-paper:[:root:root_&]:[&[aria-pressed='true']]:[background:var(--ds-print-slide-surface)] tw:material-paper:[:root:root_&]:[&[aria-pressed='true']]:relief-slide",
  /** One of several larger things (a reading of a measure): the chosen one lies in the paper, ringed in gold. */
  chosen: "tw:material-paper:[:root:root_&]:[&[aria-pressed='true']:not(:active)]:shadow-print-chosen",
  /** A sheet held above the page: its upper edge in the light, smooth where one reads (D78). */
  float: "tw:material-paper:[:root:root_&]:[background:var(--ds-print-float-surface)] tw:material-paper:[:root:root_&]:[backdrop-filter:var(--ds-print-float-filter)] tw:material-paper:[:root:root_&]:[-webkit-backdrop-filter:var(--ds-print-float-filter)] tw:material-paper:reduced-transparency:[:root:root_&]:surface-surface-raised tw:material-paper:reduced-transparency:[:root:root_&]:[backdrop-filter:none] tw:material-paper:reduced-transparency:[:root:root_&]:[-webkit-backdrop-filter:none]",
  /**
   * The levels around the stage are one thick card (D56): where two of them meet it is scored (a
   * dark line, its far lip lit), and the stage is a window cut into it (stage.css).
   * This one: above the stage (header, chips).
   */
  levelDown: "tw:material-paper:[:root:root_&]:relative tw:material-paper:[:root:root_&]:[z-index:var(--ds-layer-content)] tw:material-paper:[:root:root_&]:[border-bottom-color:var(--ds-print-fold-shade)] tw:material-paper:[:root:root_&]:[box-shadow:none]",
  /** Beside the stage (the voices): no line toward it, the window's own edge is there. */
  levelRight: "tw:material-paper:[:root:root_&]:relative tw:material-paper:[:root:root_&]:[z-index:var(--ds-layer-content)] tw:material-paper:[:root:root_&]:border-r-transparent tw:material-paper:[:root:root_&]:[box-shadow:var(--ds-print-fold-lip)]",
  /** A level lying over a page that scrolls beneath it (the library's header): its hand-cut lower edge is generated content (library.css). */
  board: "tw:material-paper:[:root:root_&]:relative tw:material-paper:[:root:root_&]:[z-index:var(--ds-layer-stage)] tw:material-paper:[:root:root_&]:border-b-transparent tw:material-paper:[:root:root_&]:[box-shadow:none]",
  /** The same sheet over the library, where nothing glows beneath it (D56): the paper itself, opaque. In the player it stays thin. */
  sheet: "tw:material-paper:[:root:root:has(#app.mode-library)_&]:[background:var(--ds-print-sheet-surface)] tw:material-paper:[:root:root:has(#app.mode-library)_&]:[backdrop-filter:none] tw:material-paper:[:root:root:has(#app.mode-library)_&]:[-webkit-backdrop-filter:none] tw:material-paper:[:root:root_&]:[box-shadow:var(--ds-print-sheet-shadow)]",
  /** Such a sheet ends in its own worn edge, not in a line (a warning keeps its red one). */
  sheetEdge: "tw:material-paper:[:root:root_&]:border-transparent",
  /** A window over the page (scan, confirmations): the same thick card, opaque, ending in its worn edge (D56). */
  panel: "tw:material-paper:[:root:root_&]:[background:var(--ds-print-sheet-surface)] tw:material-paper:[:root:root_&]:[box-shadow:var(--ds-print-sheet-shadow)]",
  /**
   * Where a form asks for something, the card is hollowed out to write in: the wall toward the lamp
   * in shade, the lower lip lit. What a password manager fills in keeps the hollow's floor: the
   * browser's own colour can't be overridden, only covered (an inset shadow lies above it).
   */
  hollow: "tw:material-paper:[:root:root_&]:rounded-card tw:material-paper:[:root:root_&]:relief-tray tw:material-paper:[:root:root_&]:surface-print-hollow-surface tw:material-paper:[:root:root_&]:[&:focus]:shadow-print-hollow-focus tw:material-paper:[:root:root_&]:[&:autofill]:shadow-print-hollow-filled tw:material-paper:[:root:root_&]:[&:autofill]:bg-clip-padding tw:material-paper:[:root:root_&]:[&:autofill]:[-webkit-text-fill-color:var(--ds-ink)] tw:material-paper:[:root:root_&]:[&:autofill:focus]:shadow-print-hollow-filled-focus",
  /** What was written there is not right: its rim in the warning's red. */
  hollowInvalid: "tw:material-paper:[:root:root_&]:[&:not(:focus)]:shadow-print-hollow-invalid",
  /** The one thing that can't be undone: a piece of the warning's red card, standing like the others. */
  danger: "tw:material-paper:[:root:root_&]:relief-raised tw:material-paper:[:root:root_&]:[&:active]:relief-pressed",
  /** A switch: a disc of ivory in a groove; on, the groove's floor is gold (D56). */
  switchTrack: "tw:material-paper:[:root:root_&]:border-transparent tw:material-paper:[:root:root_&]:shadow-print-groove-shadow",
  switchOff: "tw:material-paper:[:root:root_&]:surface-print-groove-surface",
  /** The same for a switch that is one button and draws its disc itself (metronome, starting tones). */
  switchOne: "tw:material-paper:[:root:root_&]:[background:var(--ds-print-groove-surface)] tw:material-paper:[:root:root_&]:shadow-print-groove-shadow tw:material-paper:[:root:root_&]:[&[aria-checked='true']]:[background:var(--ds-accent)] tw:material-paper:[:root:root_&]:after:[background:var(--ds-print-disc-surface)] tw:material-paper:[:root:root_&]:after:[box-shadow:var(--ds-print-disc-shadow)]",
  /** A box to tick: a small hollow, its tick in gold (or the voice's own colour). */
  tick: "tw:material-paper:appearance-none tw:material-paper:[:root:root_&]:surface-print-groove-surface tw:material-paper:[:root:root_&]:shadow-print-groove-shadow tw:material-paper:rounded-indicator tw:material-paper:before:content-(--ds-content-empty) tw:material-paper:before:block tw:material-paper:before:size-full tw:material-paper:before:[clip-path:var(--ds-print-tick)] tw:material-paper:before:[background:var(--c,var(--ds-accent))] tw:material-paper:[&:not(:checked)]:before:opacity-opacity-hidden",
  switchThumb: "tw:material-paper:[:root:root_&]:[background:var(--ds-print-disc-surface)] tw:material-paper:[:root:root_&]:[box-shadow:var(--ds-print-disc-shadow)]",
  /** How far something has come: a groove in the card, filled as it goes. */
  progress: "tw:material-paper:[:root:root_&]:[&_progress]:appearance-none tw:material-paper:[:root:root_&]:[&_progress]:rounded-pill tw:material-paper:[:root:root_&]:[&_progress]:overflow-hidden tw:material-paper:[:root:root_&]:[&_progress]:surface-print-groove-surface tw:material-paper:[:root:root_&]:[&_progress]:shadow-print-groove-shadow tw:material-paper:[:root:root_&]:[&_progress::-webkit-progress-bar]:bg-transparent tw:material-paper:[:root:root_&]:[&_progress::-webkit-progress-value]:bg-transcription-accent tw:material-paper:[:root:root_&]:[&_progress::-moz-progress-bar]:bg-transcription-accent",
  /** A line between two parts of a sheet is scored into it, its far lip lit. */
  scored: "tw:material-paper:[:root:root_&]:[border-bottom-color:var(--ds-print-fold-shade)] tw:material-paper:[:root:root_&]:shadow-print-score-lip",
  /** A sheet lying on the page that is no song (a scan at work): the cards' paper, straight cut. */
  slip: "tw:material-paper:[:root:root_&]:border-transparent tw:material-paper:[:root:root_&]:[background:var(--ds-print-card-surface)] tw:material-paper:[:root:root_&]:[box-shadow:var(--ds-print-slip-shadow)]",
  /** Below another level (transport): the score's lip. */
  litTop: "tw:material-paper:[:root:root_&]:[border-top-color:var(--ds-print-fold-shade)] tw:material-paper:[:root:root_&]:[box-shadow:var(--ds-print-fold-lip)]",
  /** A tray pressed into the card (tempo, key): its upper wall in shade, its lower lip lit. */
  tray: "tw:material-paper:[:root:root_&]:relief-tray tw:material-paper:[:root:root_&]:surface-print-tray-surface",
  /** Gold stamped into the card (Tiefpraegung): its own foil surface, so the filter shades only the gold. */
  goldDeboss: "tw:material-paper:surface-wordmark-surface tw:material-paper:[-webkit-background-clip:var(--ds-wordmark-vendor-clip)] tw:material-paper:[background-clip:var(--ds-wordmark-clip)] tw:material-paper:text-transparent tw:material-paper:[filter:var(--ds-print-gold-filter)]",
  /** Pressed, a control sinks into the paper and springs back when let go. */
  press: "tw:material-paper:[transition:var(--ds-print-press-transition)] tw:material-paper:[&:active]:[scale:var(--ds-print-press-scale)] tw:material-paper:[&:active]:[translate:var(--ds-print-press-shift)] tw:material-paper:[&:active]:[transition-duration:var(--ds-print-press-in-duration)]",
} as const;
/** The slide itself, as one thing moving in its tray (behavior/slide.ts); it looks like the chosen half it stands for. */
export const trayThumbRecipe = "tw:absolute tw:top-flush tw:left-flush tw:rounded-menu tw:pointer-events-none tw:surface-player-segment-active-surface tw:elevation-player-segment-active-shadow tw:material-paper:[:root:root_&]:[background:var(--ds-print-slide-surface)] tw:material-paper:[:root:root_&]:relief-slide";
