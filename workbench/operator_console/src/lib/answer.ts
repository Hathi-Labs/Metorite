// One write whose WHOLE answer a rule reads: the status and the raw body.
//
// ⚠️ `send()` is the way to write. It gives the sentence of a refusal and drops
// the rest. Four acts need the rest: the seat words read the counts of a full
// tier, "make owner" reads `split`, a member act reads `refused_by`, and the
// purge reads `needs_accept_absent`. The create reads its reason too.
//
// It never throws. No `status` means that no answer came, so nobody knows.

import { refusalText } from "./send";

export type Answer = { status?: number; text: string };

export async function post(path: string, body: unknown): Promise<Answer> {
  try {
    const res = await fetch(path, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    return { status: res.status, text: await res.text() };
  } catch {
    return { text: "" };
  }
}

export const succeeded = (a: Answer): boolean =>
  a.status !== undefined && a.status >= 200 && a.status < 300;

/** Why it did not work, word for word. */
export function refusalOf(a: Answer): string {
  return a.status === undefined
    ? "No answer. Reload to see if it was saved."
    : refusalText(a.status, a.text);
}
