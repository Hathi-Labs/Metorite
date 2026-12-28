"use client";

import { useEffect, useLayoutEffect, useRef, type RefObject } from "react";

/** Open a native `<dialog>` while the component is on screen.
 *
 * The browser gives the focus trap, the top layer and the inert page. On
 * close, the focus goes back to the control that opened it. Escape calls
 * `onClose`, so the owner of the state decides, and a write in flight can
 * refuse to close. */
export function useModal(onClose: () => void): RefObject<HTMLDialogElement | null> {
  const ref = useRef<HTMLDialogElement>(null);
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  });
  useLayoutEffect(() => {
    const d = ref.current;
    if (!d) return;
    const from = document.activeElement as HTMLElement | null;
    if (!d.open) d.showModal();
    const onCancel = (e: Event) => {
      // A `cancel` of a file input inside the dialog also bubbles to here.
      if (e.target !== d) return;
      e.preventDefault();
      close.current();
    };
    d.addEventListener("cancel", onCancel);
    return () => {
      d.removeEventListener("cancel", onCancel);
      d.close();
      from?.focus?.();
    };
  }, []);
  return ref;
}
