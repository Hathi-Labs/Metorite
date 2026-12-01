"use client";

// ── The React face of the view counts (WS-53 CRM-UI-3) ──────────────────────
//
// The rules live in `counts.ts`. This hook reads again only when the set of
// keys changes, or when `token` moves (a Refresh). A render that keeps both
// asks for nothing.

import { useEffect, useRef, useState } from "react";

import { countsByChip, watchCounts, type CountTarget } from "./counts";

/** The count of each chip that has one now. */
export function useViewCounts(
  targets: readonly CountTarget[],
  token = 0,
): ReadonlyMap<string | null, number> {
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
  useEffect(
    () =>
      watchCounts(latest.current, (key, value) =>
        setSeated((prev) =>
          prev.values[key] === value ? prev : { ...prev, values: { ...prev.values, [key]: value } },
        ),
      ),
    [signature, token],
  );

  return countsByChip(targets, seated.values);
}
