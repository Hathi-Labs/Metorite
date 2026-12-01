"use client";

// ── The React face of the view counts (WS-53 CRM-UI-3) ──────────────────────
//
// The rules live in `counts.ts`. This hook reads again only when the set of
// keys changes, when `token` moves (a Refresh), or when `feed` says that the
// list on screen finished a read. A render that keeps all three asks for
// nothing.

import { useEffect, useRef, useState } from "react";

import {
  countsByChip,
  takeListTotal,
  watchCounts,
  type CountMark,
  type CountTarget,
  type CountWatch,
} from "./counts";

/**
 * Calls `onTotal` each time the list on screen finishes a read. `key` is the
 * count key of that read's request, or null when no count has that request.
 * Returns the unsubscribe. Keep it stable (`useCallback`).
 */
export type ListTotalFeed = (
  onTotal: (key: string | null, total: unknown, mark: CountMark) => void,
) => () => void;

/** The chips that can have a count, with the count of each one that has one now. */
export function useViewCounts(
  targets: readonly CountTarget[],
  token = 0,
  feed: ListTotalFeed | null = null,
): ReadonlyMap<string | null, number | null> {
  const signature = JSON.stringify(targets.map((t) => t.key));
  const [seated, setSeated] = useState<{
    signature: string;
    values: Record<string, number | null>;
  }>({ signature, values: {} });
  // A key that left the screen loses its value during the render. So a key
  // that comes back never shows an old number for a frame.
  if (seated.signature !== signature) {
    const keys = new Set(targets.map((t) => t.key));
    setSeated({
      signature,
      values: Object.fromEntries(Object.entries(seated.values).filter(([key]) => keys.has(key))),
    });
  }

  // The reads close over the request, and the key holds the request. So the
  // effect takes the targets from a ref, and watches the keys only.
  const latest = useRef(targets);
  useEffect(() => {
    latest.current = targets;
  });
  const watch = useRef<CountWatch | null>(null);
  useEffect(() => {
    const current = watchCounts(latest.current, (key, value) =>
      setSeated((prev) =>
        prev.values[key] === value ? prev : { ...prev, values: { ...prev.values, [key]: value } },
      ),
    );
    watch.current = current;
    return () => {
      current();
      if (watch.current === current) watch.current = null;
    };
  }, [signature, token]);

  // The list on screen read. The chip with the same request takes its total,
  // and each old count is read again.
  useEffect(() => {
    if (!feed) return;
    return feed((key, total, mark) => takeListTotal(watch.current, latest.current, key, total, mark));
  }, [feed]);

  return countsByChip(targets, seated.values);
}
