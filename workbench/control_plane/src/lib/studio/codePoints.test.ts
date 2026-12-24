/**
 * STU-AF7f (task 4865): the one count of text length for the Studio editors.
 *
 * Mutation 1: make `clipCodePoints` cut by `.length`. "never cuts an emoji in two" turns red.
 * Mutation 2: make `fieldMaxLength` return `cap`. "is never stricter than the model" turns red.
 * Mutation 3: make `typedText` return `raw`. "clips a paste at the cap" turns red.
 * Mutation 4: drop the full-field rule of `typedText`. "refuses one key in a full field" turns red.
 * Mutation 5: make `keepCaret` do nothing. "puts the caret back after a refused key" turns red.
 * Mutation 6: set `const composing = false` in CommitInput. "reads the composition flag" turns red.
 * Mutation 7: make the `onCompositionEnd` of CommitInput do nothing. "clips at the end of a composition" turns red.
 */
import { describe, expect, it } from "vitest";

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { clipCodePoints, codePointLength, fieldMaxLength, keepCaret, typedText } from "./codePoints";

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

describe("keepCaret", () => {
  it("puts the caret back after a refused key", () => {
    // The member typed Z at position 10 of a full field: the browser made it 61 long, caret at 11.
    const set: Array<[number, number]> = [];
    const el = { value: "a".repeat(10) + "Z" + "a".repeat(50), selectionStart: 11, setSelectionRange: (a: number, b: number) => set.push([a, b]) };
    const later: Array<() => void> = [];
    keepCaret(el, "a".repeat(60), (run) => later.push(run));
    expect(set).toEqual([]); // not before React has put the old text back
    later[0]();
    expect(set).toEqual([[10, 10]]);
  });

  it("never goes below zero, and tolerates a missing caret", () => {
    const set: Array<[number, number]> = [];
    keepCaret({ value: "xyz", selectionStart: null, setSelectionRange: (a, b) => set.push([a, b]) }, "ab", (run) => run());
    expect(set).toEqual([[1, 1]]);
  });
});

describe("CommitInput wiring", () => {
  const src = readFileSync(fileURLToPath(new URL("../../app/studio/build/components/CommitInput.tsx", import.meta.url)), "utf8");

  it("reads the composition flag from the event", () => {
    expect(src).toContain("const composing = (e.nativeEvent as InputEvent).isComposing === true;");
  });

  it("clips at the end of a composition", () => {
    expect(src).toContain("onCompositionEnd={(e) => { if (maxChars !== undefined) setText(clipCodePoints(e.currentTarget.value, maxChars)); }}");
  });

  it("keeps the caret after a refused key", () => {
    expect(src).toContain("if (next === prev && el.value !== prev) keepCaret(el, prev, (run) => setTimeout(run, 0));");
  });
});
