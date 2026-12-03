/**
 * Task 4255: no screen offers an assign or a release of the Core seat.
 *
 * Membership holds the Core seat, and the Customer Console refuses both acts
 * with 400. Mutation: pass `plans` to a member row again, or send an assign from
 * the invite form -> red.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { offeredPlans } from "./manage";
import type { SeatPlan } from "./seats";

const plan = (plan_slug: string) => ({ plan_slug }) as SeatPlan;
const source = (path: string) => readFileSync(join(__dirname, path), "utf-8");

describe("the Billing page", () => {
  it("offers no control for the Core plan", () => {
    expect(offeredPlans([plan("core")])).toEqual([]);
    expect(offeredPlans([plan(" Core "), plan("pro")])).toEqual([plan("pro")]);
  });

  it("gives a member row the offered plans only", () => {
    const page = source("../page.tsx");
    expect(page).toContain("plans={offered}");
    expect(page).toContain("canManage={canManage && offered.length > 0}");
  });
});

describe("the invite form", () => {
  it("sends no seat assign and shows no seat box", () => {
    const admin = source("../../organization/OrganizationAdmin.tsx");
    expect(admin).not.toContain("/api/billing/seats/assign");
    expect(admin).not.toContain("Assign a seat now");
  });
});
