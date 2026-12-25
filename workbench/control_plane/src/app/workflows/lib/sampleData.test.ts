/**
 * FO-61b (`workflows_app.md` §16.5): the sample data box and the draft graph.
 *
 * Mutation 1: test the value and not the key (`data?.pin ?`). "each value" turns red.
 * Mutation 2: drop the reviver. "a number that is too large" turns red.
 * Mutation 3: let `sampleSaveProblem` answer null. "stops a save" turns red.
 * Mutation 4: drop the type from the key of `keepSampleText`. "the canvas wins" turns red.
 */
import { describe, expect, it } from "vitest";

import { MAX_SAMPLE_BYTES, keepSampleText, pinOf, readSample, sampleSaveProblem, sampleTextOf } from "./sampleData";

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

  it("refuses a number that is too large, and never saves it as null", () => {
    expect(readSample('{"a": 1e999}').problem).not.toBeNull();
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
});
