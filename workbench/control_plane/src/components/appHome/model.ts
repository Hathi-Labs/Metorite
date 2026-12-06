/**
 * The App Home frame, as data (AH-1, `navigation_shell.md` §4.6.2 and §4.6.3).
 *
 * Pure, with no React, so a test reaches each rule. The frame components in
 * this folder draw what these functions decide.
 *
 * The rules:
 *
 * - **Each region has a limit** (`HOME_LIMITS`). A region never draws past
 *   it. A region with more rows shows a link to the page that holds all of
 *   them ("See all", or "All <places>").
 * - **The frame computes no number** (§4.6.3 rule 1). It draws the values that
 *   the app read from the page that owns them. "See all" carries no count.
 * - **Each region has its own read and its own state** (§4.6.3 rule 4):
 *   loading, empty, error or ready. `loading` means NOTHING TO SHOW
 *   (`AGENTS.md` rule 9). A region that holds rows shows them while a read
 *   runs again, and a failed revalidation keeps them.
 *
 * Fence: `appHome.test.tsx`.
 */
import type { ReactNode } from "react";

/** The most rows each region draws (§4.6.2). */
export const HOME_LIMITS = Object.freeze({
  numbers: 4,
  places: 12,
  needs: 5,
  recent: 6,
});

export type HomeRegion = keyof typeof HOME_LIMITS;

/**
 * The anchor of the optional list under the places (AH-3). A number tile that
 * opens the list links to it, as `/projects/home#app-home-list`.
 */
export const HOME_LIST_ANCHOR = "app-home-list";

/** The spec order of the regions after the header (§4.6.2, and §4.6.3 rule 9). */
export const REGION_ORDER: readonly HomeRegion[] = Object.freeze(["numbers", "places", "needs", "recent"]);

/**
 * The read of one region, in the shape of `useCachedResource` (`data`,
 * `loading`, `error`, `refresh`). `hasMore` is the read's own word that it
 * holds more rows than it sent.
 */
export interface RegionRead<T> {
  data?: readonly T[];
  loading: boolean;
  error: string | null;
  hasMore?: boolean;
  refresh?: () => void;
  /**
   * A part of the read failed, but the rest answered (AH-3). The region draws
   * its rows and this line under them. With no rows, the app passes the line
   * as `error` instead, so an empty answer never reads as "All clear".
   */
  note?: string | null;
}

/** What one region draws. */
export type RegionView<T> =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "empty" }
  | { kind: "ready"; shown: readonly T[]; more: boolean };

/**
 * What a region draws, from its read and its limit.
 *
 * Rows win over every other state, so a return to Home never blanks (§4.6.3
 * rule 4). With no rows, a read that runs is a skeleton, a failed read is its
 * error, and an answer with no rows is the empty state.
 */
export function regionView<T>(read: RegionRead<T>, limit: number): RegionView<T> {
  if (read.data !== undefined) {
    if (read.data.length === 0) return { kind: "empty" };
    return {
      kind: "ready",
      shown: read.data.slice(0, limit),
      more: read.data.length > limit || read.hasMore === true,
    };
  }
  if (read.error !== null && !read.loading) return { kind: "error", message: read.error };
  return { kind: "loading" };
}

/** One number tile (the Numbers region). `value` comes from the owning page's read. */
export interface HomeNumber {
  key: string;
  label: string;
  value: number | string;
  unit?: string;
  /** A change over a period, as the read wrote it. Optional. */
  delta?: number | string;
  deltaLabel?: string;
  period?: string;
  /** "down" when a fall is the good news. */
  good?: "up" | "down";
  icon?: string;
  /**
   * The list behind the number (§4.6.3 rule 3). Absent when no page lists
   * exactly the set of the number: then the tile is no link, never a link
   * to a list of another set (AH-3).
   */
  href?: string;
}

/** One place tile (the Places region). */
export interface HomePlace {
  key: string;
  title: string;
  /** The state of the place, in one line. */
  line?: string;
  icon?: string;
  href: string;
  /** A small part that the app draws, such as a bar of tasks by state. */
  detail?: ReactNode;
}

/** One row of Needs me or Recent. */
export interface HomeRow {
  key: string;
  title: string;
  /** One short fact, such as "Overdue 2 days" or "Updated by Ana". */
  meta?: string;
  /**
   * A second muted line under the title, such as the space and the lead of a
   * project (AH-3). Optional. The row stays one link.
   */
  sub?: string;
  icon?: string;
  href: string;
}

/** The words of an empty region: what is empty, why, and one next act (§10). */
export interface HomeEmpty {
  message: string;
  hint?: string;
  action?: { label: string; icon?: string; onClick: () => void };
}

/** The words of an empty Needs me, by default (§4.6.3 rule 7). */
export const NEEDS_CLEAR: HomeEmpty = Object.freeze({
  message: "All clear",
  hint: "Nothing in this app waits for you now.",
});

/**
 * Whether an App Home draws (§4.6.6, D253.6). `APP_HOME_ORGS` arrives through
 * the shell read (`useAppHomeOn`). A failed read reads as off. AH-3 wrote it
 * for the Projects Home, and AH-5 moved it here, so each Home reads one rule.
 *
 * - `wait`: the shell read has not answered yet. Draw no data, and read none.
 * - `on`: the flag holds the org. Draw the Home.
 * - `off`: the flag leaves the org out, or the shell does not read at all.
 *   The page sends the member to the first page of the app, so nothing a
 *   member sees changes while the flag is off.
 */
export type HomeGate = "wait" | "on" | "off";

export function homeGate(a: {
  /** The shell read runs for this member (`useShellPrefs().enabled`). */
  enabled: boolean;
  /** The shell read of this page answered (`useShellPrefs().answered`). */
  answered: boolean;
  /** The flag, as the shell read said (`useAppHomeOn`). */
  appHome: boolean;
  /** The session or the access read still loads, so `enabled` can change. */
  settling: boolean;
}): HomeGate {
  if (a.appHome) return "on";
  if (a.enabled) return a.answered ? "off" : "wait";
  return a.settling ? "wait" : "off";
}

/** The words of a failed read. What happened, and what to do next (§10). */
export function regionError(what: string): string {
  return `Could not load ${what}. Try again.`;
}

// ── The name of a Home (AH-6, §4.6.9b) ─────────────────────────────────────

/** The first entry of an app's side navigation, and the "Open on" choice. */
export const HOME_NAV_LABEL = "Dashboard";
/** The icon of that entry. */
export const HOME_NAV_ICON = "LayoutDashboard";

/**
 * The name a member reads for an App Home: "Projects dashboard". Routes and
 * code names stay `home`.
 */
export function dashboardName(app: string): string {
  return `${app} dashboard`;
}
