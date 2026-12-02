"use client";

// ── The React face of the view counts (WS-53 CRM-UI-3) ──────────────────────
//
// The rules live in `counts.ts`. This hook watches the targets while their
// keys stay the same. The triggers reach the watch there: a read of the list
// on screen, a write and a Refresh.

import { useEffect, useRef, useState } from "react";

import { countsByChip, watchCounts, type ChipCount, type CountTarget } from "./counts";

type Seated = {
  signature: string;
  values: Record<string, number | null>;
  /** The last number of each key, whose width a hidden count keeps. */
  rooms: Record<string, number>;
};

function only<T>(record: Record<string, T>, keys: Set<string>): Record<string, T> {
  return Object.fromEntries(Object.entries(record).filter(([key]) => keys.has(key)));
}

/** The chips that can have a count, with what each one draws now. */
export function useViewCounts(targets: readonly CountTarget[]): ReadonlyMap<string | null, ChipCount> {
  const signature = JSON.stringify(targets.map((t) => t.key));
  const [seated, setSeated] = useState<Seated>({ signature, values: {}, rooms: {} });
  // A key that left the screen loses its value during the render. So a key
  // that comes back never shows an old number for a frame.
  if (seated.signature !== signature) {
    const keys = new Set(targets.map((t) => t.key));
    setSeated({ signature, values: only(seated.values, keys), rooms: only(seated.rooms, keys) });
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
          prev.values[key] === value
            ? prev
            : {
                ...prev,
                values: { ...prev.values, [key]: value },
                rooms: value === null ? prev.rooms : { ...prev.rooms, [key]: value },
              },
        ),
      ),
    [signature],
  );

  return countsByChip(targets, seated.values, seated.rooms);
}
