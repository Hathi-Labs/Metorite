import { describe, expect, it } from "vitest";

import { staffActs, staffEmails } from "./customerActs";

const NOW = new Date("2026-12-28T06:00:00Z");
const act = (id: number, actor: string | null) => ({ id, actor, action: "seat.assign", created_at: "2026-12-27T08:30:00Z" });
const STAFF = ["asha@staff.test", "a@staff.test", "both@acme.test"];

describe("staffActs", () => {
  it("🔴 shows an act of our staff only, and never one of the customer's admins", () => {
    const body = { activity: [
      act(1, "Ana@acme.test"), // on the roster
      act(2, "left@acme.test"), // an admin who left: on no roster now
      act(3, "both@acme.test"), // staff and a member here: nobody can tell
      act(4, "system"), act(5, "organization"), act(6, "operator"), act(7, null), null,
      act(8, "Asha@staff.test"), act(9, "breakglass"),
    ] };
    const got = staffActs(body, STAFF, ["ana@acme.test", "Both@acme.test"], NOW)!;
    expect(got.map((a) => a.who)).toEqual(["Asha@staff.test", "Shared token"]);
    expect(got[0].when).toBe("27 Dec, 14:00");
  });
  it("keeps the newest, and stops at the limit", () => {
    const body = { activity: Array.from({ length: 9 }, (_, i) => act(i, "a@staff.test")) };
    expect(staffActs(body, STAFF, [], NOW)!.map((a) => a.id)).toEqual(["0", "1", "2", "3", "4", "5"]);
  });
  it("tells no acts from an answer that has none to give", () => {
    expect(staffActs({ activity: [] }, STAFF, [], NOW)).toEqual([]);
    for (const bad of [null, {}, { activity: "x" }]) expect(staffActs(bad, STAFF, [], NOW)).toBeNull();
    expect(staffEmails({ operators: [{ email: "a@staff.test" }, null, {}] })).toEqual(["a@staff.test"]);
    for (const bad of [null, {}, { operators: "x" }]) expect(staffEmails(bad)).toBeNull();
  });
});
