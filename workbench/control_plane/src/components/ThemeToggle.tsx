"use client";

import Button from "@/components/ui/Button";
import Icon from "@/components/Icon";
import { useMemberMode } from "@/lib/theme/syncAppearance";
import { useEffect, useState } from "react";

/**
 * ThemeToggle — light/dark COLOUR MODE switch (Sun/Moon icons).
 *
 * Uses next-themes. Mounted-only render prevents hydration mismatch.
 * Add to sidebar footer and mobile overflow menu.
 *
 * The name is a fossil: `next-themes` calls the light/dark class a "theme", and
 * this component is named after its hook. It has never switched a theme, and
 * since the engine retired (2026-08-31) there is only one to switch to. Every
 * string it shows says "mode", which is what a member actually changes.
 *
 * A click is a member change, so it goes through `useMemberMode`, and the
 * server copy of the appearance follows it (PKG-20).
 */

/** The centred layout of a shaped control: the default layout of `Button`. */
const CENTRE = "inline-flex items-center justify-center";

export default function ThemeToggle({
  iconSize = 15,
  strokeWidth,
  className,
}: {
  /** The glyph's edge in px. The Aroh header draws it at 20 (`aroh_look.md` §5). */
  iconSize?: number;
  /** The glyph's stroke. Absent: the icon seam's own. */
  strokeWidth?: number;
  /** Layout and shape only. */
  className?: string;
} = {}) {
  const { mode: theme, setMode: setTheme } = useMemberMode();
  const [mounted, setMounted] = useState(false);

  useEffect(() => setMounted(true), []);

  // A caller that shapes the control (the Aroh header's 40 px circle) gets a
  // centred glyph. With no `className` the control keeps its own layout, so a
  // Metorite build draws the same classes as before.
  const centre = className ? CENTRE : "";

  if (!mounted) {
    return (
      <button className={className ? `rounded-lg p-1.5 text-muted-foreground ${centre} ${className}` : "rounded-lg p-1.5 text-muted-foreground"} aria-label="Toggle colour mode">
        {className ? <div style={{ width: iconSize, height: iconSize }} /> : <div className="w-4 h-4" />}
      </button>
    );
  }

  const isDark = theme === "dark";

  return (
    <Button variant="ghost" size="icon-sm" layout={centre} onClick={() => setTheme(isDark ? "light" : "dark")} aria-label={isDark ? "Switch to light mode" : "Switch to dark mode"} title={isDark ? "Light mode" : "Dark mode"} className={className}>
      {isDark ? <Icon name="Sun" size={iconSize} strokeWidth={strokeWidth} /> : <Icon name="Moon" size={iconSize} strokeWidth={strokeWidth} />}
    </Button>
  );
}

/**
 * ThemeToggleMenuItem — same toggle but styled as a full-width menu item
 * (for use in dropdowns and drawer menus). Accepts an optional onClick callback
 * to close the parent menu/drawer after toggling. `className` sets the row's
 * padding and type, so a menu's rows can share one rhythm (the Metorite menu).
 */
export function ThemeToggleMenuItem({
  onClick,
  className = "w-full gap-3 px-3 py-2.5 text-sm",
}: {
  onClick?: () => void;
  className?: string;
}) {
  const { mode: theme, setMode: setTheme } = useMemberMode();
  const [mounted, setMounted] = useState(false);

  useEffect(() => setMounted(true), []);

  if (!mounted) {
    return <div className={`flex items-center rounded-lg text-muted-foreground ${className}`}>Colour mode</div>;
  }

  const isDark = theme === "dark";

  return (
    <Button variant="ghost" size="none" layout="flex items-center" onClick={() => {
        setTheme(isDark ? "light" : "dark");
        onClick?.();
      }} className={className}>
      {isDark ? <Icon name="Sun" size={16} className="shrink-0" /> : <Icon name="Moon" size={16} className="shrink-0" />}
      {isDark ? "Light mode" : "Dark mode"}
    </Button>
  );
}
