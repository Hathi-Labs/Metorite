// The staff screen with the role super admin on, pressed (OPC-ID-9c, task 7019).

import { createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("react", async (real) => ({ ...(await real<object>()), ...(await import("@/lib/draw.testkit")).hooks }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: () => void refreshed++ }) }));
vi.mock("../ui/modal", () => ({ useModal: () => ({ current: null }) }));

import { flush, mount } from "@/lib/draw.testkit";
import type { StaffList, StaffRow } from "@/lib/staffList";
import StaffRoles from "./StaffRoles";

let refreshed = 0;
let sent: [string, string, unknown][];
let answer: (path: string) => Response;
beforeEach(() => {
  refreshed = 0;
  sent = [];
  answer = () => new Response("{}");
  // The focus rules of the drawer read it. No focus here.
  vi.stubGlobal("document", { activeElement: null, body: {} });
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    sent.push([init.method as string, path, JSON.parse(init.body as string)]);
    return answer(path);
  });
});
afterEach(() => vi.unstubAllGlobals());

const KITE = { slug: "kite", name: "Kite" };
const ACME = { slug: "acme", name: "Acme" };
const row = (id: string, role: string, over: Partial<StaffRow> = {}): StaffRow => ({
  id, email: `p${id}@example.com`, role, status: "active", has_signed_in: true, live_sessions: 1,
  customer_scope: "all", customers: [], ...over,
});
const LIST: StaffList = {
  me: "1", super_admin: true, may_write: true, may_scope: true, scope_enforced: true,
  operators: [
    row("1", "super_admin"),
    row("2", "viewer", { customer_scope: "assigned", customers: [KITE] }),
    row("3", "editor", { status: "deactivated" }),
  ],
};
const open = (over: Partial<StaffList> = {}) =>
  mount(() => createElement(StaffRoles, { list: { ...LIST, ...over }, orgs: [ACME, KITE] }));
type Screen = ReturnType<typeof open>;
const radio = (s: Screen, value: string) => s.all().find((d) => d.type === "input" && d.props.value === value)!;
const pick = async (s: Screen, value: string) => {
  (radio(s, value).props.onChange as () => void)();
  await flush();
};
const PATH = "/api/operator/operators/2";

describe("a super admin", () => {
  it("adds a customer by search, takes one off, and saves the whole list", async () => {
    const s = open();
    await s.press("Edit, p2@example.com");
    await s.type("Add a customer", "acm");
    await s.press(/^Acme/);
    await s.press("Remove Kite");
    await s.press("Save");
    expect(sent).toEqual([["PATCH", `${PATH}/scope`, { customer_scope: "assigned", org_slugs: ["acme"], was_scope: "assigned", was_slugs: ["kite"] }]]);
    expect(refreshed).toBe(1);
    expect(s.has("Save")).toBe(false);
  });
  it("gives the role, and a super admin always gets all customers", async () => {
    const s = open();
    await s.press("Edit, p2@example.com");
    await pick(s, "super_admin");
    expect(radio(s, "all").props.checked).toBe(true);
    await s.press("Save");
    expect(sent.map((x) => x.slice(1))).toEqual([
      [`${PATH}/scope`, { customer_scope: "all", org_slugs: [], was_scope: "assigned", was_slugs: ["kite"] }],
      [PATH, { role: "super_admin" }],
    ]);
  });
  it("🔴 a half Save stays open and says what is saved", async () => {
    answer = (p) => (p.endsWith("/scope") ? new Response("{}") : new Response('{"detail":"Refused."}', { status: 409 }));
    const s = open();
    await s.press("Edit, p2@example.com");
    await pick(s, "editor");
    await pick(s, "all");
    await s.press("Save");
    await flush();
    expect(s.text()).toContain("Customers saved. Role not saved: Refused.");
    expect(refreshed).toBe(1);
  });
  it("takes access away only after a confirm step", async () => {
    const s = open();
    await s.press("Edit, p2@example.com");
    await s.press("Take access away");
    expect(sent).toEqual([]);
    expect(s.text()).toContain("Take access away?");
    await s.submit();
    expect(sent).toEqual([["PATCH", PATH, { status: "deactivated" }]]);
  });
  it("cannot change the own row, and reads why", async () => {
    const s = open();
    await s.press("Edit, p1@example.com");
    expect(s.text()).toContain("Nobody changes their own role.");
    expect(s.has("Save") || s.has("Take access away")).toBe(false);
  });
  it("adds a person with one customer, in one act", async () => {
    const s = open();
    await s.press("Add person");
    await s.type("Work email", "new@example.com");
    await pick(s, "some");
    await s.type("Add a customer", "kite");
    await s.press(/^Kite/);
    await s.submit();
    expect(sent).toEqual([
      ["POST", "/api/operator/operators", { email: "new@example.com", role: "viewer", customer_scope: "assigned", org_slugs: ["kite"] }],
    ]);
  });
  it("🔴 after a lost answer there is no Save, because the screen can be old", async () => {
    answer = () => new Response("<html>", { status: 502 });
    const s = open();
    await s.press("Edit, p2@example.com");
    await pick(s, "editor");
    await s.press("Save");
    await flush();
    expect(s.text()).toContain("Role not confirmed.");
    expect(refreshed).toBe(1);
    await pick(s, "admin");
    expect(s.control("Save").props.disabled).toBe(true);
  });
  it("🔴 the list says it too when the customers do not bind yet", () => {
    expect(open().text()).not.toContain("not in force");
    expect(open({ scope_enforced: false }).text()).toContain("1 customer, not in force");
  });
  it("says that a choice does not bind yet", async () => {
    const line = "Not in force yet";
    const on = open();
    await on.press("Edit, p2@example.com");
    expect(on.text()).not.toContain(line);
    const off = open({ scope_enforced: false });
    await off.press("Edit, p2@example.com");
    expect(off.text()).toContain(line);
  });
});

describe("another reader", () => {
  it("🔴 who may not write sees no act, and not which customers", () => {
    const s = open({ me: "9", may_write: false, may_scope: false, operators: LIST.operators.map((o) => ({ ...o, customers: null })) });
    expect(s.has("Add person") || s.has(/^Edit/) || s.has(/^Give access back/)).toBe(false);
    expect(s.text()).toContain("Some");
  });
  it("reads whom to ask about the own role", async () => {
    const s = open({ me: "2", may_scope: false });
    await s.press("Edit, p2@example.com");
    expect(s.text()).toContain("Ask another admin.");
  });
  it("who writes roles only gives no customers, and adds no super admin", async () => {
    const s = open({ me: "9", may_scope: false });
    await s.press("Edit, p2@example.com");
    expect(s.text()).toContain("Only a super admin gives customers.");
    expect(radio(s, "all")).toBeUndefined();
    const add = open({ me: "9", may_scope: false });
    await add.press("Add person");
    expect(radio(add, "super_admin")).toBeUndefined();
    expect(radio(add, "admin")).toBeTruthy();
  });
});
