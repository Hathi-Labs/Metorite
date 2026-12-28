import { describe, expect, it } from "vitest";

import { staffActs } from "./customerActs";

const NOW = new Date("2026-12-28T06:00:00Z");
const act = (id: number, actor: string) => ({ id, actor, action: "seat.assign", created_at: "2026-12-27T08:30:00Z" });

describe("staffActs", () => {
  it("🔴 leaves out the customer's own people and the machines", () => {
    const body = { activity: [act(1, "Ana@acme.test"), act(2, "system"), act(3, "asha@staff.test"), act(4, "breakglass")] };
    const got = staffActs(body, ["ana@acme.test"], NOW)!;
    expect(got.map((a) => a.who)).toEqual(["asha@staff.test", "Shared token"]);
    expect(got[0].when).toBe("27 Dec, 14:00");
  });
  it("keeps the newest, and stops at the limit", () => {
    const body = { activity: Array.from({ length: 9 }, (_, i) => act(i, "a@staff.test")) };
    expect(staffActs(body, [], NOW)!.map((a) => a.id)).toEqual(["0", "1", "2", "3", "4", "5"]);
  });
  it("tells no acts from an answer that has none to give", () => {
    expect(staffActs({ activity: [] }, [], NOW)).toEqual([]);
    for (const bad of [null, {}, { activity: "x" }]) expect(staffActs(bad, [], NOW)).toBeNull();
  });
});
