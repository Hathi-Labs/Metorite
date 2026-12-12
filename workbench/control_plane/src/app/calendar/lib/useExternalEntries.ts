"use client";

/**
 * The hook of the Calendar's external events (CE-5a). With the client flag
 * off the key is `null`, so the hook asks for nothing and the list is empty.
 * The key differs from the one `useTodayItems` uses for the same route,
 * because the cached value has another shape.
 */
import { useMemo, useRef, useState } from "react";

import { projectsKey } from "@/app/projects/lib/api";
import { lensFetchCalendar } from "@/app/tasks/lib/lens";
import { useCachedResource } from "@/lib/useCachedResource";
import { calendarEventsOn } from "@/lib/shell/calendarEventsFlag";

import { declinedWords, externalReadNote, externalViews, shownViews, type ExternalView } from "./externalEntries";

const NONE: ExternalView[] = [];
const NO_HIDDEN: ReadonlySet<string> = new Set();

/** The visible days as ISO instants: the first midnight to the last one. */
export function visibleWindow(first: Date, afterLast: Date): { start: string; end: string } {
  const at = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).toISOString();
  return { start: at(first), end: at(afterLast) };
}

/**
 * The drawable events, the line to show when the last read failed, and the
 * "Show declined" toggle (CE-18). `declined` is null when nothing is declined.
 */
export function useExternalEntries(
  window: { start: string; end: string },
  hidden: ReadonlySet<string> = NO_HIDDEN,
): {
  views: ExternalView[];
  /** Each entry of the read, also one of a hidden calendar. The New event window warns from it. */
  all: ExternalView[];
  note: string | null;
  declined: { label: string; toggle: () => void } | null;
  /** "Show declined meetings" of the Calendars tab: always there, even when none is declined. */
  showDeclined: boolean;
  setShowDeclined: (on: boolean) => void;
  refresh: () => void;
  /** The server sends events (`CALENDAR_EVENTS` is on there). */
  served: boolean;
} {
  const [showDeclined, setShowDeclined] = useState(false);
  const on = calendarEventsOn();
  const res = useCachedResource<{ tasks: unknown; entries: unknown[] }>(
    on ? projectsKey("my/calendar/with-entries", window) : null,
    () => lensFetchCalendar(window.start, window.end),
  );
  const entries = res.data?.entries;
  const fresh = useMemo(() => (on && entries ? externalViews(entries) : null), [on, entries]);
  // A failed read keeps the last good list, and says so.
  const last = useRef<ExternalView[]>(NONE);
  if (!on) last.current = NONE;
  else if (fresh) last.current = fresh;
  const all = on ? last.current : NONE;
  // Kept across a move to a window that is not read yet.
  const served = useRef(false);
  if (!on) served.current = false;
  else if (res.data) served.current = Array.isArray(entries);
  const views = useMemo(() => shownViews(all, showDeclined, hidden), [all, showDeclined, hidden]);
  const label = declinedWords(all, showDeclined);
  return {
    views,
    all,
    note: on ? externalReadNote(res.error) : null,
    declined: label ? { label, toggle: () => setShowDeclined((v) => !v) } : null,
    showDeclined,
    setShowDeclined,
    refresh: res.refresh,
    served: served.current,
  };
}
