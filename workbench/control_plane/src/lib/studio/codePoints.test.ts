/**
 * STU-AF7f (task 4865): the one count of text length for the Studio editors.
 *
 * Mutation 1: make `clipCodePoints` cut by `.length`. "never cuts an emoji in two" turns red.
 * Mutation 2: make `fieldMaxLength` return `cap`. "is never stricter than the model" turns red.
 * Mutation 3: make `typedText` return `raw`. "clips a paste at the cap" turns red.
 * Mutation 4: drop the full-field rule of `typedText`. "refuses one key in a full field" turns red.
 */
import { describe, expect, it } from "vitest";

import { clipCodePoints, codePointLength, fieldMaxLength, typedText } from "./codePoints";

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

describe("typedText", () => {
  const cap = 5;
  it("keeps a text within the cap and any text during a composition", () => {
    expect(typedText("abc", "abcd", cap, false)).toBe("abcd");
    expect(typedText("abcde", "abcdeXYZ", cap, true)).toBe("abcdeXYZ");
  });

  it("clips a paste at the cap", () => {
    expect(typedText("", "abcdefghij", cap, false)).toBe("abcde");
    expect(typedText("ab", "abcdefghij", cap, false)).toBe("abcde");
  });

  it("refuses one key in a full field and keeps the old text", () => {
    expect(typedText("abcde", "abcZde", cap, false)).toBe("abcde");
    expect(typedText("😀😀😀😀😀", "😀😀Z😀😀😀", cap, false)).toBe("😀😀😀😀😀");
  });

  it("clips an emoji sequence without a dangling joiner", () => {
    expect(clipCodePoints("ab\u{1F468}\u200D\u{1F469}", 3)).toBe("ab\u{1F468}");
  });
});
