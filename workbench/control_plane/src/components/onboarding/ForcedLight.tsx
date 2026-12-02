"use client";

/**
 * Light mode for the onboarding screens of the design refresh (AROH-8, task
 * 4947, stage 8a).
 *
 * The refresh shows onboarding on light, bright surfaces. next-themes owns
 * the mode, and its `forcedTheme` shows a mode without saving it, so the
 * member's own choice is kept for every other screen.
 *
 * Two things ask for light:
 * - a signed-out onboarding route (`refreshForcesLight`), by its path;
 * - the "no organization" card, which renders on any route, through
 *   `useForceLight()` while it is mounted.
 *
 * With the flag off, `forcedTheme` is undefined, which is the next-themes
 * default, so nothing changes.
 */
import { usePathname } from "next/navigation";
import { createContext, useContext, useEffect, useState } from "react";

import { DESIGN_REFRESH, refreshForcesLight } from "@/lib/designRefresh";

const ForceLightContext = createContext<(on: boolean) => void>(() => {});

/** Light while the caller is mounted. A no-op with the flag off. */
export function useForceLight(): void {
  const set = useContext(ForceLightContext);
  useEffect(() => {
    if (!DESIGN_REFRESH) return;
    set(true);
    return () => set(false);
  }, [set]);
}

/** The `forcedTheme` of next-themes, and the setter that cards call. */
export function useForcedTheme(): { forcedTheme: "light" | undefined; setForced: (on: boolean) => void } {
  const pathname = usePathname();
  const [held, setForced] = useState(false);
  const on = DESIGN_REFRESH && (held || refreshForcesLight(pathname));
  return { forcedTheme: on ? "light" : undefined, setForced };
}

export const ForceLightProvider = ForceLightContext.Provider;
