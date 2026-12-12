/**
 * "Apps you approved" (task 6229, `agent_architecture.md` §12.2, item 38).
 *
 * The proxies of the member's approved MCP operations. The gateway takes the
 * member from the session, so no call here names a member or an organization.
 */
import { formatCardDate } from "@/lib/cardFields";

export interface ApprovedApp {
  id: string;
  server: string;
  label: string;
  operation: string;
  approved_at: string;
  expires_at: string;
}

/** The words of an empty list. */
export const APPROVED_EMPTY =
  "You have not approved an app yet. When you approve a card in the chat, it shows here for 30 days.";

export const APPROVED_LOAD_ERROR = "The list did not load. Try again.";
export const APPROVED_WITHDRAW_ERROR = "The approval was not withdrawn. Try again.";

/** `2026-12-12T08:00:00+00:00` → `12 Dec 2026`. An odd value shows as it is. */
export function approvalDate(at: string): string {
  const m = /^(\d{4}-\d{2}-\d{2})/.exec(at);
  return m ? formatCardDate(m[1]) : at;
}

/** The list. A fault throws, so a failed read never looks like an empty list. */
export async function fetchApprovedApps(): Promise<ApprovedApp[]> {
  const res = await fetch("/api/me/mcp-approvals", { cache: "no-store" });
  if (!res.ok) throw new Error(APPROVED_LOAD_ERROR);
  const data: unknown = await res.json().catch(() => null);
  const rows = (data as { approvals?: unknown } | null)?.approvals;
  if (!Array.isArray(rows)) throw new Error(APPROVED_LOAD_ERROR);
  return rows as ApprovedApp[];
}

/** Withdraw one. A 404 means the row is already gone, so it counts as done. */
export async function withdrawApprovedApp(id: string): Promise<void> {
  const res = await fetch(`/api/me/mcp-approvals/${encodeURIComponent(id)}/withdraw`, {
    method: "POST",
    cache: "no-store",
  });
  if (!res.ok && res.status !== 404) throw new Error(APPROVED_WITHDRAW_ERROR);
}
