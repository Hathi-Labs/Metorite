import { describe, expect, it } from "vitest";
import { isHeldAction } from "./held";

describe("isHeldAction", () => {
  it("is true only when the route says held", () => {
    expect(isHeldAction({ held: true })).toBe(true);
    expect(isHeldAction({ held: false })).toBe(false);
    expect(isHeldAction({})).toBe(false);
  });
});
