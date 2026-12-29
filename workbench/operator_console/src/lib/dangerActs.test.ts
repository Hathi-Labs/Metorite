import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { dangerSight } from "./dangerActs";

const as = (role: string | null) => dangerSight({ method: "session", actor: "sam@example.com", role });
const NONE = { remove: false, purge: false, account: false };
const ALL = { remove: true, purge: true, account: true };

describe("the danger acts that a role sees", () => {
  it("🔴 follow the rank, and an unknown role sees none", () => {
    expect(as("viewer")).toEqual(NONE);
    expect(as("editor")).toEqual({ remove: true, purge: false, account: false });
    expect(as("admin")).toEqual(ALL);
    for (const r of ["owner", "", null]) expect(as(r)).toEqual(NONE);
  });
  it("🔴 are none when the Console did not say who this is", () => {
    expect(dangerSight(null)).toEqual(NONE);
  });
  it("are all of them for the shared token, as on the server", () => {
    expect(dangerSight({ method: "breakglass", actor: null, role: null })).toEqual(ALL);
  });
  it("🔴 agree with the matrix of the Console", () => {
    const matrix = readFileSync(
      join(__dirname, "../../../../apps/services/customer_console/customer_console/operator_roles.py"), "utf-8");
    const need = (path: string) => matrix.match(new RegExp(`\\("POST", "${path}"\\): _R\\((\\w+)`))?.[1];
    expect(need("/registry/members/remove")).toBe("EDITOR");
    expect(need("/orgs/lifecycle")).toBe("ADMIN");
    expect(need("/orgs/purge")).toBe("ADMIN");
    expect(need("/orgs/clean-start")).toBe("ADMIN");
  });
});
