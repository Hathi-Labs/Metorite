/**
 * "Open in editor" from the chat (STU-CHAT D6, task 5842).
 *
 * A diff in the coding trail opens its file as a tab of the Studio IDE. The chat is the shell dock,
 * outside the page, and the tabs are state of the IDE page (`app/studio/build/page.tsx`). So the
 * page registers ONE opener for its app while it is mounted, and the trail asks for it. The button
 * shows only when the IDE of the SAME app is open, so it never does nothing.
 *
 * Fence: `codingTrail.test.ts` ("Open in editor reaches only the IDE of the same app").
 */

import { useEffect, useRef, useSyncExternalStore } from "react";

interface Opener {
  pkg: string;
  open: (path: string) => void;
}

let current: Opener | null = null;
const listeners = new Set<() => void>();
const notify = () => listeners.forEach((l) => l());

/** Make `open` the opener of `pkg`. Returns the stop, which removes it only if it is still the one. */
export function registerIdeFileOpener(pkg: string, open: (path: string) => void): () => void {
  const mine: Opener = { pkg, open };
  current = mine;
  notify();
  return () => {
    if (current !== mine) return;
    current = null;
    notify();
  };
}

/** The app whose IDE is open now, or null. */
export function ideOpenerPkg(): string | null {
  return current?.pkg ?? null;
}

/** Open `path` in the IDE of `pkg`. False when that IDE is not open. */
export function openInIde(pkg: string, path: string): boolean {
  if (!current || current.pkg !== pkg || !path) return false;
  current.open(path);
  return true;
}

function subscribe(l: () => void): () => void {
  listeners.add(l);
  return () => {
    listeners.delete(l);
  };
}

/** Live: is the IDE of `pkg` open, so a diff of that app can open its file? */
export function useCanOpenInIde(pkg: string | null | undefined): boolean {
  const open = useSyncExternalStore(subscribe, ideOpenerPkg, () => null);
  return !!pkg && open === pkg;
}

/**
 * The IDE page: be the opener of `pkg` while mounted. `open` may change on each render; the newest
 * one runs. Null `pkg` registers nothing.
 */
export function useIdeFileOpener(pkg: string | null, open: (path: string) => void): void {
  const ref = useRef(open);
  useEffect(() => {
    ref.current = open;
  });
  useEffect(() => {
    if (!pkg) return;
    return registerIdeFileOpener(pkg, (path) => ref.current(path));
  }, [pkg]);
}

/** Tests only: no opener. */
export function __resetIdeOpenerForTests(): void {
  current = null;
  notify();
}
