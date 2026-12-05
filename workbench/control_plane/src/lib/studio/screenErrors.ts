// The states of a custom screen that are not Studio codes (L1a fix round, task 4785). Data only.
//
// The eleven Studio codes (`codeErrors.ts`) are golden, and the server shares them
// (`studio_limits.py`). These three belong to the browser only: the frame left its
// document, or the compiler did not load or start. A viewer reads the sentence, so no
// sentence says "console" (D7). `screenErrors.test.ts` holds each one to the rules of
// the golden sentences, and keeps the two sets apart.

import { STUDIO_CODE_ERRORS, type StudioCodeError } from "./codeErrors";

export const SCREEN_STATE_ERRORS = {
  frame_left: "The screen tried to leave its frame, so the page stopped it.",
  compiler_unavailable: "The screen tools did not load, so check the connection and try again.",
  compiler_slow: "The screen tools took too long to start, so try again on a faster connection.",
} as const;

export type ScreenStateError = keyof typeof SCREEN_STATE_ERRORS;

/** Each code that a screen can show: a Studio code, or a state of the browser. */
export type ScreenErrorCode = StudioCodeError | ScreenStateError;

export const SCREEN_ERRORS: Readonly<Record<ScreenErrorCode, string>> = Object.freeze({
  ...STUDIO_CODE_ERRORS,
  ...SCREEN_STATE_ERRORS,
});

/**
 * The codes where a second try can help. Each one is a fact of the time or the
 * network, never of the source. A screen that left its frame gets no second try.
 */
export const RETRYABLE_SCREEN_ERRORS: ReadonlySet<ScreenErrorCode> = new Set<ScreenErrorCode>([
  "timeout",
  "runtime_busy",
  "compiler_unavailable",
  "compiler_slow",
]);

/** The codes that are a fact of the source. Only these, and a success, stay in the compile cache. */
export const SOURCE_FACT_ERRORS: ReadonlySet<ScreenErrorCode> = new Set<ScreenErrorCode>(["compile_failed", "limit_exceeded"]);

/**
 * The hint of a failed screen that a second try cannot help (task 5197). A failed
 * screen is a fault of its code, never a refused data read. The author reads the
 * code and the sentence under the box. A viewer sees neither, so tells the owner.
 */
export function screenFailureHint(author: boolean): string {
  return author
    ? "Your data is safe. The reason is below."
    : "Your data is safe. This screen has a fault. Tell the owner of the app.";
}
