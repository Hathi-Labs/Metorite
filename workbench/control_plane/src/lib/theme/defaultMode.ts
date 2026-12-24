/**
 * The colour mode of a member who never chose one (THEME-1, task 4966).
 *
 * The owner, 2026-12-03: a new account defaults to a white background, and
 * sign-up asks "Light or dark?" with light preselected. A member who joined
 * before this change keeps dark. A change of `DEFAULT_MODE` alone would move
 * every member with no saved mode to light overnight.
 *
 * So the default keys on the member's join date. The gateway sends it as
 * `joined_at` in `/auth/me` (`COALESCE(joined_at, created_at)` of the
 * member's `app_user` row in this organization). It needs no migration and
 * no write to any row.
 *
 * - With the design refresh flag off, every member gets dark, as before.
 * - With the flag on, a member who joined at or after the cut-over gets
 *   light. A member who joined before it gets dark.
 * - A missing or bad join date gets dark. That is the safe side: an existing
 *   member never flips.
 *
 * The rule binds only a member with no saved mode. A saved mode always wins.
 * `scope.ts::reconcileAppearanceScope` paints it, and never saves it.
 *
 * Fence: `defaultMode.test.ts` ("an existing member with no saved mode still
 * opens in dark").
 */

import { DESIGN_REFRESH } from "@/lib/designRefresh";

import { DEFAULT_MODE } from "./storage";
import type { ThemeMode } from "./types";

/**
 * The cut-over. A member who joined at or after this time is new, and gets
 * light. It is the day this change was built. A member who joins between the
 * merge and the flag flip gets dark until the flip, and light after it, when
 * that member has no saved mode.
 */
export const LIGHT_DEFAULT_SINCE = "2026-12-04T00:00:00Z";

const CUTOVER_MS = Date.parse(LIGHT_DEFAULT_SINCE);

/** True when the member joined at or after the cut-over. A bad date is false. */
export function joinedAfterCutover(joinedAt: string | null | undefined): boolean {
  if (typeof joinedAt !== "string" || !joinedAt) return false;
  const at = Date.parse(joinedAt);
  return Number.isFinite(at) && at >= CUTOVER_MS;
}

/** The colour mode of a member with no saved mode. */
export function defaultModeFor(joinedAt: string | null | undefined, refresh: boolean = DESIGN_REFRESH): ThemeMode {
  if (!refresh) return DEFAULT_MODE;
  return joinedAfterCutover(joinedAt) ? "light" : DEFAULT_MODE;
}

/**
 * True when the member CAN get the "Light or dark?" question: the flag is
 * on, and the member is new. `modeQuestion.ts` asks only a member who also
 * never answered, after the server read.
 */
export function asksModeQuestion(joinedAt: string | null | undefined, refresh: boolean = DESIGN_REFRESH): boolean {
  return refresh && joinedAfterCutover(joinedAt);
}
