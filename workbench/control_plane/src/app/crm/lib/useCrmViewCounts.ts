"use client";

// ── The React face of the CRM view counts (WS-53 CRM-UI-3) ──────────────────
//
// The rules live in `viewCounts.ts`, and the reads in the shared seam
// (`src/lib/savedViews/counts.ts`). The store and `ModuleList` tell the seam
// each time the list on screen read (`recountAfterListRead`).

import type { ChipCount } from "@/lib/savedViews/counts";
import { useViewCounts } from "@/lib/savedViews/useViewCounts";

import { countTargets, type CountTargetsInput } from "./viewCounts";

/** The chips of the list on screen that can have a count, with what each draws. */
export function useCrmViewCounts(input: CountTargetsInput): ReadonlyMap<string | null, ChipCount> {
  return useViewCounts(countTargets(input));
}
