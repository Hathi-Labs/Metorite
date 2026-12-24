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

/** The words that a member reads in a failed screen cell (L1d D1, task 4879). */
export interface ScreenViewerWords {
  message: string;
  hint?: string;
  /** The member gets Retry. It is true only for a code of `RETRYABLE_SCREEN_ERRORS`. */
  retry: boolean;
}

/**
 * The text of each code for a member (L1d D1). A golden sentence of `codeErrors.ts`
 * is written for an author or an agent, so a member reads these words instead. No
 * text names the console, the code right, the contract, the bundle or a file.
 */
const VIEWER_TEXT: Readonly<Record<ScreenErrorCode, Omit<ScreenViewerWords, "retry">>> = {
  compile_failed: { message: "This screen has an error in its code.", hint: "Tell the owner of the app." },
  build_failed: { message: "This screen has an error in its code.", hint: "Tell the owner of the app." },
  limit_exceeded: { message: "This screen is too large to show.", hint: "Tell the owner of the app." },
  timeout: { message: "The screen took too long.", hint: "Try again." },
  door_refused: { message: "The screen asked for data that it cannot get.", hint: "Tell the owner of the app." },
  not_approved: { message: "This version of the screen is not approved yet.", hint: "Ask a publisher to approve it." },
  code_off: { message: "Custom screens are off for you.", hint: "Ask an admin." },
  code_paused: { message: "An admin stopped custom screens for your organization.", hint: "Ask an admin to turn them on again." },
  runtime_busy: { message: "The screen is busy.", hint: "Try again in a few seconds." },
  bad_output: { message: "This screen has an error in its code.", hint: "Tell the owner of the app." },
  contract_unsupported: { message: "This screen needs a newer version of the app.", hint: "Tell the owner of the app." },
  frame_left: { message: "The page stopped this screen, because it tried to leave its frame.", hint: "Tell the owner of the app." },
  compiler_unavailable: { message: "The screen tools did not load.", hint: "Check the connection and try again." },
  compiler_slow: { message: "The screen tools took too long to start.", hint: "Try again." },
};

export const SCREEN_VIEWER_WORDS: Readonly<Record<ScreenErrorCode, ScreenViewerWords>> = Object.freeze(
  Object.fromEntries(
    (Object.keys(VIEWER_TEXT) as ScreenErrorCode[]).map((code) => [
      code,
      Object.freeze({ ...VIEWER_TEXT[code], retry: RETRYABLE_SCREEN_ERRORS.has(code) }),
    ]),
  ) as Record<ScreenErrorCode, ScreenViewerWords>,
);

/** The member words of a code, or null for a code that no entry names (a code from the wire). */
export function screenViewerWords(code: string): ScreenViewerWords | null {
  return Object.hasOwn(SCREEN_VIEWER_WORDS, code) ? SCREEN_VIEWER_WORDS[code as ScreenErrorCode] : null;
}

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
