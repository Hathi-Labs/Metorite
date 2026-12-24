import { describe, expect, it } from "vitest";

import { externalLook } from "./externalLook";

const base = { free: false, tentative: false, pending: false, declined: false };

describe("how an external event looks (CE-5a, CE-18)", () => {
  it("is hatched and solid once I accepted it", () => {
    const look = externalLook(base);
    expect(look).toContain("--hatch-stripe");
    expect(look).toContain("bg-muted ");
    expect(look).not.toContain("border-dashed");
  });
  it("is dashed with the light fill while I have not accepted it", () => {
    const look = externalLook({ ...base, pending: true });
    expect(look).toContain("border-dashed");
    expect(look).toContain("bg-[var(--external-pending)]");
    expect(look).toContain("--hatch-stripe");
  });
  it("is muted and struck, with no stripe, once I declined it", () => {
    const look = externalLook({ ...base, declined: true });
    expect(look).toContain("line-through");
    expect(look).toContain("text-muted-foreground");
    expect(look).not.toContain("--hatch-stripe");
  });
  it("keeps the dashed border of a tentative event, with its full fill", () => {
    const look = externalLook({ ...base, tentative: true });
    expect(look).toContain("border-dashed");
    expect(look).not.toContain("--external-pending");
  });
});
