"use client";

// ── Is this list empty, as far as we know? (task 6300, CRX-HELP round 3) ──
//
// An empty list shows ONE explanation: its empty state. The help line under the
// view bar waits. If the line followed `loading`, it would show during each
// load and vanish when the empty answer came, and the list would jump (M1). So a
// load keeps the LAST known answer, and the first load, with no answer yet,
// counts as empty, so the line stays hidden until the answer is known.

import { useEffect, useState } from "react";

/** The answer to show: the last known one while a load runs, else the live one. */
export function knownEmpty(loading: boolean, emptyNow: boolean, last: boolean | null): boolean {
  return loading ? last !== false : emptyNow;
}

/** `key` names the list (a view or a module), so another list starts with no answer. */
export function useKnownEmpty(key: string, loading: boolean, emptyNow: boolean): boolean {
  const [seen, setSeen] = useState<{ key: string; empty: boolean } | null>(null);
  useEffect(() => {
    if (loading) return;
    setSeen((prev) => (prev && prev.key === key && prev.empty === emptyNow ? prev : { key, empty: emptyNow }));
  }, [key, loading, emptyNow]);
  const last = seen && seen.key === key ? seen.empty : null;
  return knownEmpty(loading, emptyNow, last);
}
