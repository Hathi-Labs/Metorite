// The read of the "Changed by" stamps of one page. SERVER ONLY.

import { lastChanges } from "./console";
import { type Last, type StampData, type Target, stampQueries, targetKey } from "./stamp";

/** 🔴 A read that fails never takes the page down, and it never looks like "no
 *  record": the stamps then say that they did not load. */
export async function readStamps(targets: Target[], deps: { authToken?: string }): Promise<StampData> {
  const now = new Date().toISOString();
  try {
    const parts = await Promise.all(
      stampQueries(targets).map(async (q) => {
        const res = await lastChanges(q, deps);
        if (res.status !== 200) throw new Error(`the Console answered ${res.status}`);
        const { last } = JSON.parse(res.body) as { last: Last[] };
        return last.map((l) => [targetKey({ kind: l.target_kind, id: l.target_id }), l] as const);
      }),
    );
    return { last: Object.fromEntries(parts.flat()), failed: false, now };
  } catch {
    return { last: {}, failed: true, now };
  }
}
