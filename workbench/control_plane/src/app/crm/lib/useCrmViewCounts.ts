"use client";

// ── The React face of the CRM view counts (WS-53 CRM-UI-3) ──────────────────
//
// The rules live in `viewCounts.ts`, and the reads in the shared seam
// (`src/lib/savedViews/counts.ts`). The list reads of the list on screen
// feed the chips (`feedListTotals`).

import { useCallback } from "react";

import { useViewCounts, type ListTotalFeed } from "@/lib/savedViews/useViewCounts";

import { countTargets, feedListTotals, type CountTargetsInput } from "./viewCounts";

/**
 * The chips of the list on screen that can have a count, with the count of
 * each one that has one now. A Refresh moves `reloadToken`.
 */
export function useCrmViewCounts({
  reloadToken,
  memberScope,
  scope,
  ...rest
}: CountTargetsInput & { reloadToken: number }): ReadonlyMap<string | null, number | null> {
  const feed = useCallback<ListTotalFeed>(
    (onTotal) =>
      memberScope && scope ? feedListTotals(memberScope, scope, onTotal) : () => undefined,
    [memberScope, scope],
  );
  return useViewCounts(countTargets({ ...rest, memberScope, scope }), reloadToken, feed);
}
