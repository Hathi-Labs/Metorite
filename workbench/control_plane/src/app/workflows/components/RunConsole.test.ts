/** WB-46b-2: the idle end of a conversation shows as words, not as a code. */
import { describe, expect, it } from "vitest";

import { runErrorText } from "./RunConsole";

describe("the error of a run", () => {
  it("maps the idle end to words, and keeps each other error", () => {
    expect(runErrorText("timed_out")).toBe("Timed out");
    expect(runErrorText("node x failed")).toBe("node x failed");
    expect(runErrorText(null)).toBe("");
    expect(runErrorText(undefined)).toBe("");
  });
});
