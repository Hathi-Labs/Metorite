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
 *
 * An Aroh build forces nothing (AROH-10f, task 6050). Its onboarding has a
 * light and a dark form, and it follows the member's mode.
 */
import { usePathname } from "next/navigation";
import { ThemeProvider } from "next-themes";
import type { ComponentProps, ReactNode } from "react";
import { createContext, useContext, useLayoutEffect, useState } from "react";

import { arohLook } from "@/lib/brand";
import { DESIGN_REFRESH, refreshForcesLight } from "@/lib/designRefresh";

const ForceLightContext = createContext<(on: boolean) => void>(() => {});

/**
 * Light while the caller is mounted. A no-op with the flag off, and in an
 * Aroh build. A layout
 * effect, so the client-only "no organization" card never paints in the
 * member's dark mode first.
 */
export function useForceLight(): void {
  const set = useContext(ForceLightContext);
  useLayoutEffect(() => {
    if (!DESIGN_REFRESH || arohLook()) return;
    set(true);
    return () => set(false);
  }, [set]);
}

/**
 * The next-themes provider, with `forcedTheme` from the refresh. It takes
 * `children` from its parent, so a route change re-renders only this
 * component and React skips the stable children. `Providers` and the tree
 * under it do not re-render on navigation, as before the refresh.
 */
export function RefreshThemeProvider({
  children,
  ...props
}: Omit<ComponentProps<typeof ThemeProvider>, "forcedTheme"> & { children: ReactNode }) {
  const pathname = usePathname();
  const [held, setForced] = useState(false);
  const on = DESIGN_REFRESH && (held || refreshForcesLight(pathname));
  return (
    <ThemeProvider {...props} forcedTheme={on ? "light" : undefined}>
      <ForceLightContext.Provider value={setForced}>{children}</ForceLightContext.Provider>
    </ThemeProvider>
  );
}
