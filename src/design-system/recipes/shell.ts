import { printStyles } from "./print";
export {accountStageRecipe, brandRecipe} from "./auth";
/** Named structural recipes. Values come from semantic roles; hooks remain available to behavior.
 * These native containers inherit their typography; controls use the normalized shared primitives. */

export function appShellRecipe() {
  return {
    root: "tw:flex tw:flex-col tw:h-app-height tw:w-full tw:overflow-hidden tw:motion-app-transition tw:[&.arriving]:opacity-opacity-hidden tw:[&.arriving]:pointer-events-none tw:[&.arriving]:[transition:none] tw:relative tw:z-app-z-index",
    view: "view tw:hidden tw:flex-1 tw:min-h-flush",
    landing: "tw:[#app.mode-landing_&]:flex tw:relative tw:select-none tw:select-none tw:touch-callout-none tw:flex-col tw:items-center tw:justify-center-safe tw:gap-landing-gap tw:p-landing-padding tw:box-border tw:overflow-y-auto tw:overflow-x-hidden tw:[&>*]:shrink-0 tw:[:root[data-title='zeile']_&]:gap-landing-gap-written tw:[:root[data-title='zeile']_&]:pb-landing-padding-bottom tw:[:root[data-title='buehne']_&]:gap-landing-gap-written tw:[:root[data-title='buehne']_&]:pb-landing-padding-bottom",
    library: "tw:[#app.mode-library_&]:flex tw:relative tw:flex-col",
    player: "tw:[#app.mode-player_&]:grid",
    overview: "overview tw:reduced-transparency:[-webkit-backdrop-filter:none] tw:reduced-transparency:[backdrop-filter:none] tw:reduced-transparency:surface-surface-raised",
    stage: "stage tw:surface-material-stage-background tw:material-paper:[:root:root_&]:[background:var(--ds-print-stage-shadow)]",
    layer: "stage-layer tw:absolute tw:inset-flush tw:w-full tw:h-full tw:pointer-events-none tw:opacity-opacity-hidden tw:will-change-(--ds-compositor-opacity)",
  } as const;
}

export function landingRecipe() {
  return {
    name: "landing-name tw:relative tw:m-flush tw:type-landing-name-font tw:tracking-landing-name-letter-spacing tw:text-center tw:animate-landing-name-animation tw:[:root[data-start='neu']_&]:[line-height:0] tw:[:root[data-start='neu']_&_.ink]:block tw:[:root[data-start='neu']_&_.ink]:absolute tw:[:root[data-start='neu']_&_.ink]:[filter:var(--ds-material-landing-name-ink-filter)] tw:[:root[data-start='neu']_&_.ink]:animate-landing-name-ink-animation tw:[:root[data-start='neu']_&_.ink]:[-webkit-mask-image:linear-gradient(var(--ds-writing-mask-angle),_var(--ds-writing-mask-ink)_calc(var(--written)_-_var(--ds-writing-mask-feather)),_transparent_var(--written))] tw:[:root[data-start='neu']_&_.ink]:[mask-image:linear-gradient(var(--ds-writing-mask-angle),_var(--ds-writing-mask-ink)_calc(var(--written)_-_var(--ds-writing-mask-feather)),_transparent_var(--written))] tw:motion-safe:[:root[data-start='neu']_&_.ink]:animate-landing-name-ink-animation-write tw:motion-reduce:[:root[data-start='neu']_&_.ink]:animate-none tw:motion-safe:[:root[data-start='neu']_&_.ls-score]:animate-none tw:motion-safe:[:root[data-start='neu']_&_.ls-score]:opacity-opacity-hidden tw:motion-safe:[:root[data-start='neu']_&_.ls-name.score-in_.ls-score]:animate-landing-score-entry tw:motion-safe:[:root[data-start='neu']_&_.ls-name.score-aside_.ls-score]:motion-landing-score-aside tw:[:root[data-title='zeile']_&]:animate-none tw:[:root[data-title='zeile']_&_.ls-score]:opacity-opacity-hidden tw:[:root[data-title='zeile']_&_.ls-score]:[filter:var(--ds-landing-name-title-score-filter)] tw:[:root[data-title='zeile']_&_.ls-name.score-in_.ls-score]:animate-landing-staff-entry tw:motion-reduce:[:root[data-title='zeile']_&_.ls-score]:opacity-opacity-visible tw:[:root[data-title='buehne']_&]:animate-none tw:[:root[data-title='buehne']_&_.ls-score]:opacity-opacity-hidden tw:[:root[data-title='buehne']_&_.ls-score]:[filter:var(--ds-landing-name-title-score-filter-stage)] tw:[:root[data-title='buehne']_&_.ls-score]:motion-landing-name-title-score-transition tw:[:root[data-title='buehne']_&_.ls-name.score-in_.ls-score]:animate-landing-stage-entry tw:[:root[data-title='buehne']_&_.ls-name.lit_.ls-score]:[filter:var(--ds-landing-lit-filter)] tw:motion-reduce:[:root[data-title='buehne']_&_.ls-score]:opacity-opacity-visible",
    modes: "landing-modes tw:relative tw:flex tw:gap-control tw:flex-wrap tw:justify-center tw:animate-landing-modes-animation tw:max-phone-wide-inclusive:flex-col tw:max-phone-wide-inclusive:w-full tw:max-phone-wide-inclusive:max-w-landing-modes-max-width tw:[:root[data-title='zeile']_&]:[animation-delay:var(--ds-landing-modes-animation-delay)] tw:[:root[data-title='buehne']_&]:[animation-delay:var(--ds-landing-modes-animation-delay-stage)]",
    choice: "landing-choice tw:min-w-flush tw:max-w-full tw:relative tw:flex tw:flex-col tw:items-center tw:gap-content tw:w-full tw:[.no-ensemble_&]:items-center tw:[.no-ensemble_&]:text-center",
    dedication: "landing-dedication tw:m-landing-dedication-margin tw:flex tw:items-baseline tw:justify-center tw:flex-wrap tw:gap-x-landing-dedication-column-gap tw:type-landing-dedication-font tw:[animation:rise_var(--ds-duration-dedication-enter)_var(--ded-delay,_var(--ded-wait))_var(--ds-ease-standard)_both] tw:motion-safe:[&.written_.ded-name]:[animation:ink-write_var(--ds-duration-dedication-write)_var(--ds-ease-writing)_calc(var(--ded-delay,_var(--ded-wait))_+_var(--ds-delay-dedication-write))_both]",
    dedicationName: "ded-name tw:max-w-full tw:wrap-anywhere tw:hyphens-auto tw:inline-block tw:p-ded-name-padding tw:surface-material-ded-name-background tw:[-webkit-background-clip:var(--ds-material-ded-name-vendor-background-clip)] tw:[background-clip:var(--ds-material-ded-name-background-clip)] tw:text-transparent tw:[filter:var(--ds-material-ded-name-filter)] tw:[-webkit-mask-image:linear-gradient(var(--ds-writing-mask-angle),_var(--ds-writing-mask-ink)_calc(var(--written)_-_var(--ds-writing-mask-feather)),_transparent_var(--written))] tw:[mask-image:linear-gradient(var(--ds-writing-mask-angle),_var(--ds-writing-mask-ink)_calc(var(--written)_-_var(--ds-writing-mask-feather)),_transparent_var(--written))] tw:motion-reduce:[-webkit-mask-image:none] tw:motion-reduce:[mask-image:none]",
  } as const;
}

export function libraryHeaderRecipe() {
  return {
    root: "lib-top tw:flex tw:items-center tw:justify-between tw:gap-control tw:min-h-stage tw:box-border tw:p-library-top-padding tw:frame-bottom-library-top-border-bottom tw:flex-none tw:surface-material-vellum tw:[-webkit-backdrop-filter:var(--ds-material-filter)] tw:[backdrop-filter:var(--ds-material-filter)] tw:elevation-material-library-top-box-shadow tw:reduced-transparency:[-webkit-backdrop-filter:none] tw:reduced-transparency:[backdrop-filter:none] tw:reduced-transparency:surface-surface-raised" + " " + printStyles.board,
    actions: "lib-top-r tw:flex tw:items-center tw:gap-small",
    scroll: "lib-scroll tw:flex-1 tw:overflow-y-auto tw:p-library-scroll-padding tw:max-compact-inclusive:pt-section-dense",
    heading: "lib-head tw:min-w-flush tw:[&>*]:min-w-flush tw:[&_h1]:max-w-full tw:[&_h1]:wrap-anywhere tw:[&_h1]:hyphens-auto tw:max-w-library-head-max-width tw:m-library-head-margin tw:flex tw:items-end tw:justify-between tw:gap-group tw:flex-wrap tw:[&_h1]:m-library-head-h1-margin tw:[&_h1]:type-library-head-h1-font tw:max-compact-inclusive:mb-action tw:[&_h1.ens-title]:mb-snug tw:[&_h1]:[font-family:var(--ds-type-library-heading-font-family)] tw:[&_h1]:[font-weight:var(--ds-type-library-heading-font-weight)] tw:[&_h1]:[font-size:var(--ds-type-library-heading-font-size)] tw:[&_h1]:[line-height:var(--ds-type-library-heading-line-height)] tw:[&_h1]:[letter-spacing:var(--ds-type-library-heading-letter-spacing)] tw:[&_h1]:[text-transform:var(--ds-type-library-heading-text-transform)] tw:[&_h1]:[font-synthesis:var(--ds-type-library-heading-font-synthesis)]" + " " + printStyles.heading,
    count: "tw:m-flush tw:text-ink-secondary tw:text-button" + " " + printStyles.fine,
    tools: "lib-tools tw:flex tw:gap-inline tw:items-center tw:flex-wrap tw:max-compact-inclusive:w-full tw:max-score-inclusive:flex-wrap",
    tip: "lib-tip tw:max-w-library-tip-max-width tw:m-library-tip-margin tw:flex tw:items-center tw:gap-inline tw:text-ink-muted tw:text-toast tw:[&_.ic]:w-action tw:[&_.ic]:h-action tw:hover-none:hidden",
    dropZone: "drop-veil tw:absolute tw:inset-control tw:z-drop-veil-z-index tw:hidden tw:place-items-center tw:frame-all-drop-veil-border tw:rounded-dialog tw:surface-material-drop-veil-background tw:text-headline-small tw:font-weight-label tw:pointer-events-none tw:[&_span]:flex tw:[&_span]:items-center tw:[&_span]:gap-control tw:[#library.drag-over_&]:grid",
  } as const;
}

export function titleArtworkRecipe() {
  return {
    root: "ls-name tw:[:root[data-start='neu']_&]:relative tw:[:root[data-start='neu']_&]:block tw:[:root[data-start='neu']_&]:m-title-name-margin tw:[:root[data-start='neu']_&.light-settled_.ls-light]:animate-title-settled-motion tw:motion-safe:[:root[data-start='neu']_&]:animate-title-name-animation tw:[:root[data-title='zeile']_&]:animate-none tw:[:root[data-title='zeile']_&.light-written_.ls-light]:animate-title-written-motion tw:[:root[data-title='zeile']_&.light-settled_.ls-light]:animate-title-settled-flare tw:[:root[data-title='buehne']_&]:animate-none tw:[:root[data-title='buehne']_&_.ls-light]:opacity-title-settled-opacity tw:[:root[data-title='buehne']_&_.ls-light]:[filter:var(--ds-title-settled-filter)] tw:[:root[data-title='buehne']_&_.ls-light]:animate-none tw:[:root[data-title='buehne']_&.light-settled_.ls-light]:opacity-title-settled-opacity tw:[:root[data-title='buehne']_&.light-settled_.ls-light]:[filter:var(--ds-title-settled-filter)] tw:[:root[data-title='buehne']_&.light-settled_.ls-light]:animate-none tw:[:root[data-title='buehne']_&.lit_.ls-light]:opacity-opacity-visible tw:[:root[data-title='buehne']_&.lit_.ls-light]:[filter:none] tw:[:root[data-title='buehne']_&.lit_.ls-light]:animate-title-name-lit-title-light-animation",
    light: "ls-light tw:[:root[data-start='neu']_&]:absolute",
  } as const;
}

export function powerHintRecipe() {
  return {
    root: "power-hint tw:overflow-y-auto tw:[&_b]:block tw:[&_b]:text-button tw:[&_p]:m-power-hint-p-margin tw:[&_p]:text-body-small tw:[&_p]:leading-power-hint-p-line-height",
    actions: "power-hint-actions tw:flex tw:justify-end tw:items-center tw:gap-small",
  } as const;
}

export function tourRecipe() {
  return {
    root: "intro tw:fixed tw:inset-flush tw:z-intro-z-index tw:[&.open_.intro-spot]:opacity-opacity-visible",
    block: "intro-block tw:absolute tw:inset-flush",
    spot: "intro-spot tw:absolute tw:left-flush tw:top-flush tw:rounded-tile tw:pointer-events-none tw:surface-material-intro-spot-background tw:elevation-material-intro-spot-box-shadow tw:opacity-opacity-hidden tw:motion-intro-spot-transition tw:motion-reduce:motion-intro-spot-transition-reduced",
    head: "intro-head tw:flex tw:items-center tw:justify-between tw:gap-control",
    count: "intro-count tw:type-intro-count-font tw:tracking-intro-count-letter-spacing tw:text-ink-secondary",
    dots: "intro-dots tw:flex tw:gap-control-dense tw:[&_i]:w-snug tw:[&_i]:h-snug tw:[&_i]:rounded-round tw:[&_i]:surface-material-intro-dots-i-background tw:[&_i]:motion-intro-dots-i-transition tw:[&_i.on]:surface-material-intro-dots-i-on-background tw:[&_i.on]:[transform:var(--ds-intro-dots-i-on-transform)]",
    card: "intro-card tw:[&_h2]:m-intro-card-h2-margin tw:[&_h2]:type-intro-card-h2-font tw:[&_p]:m-intro-card-p-margin tw:[&_p]:text-toast tw:[&_p]:leading-intro-card-p-line-height tw:[&_h2]:[font-family:var(--ds-type-tour-title-font-family)] tw:[&_h2]:[font-weight:var(--ds-type-tour-title-font-weight)] tw:[&_h2]:[font-size:var(--ds-type-tour-title-font-size)] tw:[&_h2]:[line-height:var(--ds-type-tour-title-line-height)] tw:[&_h2]:[letter-spacing:var(--ds-type-tour-title-letter-spacing)] tw:[&_h2]:[text-transform:var(--ds-type-tour-title-text-transform)] tw:[&_h2]:[font-synthesis:var(--ds-type-tour-title-font-synthesis)]",
    actions: "intro-actions tw:flex tw:flex-wrap tw:items-center tw:justify-between tw:gap-intro-actions-gap",
    asides: "intro-asides tw:flex tw:ml-intro-asides-margin-left",
    moves: "intro-moves tw:flex tw:gap-small tw:ml-auto",
  } as const;
}

export function ensemblePanelRecipe() {
  return {
    dropSlot: "drop-slot tw:list-none tw:frame-all-drop-slot-border tw:rounded-tile tw:surface-material-drop-slot-background",
    body: "domain-sheet tw:min-w-flush tw:[&>*]:min-w-flush tw:[&_form]:min-w-flush tw:grid tw:gap-domain-sheet-gap tw:[&_form]:grid tw:[&_form]:gap-domain-sheet-form-gap tw:[&_:focus-visible]:[outline:var(--ds-account-focus-outline)] tw:[&_:focus-visible]:[outline-offset:var(--ds-space-compact)]",
    memberRow: "member-row tw:min-w-flush tw:[&>*]:min-w-flush tw:p-member-row-padding tw:frame-bottom-member-row-border-bottom tw:grid tw:gap-member-row-gap",
    accent: "domain-gold tw:text-material-domain-gold-color tw:type-domain-gold-invitation-state-font tw:uppercase tw:tracking-domain-gold-invitation-state-tracking",
    heading: "domain-heading tw:m-domain-heading-margin tw:pt-domain-heading-padding-top tw:frame-top-domain-heading-border-top tw:type-domain-heading-font tw:uppercase tw:tracking-domain-heading-letter-spacing tw:text-ink-secondary tw:first:frame-clear tw:first:pt-flush tw:first:mt-flush",
    memberHead: "member-head tw:min-w-flush tw:flex tw:items-center tw:gap-control",
    identity: "member-identity tw:min-w-flush tw:flex-1 tw:wrap-anywhere tw:hyphens-auto tw:[&_b]:type-member-identity-b-font",
    email: "member-email tw:block tw:wrap-anywhere tw:whitespace-normal tw:m-member-email-margin tw:text-ink-secondary tw:type-member-email-font",
    invitationState: "invitation-state tw:type-domain-gold-invitation-state-font tw:uppercase tw:tracking-domain-gold-invitation-state-tracking tw:text-ink-secondary",
    capabilities: "capability-row tw:min-w-flush tw:[&>*]:min-w-flush tw:[&>*]:max-w-full tw:[&_*]:wrap-anywhere tw:flex tw:flex-wrap tw:gap-capability-row-gap",
    rowMenu: "row-menu tw:relative tw:flex-none tw:[&_summary]:list-none tw:touch:[&_summary]:box-border tw:touch:[&_summary]:inline-flex tw:touch:[&_summary]:items-center tw:touch:[&_summary]:justify-center tw:touch:[&_summary]:min-h-control-target-touch tw:touch:[&_summary]:min-w-control-target-touch tw:[&_summary]:cursor-pointer tw:[&_summary]:p-row-menu-summary-padding tw:[&_summary]:text-workspace-wordmark tw:[&_summary]:text-ink-secondary",
  } as const;
}

/** The original beside a scan's score: the page as light ink on dark, or as photographed. */
export function scanOriginalRecipe() {
  return {
    root: "tx-original tw:relative tw:flex-1 tw:min-w-flush tw:overflow-auto tw:max-h-transcription-score-wrap-max-height tw:min-h-transcription-score-wrap-min-height tw:box-border tw:pt-section tw:max-panel:max-h-reading-score-wrap-max-height-phone tw:max-panel:min-h-reading-score-wrap-min-height-phone tw:max-panel:w-full tw:focus-visible:[outline:var(--ds-job-focus-outline)]",
    sheet: "tx-sheet tw:m-flush tw:mb-section tw:[&_figcaption]:type-transcription-original-figcaption-font tw:[&_figcaption]:text-ink-secondary tw:[&_figcaption]:mb-control",
    paper: "tx-paper tw:relative tw:[aspect-ratio:var(--ds-scan-original-ratio)] tw:rounded-media tw:cursor-pointer",
    image: "tx-photo-page tw:absolute tw:inset-flush tw:w-full tw:h-full tw:rounded-media tw:[transition:var(--ds-scan-fade)] tw:[[data-ink=ready]_&]:opacity-opacity-hidden tw:[[data-photo=true]_&]:opacity-opacity-visible",
    ink: "tx-ink tw:absolute tw:inset-flush tw:w-full tw:h-full tw:pointer-events-none tw:[[data-photo=true]_&]:hidden",
    marks: "tx-marks tw:absolute tw:inset-flush tw:w-full tw:h-full tw:pointer-events-none",
    mark: "tx-original-mark tw:fill-transcription-accent tw:opacity-transcription-wash-opacity tw:[transition:var(--ds-scan-fade)] tw:[&[data-selected=true]]:opacity-transcription-wash-opacity-selected",
    lift: "tx-lift tw:absolute tw:pointer-events-none tw:[transition:var(--ds-scan-lift-transition)] tw:motion-reduce:transition-none tw:[&[data-lifted=true]]:[transform:var(--ds-scan-lift-transform)] tw:[&[data-lifted=true]]:[filter:var(--ds-scan-lift-filter)] tw:[&[data-lifted=false]]:opacity-opacity-hidden",
    error: "tx-error tw:text-danger",
  } as const;
}
/** The light on what sounds in a scan's score. */
export function scanScoreRecipe() {
  return {
    bar: "tx-bar tw:absolute tw:top-flush tw:left-flush tw:pointer-events-none tw:w-(--ds-scan-bar-width) tw:ml-(--ds-scan-bar-offset) tw:bg-(image:--ds-scan-bar-light) tw:[&[hidden]]:hidden!",
  } as const;
}
export function scanFixRecipe() {
  return {
    settling: "tw:grid tw:justify-items-start tw:gap-control tw:mt-control",
    readings: "tw:grid tw:gap-control tw:[&:empty]:hidden",
    changing: "tw:grid tw:gap-control",
    hint: "tw:m-flush tw:text-body-small tw:text-ink-secondary",
    tools: "tx-tools tw:grid tw:gap-control",
    name: "tw:m-flush tw:text-body tw:text-ink",
    row: "tx-row tw:flex tw:flex-wrap tw:items-center tw:gap-x-content",
    signs: "tx-row tx-signs tw:grid tw:justify-items-center tw:touch:gap-y-compact tw:[&_button[aria-pressed=true]]:text-ink tw:[&_button[aria-pressed=true]]:[box-shadow:var(--ds-scan-pressed-line)]",
    label: "tw:m-flush tw:w-full tw:text-body-small tw:text-ink-secondary",
    words: "tx-words tw:grid tw:gap-inline tw:[&:empty]:hidden",
    word: "tw:grid tw:items-center tw:gap-control tw:text-body-small tw:text-ink-secondary",
  } as const;
}
export function scanListenRecipe() {
  return {
    root: "tx-listen tw:flex tw:flex-col tw:gap-group tw:mt-section",
    head: "tx-listen-head tw:flex tw:items-center tw:gap-control",
    place: "tx-listen-place tw:m-flush tw:text-body-small tw:text-ink-secondary",
    voices: "tx-listen-voices tw:flex tw:flex-wrap tw:gap-x-content",
    speed: "tx-listen-speed tw:flex tw:flex-wrap tw:items-center tw:justify-between tw:gap-inline tw:[&_input]:w-full",
    label: "tw:text-body-small tw:text-ink-secondary",
    value: "tw:text-body-small tw:text-ink",
  } as const;
}

/** The original and the notes beside each other: what is pressed stands at the side, never between the two. */
export function scanCompareRecipe() {
  return {
    held: "tw:max-panel:sticky tw:max-panel:top-flush tw:max-panel:z-dialog tw:max-panel:bg-surface tw:max-panel:[background-image:var(--ds-material-fibre)]",
    stage: "tx-stage tw:relative tw:w-full tw:min-w-flush tw:overflow-auto tw:h-transcription-score-wrap-max-height tw:max-panel:h-scan-stage-height-phone tw:px-control tw:focus-visible:[outline:var(--ds-job-focus-outline)]",
    glyphs: "tw:absolute tw:w-flush tw:h-flush",
    system: "tx-system tw:mb-page",
    head: "tw:m-flush tw:mb-control tw:text-body-small tw:font-weight-body tw:font-auth-body tw:text-ink-secondary",
    pair: "tx-pair tw:grid tw:gap-x-section tw:items-start",
    photo: "tx-strip tw:relative",
    canvas: "tw:block tw:w-full",
    ours: "tx-notes tw:relative tw:text-ink",
    note: "tw:m-flush tw:mb-control tw:text-body-small tw:text-ink-secondary",
    controls: "tw:grid tw:gap-section tw:mt-section tw:max-panel:order-first tw:max-panel:mt-flush",
    group: "tx-group tw:min-w-flush tw:max-panel:scroll-mt-scan-stage-height-phone",
    choice: "tw:grid tw:justify-items-start",
    steps: "tw:flex tw:items-center tw:gap-control tw:[&:empty]:hidden",
    arrow: "tx-arrow",
    count: "tw:flex-1 tw:text-center tw:text-body tw:tabular-nums",
    why: "tx-why tw:mt-control tw:text-body-small tw:text-ink-secondary tw:[&_p]:m-flush tw:[&_p:first-child:not(:last-child)]:text-ink",
    legend: "tx-legend tw:list-none tw:m-flush tw:p-flush tw:grid tw:gap-inline tw:text-body-small tw:max-panel:flex tw:max-panel:flex-wrap tw:max-panel:gap-x-content",
  } as const;
}

export function transcriptionJobRecipe() {
  return {
    list: "tw:min-w-flush tw:[&_h2]:wrap-anywhere tw:font-auth-body tw:[&_h2]:type-job-heading tw:[&_h2]:m-flush tw:mb-heading tw:[&_h2]:mb-content tw:[&[hidden]]:hidden!",
    reviewPanel: "tx-review-panel tw:[&_h2]:type-job-heading tw:[&_h2]:m-flush tw:max-h-transcription-review-panel-max-height tw:overflow-auto tw:p-compact tw:max-panel:max-h-none tw:max-panel:flex tw:max-panel:flex-col tw:max-panel:frame-top-reading-review-top-rule tw:max-panel:pt-section",
    root: "tx-job tw:grid tw:[grid-template-columns:var(--ds-scan-card-columns)] tw:gap-x-group tw:min-w-flush tw:[&_h3]:min-w-flush tw:[&_h3]:wrap-anywhere tw:[&_h3]:hyphens-auto tw:[&_h3]:type-job-heading tw:[&_h3]:m-flush tw:p-group tw:m-transcription-job-margin tw:frame-all-transcription-job-border tw:surface-transcription-job-background tw:rounded-card-roomy tw:relative tw:[&_h3]:text-position tw:[&_details]:ml-auto tw:[&_details]:relative tw:touch:[&_summary]:box-border tw:touch:[&_summary]:inline-flex tw:touch:[&_summary]:items-center tw:touch:[&_summary]:justify-center tw:touch:[&_summary]:min-h-control-target-touch tw:touch:[&_summary]:min-w-control-target-touch tw:[&_summary]:cursor-pointer tw:[&_summary]:text-transcription-mobile tw:[&_summary]:p-transcription-job-summary-padding tw:[&_summary]:list-none tw:[&_summary]:text-ink-secondary tw:[&_summary:focus-visible]:[outline:var(--ds-job-focus-outline)] tw:[&_summary:focus-visible]:[outline-offset:var(--ds-space-compact)]" + " " + printStyles.slip,
    choices: "tx-choices tw:material-paper:mt-small tw:material-paper:[:root:root_&]:items-stretch tw:flex tw:gap-inline tw:items-center tw:flex-wrap tw:max-score-inclusive:gap-small",
    actions: "tx-actions tw:col-start-2 tw:row-start-1 tw:row-span-2 tw:max-score:col-start-1 tw:max-score:col-span-full tw:max-score:row-auto tw:max-score:mt-control tw:self-center tw:flex tw:gap-inline tw:items-center tw:flex-wrap",
    tile: "tx-tile tw:material-paper:text-center tw:[&_.ic]:w-transcription-tile-icon-width tw:[&_.ic]:h-transcription-tile-icon-height tw:[&_.ic]:mb-snug tw:[&_.tx-pencil]:text-small tw:[&_.tx-pencil]:font-weight-body tw:max-score-inclusive:[&_.tx-pencil]:text-caption",
    language: "tx-language tw:flex tw:items-center tw:gap-inline tw:flex-wrap tw:frame-bottom-reading-language-bottom-rule tw:pb-snug tw:max-score-inclusive:gap-small" + " " + printStyles.scored,
    pencil: "tx-pencil tw:text-body-small tw:leading-transcription-pencil-line-height tw:text-ink-secondary",
    start: "tx-start tw:mt-inline",
    error: "tx-error tw:text-danger tw:leading-transcription-error-line-height tw:[&:empty]:hidden",
    photos: "tx-photos tw:flex tw:gap-control tw:overflow-x-auto tw:p-transcription-photos-padding tw:[&:empty]:hidden",
    photo: "tx-photo tw:[flex:var(--ds-transcription-photo-flex)] tw:wrap-anywhere tw:text-label tw:[&_img]:block tw:[&_img]:w-transcription-photo-img-width tw:[&_img]:h-transcription-photo-img-height tw:[&_img]:object-contain tw:[&_img]:surface-surface-sunken tw:[&_img]:rounded-tile-dense tw:[&_img]:mb-small tw:[&_progress]:w-full tw:[&_progress]:h-compact tw:[&_progress]:accent-transcription-accent" + " " + printStyles.progress,
    field: "tx-field tw:[&_+_.tx-pencil]:font-auth-mono tw:[&_+_.tx-pencil]:text-small",
    segments: "tx-segments tw:col-span-full tw:relative tw:flex tw:h-scan-growth-height tw:m-transcription-segments-margin",
    growth: "tx-growth tw:absolute tw:inset-flush tw:w-full tw:h-full tw:pointer-events-none",
    segment: "tx-segment tw:relative tw:flex-1",
    reviewLayout: "tx-review-layout tw:grid tw:[grid-template-columns:var(--ds-review-columns)] tw:gap-panel tw:max-panel:flex tw:max-panel:flex-col tw:max-panel:gap-section",
    scoreWrap: "tx-score-wrap tw:flex tw:gap-section tw:min-w-flush tw:items-start tw:max-panel:flex-col tw:max-panel:items-stretch",
    score: "tx-score tw:relative tw:min-w-flush tw:flex-1 tw:overflow-auto tw:max-h-transcription-score-wrap-max-height tw:min-h-transcription-score-wrap-min-height tw:box-border tw:pt-section tw:max-panel:max-h-reading-score-wrap-max-height-phone tw:max-panel:min-h-reading-score-wrap-min-height-phone tw:max-panel:w-full tw:[.tx-score-wrap[data-comparison=original]_&]:max-panel:hidden",
    scoreContent: "tx-score-content tw:relative",
    views: "tx-views tw:grid tw:gap-control tw:mt-group tw:max-panel:[&>:first-child]:hidden! tw:[&>[hidden]]:hidden!",
    told: "tx-told tw:grid tw:gap-inline tw:mt-control tw:[&_p]:m-flush",
    scorePage: "tx-score-page tw:text-ink tw:m-transcription-score-page-margin tw:max-w-transcription-score-page-max-width tw:[&_svg]:block tw:[&_svg]:w-full tw:[&_svg]:h-auto tw:[&_svg]:max-h-none tw:[&_svg]:fill-current tw:[&_svg]:overflow-visible tw:[&_svg_[color]]:text-inherit",
    comparisonToggle: "tw:hidden tw:max-panel:block tw:mb-control",
    reviewItems: "tx-review-items tw:list-none tw:p-flush",
    reviewActions: "tx-review-actions tw:grid tw:gap-control tw:mt-section",
    secondary: "tx-secondary tw:flex tw:gap-content tw:items-center tw:flex-wrap",
    glyph: "tx-glyph tw:inline-flex tw:items-center tw:justify-center tw:flex-none tw:font-weight-label tw:text-transcription-accent tw:w-action tw:h-action tw:[&.warning]:text-transcription-warning tw:[&.warning]:frame-all-transcription-glyph-warning-border tw:[&.warning]:rounded-round tw:[&.warning]:text-small tw:[&.warning]:box-border",
    wash: "tx-wash tw:fill-transcription-accent tw:opacity-transcription-wash-opacity tw:cursor-pointer tw:[transition:var(--ds-scan-fade)] tw:[&[data-selected=true]]:opacity-transcription-wash-opacity-selected",
    mark: "tx-mark tw:fill-transcription-accent tw:font-auth-body tw:font-weight-label tw:[&.warning]:fill-transcription-warning",
    markRing: "tx-mark-ring tw:fill-none tw:stroke-transcription-warning tw:[stroke-width:var(--ds-transcription-mark-ring-stroke)]",
    dialog: "transcription-dialog tw:[&_[hidden]]:hidden!",
    entry: "tw:[&[hidden]]:hidden!",
  } as const;
}

export function controlNoteRecipe() {
  return "ctl-note tw:select-none tw:block tw:text-note tw:text-ink-secondary";
}
