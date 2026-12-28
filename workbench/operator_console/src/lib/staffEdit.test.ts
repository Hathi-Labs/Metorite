import { describe, expect, it } from "vitest";

import { ICONS } from "./icons";
import type { Sent } from "./send";
import { ROLE_CHOICES, SUPER, addBody, addPersonBlocked, customersWords, holdsAll, runStaff, staffDraft, staffLanded, staffSteps, type StaffDraft } from "./staffEdit";
import type { StaffRow } from "./staffList";

const KITE = { slug: "kite", name: "Kite" };
const ACME = { slug: "acme", name: "Acme" };
const row = (over: Partial<StaffRow> = {}): StaffRow => ({
  id: "1", email: "asha@example.com", role: "viewer", status: "active", has_signed_in: true, live_sessions: 1,
  customer_scope: "all", customers: [], ...over,
});
const was = staffDraft(row());
const parts = (d: Partial<StaffDraft>, from = was, mayScope = true) =>
  staffSteps("1", { ...from, ...d }, from, mayScope, " new team ").map((s) => [s.part, s.body]);

describe("the four roles", () => {
  it("each has an icon and one short line", () => {
    expect(ROLE_CHOICES.map((r) => r.value)).toEqual(["viewer", "editor", "admin", SUPER]);
    for (const r of ROLE_CHOICES) {
      expect(ICONS[r.icon]).toBeTruthy();
      expect(r.line.split(" ").length).toBeLessThanOrEqual(10);
    }
  });
  it("an admin is not said to change staff", () => {
    expect(ROLE_CHOICES.find((r) => r.value === "admin")!.line).not.toMatch(/staff/i);
  });
});

describe("the customers column", () => {
  it("says all, a number, or that the reader may not know it", () => {
    expect(customersWords(row())).toBe("All");
    const some = { customer_scope: "assigned" };
    expect(customersWords(row({ ...some, customers: [KITE] }))).toBe("1 customer");
    expect(customersWords(row({ ...some, customers: [KITE, ACME] }))).toBe("2 customers");
    expect(customersWords(row({ ...some, customers: [] }))).toBe("None");
    expect(customersWords(row({ ...some, customers: null }))).toBe("Some");
    expect(customersWords(row({ customer_scope: undefined }))).toBe("Not known");
  });
});

describe("the writes of a Save", () => {
  it("nothing changed, nothing sent", () => {
    expect(parts({})).toEqual([]);
    // Another order of the same customers is no change.
    const two = staffDraft(row({ customer_scope: "assigned", customers: [KITE, ACME] }));
    expect(parts({ customers: [ACME, KITE] }, two)).toEqual([]);
    // Chips that stay on screen under "All customers" are not sent.
    expect(parts({ customers: [KITE] })).toEqual([]);
  });
  it("the customers go before a new role, with the reason on both", () => {
    expect(parts({ role: "editor", all: false, customers: [KITE, ACME] })).toEqual([
      ["customers", { customer_scope: "assigned", org_slugs: ["acme", "kite"], was_scope: "all", was_slugs: [], reason: "new team" }],
      ["role", { role: "editor", reason: "new team" }],
    ]);
  });
  it("🔴 a new super admin gets all customers first, or the Console refuses", () => {
    const some = staffDraft(row({ customer_scope: "assigned", customers: [KITE] }));
    expect(parts({ role: SUPER }, some).map((p) => p[0])).toEqual(["customers", "role"]);
    expect(parts({ role: SUPER }, some)[0][1]).toMatchObject({ customer_scope: "all", org_slugs: [] });
    expect(holdsAll({ ...some, role: SUPER })).toBe(true);
  });
  it("🔴 a super admin who goes down gets the role first, or the Console refuses", () => {
    const top = staffDraft(row({ role: SUPER }));
    expect(parts({ role: "viewer", all: false, customers: [KITE] }, top).map((p) => p[0])).toEqual(["role", "customers"]);
  });
  it("🔴 a lower role goes before more customers, so half a Save never gives more", () => {
    const admin = staffDraft(row({ role: "admin", customer_scope: "assigned", customers: [KITE] }));
    expect(parts({ role: "viewer", all: true }, admin).map((p) => p[0])).toEqual(["role", "customers"]);
  });
  it("🔴 says which customers the drawer started from", () => {
    const some = staffDraft(row({ customer_scope: "assigned", customers: [KITE, ACME] }));
    expect(parts({ customers: [KITE] }, some)[0][1]).toMatchObject({ was_scope: "assigned", was_slugs: ["acme", "kite"] });
  });
  it("a reader who may not give customers sends the role only", () => {
    expect(parts({ role: "editor", all: false, customers: [KITE] }, was, false).map((p) => p[0])).toEqual(["role"]);
  });
});

describe("a Save that stops half way", () => {
  const d: StaffDraft = { role: "editor", all: false, customers: [KITE] };
  const steps = staffSteps("1", d, was, true, "");
  const send = (no: string) => async (path: string): Promise<Sent<unknown>> =>
    path.endsWith(no) ? { ok: false, status: 409, error: "Refused.", raw: "" } : { ok: true, status: 200, body: {}, raw: "" };

  it("🔴 says which part is saved, and the next Save sends the rest only", async () => {
    const out = await runStaff(steps, send("/1"));
    expect(out).toEqual({ saved: ["customers"], error: "Customers saved. Role not saved: Refused.", stale: false });
    expect(staffSteps("1", d, staffLanded(was, d, out.saved), true, "").map((s) => s.part)).toEqual(["role"]);
  });
  it("a list that another person changed stops the second write, and the drawer is old", async () => {
    expect(await runStaff(steps, send("/scope"))).toEqual({ saved: [], error: "Refused.", stale: true });
  });
  it.each([0, 502])("🔴 no clear answer (%s) is never \"not saved\"", async (status) => {
    const out = await runStaff(steps, async (path) =>
      path.endsWith("/scope") ? { ok: true, status: 200, body: {}, raw: "" } : { ok: false, status, error: "x", raw: "" });
    expect(out.stale).toBe(true);
    expect(out.error).toBe("Customers saved. Role not confirmed. Close this and open it again.");
  });
  it("all saved", async () => {
    const out = await runStaff(steps, send("/none"));
    expect(out).toEqual({ saved: ["customers", "role"], error: null, stale: false });
    expect(staffSteps("1", d, staffLanded(was, d, out.saved), true, "")).toEqual([]);
  });
});

describe("an add", () => {
  const d: StaffDraft = { role: "viewer", all: false, customers: [KITE] };
  it("🔴 sends the customers in the same act", () => {
    expect(addBody(" a@x.test ", d, true)).toEqual({ email: "a@x.test", role: "viewer", customer_scope: "assigned", org_slugs: ["kite"] });
    expect(addBody("a@x.test", { ...d, role: SUPER }, true)).toMatchObject({ customer_scope: "all", org_slugs: [] });
  });
  it("sends no customers for a reader who may not give them", () => {
    expect(addBody("a@x.test", d, false)).toEqual({ email: "a@x.test", role: "viewer" });
  });
  it("names the act of this screen for a person who is here already", () => {
    expect(addPersonBlocked([row({ status: "deactivated" })], "asha@example.com")).toBe("Already here, deactivated. Give access back");
  });
});
