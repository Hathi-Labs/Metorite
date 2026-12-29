/**
 * FO-61b (`workflows_app.md` §16.5): the sample data box and the draft graph.
 *
 * Mutation 1: test the value and not the key (`data?.pin ?`). "each value" turns red.
 * Mutation 2: drop the check of a number. "a number that JavaScript rounds" turns red.
 * Mutation 5: count with `JSON.stringify` alone. "counts the bytes of the gateway" turns red.
 * Mutation 6: `[...canvas, ...before]` in the undo. "an undo gives back" turns red.
 * Mutation 3: let `sampleSaveProblem` answer null. "stops a save" turns red.
 * Mutation 4: drop the type from the key of `keepSampleText`. "the canvas wins" turns red.
 */
import { describe, expect, it } from "vitest";

import sizes from "./sampleSizes.json";
import { MAX_SAMPLE_BYTES, MAX_SAMPLE_LEVELS, keepSampleText, pinOf, readSample, sampleSaveProblem, sampleTextOf } from "./sampleData";

const step = (id: string, nodeType: string, sampleText?: string) => ({ id, data: { label: `Step ${id}`, nodeType, sampleText } });

describe("the sample data of a step", () => {
  it.each([[{ a: [1, null] }], [[]], ["text"], [""], [0], [false], [null]])("each value goes in and out: %j", (pin) => {
    const text = sampleTextOf({ label: "x", config: {}, pin });
    expect(text).not.toBe("");
    const stored = pinOf(text);
    expect("pin" in stored).toBe(true);
    expect(stored).toEqual({ pin });
  });

  it("an empty box holds no sample data", () => {
    expect(sampleTextOf({ label: "x", config: {} })).toBe("");
    expect(sampleTextOf(undefined)).toBe("");
    for (const text of ["", "  \n", undefined]) {
      expect(readSample(text)).toEqual({ problem: null });
      expect(pinOf(text)).toEqual({});
    }
  });

  it("a text that is not JSON has words and no value", () => {
    for (const text of ["{", "Asha", "{'a': 1}", "undefined", "NaN"]) {
      expect(readSample(text).problem).toContain("not complete JSON");
      expect(pinOf(text)).toEqual({});
    }
  });

  it("refuses a number that JavaScript rounds, and says to put it in quotes", () => {
    for (const text of ['{"a": 1e999}', "12345678901234567890", "[-9007199254740993]", "9007199254740992"]) {
      expect(readSample(text).problem).toContain("Put that number in quotes");
      expect(pinOf(text)).toEqual({});
    }
    for (const text of ['"12345678901234567890"', "9007199254740991", "-9007199254740991", "0.1", "1e-300"]) {
      expect(readSample(text).problem).toBeNull();
    }
  });

  it("refuses the levels and the characters that the gateway refuses", () => {
    const deep = (n: number) => "[".repeat(n) + "]".repeat(n);
    expect(readSample(deep(MAX_SAMPLE_LEVELS)).problem).toBeNull();
    expect(readSample(deep(MAX_SAMPLE_LEVELS + 1)).problem).toContain("40 levels");
    // The value and the key of the last object are one level more, as in the gateway.
    expect(readSample(`${"[".repeat(39)}{}${"]".repeat(39)}`).problem).toBeNull();
    expect(readSample(`${"[".repeat(39)}{"a":[]}${"]".repeat(39)}`).problem).toContain("40 levels");
    expect(readSample(deep(20_000)).problem).toContain("40 levels");
    for (const text of ['"a\\u0000b"', '{"\\ud800": 1}', '["\\udc00\\ud83d"]']) {
      expect(readSample(text).problem).toContain("a character that cannot be saved");
    }
    expect(readSample('"\\ud83d\\ude00 \u{1F600} \\u0001"').problem).toBeNull();
  });

  // `test_workflows_pinned_data.py` reads the same file, so the two counts are one.
  it.each(sizes)("counts the bytes of the gateway: $json", ({ json, bytes }) => {
    const value = JSON.parse(json);
    const fill = (more: number) => JSON.stringify([value, "x".repeat(MAX_SAMPLE_BYTES - bytes - 5 + more)]);
    expect(readSample(fill(0)).problem).toBeNull();
    expect(readSample(fill(1)).problem).toContain("64 KiB");
  });

  it("refuses 13,000 small numbers that are larger in the gateway", () => {
    expect(readSample(JSON.stringify(Array(13_000).fill(1e-7))).problem).toContain("64 KiB");
  });

  it("measures the bytes, and not the spaces between the parts", () => {
    expect(readSample(JSON.stringify("x".repeat(MAX_SAMPLE_BYTES - 2))).problem).toBeNull();
    expect(readSample(JSON.stringify("x".repeat(MAX_SAMPLE_BYTES - 1))).problem).toContain("64 KiB");
    expect(readSample(JSON.stringify("é".repeat(MAX_SAMPLE_BYTES / 2))).problem).toContain("64 KiB");
    expect(readSample(`[1,${" ".repeat(MAX_SAMPLE_BYTES)}2]`).problem).toBeNull();
  });

  it("a wrong text stops a save, and the words name the step", () => {
    expect(sampleSaveProblem([step("a", "agent", "1"), step("b", "tool", "{")])).toContain('"Step b"');
    expect(sampleSaveProblem([step("a", "agent", "1"), step("b", "tool"), step("c", "wait", "")])).toBeNull();
  });

  it("the canvas wins for a step that keeps its id and its type", () => {
    const answer = [step("a", "agent", '"saved"'), step("b", "agent", '"saved"'), step("c", "tool", '"saved"'), step("new", "tool", '"saved"')];
    const canvas = [step("a", "agent", "{ half"), step("b", "agent", ""), step("c", "agent", "1")];
    expect(keepSampleText(answer, canvas).map((s) => s.data.sampleText)).toEqual(["{ half", "", '"saved"', '"saved"']);
  });

  it("an undo gives back the text of a step that the answer removed", () => {
    const before = [step("a", "agent", "{ half"), step("b", "tool", "1")];
    const canvas = [step("b", "tool", "2")];
    const back = [step("a", "agent", ""), step("b", "tool", "1")];
    expect(keepSampleText(back, [...before, ...canvas]).map((s) => s.data.sampleText)).toEqual(["{ half", "2"]);
  });
});
