/**
 * The browser states of a custom screen (L1a fix round, task 4785).
 *
 * Mutations, each turns a named case red:
 *   - add "console" to a sentence -> "each sentence follows the rules of the golden codes".
 *   - add `frame_left` to RETRYABLE_SCREEN_ERRORS -> "a frame that left gets no second try".
 */
import { describe, expect, it } from "vitest";

import { STUDIO_CODE_ERRORS } from "./codeErrors";
import { RETRYABLE_SCREEN_ERRORS, SCREEN_ERRORS, SCREEN_STATE_ERRORS, SOURCE_FACT_ERRORS } from "./screenErrors";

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
