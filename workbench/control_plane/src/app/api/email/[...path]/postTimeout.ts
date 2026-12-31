/**
 * How long the email catch-all proxy waits for a POST to the gateway.
 *
 * Most email endpoints answer in well under a second, so a tight 30s abort
 * keeps a genuinely hung upstream from pinning a Next connection. But the AI
 * drafting / agent endpoints legitimately run long: "Draft with AI" on an
 * empty reply body orchestrates memory retrieval + a routing LLM call + a
 * specialist agent (up to ~18s) + a tier-powerful generation, which routinely
 * passes 30s. Aborting those at 30s surfaced to the user as a "502 gateway
 * error" with no draft produced. The known LLM/agent-backed POST endpoints
 * get the same budget the GET handler uses for large downloads (120s).
 *
 * WS-17 EM-T6e (D1, spec §10.4.7): "Remove older mail from Metorite"
 * (`POST accounts/<id>/storage/remove-older`) also gets 120s. Its chunk loop
 * runs inside the request, and a large mailbox can take longer than 30s. Its
 * path holds the id of a mailbox, so an exact-path Set cannot name it, and a
 * pattern does. The dialog follows a removal that outlives even this budget
 * (D1), so the budget only makes that path rarer.
 *
 * WS-17 EM-T6h: a resync of a mailbox (`POST accounts/<id>/resync`) also gets
 * 120s. A Hard resync signs in and reads the first mail before it deletes, and
 * at 30s the proxy answered 502 while the gateway still ran it.
 *
 * This lives in its own module so a test can import it. A Next route file
 * may export only its handlers and its route config. Fence:
 * `postTimeout.test.ts` beside this file.
 */

export const AI_SLOW_TIMEOUT_MS = 120_000;
export const DEFAULT_POST_TIMEOUT_MS = 30_000;

/** The exact joined paths of the AI and agent POSTs. */
export const AI_SLOW_POST_PATHS: ReadonlySet<string> = new Set([
  "compose-assist",
  "draft-reply",
  "rules/generate",
  "rules/test",
  "rules/test/recent",
  "rules/run-message",
  "rules/patterns/review",
  "assistant/writing-style/generate",
  "voice-profile/sample",
  "messages/summaries",
  "senders/categorize",
  "follow-ups/scan",
]);

/**
 * True for `accounts/<id>/storage/remove-older` and for nothing else: four
 * segments, a non-empty id, and the two fixed segments after it.
 */
export function isStorageRemoval(path: readonly string[]): boolean {
  return (
    path.length === 4 &&
    path[0] === "accounts" &&
    path[1] !== "" &&
    path[2] === "storage" &&
    path[3] === "remove-older"
  );
}

/** True for `accounts/<id>/resync` and for nothing else. */
export function isResync(path: readonly string[]): boolean {
  return path.length === 3 && path[0] === "accounts" && path[1] !== "" && path[2] === "resync";
}

/**
 * The sends that fetch files before they send (follow-up 4 of #766). A
 * forward reads up to 25 MB of files from the provider and then sends them.
 * At 30 s the proxy answered 502 while the gateway still sent the mail, so a
 * member who tried again sent it twice.
 *
 * Task 7265: a mail holds up to 18 MB of files. `send` carries them, and
 * `drafts/send` of a signed Gmail draft reads them from Google and sends them
 * back before the mail goes.
 */
export const FILE_SEND_POST_PATHS: ReadonlySet<string> = new Set([
  "forward", "send", "drafts/send",
]);

/** The save of a draft carries its files, and Gmail takes each one again. */
export const FILE_SAVE_PUT_PATHS: ReadonlySet<string> = new Set(["drafts"]);

/**
 * "Fix it" of a signature (WS-17 SG-3c). It hosts up to five pictures one
 * after the other, and each one can take 10 s and wait for its turn. At 30 s
 * the page said "not changed" while the gateway still changed the signature.
 */
export const IMAGE_HOST_POST_PATHS: ReadonlySet<string> = new Set(["signature/fix-images"]);

/** The abort budget of one POST, by the path segments after `/email/`. */
export function postTimeoutMs(path: readonly string[]): number {
  const joined = path.join("/");
  return AI_SLOW_POST_PATHS.has(joined) || FILE_SEND_POST_PATHS.has(joined)
    || IMAGE_HOST_POST_PATHS.has(joined) || isStorageRemoval(path) || isResync(path)
    ? AI_SLOW_TIMEOUT_MS
    : DEFAULT_POST_TIMEOUT_MS;
}

/** The abort budget of one PUT, by the path segments after `/email/`. */
export function putTimeoutMs(path: readonly string[]): number {
  return FILE_SAVE_PUT_PATHS.has(path.join("/")) ? AI_SLOW_TIMEOUT_MS : DEFAULT_POST_TIMEOUT_MS;
}
