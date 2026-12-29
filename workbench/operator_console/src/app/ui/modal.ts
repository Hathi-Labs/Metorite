"use client";

import { useEffect, useLayoutEffect, useRef, type RefObject } from "react";

const FIELD = "input:not([type=hidden]):not([disabled]),select:not([disabled]),textarea:not([disabled])";

/** Open a native `<dialog>` while the component is on screen.
 *
 * The browser gives the focus trap, the top layer and the inert page. On
 * close, the focus goes back to the control that opened it. Escape calls
 * `onEscape`, so the owner of the state decides, and a write in flight can
 * refuse to close.
 *
 * 🔴 The browser may not close it alone. Chrome lets a page refuse only some
 * `cancel` events, and the third Escape then closed the element while React
 * still held it open: the refusal was invisible and the opener was dead. So
 * Escape stops at the key, and a close that still gets through opens again. */
export function useModal(
  onEscape: () => void,
  /** `field`: start in the first field. `panel`: start on the panel itself, so
   *  Enter does nothing yet. */
  first: "field" | "panel" = "field",
): RefObject<HTMLDialogElement | null> {
  const ref = useRef<HTMLDialogElement>(null);
  const escape = useRef(onEscape);
  useEffect(() => {
    escape.current = onEscape;
  });
  useLayoutEffect(() => {
    const d = ref.current;
    if (!d) return;
    const from = document.activeElement as HTMLElement | null;
    if (!d.open) d.showModal();
    // The browser starts on the first button, which is Close. A person who
    // opened it by keyboard then closed it with the next Enter, and lost what
    // it showed. With no field, the focus starts on the panel itself.
    d.tabIndex = -1;
    const start = () => ((first === "field" && d.querySelector<HTMLElement>(FIELD)) || d).focus();
    start();
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.isComposing) return;
      e.preventDefault();
      // An inner dialog answers first, and the outer one must not hear it.
      e.stopPropagation();
      escape.current();
    };
    const onCancel = (e: Event) => {
      // A `cancel` of a file input inside the dialog also bubbles to here.
      if (e.target !== d) return;
      e.preventDefault();
      escape.current();
    };
    let gone = false;
    const onClose = (e: Event) => {
      // The event comes later than the close. React runs an effect twice in
      // development, so the first close can arrive after the second opening.
      // `d.open` tells the two apart. Without it no dialog opened there.
      if (gone || e.target !== d || d.open) return;
      escape.current();
      requestAnimationFrame(() => {
        if (gone || !d.isConnected || d.open) return;
        d.showModal();
        start();
      });
    };
    d.addEventListener("keydown", onKey);
    d.addEventListener("cancel", onCancel);
    d.addEventListener("close", onClose);
    return () => {
      gone = true;
      d.removeEventListener("keydown", onKey);
      d.removeEventListener("cancel", onCancel);
      d.removeEventListener("close", onClose);
      d.close();
      from?.focus?.();
    };
  }, [first]);
  return ref;
}
