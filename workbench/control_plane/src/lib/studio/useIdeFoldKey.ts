"use client";

/**
 * Ctrl+B (Cmd+B on a Mac) folds the Files pane of the Studio IDE (ONE-1a). This is a local key of
 * one page, not a shell key: the shell owns ⌘K, and this hook never reads K.
 *
 * The listener is on the window in the CAPTURE phase. So it runs before the focused element, and a
 * focused Monaco editor that stops the key cannot hide it. It stops the default action of the browser
 * (a bookmarks pane in some browsers). The page fence forbids a key handler in the page and its
 * parts, so the one listener of the page is here, with its own test.
 */
import { useEffect, useRef } from "react";

import { isFoldKey } from "@/lib/studio/oneIdeLayout";

/**
 * Adds the fold listener to `target` in the capture phase, and gives back its removal. Apart from
 * the hook, so a test can run it on a plain `EventTarget`.
 */
export function installFoldKey(target: EventTarget, onToggle: () => void): () => void {
  const onKey = (ev: Event) => {
    const e = ev as KeyboardEvent;
    if (e.repeat || !isFoldKey(e)) return;
    e.preventDefault();
    onToggle();
  };
  target.addEventListener("keydown", onKey, { capture: true });
  return () => target.removeEventListener("keydown", onKey, { capture: true });
}

/** Adds the listener while `enabled`, and takes it away on leave. */
export function useIdeFoldKey(enabled: boolean, onToggle: () => void): void {
  const latest = useRef(onToggle);
  useEffect(() => { latest.current = onToggle; });
  useEffect(() => {
    if (!enabled) return;
    return installFoldKey(window, () => latest.current());
  }, [enabled]);
}
