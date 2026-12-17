"use client";

/**
 * The calendars that this device hides (CAL-UX-4). A tick in the side panel
 * shows or hides a calendar on the grid at once. It changes nothing on the
 * server: the sync keeps reading it, and no API is called. The choice stays in
 * `localStorage`, so it belongs to this browser only.
 *
 * Fence: `hiddenCalendars.test.ts`.
 */
import { useCallback, useEffect, useState } from "react";

export const HIDDEN_KEY = "calendar:hidden";

/** The key of one calendar of one account, as the entries carry it. */
export const calendarKey = (connectionId: string, calendarId: string): string => `${connectionId}:${calendarId}`;

export function readHidden(storage: Pick<Storage, "getItem"> | null): Set<string> {
  try {
    const raw = storage?.getItem(HIDDEN_KEY);
    const list: unknown = raw ? JSON.parse(raw) : [];
    return new Set(Array.isArray(list) ? list.filter((k): k is string => typeof k === "string").slice(0, 500) : []);
  } catch {
    return new Set();
  }
}

export function writeHidden(storage: Pick<Storage, "setItem"> | null, hidden: ReadonlySet<string>): void {
  try {
    storage?.setItem(HIDDEN_KEY, JSON.stringify([...hidden]));
  } catch {
    /* a full or blocked store: the choice lasts until the page closes */
  }
}

const store = (): Storage | null => (typeof window === "undefined" ? null : window.localStorage);

/** The hidden set and a toggle. It reads the store after mount, so the first render matches the server. */
export function useHiddenCalendars(): { hidden: ReadonlySet<string>; toggle: (key: string) => void } {
  const [hidden, setHidden] = useState<ReadonlySet<string>>(() => new Set());
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- localStorage is client-only
    setHidden(readHidden(store()));
  }, []);
  const toggle = useCallback((key: string) => {
    setHidden((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      writeHidden(store(), next);
      return next;
    });
  }, []);
  return { hidden, toggle };
}
