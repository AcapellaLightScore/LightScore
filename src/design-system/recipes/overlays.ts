import { normalizeRecipe } from "./normalize";
import { controlBase, disabledRecipe, buttonRecipe } from "./controls";
import { printStyles } from "./print";

/** D12 centers forms/panels; D48 anchors small desktop menus. */
export const dialogVariants = [
  "library-prompt", "library-sheet", "library-popover",
  "dialog",
  "sheet",
  "admin-detail",
  "confirm",
  "transcription",
  "domain-sheet", "transcription-review",
] as const;
export type DialogVariant = (typeof dialogVariants)[number];
export interface DialogOptions {
  variant?: DialogVariant;
  destructive?: boolean;
  presentation?: "centered" | "anchored";
}
/** D13: compact row menus remain anchored at every viewport width. */
export const menuVariants = ["library", "popover", "sheet", "member", "job"] as const;
export interface MenuOptions {
  variant?: (typeof menuVariants)[number];
}
export const toastVariants = ["info", "error"] as const;
export interface ToastOptions {
  kind?: (typeof toastVariants)[number];
  font?: "body" | "auth";
}
/** Geometry is a typed recipe variant, shared with library dialogs and extension recipes. */
export function dialogPresentationRecipe(presentation: DialogOptions["presentation"] = "centered") {
  return presentation === "anchored"
    ? "tw:inset-auto tw:m-flush tw:w-panel-popover-width tw:max-w-none tw:max-h-none tw:p-small tw:rounded-menu tw:backdrop:bg-transparent"
    : "tw:inset-flush tw:m-auto tw:max-w-max-width-dialog tw:max-h-max-height-dialog tw:p-section tw:rounded-dialog tw:backdrop:bg-backdrop";
}
function missingArea(name:string):never { throw Error("Use app recipes for " + name); }
export function createOverlayRecipes(extensions: {
 dialog?:(variant:'library-prompt'|'library-sheet'|'library-popover',destructive:boolean,presentation:DialogOptions['presentation'])=>Record<'panel'|'content'|'header'|'title'|'body'|'actions',string>;
 menu?:()=>{root:string;item:string;danger:string;check:string;option?:string;value?:string;chevron?:string;sub?:string};
} = {}) {

const dialogPanel = "tw:fixed tw:h-fit tw:box-border tw:overflow-auto tw:overscroll-contain tw:outline-none tw:border-(length:--ds-stroke-thin) tw:border-solid tw:bg-surface-raised tw:text-ink tw:font-body tw:leading-leading-body tw:shadow-component-overlay-shadow tw:motion-library-prompt-transition tw:data-[panel-state=entering]:opacity-opacity-hidden tw:data-[panel-state=closing]:opacity-opacity-hidden tw:motion-reduce:transition-none";
function dialogRecipeStyles({ variant = "dialog", destructive = false, presentation = "centered" }: DialogOptions = {}) {
  if (variant === "library-prompt" || variant === "library-sheet" || variant === "library-popover") return extensions.dialog?.(variant, destructive, presentation) ?? missingArea("library dialog");
  if (variant === "transcription-review") return {
    panel: "tw:box-border tw:border-0 tw:border-solid tw:outline-none tw:overflow-auto tw:text-ink tw:font-auth-body tw:leading-leading-body ds-transcription-panel tw:[background-image:var(--ds-material-fibre)] tw:border-rule-strong tw:backdrop:bg-transcription-backdrop tw:backdrop:backdrop-blur-(--ds-space-control-dense) tw:w-screen tw:h-dvh tw:max-w-none tw:max-h-none tw:m-flush tw:rounded-field tw:p-section tw:max-score:p-content tw:sideways:[padding:var(--ds-scan-check-inset-sideways)] tw:bg-surface",
    content: "tw:block tw:font-auth-body tw:leading-leading-body tw:text-ink",
    header: "tw:flex tw:items-center tw:justify-between tw:gap-group tw:mb-section tw:sideways:mb-flush tw:min-h-voice-row tw:font-auth-body",
    title: "tw:m-flush tw:font-auth-display tw:font-weight-medium tw:text-transcription-title tw:max-score:text-transcription-title-phone tw:leading-leading-label",
    body: "tw:m-flush tw:font-auth-body tw:text-body tw:leading-leading-body", actions: "tw:flex tw:gap-inline",
  };
  const admin = variant === "admin-detail";
  return {
    panel: dialogPanel + " " + dialogPresentationRecipe(presentation) + (presentation === "anchored" ? "" : (variant === "domain-sheet" || variant === "sheet" || admin ? " tw:w-width-sheet" : variant === "transcription" ? " tw:w-width-transcription" : " tw:w-width-dialog")) + (admin ? " tw:tabular-nums" : "") + (destructive ? " tw:border-danger" : " tw:border-rule-strong " + printStyles.sheetEdge) + " " + printStyles.panel,
    content: "tw:grid tw:gap-row tw:min-w-flush",
    header: "tw:flex tw:items-center tw:justify-between tw:gap-group",
    title: "tw:m-flush tw:font-body tw:text-dialog tw:font-weight-strong tw:leading-leading-label tw:wrap-anywhere",
    body: "tw:m-flush tw:text-ink-secondary tw:font-body tw:text-body tw:leading-leading-body",
    actions: "tw:flex tw:flex-wrap tw:justify-end tw:gap-inline tw:mt-snug",
  };
}
const sheetRecipe = () => dialogRecipe({ variant: "sheet" });
const confirmRecipe = () => dialogRecipe({ variant: "confirm" });
function menuRecipeStyles({ variant = "popover" }: MenuOptions = {}) {
  if (variant === "library") return extensions.menu?.() ?? missingArea("library menu");
  if (variant === "member" || variant === "job") return {
    root: "tw:fixed tw:inset-auto tw:m-flush tw:overflow-auto tw:overscroll-contain tw:wrap-anywhere tw:grid tw:box-border tw:border-(length:--ds-stroke-thin) tw:border-solid tw:border-rule-strong tw:bg-surface-raised tw:text-ink tw:shadow-menu " + (variant === "member" ? "tw:z-menu tw:min-w-menu-member-width tw:p-flush tw:gap-flush" : "tw:z-transcription tw:min-w-menu-job-width tw:p-control tw:gap-small tw:rounded-menu"),
    item: variant === "member" ? controlBase + " " + disabledRecipe + " ds-menu-item tw:flex tw:items-center tw:gap-control tw:min-h-touch tw:px-control tw:py-flush tw:rounded-control tw:border-0 tw:bg-transparent tw:font-body tw:font-weight-label tw:text-button tw:text-left tw:text-ink tw:cursor-pointer" : "ds-job-menu-item " + buttonRecipe(),
    danger: "tw:text-danger!", check: "tw:ml-auto tw:text-component-menu-check",
  };
  return {
    root: "tw:grid tw:gap-flush tw:box-border tw:p-small tw:rounded-tile tw:border-(length:--ds-stroke-thin) tw:border-solid tw:border-rule-strong tw:bg-surface-raised tw:text-ink tw:font-body tw:shadow-menu",
    item:
      controlBase +
      " " +
      disabledRecipe +
      " ds-menu-item tw:flex tw:items-center tw:gap-control tw:min-h-touch tw:px-control tw:py-flush tw:rounded-control tw:border-0 tw:bg-transparent tw:font-weight-label tw:text-button tw:text-left tw:cursor-pointer ",
    danger: "tw:text-danger!",
    check: "tw:ml-auto tw:text-component-menu-check",
  };
}
function toastRecipeStyles({
  kind = "info",
  font = "body",
}: ToastOptions = {}) {
  return (
    "tw:box-border tw:m-flush tw:border-0 tw:px-content tw:py-control tw:rounded-card tw:text-toast tw:font-weight-label tw:leading-leading-body tw:shadow-component-toast-shadow tw:[&_button]:text-inherit tw:[&_button]:border-current tw:[&_button:hover]:border-current tw:[&_button:focus-visible]:outline-current " +
    (font === "auth" ? "tw:font-auth-body " : "tw:font-body ") +
    (kind === "error"
      ? "tw:bg-danger tw:text-surface-sunken"
      : "tw:bg-ink tw:text-surface-sunken")
  );
}
/** Body host geometry is separate from the static notification appearance. */
function toastPlacementRecipe() {
  return "ds-toast-placement tw:fixed tw:z-toast tw:pointer-events-auto tw:inset-auto tw:left-1/2 tw:bottom-toast-bottom tw:max-panel:bottom-toast-bottom-phone tw:w-toast-max-width tw:max-w-toast-max-width tw:[transform:var(--ds-panel-toast-enter-transform)] tw:opacity-opacity-hidden tw:motion-panel-toast-transition tw:[&.show]:opacity-opacity-visible tw:[&.show]:[transform:var(--ds-panel-toast-shown-transform)] tw:flex tw:flex-wrap tw:items-center tw:justify-end tw:gap-control tw:wrap-anywhere";
}

function dialogRecipe(
  ...args: Parameters<typeof dialogRecipeStyles>
): ReturnType<typeof dialogRecipeStyles> {
  return normalizeRecipe(dialogRecipeStyles(...args));
}
function menuRecipe(
  ...args: Parameters<typeof menuRecipeStyles>
): ReturnType<typeof menuRecipeStyles> {
  const slots = menuRecipeStyles(...args);
  return normalizeRecipe({ ...slots, item: slots.item + " tw:relative tw:isolate tw:hover:text-component-menu-hover tw:focus-visible:text-component-menu-hover tw:hover:[text-shadow:var(--ds-component-menu-shadow)] tw:focus-visible:[text-shadow:var(--ds-component-menu-shadow)] tw:hover:before:opacity-opacity-visible tw:focus-visible:before:opacity-opacity-visible" });
}
function toastRecipe(
  ...args: Parameters<typeof toastRecipeStyles>
): ReturnType<typeof toastRecipeStyles> {
  return normalizeRecipe(toastRecipeStyles(...args));
}
return { sheetRecipe, confirmRecipe, toastPlacementRecipe, dialogRecipe, menuRecipe, toastRecipe };
}
export const { sheetRecipe, confirmRecipe, toastPlacementRecipe, dialogRecipe, menuRecipe, toastRecipe } = /* @__PURE__ */ createOverlayRecipes();
