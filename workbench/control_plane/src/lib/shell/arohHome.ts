/**
 * The pure rules of the Aroh Home (AROH-10e, Metorite task 6049,
 * `aroh_look.md` §8.2). `ArohHome.tsx` draws them, and only a build with
 * `BRAND=aroh` renders that page (`app/page.tsx`).
 *
 * Four rules, so each one is a test (`arohHome.test.ts`):
 *
 * 1. `launcherSections` gives the sections of the launcher. Home holds no
 *    Admin section (decision 4). Admin lives in the Settings area.
 * 2. `launcherShown` cuts a card section to one row of four. "View all"
 *    opens the rest in place. A section of four or fewer has no control.
 * 3. `welcomeName` gives the name of the banner: the form of address that the
 *    member chose, else the first word of the session name, else nothing.
 * 4. `launcherNote` gives the one line under a card title.
 *
 * No colour and no brand word lives here. The brand check is `arohLook()` in
 * `lib/brand.ts`, read once by `app/page.tsx`.
 */
import type { NavPane, NavSection } from "@/lib/nav";

import { firstName } from "./myDay";

/** The id of the Admin section in `NAV_SECTIONS` (`lib/nav.ts`). */
export const ADMIN_SECTION = "admin";

/** The cards of one launcher row at desktop width. */
export const LAUNCHER_ROW = 4;

/**
 * The sections that Home's launcher draws: every visible section but Admin.
 * The input is the answer of `visibleSections`, so the access filter and the
 * live set stay the ones of the sidebar.
 */
export function launcherSections(sections: readonly NavSection[]): NavSection[] {
  return sections.filter((s) => s.id !== ADMIN_SECTION && s.items.length > 0);
}

/**
 * The cards of a section before and after "View all". `hidden` is the count
 * that the control opens. A section of `LAUNCHER_ROW` or fewer shows whole.
 */
export function launcherShown(
  items: readonly NavPane[],
  expanded: boolean,
  row: number = LAUNCHER_ROW,
): { items: readonly NavPane[]; hidden: number } {
  if (expanded || items.length <= row) return { items, hidden: 0 };
  return { items: items.slice(0, row), hidden: items.length - row };
}

/**
 * The name under "Welcome back,". A fetched name is whole, because the
 * member chose it (`addressName.ts`). With none, the first word of the
 * session name. With neither, `null`, and the banner says "Welcome back".
 */
export function welcomeName(fetched: string | null | undefined, sessionName: string | null | undefined): string | null {
  const chosen = (fetched ?? "").trim();
  return chosen || firstName(sessionName);
}

/** The one line under a card title: what the app is for. */
export function launcherNote(pane: Pick<NavPane, "note" | "blurb">): string {
  return pane.note || pane.blurb || "";
}

/**
 * True when the member holds no app that a grant opens. A pane with no
 * `feature` (My Profile) is open to every member, so a member with no grant
 * at all still has a launcher. Home then explains itself in the place of
 * "Needs you", and does not draw a work section that can only be empty.
 *
 * Give it the sidebar's list (`visibleSections`), with Admin. A grant that
 * opens only an Admin app, such as Approvals, is still a grant, and Home
 * must not tell that member that nothing is enabled.
 */
export function holdsNoApp(sections: readonly NavSection[]): boolean {
  return sections.every((section) => section.items.every((pane) => !pane.feature));
}
