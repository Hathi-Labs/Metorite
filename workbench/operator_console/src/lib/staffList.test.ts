import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { ROLES, ROLE_SAYS, addBlocked, capital, filterStaff, roleChoices, staffRefusal, staffState, type StaffRow } from "./staffList";
import { SRC, code } from "./walk.testkit";

const row = (over: Partial<StaffRow> = {}): StaffRow => ({
  id: "1", email: "asha@example.com", role: "admin", status: "active", has_signed_in: true, live_sessions: 1, ...over,
});

describe("the state of a person", () => {
  it("tells a person who never signed in from an active one", () => {
    expect(staffState(row()).text).toBe("Active");
    expect(staffState(row({ has_signed_in: false }))).toMatchObject({ text: "Invited", tone: "off" });
  });
  it("a sealed row is never Active, whatever it did before", () => {
    expect(staffState(row({ status: "deactivated" }))).toMatchObject({ text: "Deactivated", tone: "off" });
    expect(staffState(row({ status: "suspended" }))).toMatchObject({ text: "Suspended", tone: "warn" });
  });
});

describe("each role says what it may do", () => {
  it.each(ROLES)("%s, in at most ten words", (r) => {
    expect(ROLE_SAYS[r].split(" ").length).toBeLessThanOrEqual(10);
  });
});

// OPC-ID-9a (D277). The Console holds the role before the picker offers it.
describe("the role super_admin, before the picker has it", () => {
  it("is no choice for a new person, or for a person with another role", () => {
    expect(ROLES).toEqual(["viewer", "editor", "admin"]);
    for (const held of ROLES) expect(roleChoices(held)).toEqual([...ROLES]);
  });
  it("shows for the person who holds it, in words", () => {
    expect(roleChoices("super_admin")).toEqual([...ROLES, "super_admin"]);
    expect(capital("super_admin")).toBe("Super admin");
    expect(ROLE_SAYS.super_admin.split(" ").length).toBeLessThanOrEqual(10);
    expect(filterStaff([row({ role: "super_admin" }), row()], "super admin")).toHaveLength(1);
  });
});

describe("a refusal", () => {
  it("🔴 keeps the words of the Console for the last admin and for yourself", () => {
    for (const said of ["this is the last active admin — promote somebody else first", "an operator cannot change their own role or status"])
      expect(staffRefusal(409, said)).toBe(said);
  });
  it("gives a bare 403 a sentence, and keeps one that has its own", () => {
    expect(staffRefusal(403, "forbidden")).toBe("Only an admin can do that.");
    expect(staffRefusal(403, "Sign in again.")).toBe("Sign in again.");
  });
  it("names the likely cause of a 500 on a new Console", () => {
    expect(staffRefusal(500, "The Console answered 500.")).toContain("may not be set up");
  });
});

describe("add staff", () => {
  // The Console ignores a second add and answers 200. A deactivated person
  // would then look added, and could still not sign in.
  it("stops an address that is on the list already", () => {
    const rows = [row(), row({ id: "2", email: "old@example.com", status: "deactivated" })];
    expect(addBlocked(rows, " ASHA@example.com ")).toBe("Already on the list");
    expect(addBlocked(rows, "old@example.com")).toBe("Already here, deactivated");
    expect(addBlocked(rows, "new@example.com")).toBeNull();
    expect(addBlocked(rows, "")).toBeNull();
  });
});

describe("the staff page", () => {
  const src = code(join(SRC, "app/team/Staff.tsx"));

  it("filters by email, role and state", () => {
    const rows = [row(), row({ id: "2", email: "dev@example.com", role: "editor", has_signed_in: false })];
    for (const q of ["dev", "EDITOR", "invited"]) expect(filterStaff(rows, q).map((r) => r.id)).toEqual(["2"]);
    expect(filterStaff(rows, " ")).toHaveLength(2);
  });
  it("🔴 each write sits in a dialog that names the person", () => {
    // The three writes are the `run` of a Dialog, and two of them have a target.
    expect(src.match(/run: async \(\) =>\s*done\(await send\(/g)).toHaveLength(3);
    // A reset too, with its own words for a refusal.
    expect(src.match(/\bsend\(/g)).toHaveLength(4);
    expect(src.match(/target=\{row\.email\}/g)).toHaveLength(3);
  });
  it("names no directory: we hold none", () => {
    expect(src).not.toMatch(/microsoft|entra|directory/i);
  });
});
