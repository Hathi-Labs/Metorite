// The own passkeys of a person: what the list and a removal answered.

import type { Sent } from "./send";

export type MyPasskey = { id: string; label: string; created_at: string; last_used_at: string | null };

/** Null for a body that is not the list. A half list would hide a way in. */
export function readMyPasskeys(raw: string): MyPasskey[] | null {
  try {
    const rows = (JSON.parse(raw) as { passkeys?: unknown } | null)?.passkeys;
    if (!Array.isArray(rows)) return null;
    const good = (r: Partial<MyPasskey> | null) =>
      r !== null && typeof r === "object" && typeof r.id === "string" && typeof r.label === "string" && typeof r.created_at === "string";
    return rows.every(good) ? (rows as MyPasskey[]) : null;
  } catch {
    return null;
  }
}

/** 🔴 Two different 401. "not accepted": the session is good and too old for this
 *  act (`again`). Each other one: the session is over (`out`). */
export function endOfRemoval(got: Sent<unknown>): "removed" | "again" | "out" | { error: string } {
  if (got.ok) return "removed";
  if (got.status === 401) return got.error === "not accepted" ? "again" : "out";
  // Another tab removed it. The list of now is the answer.
  if (got.status === 404 && got.error === "you have no such passkey") return "removed";
  return { error: got.error };
}
