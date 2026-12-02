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
 * - A lost connection ("Failed to fetch", "NetworkError…", "Load failed")
 *   gives `CONNECTION_DROPPED`.
 * - Anything else gives the caller's `fallback`, or `FAILURE_FALLBACK`.
 *
 * The existing helpers (CRM-U17b-1 decided each one, `crm_platform.md`
 * §20.21):
 *
 * - `app/crm/lib/rules.ts` `ruleError` folds in at U17b-3. It is this
 *   function with a CRM-only type check.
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

/** A message longer than this is a dump, not a sentence. */
const MAX_LENGTH = 300;

/** The browsers' words for a fetch that got no answer. */
const NETWORK = /^(?:failed to fetch|networkerror when attempting to fetch resource\.?|load failed|network ?error)$/i;

/** Text that a member must never read. Each entry is one raw shape. */
const RAW: readonly RegExp[] = [
  /gateway error/i,
  /\[object\b/i,
  // A status code with its word: "HTTP 500", "status 404", "error 502", "code: 503".
  /\b(?:http|status|error|code)\s*:?\s*[1-5]\d\d\b/i,
  // A message that starts with a status: "500 Internal Server Error".
  /^[1-5]\d\d\b/,
  // A status text with no number.
  /\b(?:internal server error|bad gateway|service unavailable|gateway time-?out)\b/i,
  // A stack line, or a JavaScript error name in front of its message.
  /\n\s*at\s/,
  /^(?:[A-Z]\w*)?Error:/,
  // A JSON or HTML body.
  /^\s*[{[<]/,
  /^(?:undefined|null|NaN)$/,
];

function isRaw(text: string): boolean {
  return text.length > MAX_LENGTH || RAW.some((re) => re.test(text));
}

function messageOf(error: unknown): string | null {
  if (typeof error === "string") return error;
  if (error && typeof error === "object") {
    const message = (error as { message?: unknown }).message;
    if (typeof message === "string") return message;
  }
  return null;
}

/**
 * The words for one failure. Never `String(err)`, never a status code.
 *
 * `fallback` is the caller's own sentence for this act, such as "Could not
 * save the stage. Try again." The caller writes it, so this function trusts it.
 */
export function failureWords(error: unknown, fallback: string = FAILURE_FALLBACK): string {
  const raw = messageOf(error);
  const text = raw?.trim() ?? "";
  if (!text) return fallback;
  if (NETWORK.test(text)) return CONNECTION_DROPPED;
  if (isRaw(text)) return fallback;
  return text;
}
