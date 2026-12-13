/**
 * The member's own usage read (ORG-USAGE-3a, `launch_surface.md` §12.8).
 *
 * `GET /api/me/usage` answers the session member's own row of the five
 * counts for the last 7 days. The gateway answers 404 while
 * `MEMBER_USAGE_ORGS` does not hold the org of the session, and it takes the
 * member from the session only. So one read says two things: whether the
 * account menu shows "Your usage", and what `/settings/usage` draws.
 *
 * It fails closed. While the read is out, after a fault, or on any answer
 * but a 200 that parses, the menu shows no row. The read goes through the
 * data cache under one key, so the sidebar, the account foot and the page
 * share one request.
 *
 * Fence: `useMyUsage.test.ts`.
 */
import type { UsageRow } from "@/app/settings/organization/lib/usageTable";

import { useCachedResource } from "./useCachedResource";

/** The BFF route of the own read. A literal path, so the chat parity fence can read it. */
export const MY_USAGE_URL = "/api/me/usage";
/** The cache key of the read. Not the URL, so no other read shares the entry. */
export const MY_USAGE_KEY = "me:usage";

/**
 * How long the menu treats an answer as fresh. The flag changes rarely, and
 * each read runs the counts on the gateway, so a mount of the shell inside
 * this window asks again only behind the cached answer.
 */
export const MY_USAGE_MENU_TTL_MS = 5 * 60_000;

/** The 200 answer of the own read: one row, the window and the AI state. */
export interface MyUsage {
  window: { start: string; end: string; days: number; tz: string };
  row: UsageRow;
  ai: { available: boolean };
}

/**
 * Read a 200 answer, or null for a shape the page cannot draw. A malformed
 * answer must not white-screen the page, and it shows no menu row.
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
 * The read. A 200 that parses gives the answer. A 404, 401 or 403 gives
 * null: the flag is off, or the member has no row, so nothing draws. Any
 * other fault throws, so the cache keeps no wrong answer.
 */
export async function fetchMyUsage(fetchImpl: typeof fetch = fetch): Promise<MyUsage | null> {
  // `fetchImpl`, a name that the chat parity reader follows (AGENTS.md rule 15).
  const res = await fetchImpl(MY_USAGE_URL, { cache: "no-store" });
  if (res.status === 401 || res.status === 403 || res.status === 404) return null;
  if (!res.ok) throw new Error(`my usage ${res.status}`);
  const parsed = readMyUsage(await res.json().catch(() => null));
  if (parsed === null) throw new Error("my usage: an answer of the wrong shape");
  return parsed;
}

/** What the web app knows: on, off, still asking, or the read failed. */
export type MyUsageState = "on" | "off" | "pending" | "error";

/**
 * The pure rule. "on" needs a parsed 200. A fault is "error", also over an
 * earlier answer, so no caller keeps a stale yes. "pending" is a read that
 * is still out with no answer yet.
 */
export function myUsageState(
  read: { data: MyUsage | null | undefined; loading: boolean; error: string | null },
): MyUsageState {
  if (read.error) return "error";
  if (read.data) return "on";
  return read.data === undefined && read.loading ? "pending" : "off";
}

/** The page's read: the state, the answer and a retry. */
export function useMyUsageRead(): { state: MyUsageState; usage: MyUsage | null; refresh: () => void } {
  const read = useCachedResource<MyUsage | null>(MY_USAGE_KEY, () => fetchMyUsage());
  const state = myUsageState(read);
  return { state, usage: state === "on" ? (read.data ?? null) : null, refresh: read.refresh };
}

/** True only when the own read answered a 200. The account menu reads it. */
export function useMyUsageEnabled(): boolean {
  const read = useCachedResource<MyUsage | null>(MY_USAGE_KEY, () => fetchMyUsage(), {
    ttl: MY_USAGE_MENU_TTL_MS,
    revalidateOnFocus: false,
  });
  return myUsageState(read) === "on";
}
