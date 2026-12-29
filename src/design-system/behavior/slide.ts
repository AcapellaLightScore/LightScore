import { trayThumbRecipe } from "../recipes/print";

/**
 * The slide of a switch: what is chosen is one thing, moving from place to place in its tray. It goes by the
 * buttons' own `aria-pressed`, so whoever changes the choice need not know of it. Taken by the hand
 * (`grab`) it comes along and settles on the nearest choice when let go, by that button's own click.
 * With `middle` it may also be laid to rest between two choices: that is for the hand alone, no click leads there.
 */
export interface SlideOptions {
  grab?: boolean;
  /** Let go halfway: what both together mean. Shown while both buttons are pressed. */
  middle?: () => void;
}

const GRAB_PX = 4; // moved less than this, it was a click
const MIDDLE = 0.16; // how far from halfway still counts as the middle, as a share of the whole way
const ANSWER_MS = 1600; // how long it waits where it was put for the choice to be taken (singing is asked for first)
const MOVING_MS = 400;

type Place = { x: number; y: number; w: number; h: number };
const placeOf = (el: HTMLElement): Place => ({ x: el.offsetLeft, y: el.offsetTop, w: el.offsetWidth, h: el.offsetHeight });
const middleOf = (p: Place) => p.x + p.w / 2;
const between = (a: Place, b: Place, k: number): Place => ({ x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k, w: a.w + (b.w - a.w) * k, h: a.h + (b.h - a.h) * k });

/** Where the middle of two halves is seen: as much tray left of the slide as right of it (they may differ in width). */
const halfOf = ([a, b]: HTMLElement[]) => b.offsetWidth / Math.max(1, a.offsetWidth + b.offsetWidth);
const halfway = (all: HTMLElement[]) => between(placeOf(all[0]), placeOf(all[1]), halfOf(all));

export function slideTray<T extends HTMLElement>(tray: T, options: SlideOptions = {}): T {
  const thumb = document.createElement("i");
  thumb.className = "tray-thumb " + trayThumbRecipe;
  thumb.setAttribute("aria-hidden", "true");
  let shown: Place | null = null;
  let seen = "";
  let movedAt = -Infinity;
  let held: { id: number; startX: number; from: number; moving: boolean; at: number } | null = null;
  let waiting = 0;
  let pulledUntil = 0;

  const buttons = () => [...tray.querySelectorAll<HTMLElement>(":scope > [aria-pressed]")].filter((b) => b.offsetWidth > 0);
  const pressed = (all: HTMLElement[]) => all.filter((b) => b.getAttribute("aria-pressed") === "true");

  function put(place: Place, moving: boolean) {
    if (shown && !moving && shown.x === place.x && shown.y === place.y && shown.w === place.w && shown.h === place.h) return;
    thumb.toggleAttribute("data-still", !moving || !shown);
    thumb.style.width = `${place.w}px`;
    thumb.style.height = `${place.h}px`;
    thumb.style.transform = `translate(${place.x}px, ${place.y}px)`;
    shown = place;
  }

  /** Where the choice is. Nothing chosen, or several of many: no one slide; the buttons show it themselves. */
  function settle(moving: boolean) {
    if (held?.moving || waiting) return;
    const all = buttons(), on = pressed(all);
    const both = !!options.middle && all.length === 2 && on.length === 2;
    if (on.length !== 1 && !both) {
      if (all.length) { tray.removeAttribute("data-slide"); shown = null; }
      return;
    }
    if (thumb.parentElement !== tray) tray.append(thumb);
    tray.setAttribute("data-slide", options.grab ? "grab" : "");
    put(both ? halfway(all) : placeOf(on[0]), moving);
  }

  const choice = () => [...tray.querySelectorAll(":scope > [aria-pressed]")].map((b) => b.getAttribute("aria-pressed")).join();
  new MutationObserver(() => {
    const now = choice();
    if (now === seen) return;
    seen = now;
    window.clearTimeout(waiting);
    waiting = 0;
    movedAt = performance.now();
    settle(true);
  }).observe(tray, { subtree: true, childList: true, attributes: true, attributeFilter: ["aria-pressed"] });
  // Its size came, or changed: there at once, unless it is just on its way (a chosen half may grow as it says its name).
  new ResizeObserver(() => settle(performance.now() - movedAt < MOVING_MS)).observe(tray);

  if (!options.grab) return tray;

  /** How far along the way its middle is (0: the first button, 1: the last), and the place there. The halves may differ in width. */
  const along = (all: HTMLElement[], x: number) => {
    const first = placeOf(all[0]), last = placeOf(all[all.length - 1]);
    const k = Math.max(0, Math.min(1, (x - middleOf(first)) / Math.max(1, middleOf(last) - middleOf(first))));
    return { k, place: between(first, last, k) };
  };
  tray.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || !shown || held || !tray.hasAttribute("data-slide")) return;
    const box = thumb.getBoundingClientRect();
    if (e.clientX < box.left || e.clientX > box.right) return; // beside it: a click on the other choice
    held = { id: e.pointerId, startX: e.clientX, from: middleOf(shown), moving: false, at: 0 };
  });
  window.addEventListener("pointermove", (e) => {
    if (held?.id !== e.pointerId) return;
    if (!tray.isConnected) { held = null; return; }
    if (!held.moving) {
      if (Math.abs(e.clientX - held.startX) < GRAB_PX) return;
      held.moving = true;
      tray.setPointerCapture(e.pointerId); // (now the click after it goes to the tray, not to a button)
      tray.setAttribute("data-held", "");
    }
    const { k, place } = along(buttons(), held.from + e.clientX - held.startX);
    held.at = k;
    put(place, false);
  });
  const letGo = (e: PointerEvent) => {
    if (held?.id !== e.pointerId) return;
    const { moving, at } = held;
    held = null;
    if (!moving) return;
    pulledUntil = performance.now() + 60;
    tray.removeAttribute("data-held");
    movedAt = performance.now();
    const all = buttons(), on = pressed(all);
    if (e.type === "pointercancel" || !all.length) return settle(true);
    const middle = !!options.middle && all.length === 2 && Math.abs(at - halfOf(all)) <= MIDDLE;
    const chosen = all.length === 2 ? all[at < halfOf(all) ? 0 : 1] : all[Math.round(at * (all.length - 1))];
    if (middle ? on.length === 2 : on.length === 1 && on[0] === chosen) return settle(true);
    put(middle ? halfway(all) : placeOf(chosen), true);
    // It lies where it was put until the choice is taken; not taken, it goes back.
    waiting = window.setTimeout(() => { waiting = 0; movedAt = performance.now(); settle(true); }, ANSWER_MS);
    if (middle) options.middle!();
    else chosen.click();
  };
  // The browser's own click at the end of a pull is none: where it was let go has decided.
  tray.addEventListener("click", (e) => {
    if (e.isTrusted && performance.now() < pulledUntil) { e.stopPropagation(); e.preventDefault(); }
  }, true);
  window.addEventListener("pointerup", letGo);
  window.addEventListener("pointercancel", letGo);
  return tray;
}
