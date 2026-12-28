// One write whose WHOLE answer a rule reads: the status and the raw body.
//
// `send()` writes, and this file only keeps its raw answer. The seat words read
// the counts of a full tier, "make owner" reads `split`, a member act reads
// `refused_by`, and the purge reads `needs_accept_absent`.
//
// It never throws. No `status` means that no answer came, so nobody knows.

import { refusalText, send } from "./send";

export type Answer = { status?: number; text: string };

export async function post(path: string, body: unknown): Promise<Answer> {
  const r = await send(path, "POST", body);
  return r.status === 0 ? { text: "" } : { status: r.status, text: r.raw };
}

export const succeeded = (a: Answer): boolean =>
  a.status !== undefined && a.status >= 200 && a.status < 300;

/** Why it did not work, word for word. */
export function refusalOf(a: Answer): string {
  return a.status === undefined
    ? "No answer. Reload to see if it was saved."
    : refusalText(a.status, a.text);
}
