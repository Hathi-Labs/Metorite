/**
 * One helper that turns a failure into words a member reads
 * (`DESIGN_SYSTEM.md` §10 and §12 beat 4, UXD-5 item 8, CRM-U17b-1).
 *
 * A failed write shows its reason next to the control. The reason must say
 * what happened and what to do. It must never be a raw status ("HTTP 500",
 * "Gateway error 502"), `String(err)` ("[object Object]"), a JSON body or a
 * stack. This function keeps a clean message and replaces a raw one.
 *
 * The rules:
 *
 * - An `Error`, or an object with a string `message`, gives its message when
 *   the message is clean. A plain string gives itself when it is clean.
 * - A lost connection ("Failed to fetch", "NetworkError…", "Load failed",
 *   Node's "fetch failed") gives `CONNECTION_DROPPED`.
 * - An `AbortError` or a `TimeoutError` gives `REQUEST_STOPPED`.
 * - An engine error (`TypeError`, `SyntaxError`, `ReferenceError`,
 *   `RangeError`, `EvalError`, `URIError`) gives the fallback. Its message
 *   describes the code, such as `Unexpected token '<'` when a gateway
 *   answers in HTML.
 * - A raw message gives the fallback: a status code, a stack, a JSON or HTML
 *   body, database text, a file path of the code, a URL with a key or a
 *   token, a JWT, or a bare email address.
 * - Anything else gives the caller's `fallback`, or `FAILURE_FALLBACK`.
 *
 * Left out on purpose: a UUID, a host name and an IP address. Each can be
 * a fair part of a sentence ("The record 3f2a… is locked."), and no
 * regex here can tell the two apart.
 *
 * The existing helpers (CRM-U17b-1 decided each one, `crm_platform.md`
 * §20.21):
 *
 * - `app/crm/lib/rules.ts` `ruleError` folds in at U17b-3. It differs today:
 *   it shows the message of a `CrmError` only, and the fallback for any other
 *   error. The fold-in keeps that rule. A non-`CrmError` gets the fallback,
 *   and `failureWords` checks the words of a `CrmError`.
 * - `app/crm/lib/fieldStudio.ts` `errorPart` keeps its place logic. Its
 *   message folds in at U17b-2c, because it calls `String(err)` today.
 * - `app/integrations/lib/connections.ts` `errorMessage` stays. It reads a
 *   stored sync code, not a thrown failure.
 * - `lib/layoutBoundary.ts` `describeError` stays. It words a render crash
 *   of a page, not a failed write.
 * - `lib/chatTurnFailure.ts` stays. A chat turn takes its words from the
 *   server's code through `lib/runErrors.ts`.
 *
 * Fence: `src/lib/failureWords.test.ts`.
 */

/** The words when a failure says nothing a member can use. */
export const FAILURE_FALLBACK = "That did not work. Try again.";

/** The words when the browser lost the connection before an answer came. */
export const CONNECTION_DROPPED = "The connection dropped. Try again.";

/** The words when the request stopped (an `AbortError` or a time-out). */
export const REQUEST_STOPPED = "The request stopped before it finished. Try again.";

/** A message longer than this many characters is a dump, not a sentence. */
const MAX_LENGTH = 300;

/** The words for a fetch that got no answer: Chrome, Firefox, Safari, Node. */
const NETWORK = /^(?:failed to fetch|networkerror when attempting to fetch resource\.?|load failed|network ?error|fetch failed)$/i;

/** The names of an error that stopped before an answer. */
const STOPPED_NAMES = new Set(["AbortError", "TimeoutError"]);
const STOPPED = /^(?:this operation was aborted|the operation was aborted\.?|the user aborted a request\.?|signal is aborted without reason|signal timed out\.?)$/i;

/**
 * The names of a JavaScript engine error. Its message describes the code,
 * not the act, so a member never reads it. A `TypeError` from a lost fetch
 * is the one exception, and `NETWORK` catches it first.
 */
const ENGINE_NAMES = new Set([
  "TypeError",
  "SyntaxError",
  "ReferenceError",
  "RangeError",
  "EvalError",
  "URIError",
  "InternalError",
]);

/** Text that a member must never read. Each entry is one raw shape. */
const RAW: readonly RegExp[] = [
  /gateway error/i,
  /\[object\b/i,
  // A status code with its word: "HTTP 500", "status 404", "error 502", "code: 503".
  /\b(?:http|status|error|code)\s*:?\s*[1-5]\d\d\b/i,
  // A message that starts with a status line: "500 Internal Server Error",
  // "404: Not Found", "404". A count such as "500 records is the limit." stays.
  /^[1-5]\d\d(?:\s*[:\-–]|\s+[A-Z]|\s*$)/,
  // A status code in brackets: "Not found (404)."
  /\(\s*[1-5]\d\d\s*\)/,
  // A status code that something "got" or "returned": "You got a 401 from
  // the server." A count after the number ("returned 200 rows") stays.
  /\b(?:an?|got|returned|answered|gave|sent)\s+[1-5]\d\d\b(?!\s+(?!from\b|error\b|status\b|response\b|code\b|answer\b)[a-z])/i,
  // A status text with no number.
  /\b(?:internal server error|bad gateway|service unavailable|gateway time-?out)\b/i,
  // A stack line, or a JavaScript error name in front of its message.
  /\n\s*at\s/,
  /^(?:[A-Z]\w*)?Error:/,
  // The usual words of an engine error, when the name was lost on the way.
  /is not valid JSON|unexpected token|unexpected end of (?:JSON )?input|cannot (?:read|set) propert(?:y|ies) of|is not defined\b|is not a function\b|is not iterable\b|is not an object\b|can't access property|invalid array length|maximum call stack|URI malformed|invalid time value/i,
  // A JSON or HTML body.
  /^\s*[{[<]/,
  /^(?:undefined|null|NaN)$/,
  // Database text: "duplicate key value violates unique constraint …".
  /violates [\w ]*constraint|relation "[^"]+" does not exist|\bSQLSTATE\b|duplicate key value|\b(?:psycopg|asyncpg|sqlalchemy)\b|\bSELECT\b[\s\S]*\bFROM\b/i,
  // A file path of the code: "src/lib/api.ts", "node_modules/…", "C:\…".
  /\bnode_modules\b|(?:^|[\s("'])[A-Za-z]:\\|(?:[\w.-]+\/)+[\w.-]+\.(?:tsx?|jsx?|mjs|cjs|py|json|sql|go|rs)\b/,
  // A URL that carries a key, a token or a secret.
  /https?:\/\/\S*[?&](?:key|api_key|apikey|token|access_token|secret|sig|signature)=/i,
  // A token that looks like a JWT.
  /\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}/,
  // A message that is only an email address.
  /^[^\s@]+@[^\s@]+\.[^\s@]+$/,
];

function isRaw(text: string): boolean {
  // Count characters, not UTF-16 units, so an emoji counts once.
  return Array.from(text).length > MAX_LENGTH || RAW.some((re) => re.test(text));
}

function messageOf(error: unknown): string | null {
  if (typeof error === "string") return error;
  if (error && typeof error === "object") {
    const message = (error as { message?: unknown }).message;
    if (typeof message === "string") return message;
  }
  return null;
}

function nameOf(error: unknown): string | null {
  if (error && typeof error === "object") {
    const name = (error as { name?: unknown }).name;
    if (typeof name === "string") return name;
  }
  return null;
}

/**
 * The words for one failure. Never `String(err)`, never a status code, never
 * the message of an engine error.
 *
 * `fallback` is the caller's own sentence for this act, such as "Could not
 * save the stage. Try again." The caller writes it, so this function trusts it.
 */
export function failureWords(error: unknown, fallback: string = FAILURE_FALLBACK): string {
  const text = messageOf(error)?.trim() ?? "";
  const name = nameOf(error);
  if (NETWORK.test(text)) return CONNECTION_DROPPED;
  if ((name && STOPPED_NAMES.has(name)) || STOPPED.test(text)) return REQUEST_STOPPED;
  if (!text) return fallback;
  if (name && ENGINE_NAMES.has(name)) return fallback;
  if (isRaw(text)) return fallback;
  return text;
}
