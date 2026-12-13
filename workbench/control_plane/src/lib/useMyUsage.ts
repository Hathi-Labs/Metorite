/**
 * The member's own usage reads (ORG-USAGE-3a, `launch_surface.md` §12.8).
 *
 * Two reads, as the admin Usage tab has (fix round 1):
 *
 * 1. **The check.** `GET /api/me/usage/status` says only whether the own
 *    usage page is on for this org and this member. The gateway runs no SQL
 *    and makes no Console call for it. The account menu asks it on each load
 *    of the shell, and shows "Your usage" only on its 200.
 * 2. **The own read.** `GET /api/me/usage` answers the member's own row of
 *    the five counts for the last 7 days. Only the page `/settings/usage`
 *    asks it, when the member opens the page.
 *
 * Both take the member and the org from the session only. A 404 means that
 * `MEMBER_USAGE_ORGS` does not hold the org. Both fail closed: while a read
 * is out, after a fault, or on any answer but a 200, the menu shows no row.
 *
 * Fence: `useMyUsage.test.ts`.
 */
import type { UsageRow } from "@/app/settings/organization/lib/usageTable";

import { useCachedResource } from "./useCachedResource";

/** The BFF route of the own read. A literal path, so the chat parity fence can read it. */
export const MY_USAGE_URL = "/api/me/usage";
/** The BFF route of the check. A literal path, for the same reason. */
export const MY_USAGE_STATUS_URL = "/api/me/usage/status";
/** The cache key of the own read. Not the URL, so no other read shares the entry. */
export const MY_USAGE_KEY = "me:usage";
/** The cache key of the check. */
export const MY_USAGE_STATUS_KEY = "me:usage:status";

/**
 * How long the menu treats an answer of the check as fresh. The flag
 * changes rarely, so a mount of the shell inside this window asks again only
 * behind the cached answer.
 */
export const MY_USAGE_MENU_TTL_MS = 5 * 60_000;

/** The 200 answer of the own read: one row, the window and the AI state. */
export interface MyUsage {
  window: { start: string; end: string; days: number; tz: string };
  row: UsageRow;
  ai: { available: boolean };
}

/**
 * What the own read answered.
 *
 * - `on`: a 200 that parses.
 * - `off`: a 404. The page is not on for this company.
 * - `signed-out`: a 401. The session ended.
 * - `inactive`: a 403. The access of the member is not active.
 */
export type MyUsageAnswer =
  | { kind: "on"; usage: MyUsage }
  | { kind: "off" }
  | { kind: "signed-out" }
  | { kind: "inactive" };

/**
 * Read a 200 answer, or null for a shape the page cannot draw. A malformed
 * answer must not white-screen the page.
 */
export function readMyUsage(body: unknown): MyUsage | null {
  if (!body || typeof body !== "object") return null;
  const b = body as Partial<MyUsage>;
  const row = b.row as Partial<UsageRow> | undefined;
  if (!b.window || !b.ai || !row || typeof row !== "object") return null;
  if (typeof row.email !== "string" || !Array.isArray(row.apps)) return null;
  if (typeof row.days_active !== "number" || typeof row.questions !== "number") return null;
  return b as MyUsage;
}

/**
 * The own read, for the page. 401, 403 and 404 each give their own answer.
 * Any other fault throws, so the cache keeps no wrong answer.
 */
export async function fetchMyUsage(fetchImpl: typeof fetch = fetch): Promise<MyUsageAnswer> {
  // `fetchImpl`, a name that the chat parity reader follows (AGENTS.md rule 15).
  const res = await fetchImpl(MY_USAGE_URL, { cache: "no-store" });
  if (res.status === 401) return { kind: "signed-out" };
  if (res.status === 403) return { kind: "inactive" };
  if (res.status === 404) return { kind: "off" };
  if (!res.ok) throw new Error(`my usage ${res.status}`);
  const parsed = readMyUsage(await res.json().catch(() => null));
  if (parsed === null) throw new Error("my usage: an answer of the wrong shape");
  return { kind: "on", usage: parsed };
}

/**
 * The check, for the menu. True only on a 200. A 401, 403 or 404 is false.
 * A server fault throws, so the cache keeps no wrong yes.
 */
export async function fetchMyUsageOn(fetchImpl: typeof fetch = fetch): Promise<boolean> {
  const res = await fetchImpl(MY_USAGE_STATUS_URL, { cache: "no-store" });
  if (res.status >= 500) throw new Error(`my usage status ${res.status}`);
  return res.ok;
}

/** What the page knows: each answer of the own read, still asking, or a fault. */
export type MyUsageState = "on" | "off" | "signed-out" | "inactive" | "pending" | "error";

/**
 * The pure rule. A fault is "error", also over an earlier answer, so no
 * caller keeps a stale yes. "pending" is a read that is still out with no
 * answer yet.
 */
export function myUsageState(
  read: { data: MyUsageAnswer | undefined; loading: boolean; error: string | null },
): MyUsageState {
  if (read.error) return "error";
  if (read.data) return read.data.kind;
  return read.loading ? "pending" : "off";
}

/** The page's read: the state, the answer and a retry. */
export function useMyUsageRead(): { state: MyUsageState; usage: MyUsage | null; refresh: () => void } {
  const read = useCachedResource<MyUsageAnswer>(MY_USAGE_KEY, () => fetchMyUsage());
  const state = myUsageState(read);
  const usage = state === "on" && read.data?.kind === "on" ? read.data.usage : null;
  return { state, usage, refresh: read.refresh };
}

/** True only when the check answered a 200. The account menu reads it. */
export function useMyUsageEnabled(): boolean {
  const read = useCachedResource<boolean>(MY_USAGE_STATUS_KEY, () => fetchMyUsageOn(), {
    ttl: MY_USAGE_MENU_TTL_MS,
    revalidateOnFocus: false,
  });
  return !read.error && read.data === true;
}
