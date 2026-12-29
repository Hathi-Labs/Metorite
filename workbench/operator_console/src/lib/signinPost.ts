// One POST of the sign-in page to its own server, and the words of a refusal.

export type Said<T> = { ok: true; body: T } | { ok: false; error: string; again: boolean };

export async function answerOf<T>(res: Response): Promise<Said<T>> {
  const body = (await res.json().catch(() => null)) as (T & { error?: unknown; kind?: unknown }) | null;
  if (res.ok && body) return { ok: true, body };
  const error = typeof body?.error === "string" ? body.error : `Sign-in failed (${res.status}).`;
  return { ok: false, error, again: body?.kind === "again" };
}

export const NO_ANSWER = "No answer from the server. Check the network, then try again.";

export const asPost = (body: object = {}) => ({
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify(body),
});
