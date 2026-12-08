/**
 * The client of the code setting routes (WS-STU J7-UI). One thin layer over
 * `/api/studio/*`, the BFF proxy of the gateway `/studio` routes of J7a.
 *
 *   GET  /api/studio/settings/code
 *   PUT  /api/studio/settings/code          {"writers": [...]}  + If-Match
 *   POST /api/studio/settings/code/pause    no body
 *   POST /api/studio/settings/code/resume   no body
 *
 * It sends no identity and no org. The proxy and the gateway take those from
 * the session. Every call answers a value and never throws. A failure carries
 * the plain words of `failureWords`, never a raw code. A 412 also carries
 * `current`, the setting that the server holds now. When the body of a 412 has
 * no readable `current`, the client reads the setting once more. When that read
 * fails too, there is no `current`, and the words say to reload the page.
 *
 * `GET /settings/code/mine` is not an admin route, and this client does not
 * call it.
 */
import {
  failureWords,
  ifMatchOf,
  readSetting,
  serverMessageOf,
  BAD_ANSWER,
  type CodeSetting,
  type Operation,
} from "./codeRightModel";

export type CodeReply =
  | { ok: true; data: CodeSetting }
  | { ok: false; status: number; words: string; current?: CodeSetting };

const PATH = "/api/studio/settings/code";

async function send(request: () => Promise<Response>, op: Operation): Promise<CodeReply> {
  let res: Response;
  try {
    res = await request();
  } catch {
    return { ok: false, status: 0, words: failureWords(0, null, op) };
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    let current: CodeSetting | null = null;
    if (res.status === 412) {
      current = readSetting((body as { detail?: { current?: unknown } } | null)?.detail?.current);
      if (!current) {
        const again = await readCodeSetting();
        if (again.ok) current = again.data;
      }
    }
    const out: CodeReply = {
      ok: false,
      status: res.status,
      words: failureWords(res.status, serverMessageOf(body), op, current !== null),
    };
    if (current) out.current = current;
    return out;
  }
  const data = readSetting(body);
  if (!data) return { ok: false, status: res.status, words: BAD_ANSWER };
  return { ok: true, data };
}

/** Read the setting of the org. */
export function readCodeSetting(): Promise<CodeReply> {
  return send(() => fetch(PATH, { cache: "no-store" }), "read");
}

/**
 * Replace the list. `seen` is the last read: its `updated_at` goes out as
 * `If-Match`, so a stale page cannot put back a writer that another admin
 * removed. Task 5540, D258: `restricted` restricts code to the list (true) or
 * opens it to each member who can use AI Studio (false). The body holds it
 * only when the caller gives it, so an org off `STUDIO_CODE_OPEN_ORGS` gets the
 * body of today. A save without it keeps the value that the server holds.
 */
export function saveCodeWriters(
  writers: string[],
  seen: CodeSetting | null,
  opts: { restricted?: boolean } = {},
): Promise<CodeReply> {
  const token = ifMatchOf(seen);
  const body = typeof opts.restricted === "boolean" ? { writers, restricted: opts.restricted } : { writers };
  return send(
    () =>
      fetch(PATH, {
        method: "PUT",
        headers: { "Content-Type": "application/json", ...(token ? { "If-Match": token } : {}) },
        body: JSON.stringify(body),
      }),
    "write",
  );
}

/** Turn the switch on: all code of the org stops. The list stays. */
export function pauseCode(): Promise<CodeReply> {
  return send(
    () => fetch(`${PATH}/pause`, { method: "POST", headers: { "Content-Type": "application/json" } }),
    "write",
  );
}

/** Turn the switch off. The list stays. */
export function resumeCode(): Promise<CodeReply> {
  return send(
    () => fetch(`${PATH}/resume`, { method: "POST", headers: { "Content-Type": "application/json" } }),
    "write",
  );
}
