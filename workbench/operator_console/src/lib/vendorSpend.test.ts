import { describe, expect, it } from "vitest";

import { formatUsd, vendorRows, vendorTotal } from "./vendorSpend";

const row = (provider: string, costUsd: string, measuredUsd: string) => ({ provider, calls: 10, measuredCalls: 0, costUsd, measuredUsd });

describe("what a vendor cost us", () => {
  const rows = vendorRows([row("free", "0", "0"), row("deepseek", "3.5", "0"), row("openrouter", "30", "20")]);

  it("puts the biggest bill first and the unknown one last", () => {
    expect(rows.map((r) => r.provider)).toEqual(["openrouter", "deepseek", "free"]);
  });
  it("🔴 a zero cost is unknown, never free", () => {
    expect(rows[2]).toMatchObject({ cost: null, stated: null, ours: null });
  });
  it("🔴 a vendor that states no cost has none, and never a zero", () => {
    expect(rows[1]).toMatchObject({ cost: 3.5, stated: null, ours: 3.5 });
  });
  it("🔴 the stated part and our estimate stay two figures", () => {
    expect(rows[0]).toMatchObject({ cost: 30, stated: 20, ours: 10 });
    expect(vendorTotal(rows)).toEqual({ cost: 33.5, stated: 20, ours: 13.5, unknown: 1 });
  });
  it("leaves no float residue that would read as an estimate", () => {
    const all = vendorRows([row("a", "0.1", "0.1"), row("b", "0.2", "0.2")]);
    expect(vendorTotal(all)).toMatchObject({ cost: 0.3, stated: 0.3, ours: 0 });
  });
  it("has no total when nobody has a known cost", () => {
    expect(vendorTotal(vendorRows([row("free", "0", "0")]))).toBeNull();
    expect(vendorTotal([])).toBeNull();
  });
  it("shows a small bill to the fourth place", () => {
    expect(formatUsd(0.0042)).toBe("$0.0042");
    expect(formatUsd(101.2431)).toBe("$101.24");
    expect(formatUsd(1234.5)).toBe("$1,234.50");
  });
});
