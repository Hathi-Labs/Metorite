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
 * - An error that the platform made gives the fallback: an engine error
 *   (`TypeError`, `SyntaxError`, `RangeError` …) or a browser `DOMException`
 *   (`QuotaExceededError`, `DataCloneError` …). `isPlatformError` tells by
 *   the shape: its constructor is native code. Its message describes the
 *   code or the browser, such as `Unexpected token '<'` when a gateway
 *   answers in HTML. An app error class such as `CrmError` keeps its words.
 * - A raw message gives the fallback: a status code, a stack, a JSON or HTML
 *   body, database text, a file path of the code, a URL with a key or a
 *   token, a JWT, or a bare email address.
 * - Anything else gives the caller's `fallback`, or `FAILURE_FALLBACK`.
 * - It never throws. A throwing getter or a Proxy trap gives the fallback.
 * - It works across realms (an iframe, a `vm` context), by the tag of
 *   `Object.prototype.toString` and not by `instanceof` alone.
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
const NETWORK = /^(?:failed to fetch|networkerror when attempting to fetch resource\.?|load failed|network ?error|fetch failed|network request failed)$/i;

/** The names of an error that stopped before an answer. */
const STOPPED_NAMES = new Set(["AbortError", "TimeoutError"]);
const STOPPED = /^(?:this operation was aborted|the operation was aborted\.?|the user aborted a request\.?|signal is aborted without reason|signal timed out\.?)$/i;

/** The name of a DOMException for a lost connection. */
const NETWORK_NAMES = new Set(["NetworkError"]);

/** The source text of a constructor that the platform built in. */
const NATIVE_CODE = /\{\s*\[native code\]\s*\}\s*$/;

/**
 * Did the PLATFORM make this error, and not the app?
 *
 * The rule is the shape of the error, not a list of names. An engine error
 * (`TypeError`, `SyntaxError`, `RangeError` …) and a browser `DOMException`
 * (`QuotaExceededError`, `DataCloneError`, `SecurityError` …) each come from
 * a constructor that the platform built in, so its source reads
 * `[native code]`. Their messages describe the code or the browser, never the
 * act. An app error class such as `CrmError` or `ZodError` is a class in our
 * code or in a library, so its constructor is not native, and its words go
 * on to the raw checks below. A plain `Error` is native too, but an app
 * throws it with its own words, so it goes on to the raw checks as well.
 */
function isPlatformError(error: unknown): boolean {
  if (!error || typeof error !== "object") return false;
  // The tag works across realms (an iframe, a `vm` context), where
  // `instanceof` sees another realm's constructors and says no.
  const tag = Object.prototype.toString.call(error);
  if (tag === "[object DOMException]") return true;
  if (typeof DOMException !== "undefined" && error instanceof DOMException) return true;
  if (tag !== "[object Error]" && !(error instanceof Error)) return false;
  const ctor = (error as { constructor?: unknown }).constructor;
  // `name === "Error"` keeps a plain Error of ANOTHER realm, whose
  // constructor is not this realm's `Error` but is native code too.
  if (typeof ctor !== "function" || ctor === Error || (error as Error).name === "Error") return false;
  return NATIVE_CODE.test(Function.prototype.toString.call(ctor));
}

/** Text that a member must never read. Each entry is one raw shape. */
const RAW: readonly RegExp[] = [
  /gateway error/i,
  /\[object\b/i,
  // A status code with its word: "HTTP 500", "status 404", "error 502", "code: 503".
  /\b(?:http|status|error|code)\s*:?\s*[1-5]\d\d\b/i,
  // A message that starts with a status code and a colon or a dash, or is
  // only a code: "404: Not Found", "404". A count stays: "400 Deals is the cap."
  /^[1-5]\d\d(?:\s*[:\-–]|\s*$)/,
  // A status code with its own phrase, anywhere: "500 Internal Server Error",
  // "We got 401 Unauthorized." Case-sensitive, as the servers write it.
  /\b[1-5]\d\d\s+(?:Internal Server Error|Not Found|Unauthorized|Forbidden|Bad Request|Bad Gateway|Service Unavailable|Gateway Time-?out|Too Many Requests|Conflict|Method Not Allowed|Unprocessable (?:Entity|Content)|Payment Required|Request Timeout|Not Implemented)\b/,
  // A status line or a status class: "HTTP/1.1 502", "5xx", "a status of 500".
  /\bHTTP\/\d(?:\.\d)?\s+[1-5]\d\d\b|\b[1-5]xx\b|\bstatus of [1-5]\d\d\b|^Failed to load resource\b/i,
  // A status code in brackets: "Not found (404)."
  /\(\s*[1-5]\d\d\s*\)/,
  // A status code that something "got" or "returned": "You got a 401 from
  // the server." A count after the number ("returned 200 rows") stays.
  /\b(?:an?|got|returned|answered|gave|sent)\s+[1-5]\d\d\b(?!\s+(?!from\b|error\b|status\b|response\b|code\b|answer\b)[a-z])/i,
  // A status text with no number.
  /\b(?:internal server error|bad gateway|service unavailable|gateway time-?out)\b/i,
  // A stack line, or a JavaScript error name in front of its message.
  /\n\s*at\s/,
  // A bare "Error:" stays: "Error: the stage name is empty." is a sentence.
  // Database text after it is caught by the database rules.
  /^[A-Z]\w*Error:/,
  // The engine's own phrasing, when the name was lost on the way. Each shape
  // is anchored, so a sentence such as "The name is not defined for this
  // stage." stays.
  /^Unexpected (?:token|end|non-whitespace|character)\b|^Expected [\s\S]* in JSON at position \d+|"\s*(?:\.\.\.)?\s*is not valid JSON|^[\w.$]+ is not defined$|^[\w.$()[\]\s,]+ is not a function\.?$|^[\w.$]+ is not iterable|^\S+ is not an object \(evaluating|^Cannot (?:read|set) properties of (?:undefined|null)|^can't access property|^Invalid array length$|^Maximum call stack|^URI malformed$|^Invalid time value$/,
  // A JSON or HTML body.
  /^\s*[{[<]/,
  /^(?:undefined|null|NaN)$/,
  // Database text: "duplicate key value violates unique constraint …".
  /violates [\w -]*constraint|relation "[^"]+" does not exist|\bSQLSTATE\b|duplicate key value|\b(?:psycopg|asyncpg|sqlalchemy)\b/i,
  // A SQL statement: upper-case SELECT … FROM with a table, then the end,
  // a ";" or a clause. "Select a stage from the list." stays.
  /\bSELECT\s+[\s\S]+?\s+FROM\s+["\w.]+(?:\s*;|\s*$|\s+(?:WHERE|JOIN|LIMIT|ORDER|GROUP)\b)/,
  // A message that starts as a SQL statement, in any case, and carries a
  // SQL cue: a bind parameter, a comparison, a bracket, ";", "*", CAST( or a
  // snake_case name. "Update the stage name, then save." has no cue. A "?"
  // is no cue, because a sentence ends with one. A bracket is one, so
  // "Update the stage (Won) first." falls back: a rare false positive.
  /^\s*(?:ERROR:\s*)?(?:select|insert\s+into|update|delete\s+from|with)\b(?=[\s\S]*(?:\$\d|(?<![\w:]):[a-z_]\w*|%s|[=<>]|\(|;|\*|\b[a-z][a-z0-9]*_[a-z0-9_]+\b))/i,
  // psql and the server log print "ERROR:" and two spaces before the text of
  // the database: that shape is raw, whatever follows. A sentence that starts
  // with "Error: " and one space stays.
  /^\s*ERROR:\s{2,}\S/,
  // Node and Python phrasing in front of a code or a trace.
  /^(?:connect|getaddrinfo|read|write)\s+E[A-Z]{3,}\b|^Traceback \(most recent call last\)/,
  // More engine and Node phrasing, at the start.
  /^(?:Assignment to constant variable|Converting circular structure to JSON|Cannot convert undefined or null to object|Invalid or unexpected token)\b/,
  /^(?:ENOENT|ECONNREFUSED|ETIMEDOUT|ECONNRESET|EAI_AGAIN|EACCES|EPERM|EPIPE|ENOTFOUND|EHOSTUNREACH|EADDRINUSE)\b/,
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
  // It never throws: a getter or a Proxy trap that throws gives the fallback.
  try {
    return wordsOf(error, fallback);
  } catch {
    return fallback;
  }
}

function wordsOf(error: unknown, fallback: string): string {
  const text = messageOf(error)?.trim() ?? "";
  const name = nameOf(error);
  if ((name && NETWORK_NAMES.has(name)) || NETWORK.test(text)) return CONNECTION_DROPPED;
  if ((name && STOPPED_NAMES.has(name)) || STOPPED.test(text)) return REQUEST_STOPPED;
  if (!text) return fallback;
  if (isPlatformError(error)) return fallback;
  if (isRaw(text)) return fallback;
  return text;
}
