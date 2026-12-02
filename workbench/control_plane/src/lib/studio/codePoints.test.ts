/**
 * STU-AF7f (task 4865): the one count of text length for the Studio editors.
 *
 * Mutation 1: make `clipCodePoints` cut by `.length`. "never cuts an emoji in two" turns red.
 * Mutation 2: make `fieldMaxLength` return `cap`. "is never stricter than the model" turns red.
 */
import { describe, expect, it } from "vitest";

import { clipCodePoints, codePointLength, fieldMaxLength } from "./codePoints";

describe("codePoints", () => {
  it("counts an emoji as one", () => {
    expect(codePointLength("😀😀")).toBe(2);
    expect(codePointLength("ab")).toBe(2);
    expect(codePointLength("")).toBe(0);
  });

  it("is never stricter than the model", () => {
    for (const cap of [40, 60, 160]) expect("😀".repeat(cap).length).toBeLessThanOrEqual(fieldMaxLength(cap));
  });

  it("clips at the cap and keeps a text within it as it is", () => {
    expect(clipCodePoints("abcdef", 3)).toBe("abc");
    expect(clipCodePoints("abc", 3)).toBe("abc");
    expect(clipCodePoints("", 3)).toBe("");
  });

  it("never cuts an emoji in two", () => {
    expect(clipCodePoints("😀😀😀", 2)).toBe("😀😀");
    expect(clipCodePoints("a😀😀", 2)).toBe("a😀");
  });
});
