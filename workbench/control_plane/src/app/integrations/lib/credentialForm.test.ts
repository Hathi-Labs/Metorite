import { describe, expect, it } from "vitest";
import { emptyFieldNote } from "./credentialForm";

const FIELDS = [
  { key: "A_KEY", label: "Master API Key" },
  { key: "A_SECRET", label: "Secret" },
];

describe("emptyFieldNote", () => {
  it("names every field when none holds a value", () => {
    expect(emptyFieldNote(FIELDS, { A_KEY: "", A_SECRET: "  " })).toBe(
      "Enter a value first. Missing: Master API Key, Secret.",
    );
  });
  it("lets a save through when one field holds a value", () => {
    expect(emptyFieldNote(FIELDS, { A_KEY: "abc", A_SECRET: "" })).toBeNull();
  });
});
