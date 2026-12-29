// One write from a screen to a BFF route, and the one way to read a refusal.
//
// Client-safe: it holds no credential, and it calls this app only. It never
// throws. A dropped request is an answer too, so a button always comes back.

/** `raw` is the whole answer, for a rule that reads more than the sentence.
 *  `status` 0 means that no answer came. */
export type Sent<T> = ({ ok: true; body: T } | { ok: false; error: string }) & { status: number; raw: string };

/** The sentence of a refusal, word for word. The Console says `detail` and the
 *  BFF gate says `error`. FastAPI sends a list for a body that it cannot read. */
export function refusalText(status: number, raw: string): string {
  let body: { detail?: unknown; error?: unknown } = {};
  try {
    body = (JSON.parse(raw) ?? {}) as typeof body;
  } catch {
    // Not JSON: a proxy page or plain text. The status is the honest part.
  }
  const said = body.detail ?? body.error;
  if (typeof said === "string" && said.trim()) return said.trim();
  if (Array.isArray(said)) {
    const parts = said
      .map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg) : ""))
      .filter(Boolean);
    if (parts.length) return parts.join(". ");
  }
  if (said && typeof said === "object") return JSON.stringify(said);
  return `The Console answered ${status}.`;
}

export async function send<T = unknown>(
  path: string,
  method: "POST" | "PATCH" | "PUT" | "DELETE",
  body?: unknown,
): Promise<Sent<T>> {
  try {
    const form = typeof FormData !== "undefined" && body instanceof FormData;
    const res = await fetch(path, {
      method,
      ...(body === undefined
        ? {}
        : form
          ? { body: body as FormData }
          : { headers: { "content-type": "application/json" }, body: JSON.stringify(body) }),
    });
    const raw = await res.text();
    if (!res.ok) return { ok: false, status: res.status, error: refusalText(res.status, raw), raw };
    let parsed: unknown = null;
    try {
      parsed = raw ? JSON.parse(raw) : null;
    } catch {
      parsed = raw;
    }
    return { ok: true, status: res.status, body: parsed as T, raw };
  } catch {
    return { ok: false, status: 0, error: "No answer. Reload to see if it was saved.", raw: "" };
  }
}
