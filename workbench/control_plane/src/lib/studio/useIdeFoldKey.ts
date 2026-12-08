"use client";

/**
 * Ctrl+B (Cmd+B on a Mac) folds the Files pane of the Studio IDE (ONE-1a). This is a local key of
 * one page, not a shell key: the shell owns ⌘K, and this hook never reads K.
 *
 * The listener is on the window in the CAPTURE phase. So it runs before the focused element, and a
 * focused Monaco editor that stops the key cannot hide it. It stops the default action of the browser
 * (a bookmarks pane in some browsers). In a rich text field (`contenteditable`) Ctrl+B is bold, so
 * the listener leaves the key to that field. An input, a textarea and Monaco still fold. The page
 * fence forbids a key handler in the page and its parts, so the one listener of the page is here,
 * with its own test.
 */
import { useEffect, useRef, useSyncExternalStore } from "react";

import { isMacPlatform } from "@/lib/keyboard";
import { isFoldKey } from "@/lib/studio/oneIdeLayout";

/**
 * Adds the fold listener to `target` in the capture phase, and gives back its removal. Apart from
 * the hook, so a test can run it on a plain `EventTarget`.
 */
export function installFoldKey(target: EventTarget, onToggle: () => void): () => void {
  const onKey = (ev: Event) => {
    const e = ev as KeyboardEvent;
    if (e.repeat || !isFoldKey(e)) return;
    if ((e.target as { isContentEditable?: boolean } | null)?.isContentEditable === true) return;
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

/**
 * The words of the fold key, for the rail label: "⌘B" on a Mac, else "Ctrl+B". The rule is
 * `isMacPlatform`, which `SidebarFold.tsx` also uses. The server snapshot says "Ctrl+B", so the page
 * hydrates with no mismatch, and then React reads the platform of the browser.
 */
export function foldKeyLabel(mac: boolean): string {
  return mac ? "⌘B" : "Ctrl+B";
}

const noSubscribe = () => () => undefined;

export function useFoldKeyLabel(): string {
  return foldKeyLabel(useSyncExternalStore(noSubscribe, () => isMacPlatform(), () => false));
}
