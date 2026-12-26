// STU-CF-R3 (task 5554). The words that a screen receives when the door refuses a call. Data and pure functions.
//
// A golden sentence of `codeErrors.ts` is for Mira and the build check ("read its reason and change the call to fit").
// A member must never read it. The frame SDK (`app/build/apps/lib/ccBridge.ts`) gives a screen an Error whose `message`
// holds these member words. The developer sentence stays in `err.hint`, and the code in `err.code`.
// Fence: `screenMemberWords.test.ts`.

import { STUDIO_CODE_ERRORS } from "./codeErrors";
import { screenViewerWords } from "./screenErrors";

/** The sentence for a refused read that has no plain reason for a member. */
export const READ_REFUSED_WORDS = "This app could not read its data. Try again, or ask the person who built it.";
/** The sentence for a refused change that has no plain reason for a member. */
export const CHANGE_REFUSED_WORDS = "This app could not make that change. Try again, or ask the person who built it.";

/**
 * A reason that names a part of the code (an action, a source, an argument, a call or the door), or holds a quote or a
 * backtick, is a note for the author. The SDK source reads this pattern as a string, so it has no flags in it.
 */
export const DEV_REASON_SOURCE =
  "\\b(actions?|args?|sources?|calls?|door|bridge|method|manifest|schema|sdk|handler|nonce)\\b|object:|[\"`]|\\bcc\\.";

/** True when the reason of a door is plain text that a member can read. */
export function isMemberReason(reason: unknown): reason is string {
  if (typeof reason !== "string") return false;
  const r = reason.trim();
  return r.length > 0 && r.length <= 200 && !new RegExp(DEV_REASON_SOURCE, "i").test(r);
}

/**
 * Task 6678. The words of a refused write as a screen reads them. The store puts "Line 1 of `lines`: Rule `r` of object
 * `o`: " before the sentence of a rule that a line broke. The names of that prefix make the reason a note for the author,
 * so the member read a general sentence. This keeps the sentence of the rule only. Each other reason stays as it is.
 *
 * It is for a screen only. The sheet of the kit needs the place to mark its row (`sheetModel.readSheetRefusal`), so
 * `ownMessage` of the door keeps it.
 */
export function ruleSentence(message: string): string {
  return /^Line \d+ of `[^`]+`: Rule `[^`]+` of object `[^`]+`: ([\s\S]+)$/.exec(message)?.[1] ?? message;
}

/** The member words of each code of the SDK, as the frame reads them. `door_refused` has the read sentence. */
export function memberWordsByCode(): Record<string, string> {
  const out: Record<string, string> = {};
  for (const code of Object.keys(STUDIO_CODE_ERRORS)) {
    out[code] = code === "door_refused" ? READ_REFUSED_WORDS : (screenViewerWords(code)?.message ?? READ_REFUSED_WORDS);
  }
  return out;
}

/** The `message` of the Error that a screen gets: the plain reason of the door, else the member sentence of the code. */
export function memberMessage(code: string, reason?: unknown): string {
  if (code === "door_refused" && isMemberReason(reason)) return reason.trim();
  return memberWordsByCode()[code] ?? READ_REFUSED_WORDS;
}

/**
 * Task 6499. What a screen gets when nobody knows if the change ran. It is not a refusal, so an app never says
 * "is not saved" for it. It names no cause, because a fault of the CRM ends here too (BRAIN-8c). The frame marks this answer with `unsure` (`ActionResult`).
 */
export const UNSURE_SENTENCE = "This change may be saved. Look for it before you try again.";
