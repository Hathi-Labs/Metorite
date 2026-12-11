"use client";

/**
 * The frame of the Settings area (AROH-10g, task 6051, `aroh_look.md` §8.4).
 *
 * Under `BRAND=aroh`, each page of the area draws beside ONE left list:
 * Organisation, Appearance, Integrations and Approvals. The list is a rail of
 * `RailRow`s (`AGENTS.md` rule 12). It looks like a utility: flat, dense, no
 * gradient (§7.1, "Inner pages").
 *
 * - **A Metorite build draws the page alone.** `SettingsAreaFrame` returns its
 *   children and nothing else, so the markup of a Metorite page is the same
 *   with the frame as without it. It runs no hook there.
 * - **The rows come from `useSettingsAreaGroups()`,** which reads
 *   `visibleSections()`. The list holds no gate of its own. The second
 *   group, "More", holds Assistant settings and Agents, under the
 *   conditions of the account menu.
 * - **A phone has no left list** (§8.5). The area page is the list there, and
 *   each other page gets one row back to it. A page that draws its own way
 *   back in its title bar gets no row, so no page has two ways back.
 * - **The page keeps its own title bar.** The frame draws no heading, and it
 *   mounts no ⌘K handler, bell or assistant rail (rules 10 and 11).
 *
 * The routes join it through their `layout.tsx`: `app/settings`,
 * `app/integrations` and `app/approvals`.
 *
 * Fences: `src/lib/shell/settingsArea.test.ts` and `src/lib/railRows.test.ts`.
 */
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { ReactNode } from "react";

import Icon from "@/components/Icon";
import RailRow from "@/components/ui/RailRow";
import { useViewMode } from "@/components/ViewModeProvider";
import { arohLook } from "@/lib/brand";
import {
  SETTINGS_AREA_HREF,
  SETTINGS_AREA_LABEL,
  settingsAreaBackRow,
  settingsAreaRowFor,
} from "@/lib/shell/settingsArea";
import { useRovingFocus } from "@/lib/shell/rovingFocus";
import { useSettingsAreaGroups } from "@/lib/shell/useSettingsArea";

export default function SettingsAreaFrame({ children }: { children: ReactNode }) {
  if (!arohLook()) return <>{children}</>;
  return <SettingsArea>{children}</SettingsArea>;
}

function SettingsArea({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { isMobile } = useViewMode();
  const groups = useSettingsAreaGroups();
  const rows = groups.flatMap((g) => g.rows);
  const here = settingsAreaRowFor(pathname, rows);
  // One Tab stop for the list (aroh_look.md §6a): the open row, or the first.
  const rove = useRovingFocus({
    count: rows.length,
    preferred: here ? rows.findIndex((r) => r.href === here.href) : null,
    selector: "[data-rail-row] > [data-rail-label]",
  });

  if (isMobile) {
    return (
      <div data-settings-area="phone" className="flex h-full min-h-0 flex-col">
        {!settingsAreaBackRow(pathname) ? null : (
          <Link
            href={SETTINGS_AREA_HREF}
            data-settings-back=""
            className="cc-link flex h-10 shrink-0 items-center gap-1 border-b border-border bg-card px-2 text-xs text-muted-foreground tech-transition hover:text-foreground"
          >
            <Icon name="ChevronLeft" size={15} className="shrink-0" aria-hidden />
            {SETTINGS_AREA_LABEL}
          </Link>
        )}
        <div className="min-h-0 flex-1 overflow-auto">{children}</div>
      </div>
    );
  }

  return (
    <div data-settings-area="desktop" className="flex h-full min-h-0">
      <nav
        aria-label={SETTINGS_AREA_LABEL}
        className="flex w-56 shrink-0 flex-col overflow-y-auto border-r border-border bg-card p-2"
        onKeyDown={rove.onKeyDown}
        onFocus={rove.onFocus}
      >
        {groups.map((group) => (
          <div key={group.id} role="group" aria-label={group.label} className="flex flex-col gap-0.5 pb-2">
            <p className="px-2 pb-1 pt-2 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
              {group.label}
            </p>
            {group.rows.map((row) => (
              <RailRow
                key={row.href}
                label={row.label}
                selected={here?.href === row.href}
                icon={<Icon name={row.icon} weight={here?.href === row.href ? "fill" : undefined} className="h-4 w-4 shrink-0" />}
                buttonProps={{
                  "aria-current": here?.href === row.href ? "page" : undefined,
                  tabIndex: rove.tabIndexOf(rows.indexOf(row)),
                }}
                onSelect={() => router.push(row.href)}
              />
            ))}
          </div>
        ))}
      </nav>
      <div className="h-full min-w-0 flex-1 overflow-auto">{children}</div>
    </div>
  );
}
