/**
 * Whether the member can see an anchor (WS-OB GD-4). It lives apart from
 * `GuideSpotlight.tsx`, whose fence (`GuideSpotlight.test.ts` rule 4) forbids
 * any word of focus capture in that file, and a closed assistant panel is
 * marked by the attribute that names it here.
 */

/**
 * Keep the tour card reachable while a dialog is open (GD-10b-2). An open
 * `Modal` marks every part of the page outside it `aria-hidden`, with a
 * `data-base-ui-inert` marker (`ui/Modal.tsx`). The tour card floats outside the
 * dialog on purpose, so it would drop out of the reading order of a screen
 * reader and out of `getByRole`. This takes the two marks off the card, now
 * and each time they come back. It touches the card only, never the page and
 * never the dialog. Without it, Base UI treats the card as a node of the
 * page behind the dialog (e2e `guide-tour.spec.ts`, Next inside the form).
 * Returns the stop function.
 */
export function keepReachable(el: HTMLElement): () => void {
  const clear = () => {
    if (el.getAttribute("aria-hidden") === "true") el.removeAttribute("aria-hidden");
    if (el.hasAttribute("data-base-ui-inert")) el.removeAttribute("data-base-ui-inert");
  };
  clear();
  const mo = new MutationObserver(clear);
  mo.observe(el, { attributes: true, attributeFilter: ["aria-hidden", "data-base-ui-inert"] });
  return () => mo.disconnect();
}

/**
 * Escape while the guide points inside a dialog ends the tour and nothing else
 * (GD-10b-2). The dialog keeps its form, with the values that the member typed.
 * The handler runs first, in the capture phase, and stops the key there, so the
 * dialog never hears it. `inDialog` says whether the ringed part sits in one.
 * Outside a dialog it does nothing, and the host's own Escape ends the tour.
 */
export function bindDialogEscape(
  doc: Pick<Document, "addEventListener" | "removeEventListener">,
  inDialog: () => boolean,
  onEnd: () => void,
  /** A list or popup is open in the form: its own Escape closes it first, and the tour stays. */
  popupOpen: (e: Event) => boolean = () => false,
): () => void {
  const handler = (e: Event) => {
    if ((e as KeyboardEvent).key !== "Escape" || !inDialog()) return;
    if (popupOpen(e)) return;
    e.stopImmediatePropagation();
    e.preventDefault();
    onEnd();
  };
  doc.addEventListener("keydown", handler, true);
  return () => doc.removeEventListener("keydown", handler, true);
}

/** Whether a dialog is open in the document, whatever the step kind. */
export function dialogOpen(): boolean {
  return typeof document !== "undefined" && !!document.querySelector('[role="dialog"]');
}

/** Whether a list or popup is open inside the form: the key belongs to it first. */
export function popupOpenInDialog(e: Event): boolean {
  if (typeof document === "undefined") return false;
  const t = e.target as Element | null;
  if (t?.closest?.('[role="listbox"]')) return true;
  return !!document.querySelector('[role="dialog"] [aria-expanded="true"]');
}

/**
 * The attributes whose change can make an anchor appear: it is added, or its
 * panel is shown (a class swap drops `invisible` from the sheet's body when the
 * strip rises), or the panel is no longer closed. The watch lasts a few seconds.
 */
export const WATCHED_ATTRIBUTES = ["data-guide", "inert", "data-shown", "class", "style", "hidden"];

/**
 * Whether the element has a box, is not hidden, and has no closed panel
 * above it. A closed assistant panel stays in the tree with its box intact.
 */
export function isShown(el: HTMLElement): boolean {
  const r = el.getBoundingClientRect();
  if (r.width <= 0 || r.height <= 0) return false;
  if (el.closest("[inert]")) return false;
  const cs = getComputedStyle(el);
  return cs.visibility !== "hidden" && cs.display !== "none";
}
