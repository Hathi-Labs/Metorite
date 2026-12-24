/**
 * The browser states of a custom screen (L1a fix round, task 4785).
 *
 * Mutations, each turns a named case red:
 *   - add "console" to a sentence -> "each sentence follows the rules of the golden codes".
 *   - add `frame_left` to RETRYABLE_SCREEN_ERRORS -> "a frame that left gets no second try".
 *   - drop one entry of SCREEN_VIEWER_WORDS -> "each code has one entry" (L1d done-when 1).
 *   - put "console" or a file name in a member text -> "no member text holds a banned word".
 *   - give `retry` its own list -> "Retry follows RETRYABLE_SCREEN_ERRORS only".
 */
import { describe, expect, it } from "vitest";

import { STUDIO_CODE_ERRORS } from "./codeErrors";
import {
  RETRYABLE_SCREEN_ERRORS,
  SCREEN_ERRORS,
  SCREEN_STATE_ERRORS,
  SCREEN_VIEWER_WORDS,
  SOURCE_FACT_ERRORS,
  screenViewerWords,
} from "./screenErrors";

describe("the browser states of a screen", () => {
  it("are not Studio codes, and the golden set stays eleven", () => {
    for (const k of Object.keys(SCREEN_STATE_ERRORS)) expect(Object.hasOwn(STUDIO_CODE_ERRORS, k), k).toBe(false);
    expect(Object.keys(STUDIO_CODE_ERRORS)).toHaveLength(11);
    expect(Object.keys(SCREEN_ERRORS)).toHaveLength(14);
  });

  it("each sentence follows the rules of the golden codes, and names no console", () => {
    for (const [k, s] of Object.entries(SCREEN_STATE_ERRORS)) {
      expect(s.endsWith("."), k).toBe(true);
      expect(s.split(".").length - 1, k).toBe(1);
      expect(s, k).not.toMatch(/;|\d|\/|\\/);
      expect(s.split(/\s+/).length, k).toBeLessThanOrEqual(20);
      expect(s, k).not.toMatch(/console/i);
    }
  });

  it("a frame that left gets no second try, and a load or start failure does", () => {
    expect(RETRYABLE_SCREEN_ERRORS.has("frame_left")).toBe(false);
    for (const c of ["compiler_unavailable", "compiler_slow", "timeout", "runtime_busy"] as const) expect(RETRYABLE_SCREEN_ERRORS.has(c), c).toBe(true);
    for (const c of RETRYABLE_SCREEN_ERRORS) expect(SOURCE_FACT_ERRORS.has(c), c).toBe(false);
  });
});

// STU-L1d done-when 1 (task 4879): the words that a member reads for each code.
describe("the member words of each screen code (L1d D1)", () => {
  it("each code has one entry, and no entry names a code that does not exist", () => {
    expect(Object.keys(SCREEN_VIEWER_WORDS).sort()).toEqual(Object.keys(SCREEN_ERRORS).sort());
  });

  it("no member text holds a banned word, and each one is a short sentence", () => {
    for (const [code, w] of Object.entries(SCREEN_VIEWER_WORDS)) {
      for (const text of [w.message, w.hint ?? ""]) {
        expect(text, code).not.toMatch(/console|code right|contract|bundle|\.tsx?\b|\.js\b|;/i);
        expect(text.split(/\s+/).length, code).toBeLessThanOrEqual(20);
      }
      expect(w.message.endsWith("."), code).toBe(true);
      expect(w.message, code).not.toBe(SCREEN_ERRORS[code as keyof typeof SCREEN_ERRORS]);
    }
  });

  it("Retry follows RETRYABLE_SCREEN_ERRORS only", () => {
    for (const [code, w] of Object.entries(SCREEN_VIEWER_WORDS)) {
      expect(w.retry, code).toBe(RETRYABLE_SCREEN_ERRORS.has(code as keyof typeof SCREEN_ERRORS));
    }
  });

  it("holds the words of the D1 table", () => {
    expect(SCREEN_VIEWER_WORDS.frame_left).toEqual({
      message: "The page stopped this screen, because it tried to leave its frame.",
      hint: "Tell the owner of the app.",
      retry: false,
    });
    expect(SCREEN_VIEWER_WORDS.code_paused.message).toBe("An admin stopped custom screens for your organization.");
    expect(SCREEN_VIEWER_WORDS.code_paused.hint).toBe("Ask an admin to turn them on again.");
    expect(SCREEN_VIEWER_WORDS.not_approved.hint).toBe("Ask a publisher to approve it.");
    expect(SCREEN_VIEWER_WORDS.compile_failed.message).toBe("This screen has an error in its code.");
  });

  it("gives no words for a code from the wire that no entry names", () => {
    expect(screenViewerWords("toString")).toBeNull();
    expect(screenViewerWords("unknown_code")).toBeNull();
    expect(screenViewerWords("timeout")?.message).toBe("The screen took too long.");
  });
});
