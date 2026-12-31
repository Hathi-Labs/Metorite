"use client";

/** The milestone flag as a hook. `planFlag.ts` holds the state and says why
 *  the two are separate files. */
import { useSyncExternalStore } from "react";

import { milestoneFlagOn, subscribeMilestoneFlag } from "./planFlag";

export function useMilestoneFlag(): boolean {
  return useSyncExternalStore(subscribeMilestoneFlag, milestoneFlagOn, () => false);
}
