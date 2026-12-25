import { dialogPresentationRecipe, type DialogOptions } from "./overlays";
import { emptyStateRecipe } from "./display";
import { normalizeRecipe } from "./normalize";
import { accountStyles } from "./account";
import { printStyles } from "./print";
/** D02/D08/D12/D13: library controls, cards and overlays share named semantic slots. */
const libraryStyles = {
  button: "tw:[:where(&)]:font-inherit tw:[:where(&)]:font-family-inherit tw:[:where(&)]:text-inherit tw:[:where(&)]:surface-material-clear tw:[:where(&)]:border-0 tw:[:where(&)]:p-flush tw:[:where(&)]:cursor-pointer tw:[&:disabled]:cursor-default tw:[&:disabled]:opacity-opacity-disabled tw:[&:focus-visible]:[outline:var(--ds-library-button-outline)] tw:[&:focus-visible]:outline-offset-(--ds-space-micro)",
  modeBtn: "tw:inline-flex tw:items-center tw:gap-inline tw:text-body tw:font-weight-label tw:max-phone-wide-inclusive:justify-center tw:h-library-mode-btn-height-neu tw:p-choice-padding tw:border-0 tw:rounded-icon tw:surface-choice-surface tw:[-webkit-backdrop-filter:none] tw:backdrop-filter-none tw:text-choice-ink tw:[text-shadow:var(--ds-choice-text-shadow)] tw:shadow-choice-shadow tw:motion-choice-motion tw:[&_.ic]:[filter:var(--ds-choice-icon-filter)] tw:[&:hover]:surface-choice-hover-surface tw:[&:hover]:[transform:var(--ds-choice-hover-transform)] tw:[&:hover]:shadow-choice-hover-shadow tw:[&:active]:transform-none tw:[&:active]:shadow-emboss-pressed tw:[&.last-used]:shadow-choice-recent-shadow",
  search: "tw:flex tw:items-center tw:gap-small tw:w-library-search-width tw:max-w-full tw:h-control-height tw:touch:h-control-target-touch tw:p-library-search-padding tw:rounded-card tw:frame-all-library-search-border tw:surface-material-vellum tw:text-ink-muted tw:[-webkit-backdrop-filter:var(--ds-material-filter)] tw:[backdrop-filter:var(--ds-material-filter)] tw:border-material-edge tw:shadow-material-highlight tw:[&_input]:flex-1 tw:[&_input]:min-w-flush tw:[&_input]:border-0 tw:[&_input]:bg-none tw:[&_input]:outline-none tw:[&_input]:text-ink tw:[&_input]:text-button tw:[&:focus-within]:border-ink-secondary tw:max-panel:w-(--ds-library-search-width-narrow) tw:max-compact-inclusive:w-auto tw:max-compact-inclusive:flex-1 tw:max-compact-inclusive:min-w-flush tw:reduced-transparency:[-webkit-backdrop-filter:none] tw:reduced-transparency:backdrop-filter-none tw:reduced-transparency:surface-surface-raised",
  banner: "tw:max-w-library-banner-max-width tw:m-library-banner-margin tw:flex tw:items-center tw:justify-between tw:gap-content tw:p-library-banner-padding tw:rounded-card tw:surface-material-vellum tw:frame-all-library-banner-border tw:text-ink-secondary tw:text-toast tw:[-webkit-backdrop-filter:var(--ds-material-filter)] tw:[backdrop-filter:var(--ds-material-filter)] tw:border-material-edge tw:shadow-material-highlight tw:[&_b]:block tw:[&_b]:text-ink tw:[&_b]:text-button tw:[&_b]:mb-stroke-focus tw:[&.muted]:surface-material-clear tw:reduced-transparency:[-webkit-backdrop-filter:none] tw:reduced-transparency:backdrop-filter-none tw:reduced-transparency:surface-surface-raised",
  // D68, D71: a booklet that opens over the page (opening.ts moves it): its picture, and beneath that the left page.
  opening: "tw:absolute tw:inset-flush tw:z-(--ds-opening-layer) tw:overflow-hidden tw:contain-strict tw:[&.is-closing]:pointer-events-none",
  openingPicture: "tw:absolute tw:inset-flush tw:size-full",
  openingPage: "tw:absolute tw:inset-y-flush tw:left-flush tw:overflow-hidden tw:origin-top-left tw:will-change-transform tw:[background:var(--ds-page-background)]",
  // D67: the repertoire as booklets lying on the cloth, or as one printed index sheet.
  songGrid: "tw:list-none tw:m-library-song-grid-margin tw:p-flush tw:max-w-library-song-grid-max-width",
  booklets: "tw:grid tw:grid-cols-(--ds-booklet-columns) tw:gap-(--ds-booklet-gap) tw:max-panel:grid-cols-(--ds-booklet-columns-tablet) tw:max-panel:gap-(--ds-booklet-gap-tablet) tw:max-compact-inclusive:grid-cols-(--ds-booklet-columns-phone) tw:max-compact-inclusive:gap-(--ds-booklet-gap-phone)",
  index: "tw:relative tw:p-(--ds-index-padding) tw:rounded-(--ds-booklet-sheet-corners) tw:[background:var(--ds-booklet-sheet-surface)] tw:[box-shadow:var(--ds-booklet-leaves-thin),var(--ds-booklet-shadow)] tw:max-compact-inclusive:mx-(--ds-index-phone-overhang) tw:max-compact-inclusive:p-(--ds-index-padding-phone)",
  songCard: "tw:relative tw:[&[data-id]]:touch-callout-none tw:[&[data-id]]:select-none tw:[&.lifted]:z-toolbar tw:[&.lifted]:pointer-events-none",
  booklet: "tw:grid tw:aspect-(--ds-booklet-shape) tw:rounded-(--ds-booklet-corners) tw:[background:var(--ds-booklet-surface)] tw:[--ds-booklet-leaves:var(--ds-booklet-leaves-thin)] tw:[&[data-leaves=slim]]:[--ds-booklet-leaves:var(--ds-booklet-leaves-slim)] tw:[&[data-leaves=full]]:[--ds-booklet-leaves:var(--ds-booklet-leaves-full)] tw:[&[data-leaves=thick]]:[--ds-booklet-leaves:var(--ds-booklet-leaves-thick)] tw:[box-shadow:var(--ds-booklet-leaves),var(--ds-booklet-shadow)] tw:[transition:var(--ds-booklet-motion)] tw:motion-reduce:transition-none tw:pointer-motion:[&:hover]:[transform:var(--ds-booklet-lift)] tw:pointer-motion:[&:hover]:[box-shadow:var(--ds-booklet-leaves),var(--ds-booklet-shadow-lifted)] tw:[&.lifted]:[box-shadow:var(--ds-booklet-leaves),var(--ds-booklet-shadow-lifted)] tw:[&.lifted]:transition-none tw:[&:has(>.song-open:focus-visible)]:[outline:var(--ds-library-button-outline)] tw:[&:has(>.song-open:focus-visible)]:outline-offset-(--ds-space-compact)",
  row: "tw:list-none tw:border-b tw:border-(--ds-booklet-row-rule) tw:last:border-b-0 tw:[&:hover]:bg-(--ds-booklet-row-hover) tw:[&.lifted]:[background:var(--ds-booklet-paper)] tw:[&.lifted]:border-transparent tw:[&.lifted]:[box-shadow:var(--ds-booklet-shadow-lifted)] tw:[&:has(>.song-open:focus-visible)]:[outline:var(--ds-library-button-outline)]",
  indexGrid: "tw:grid tw:items-center tw:w-full tw:grid-cols-(--ds-index-columns) tw:gap-(--ds-index-gap) tw:p-(--ds-index-row-padding) tw:max-panel:grid-cols-(--ds-index-columns-tablet) tw:max-panel:gap-row tw:max-compact-inclusive:grid-cols-(--ds-index-columns-phone) tw:max-compact-inclusive:gap-control tw:max-compact-inclusive:p-(--ds-index-row-padding-phone)",
  indexHead: "tw:list-none tw:min-h-(--ds-index-head-height) tw:border-b tw:border-(--ds-booklet-head-rule) tw:max-compact-inclusive:hidden",
  indexWord: "tw:[font:var(--ds-index-head-font)] tw:tracking-(--ds-index-head-tracking) tw:text-ink-secondary tw:text-left",
  indexSort: "tw:min-h-(--ds-index-head-height) tw:touch:min-h-control-target-touch tw:[&[aria-pressed=true]]:text-ink tw:[&[aria-pressed=true]]:font-weight-label tw:[&:hover]:text-ink",
  songOpen: "tw:relative tw:min-w-flush tw:[&:focus-visible]:outline-none",
  bookletOpen: "tw:flex tw:flex-col tw:items-center tw:text-center tw:p-(--ds-booklet-padding)",
  rowOpen: "tw:min-h-(--ds-index-row-height) tw:text-left tw:max-compact-inclusive:min-h-(--ds-index-row-height-phone)",
  cover: "tw:block tw:pointer-events-none tw:[&[data-light]]:opacity-opacity-hidden tw:[&[data-light]]:[transition:var(--ds-booklet-light-motion)] tw:motion-reduce:[&[data-light]]:transition-none tw:[.is-lit_&[data-light]]:opacity-opacity-visible",
  bookletCover: "tw:absolute tw:inset-flush tw:size-full",
  strip: "tw:col-start-1 tw:row-start-1 tw:w-full tw:h-(--ds-index-strip-height)",
  strips: "tw:grid tw:min-w-flush",
  songBody: "tw:min-w-flush",
  songBy: "tw:[font:var(--ds-booklet-by-font)] tw:tracking-(--ds-booklet-by-tracking) tw:uppercase tw:text-ink-secondary tw:min-h-row tw:max-w-full tw:wrap-anywhere",
  songFoot: "tw:mt-auto tw:[font:var(--ds-booklet-foot-font)] tw:tracking-(--ds-booklet-foot-tracking) tw:text-ink-secondary tw:max-w-full",
  songFact: "tw:[font:var(--ds-index-text-font)] tw:text-ink-secondary tw:min-w-flush tw:wrap-anywhere",
  wideOnly: "tw:max-panel:hidden",
  notPhone: "tw:max-compact-inclusive:hidden",
  figure: "tw:text-right tw:tabular-nums",
  songNumber: "tw:[font:var(--ds-index-note-font)] tw:text-right tw:tabular-nums tw:text-ink-secondary tw:max-compact-inclusive:text-left",
  songNote: "tw:[font:var(--ds-index-note-font)] tw:text-ink-secondary tw:ml-control tw:whitespace-nowrap",
  phoneLine: "tw:hidden tw:max-compact-inclusive:block tw:[font:var(--ds-index-note-font)] tw:text-ink-secondary tw:mt-micro",
  songTitle: "tw:max-w-full tw:wrap-break-word tw:[font-family:var(--ds-type-library-song-font-family)] tw:[font-weight:var(--ds-type-library-song-font-weight)] tw:[letter-spacing:var(--ds-type-library-song-letter-spacing)] tw:[font-synthesis:var(--ds-type-library-song-font-synthesis)] tw:text-ink",
  bookletTitle: "tw:block tw:mt-segment-dense tw:text-balance tw:text-(length:--ds-booklet-title-size) tw:leading-(--ds-booklet-title-leading) tw:[&[data-long]]:text-(length:--ds-booklet-title-size-long)",
  rowTitle: "tw:text-(length:--ds-index-title-size) tw:leading-(--ds-booklet-title-leading) tw:max-compact-inclusive:text-(length:--ds-index-title-size-phone)",
  songMore: "tw:absolute tw:text-ink-secondary tw:text-center tw:[&:hover]:text-ink",
  bookletMore: "tw:[inset:var(--ds-booklet-more-inset)] tw:desk:opacity-opacity-hidden tw:desk:[.song-card:hover_&]:opacity-opacity-visible tw:desk:[.song-card:focus-within_&]:opacity-opacity-visible",
  rowMore: "tw:right-flush tw:top-1/2 tw:-translate-y-1/2",
  emptyNote: "tw:col-span-full tw:min-w-flush tw:p-flush tw:col-span-full tw:list-none",
  soundPrompt: "tw:fixed tw:left-center tw:top-library-sound-prompt-top tw:z-dialog tw:hidden tw:items-center tw:gap-inline tw:p-library-sound-prompt-padding tw:border-0 tw:rounded-pill tw:surface-ink tw:text-surface-sunken tw:type-library-sound-prompt-font tw:[white-space:var(--ds-library-sound-prompt-white-space)] tw:max-w-library-sound-prompt-max-width tw:shadow-library-sound-prompt-box-shadow tw:[transform:var(--ds-library-sound-prompt-transform)] tw:[cursor:var(--ds-library-sound-prompt-cursor)] tw:[&.show]:inline-flex tw:[&_svg]:w-action tw:[&_svg]:h-action",
  paperList: "tw:grid tw:gap-inline tw:mt-row",
  paperOption: "tw:grid tw:grid-cols-paper-options tw:gap-row tw:items-center tw:p-small tw:rounded-card tw:frame-all-library-paper-option-border tw:text-left tw:motion-library-paper-option-transition tw:[&:hover]:border-rule-strong tw:[&[aria-checked=true]]:border-ink tw:[&[aria-checked=true]]:surface-paper-selected-surface tw:max-phone-inclusive:grid-cols-1",
  paperSwatch: "tw:text-start tw:w-library-paper-swatch-width tw:h-library-paper-swatch-height tw:rounded-menu tw:block tw:surface-library-paper-swatch-background tw:overflow-clip tw:max-phone-inclusive:w-full",
  paperText: "tw:text-start tw:grid tw:gap-compact tw:text-note tw:leading-library-paper-text-line-height tw:text-ink-secondary tw:[&_b]:text-ink tw:[&_b]:text-button",
  landingAside: "tw:text-body-small",
  landingEmpty: emptyStateRecipe().root + " tw:[&>p]:m-flush tw:[&>p]:font-control tw:[&>p]:leading-leading-body tw:[&>p:first-child]:text-body tw:[&>p:first-child]:font-weight-label tw:[&>p:first-child]:text-ink tw:[&>p:not(:first-child)]:text-body-small tw:[&>p:not(:first-child)]:text-ink-secondary tw:[&[hidden]]:hidden!",
  searchInput: "tw:font-inherit tw:font-family-inherit tw:text-inherit tw:p-library-search-input-padding",
  promptBody: "tw:m-flush tw:text-ink-secondary tw:select-text tw:font-smoothing-inherit tw:locale-inherit tw:tap-highlight-inherit",
  promptActions: "tw:flex tw:justify-end tw:gap-inline tw:mt-snug",
  menu: "tw:grid",
  menuItem: "tw:flex tw:items-center tw:gap-control tw:min-h-touch tw:p-library-menu-item-padding tw:border-0 tw:rounded-control tw:font-inherit tw:font-family-inherit tw:text-button tw:font-weight-label tw:[:where(&)]:text-inherit tw:surface-material-clear tw:text-left tw:cursor-pointer tw:motion-library-menu-item-transition tw:[&:hover]:outline-none tw:[&:focus-visible]:outline-none tw:[&:disabled]:cursor-default tw:[&:disabled]:opacity-opacity-disabled tw:[&_.ic]:w-action tw:[&_.ic]:h-action tw:[&_.ic]:text-ink-secondary tw:[&[aria-checked=true]_.ds-library-menu-check]:text-component-menu-check tw:[&_.ic.ds-library-menu-chevron]:w-content tw:[&_.ic.ds-library-menu-chevron]:h-content tw:[&_.ic.ds-library-menu-chevron]:motion-library-menu-item-transition-phone tw:[&[aria-expanded=true]_.ds-library-menu-chevron]:[transform:var(--ds-library-menu-item-transform)]",
  menuCheck: "tw:text-start tw:ml-auto tw:text-ink-secondary tw:font-inherit tw:font-family-inherit tw:cursor-inherit tw:text-inherit tw:select-text tw:font-smoothing-inherit tw:locale-inherit tw:tap-highlight-inherit",
  menuValue: "tw:ml-auto tw:text-ink-secondary tw:font-weight-medium",
  menuSub: "tw:grid",
  menuOption: "tw:min-h-toolbar! tw:font-weight-medium!",
  menuDanger: "tw:text-danger tw:[&_.ic]:text-danger!",
  offlineUpdate: "tw:flex-none tw:self-end tw:m-small tw:max-w-full tw:whitespace-normal",
  link: "tw:min-h-flush tw:touch:min-h-control-target-touch tw:touch:min-w-control-target-touch tw:max-w-full tw:wrap-anywhere tw:text-label tw:font-weight-label tw:text-ink-secondary tw:p-library-link-padding tw:rounded-tile-dense tw:text-center tw:[&:hover]:text-ink tw:[&.ds-library-landing-aside]:text-body-small",
  tag: "tw:[font:var(--ds-index-note-font)] tw:text-ink-secondary",
  bookletMark: "tw:absolute tw:[inset:var(--ds-booklet-mark-inset)] tw:pointer-events-none",
  rowMark: "tw:inline-block tw:align-middle tw:ml-control",
} as const;
export const libraryParts = ["song-grid","song-index","index-head","index-word","index-word-wide","index-word-figure","song-body","booklet-cover","row-cover","row-covers","booklet-title","row-title","booklet-by","booklet-foot","row-number","row-fact","row-fact-wide","row-figure","row-fact-voices","row-note","row-phone","banner","paper-list","paper-swatch","paper-text","landing-empty","landing-aside","empty-note","opening","opening-picture","opening-page"] as const;
export type LibraryPart = (typeof libraryParts)[number];
const parts = {
  "opening": "ds-library-opening " + libraryStyles.opening,
  "opening-picture": libraryStyles.openingPicture,
  "opening-page": libraryStyles.openingPage,
  "song-grid": "ds-library-song-grid song-grid " + libraryStyles.songGrid + " " + libraryStyles.booklets,
  "song-index": "ds-library-song-index song-grid " + libraryStyles.songGrid + " " + libraryStyles.index,
  "index-head": "song-index-head " + libraryStyles.indexGrid + " " + libraryStyles.indexHead,
  "index-word": libraryStyles.indexWord,
  "index-word-wide": libraryStyles.indexWord + " " + libraryStyles.wideOnly,
  "index-word-figure": libraryStyles.indexWord.replace(" tw:text-left","") + " " + libraryStyles.figure + " " + libraryStyles.wideOnly,
  "song-body": "song-body " + libraryStyles.songBody,
  "booklet-cover": "ds-library-cover cover " + libraryStyles.cover + " " + libraryStyles.bookletCover,
  "row-cover": "ds-library-cover cover " + libraryStyles.cover + " " + libraryStyles.strip,
  "row-covers": libraryStyles.strips,
  "booklet-title": "ds-library-song-title song-title " + libraryStyles.songTitle + " " + libraryStyles.bookletTitle + " " + printStyles.display,
  "row-title": "ds-library-song-title song-title " + libraryStyles.songTitle + " " + libraryStyles.rowTitle + " " + printStyles.display,
  "booklet-by": "song-by " + libraryStyles.songBy + " " + printStyles.fine,
  "booklet-foot": "song-foot " + libraryStyles.songFoot + " " + printStyles.fine,
  "row-number": "song-number " + libraryStyles.songNumber,
  "row-fact": "song-by " + libraryStyles.songFact + " " + libraryStyles.notPhone,
  "row-fact-voices": "song-voices " + libraryStyles.songFact + " " + libraryStyles.notPhone,
  "row-fact-wide": libraryStyles.songFact + " " + libraryStyles.wideOnly,
  "row-figure": libraryStyles.songFact + " " + libraryStyles.figure + " " + libraryStyles.wideOnly,
  "row-note": "song-note " + libraryStyles.songNote + " " + libraryStyles.notPhone,
  "row-phone": "song-phone-line " + libraryStyles.phoneLine,
  "banner": "ds-library-banner banner" + " " + libraryStyles.banner,
  "paper-list": "ds-library-paper-list paper-list" + " " + libraryStyles.paperList,
  "paper-swatch": "ds-library-paper-swatch paper-swatch" + " " + libraryStyles.paperSwatch,
  "paper-text": "ds-library-paper-text paper-text" + " " + libraryStyles.paperText,
  "landing-empty": "ds-library-landing-empty landing-empty" + " " + libraryStyles.landingEmpty,
  "landing-aside": "ds-library-landing-aside landing-aside" + " " + libraryStyles.landingAside,
  "empty-note": "ds-library-empty-note empty-note" + " " + libraryStyles.emptyNote,
};
export function libraryPartRecipe(part: LibraryPart) { return normalizeRecipe(parts[part]); }
const controls = {
  "ensemble-switch": "ds-library-button ds-navigation-switch ens-switch" + " " + libraryStyles.button + " " + accountStyles.navigationSwitch,
  "ensemble-other": "ds-library-button ds-navigation-other ded-other" + " " + libraryStyles.button + " " + accountStyles.navigationOther,
  "device-link": "ds-library-button ds-library-link" + " " + libraryStyles.button + " " + libraryStyles.link,
  "landing-link": "ds-library-button ds-library-link" + " " + libraryStyles.button + " " + libraryStyles.link,
  "landing-aside": "ds-library-button ds-library-link ds-library-landing-aside" + " " + libraryStyles.button + " " + libraryStyles.link + " " + libraryStyles.landingAside,
  "library-open": "ds-library-button ds-library-song-open song-open " + libraryStyles.button + " " + libraryStyles.songOpen + " " + libraryStyles.bookletOpen,
  "library-row-open": "ds-library-button ds-library-song-open song-open " + libraryStyles.button + " " + libraryStyles.songOpen + " " + libraryStyles.indexGrid + " " + libraryStyles.rowOpen,
  "library-sort": "ds-library-button " + libraryStyles.button + " " + libraryStyles.indexWord + " " + libraryStyles.indexSort,
  "landing-mode": "ds-library-button ds-library-mode-btn mode-btn" + " " + libraryStyles.button + " " + libraryStyles.modeBtn,
  "paper-choice": "ds-library-button ds-library-paper-option" + " " + libraryStyles.button + " " + libraryStyles.paperOption,
  "sound-prompt": "ds-library-button ds-library-sound-prompt" + " " + libraryStyles.button + " " + libraryStyles.soundPrompt,
} as const;
export type LibraryControl = keyof typeof controls;
export function libraryControlRecipe(variant: LibraryControl) { return controls[variant]; }
export function libraryCardRecipe(form: "booklet"|"row" = "booklet") { return "ds-library-song-card song-card " + libraryStyles.songCard + " " + accountStyles.songCard + " " + (form === "row" ? libraryStyles.row : "ds-library-booklet " + libraryStyles.booklet); }
export function libraryMoreRecipe(form: "booklet"|"row" = "booklet") { return "ds-library-button ds-library-song-more song-more " + libraryStyles.button + " " + libraryStyles.songMore + " " + (form === "row" ? libraryStyles.rowMore : libraryStyles.bookletMore) + " tw:inline-grid tw:place-items-center tw:flex-none tw:size-toolbar tw:touch:min-w-control-target-touch tw:touch:min-h-control-target-touch tw:rounded-icon"; }
export function libraryBadgeRecipe(variant:"tag"|"prepared"|"prepared-row") { return variant==="tag" ? "ds-library-tag tag " + libraryStyles.tag : "ds-offline-mark offline-mark " + accountStyles.offlineMark + " " + (variant === "prepared" ? libraryStyles.bookletMark : libraryStyles.rowMark); }
export function offlineUpdateRecipe() { return "ds-library-offline-update" + " " + libraryStyles.offlineUpdate; }
export function librarySearchRecipe() { return {root:"ds-library-search" + " " + libraryStyles.search + " " + printStyles.field,label:"tw:sr-only",control:"ds-library-search-input" + " " + libraryStyles.searchInput + " tw:rounded-field",hint:"tw:sr-only",error:"tw:sr-only"}; }
export function libraryMenuRecipe() { return {option:"ds-library-menu-option " + libraryStyles.menuOption,value:"ds-library-menu-value " + libraryStyles.menuValue,chevron:"ds-library-menu-chevron",sub:"ds-library-menu-sub " + libraryStyles.menuSub,root:"ds-library-menu" + " " + libraryStyles.menu,item:"ds-library-menu-item ds-menu-item" + " " + libraryStyles.menuItem,danger:"ds-library-menu-danger" + " " + libraryStyles.menuDanger,check:"ds-library-menu-check" + " " + libraryStyles.menuCheck}; }
/** D12 forms/panels stay centered; D48 small menus can use anchored geometry. */
export function libraryDialogRecipe(variant:"library-prompt"|"library-sheet"|"library-popover", destructive = false, presentation: DialogOptions["presentation"] = "centered") {
 return {
  panel: "ds-library-overlay " + (variant === "library-sheet" ? "ds-library-sheet " : variant === "library-popover" ? "ds-library-popover " : "ds-library-prompt ") + dialogPresentationRecipe(presentation) + (presentation === "centered" ? " tw:w-width-sheet " : " ") + "tw:fixed tw:h-fit tw:box-border tw:overflow-auto tw:overscroll-contain tw:outline-none tw:font-body tw:text-body tw:leading-leading-body tw:text-ink tw:bg-surface-raised tw:border-(length:--ds-stroke-thin) tw:border-solid " + (destructive ? "tw:border-danger" : "tw:border-rule-strong") + " " + printStyles.float + " " + printStyles.sheet + (destructive ? "" : " " + printStyles.sheetEdge) + " tw:shadow-component-overlay-shadow tw:motion-library-prompt-transition tw:data-[panel-state=entering]:opacity-opacity-hidden tw:data-[panel-state=closing]:opacity-opacity-hidden tw:motion-reduce:transition-none tw:[&_form:empty]:hidden",
  content:"ds-library-overlay-content tw:grid tw:gap-row tw:min-w-flush",
  header:"ds-library-sheet-head tw:flex tw:items-center tw:justify-between tw:gap-group tw:[.ds-library-overlay:has(.ds-library-menu)_&]:pl-control",
  title:"ds-library-sheet-title tw:m-flush tw:font-body tw:text-dialog tw:font-weight-strong tw:leading-leading-label tw:wrap-anywhere",
  body:"ds-library-prompt-body " + libraryStyles.promptBody,
  actions:"ds-library-prompt-actions " + libraryStyles.promptActions + " tw:flex-wrap",
 };
}
