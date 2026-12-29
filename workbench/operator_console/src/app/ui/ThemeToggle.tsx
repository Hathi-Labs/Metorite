"use client";

// Light/dark switch for the staff console.
//
// ⚠️ **The stored value is the authority, and `layout.tsx` applies it BEFORE
// paint.** A toggle that only runs after hydration flashes the old theme on
// every navigation, which is worse than having no toggle: it reads as the page
// breaking. The inline boot script there and this component must agree on the
// storage key, so both import it from `@/lib/theme`.
//
// ⚠️ **Every storage access is wrapped.** `localStorage` throws outright in a
// browser configured to block site data, not merely return null, and an
// uncaught throw here takes the whole top bar down with it — including sign-out
// and the elevation control.

import { useEffect, useState } from "react";

import { DEFAULT_THEME, STORAGE_KEY, type Theme, applyTheme, readStoredTheme } from "@/lib/theme";
import { IconButton } from "./Button";

export default function ThemeToggle() {
  // Starts at the default of the brand, which is what the server drew. Reading
  // storage during render would make the server and the client disagree.
  const [theme, setTheme] = useState<Theme>(DEFAULT_THEME);

  useEffect(() => {
    setTheme(readStoredTheme() ?? DEFAULT_THEME);
  }, []);

  function choose(next: Theme) {
    setTheme(next);
    applyTheme(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // A viewer who cannot persist still gets the switch for this tab.
    }
  }

  const next: Theme = theme === "light" ? "dark" : "light";

  return <IconButton icon={next} label={`Use ${next} theme`} onClick={() => choose(next)} />;
}
