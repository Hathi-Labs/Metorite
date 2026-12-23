import { describe, expect, it } from "vitest";
import { fixProblems } from "./fixAnswer";

describe("fixProblems", () => {
  it("says nothing when the whole Fix worked", () => {
    expect(fixProblems({ status_correction: {} }, "why")).toEqual([]);
    expect(fixProblems({}, "")).toEqual([]);
  });

  it("names the lost explanation and the next step", () => {
    expect(fixProblems({ lesson_saved: false }, "Quotes wait for them.")).toEqual([
      "Your explanation was not saved. Send it again.",
    ]);
  });

  it("claims no lost explanation when the member typed none", () => {
    expect(fixProblems({ lesson_saved: false }, "  ")).toEqual([
      "The rest of your correction was not saved. Send it again.",
    ]);
  });

  it("says that the label did not change", () => {
    expect(
      fixProblems({ status_correction: { label_changed: false } }, ""),
    ).toEqual(["The label did not change. Send the correction again."]);
  });
});
