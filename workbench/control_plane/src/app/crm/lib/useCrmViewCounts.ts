"use client";

// ── The React face of the CRM view counts (WS-53 CRM-UI-3) ──────────────────
//
// The rules live in `viewCounts.ts`, and the reads in the shared seam
// (`src/lib/savedViews/counts.ts`).

import { useViewCounts } from "@/lib/savedViews/useViewCounts";

import { countTargets, type CountTargetsInput } from "./viewCounts";

/** The count of each chip of the list on screen. A Refresh moves `reloadToken`. */
export function useCrmViewCounts({
  reloadToken,
  ...input
}: CountTargetsInput & { reloadToken: number }): ReadonlyMap<string | null, number> {
  return useViewCounts(countTargets(input), reloadToken);
}
