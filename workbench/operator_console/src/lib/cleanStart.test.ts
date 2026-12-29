// OPC-8: what the clean-start page sends and says.

import { describe, expect, it } from "vitest";

import { finishedWords, resultWords, runName, startBlocked, startBody, startCells, willChange, type Side, type StartForm, type StartRow } from "./cleanStart";

const NOW = new Date("2026-12-29T06:00:00Z");
const TODAY = "2026-12-29";
const FORM: StartForm = {
  slugs: ["kite"], ends: "2027-01-28", from: TODAY, credits: "5000", reason: " clean start ", suspended: false, paid: false,
};
const BEFORE: Side = {
  status: "active", subscription_status: "active", trial_ends_at: null, provider: "manual",
  current_period_end: "2027-01-15", counts_from: null, balance: "-420.0000", lots_left: "0.0000",
};
const AFTER: Side = {
  ...BEFORE, status: "trial", subscription_status: "trial", trial_ends_at: "2027-01-28T23:59:59+05:30",
  provider: null, current_period_end: null, counts_from: "2026-12-29T00:00:00+05:30", balance: "5000.0000", lots_left: "5000.0000",
};
const ROW = (r: Partial<StartRow> = {}): StartRow => ({ slug: "kite", outcome: "would_change", why: null, before: BEFORE, after: AFTER, ...r });

describe("the form", () => {
  it("waits for a customer, a later day, whole credits and a reason", () => {
    expect(startBlocked(FORM, TODAY)).toBeNull();
    expect(startBlocked({ ...FORM, slugs: [] }, TODAY)).toBe("Pick a customer");
    expect(startBlocked({ ...FORM, slugs: Array(201).fill("x") }, TODAY)).toBe("At most 200 customers");
    expect(startBlocked({ ...FORM, ends: TODAY }, TODAY)).toBe("Pick a later end date");
    for (const credits of ["", "-1", "1.5", "100001"]) {
      expect(startBlocked({ ...FORM, credits }, TODAY)).toBe("Check the credits");
    }
    expect(startBlocked({ ...FORM, reason: "  " }, TODAY)).toBe("Give a reason");
  });

  it("says dry_run each time, and trims the reason", () => {
    expect(startBody(FORM, true)).toMatchObject({ dry_run: true, reason: "clean start", credits: 5000, org_slugs: ["kite"] });
    expect(startBody(FORM, false).dry_run).toBe(false);
  });

  it("names one run for one set of values, so a retry gives nothing twice", () => {
    expect(runName(FORM)).toBe("2026-12-29-to-2027-01-28-5000");
    expect(runName({ ...FORM, credits: "05000" })).toBe(runName(FORM));
    expect(runName({ ...FORM, credits: "100" })).not.toBe(runName(FORM));
    expect(runName(FORM)).toMatch(/^[a-z0-9][a-z0-9-]{2,59}$/);
  });
});

describe("a row", () => {
  it("shows before and after", () => {
    expect(startCells(ROW(), NOW)).toEqual({ status: "Active → Trial", credits: "-420 → 5,000", ends: "None → 28 Jan", paid: "15 Jan, Bank" });
  });

  it("shows one value when nothing changes, and none for a failure", () => {
    expect(startCells(ROW({ outcome: "skipped", why: "closed", after: BEFORE }), NOW)?.status).toBe("Active");
    expect(startCells(ROW({ outcome: "failed", before: null, after: null }), NOW)).toBeNull();
  });

  it("has words for each outcome, and an unknown reason is not silent", () => {
    expect(resultWords(ROW()).text).toBe("Will change");
    expect(resultWords(ROW({ outcome: "changed" })).text).toBe("Changed");
    expect(resultWords(ROW({ outcome: "already_done" })).text).toBe("Done before");
    expect(resultWords(ROW({ outcome: "failed", why: "error" }))).toEqual({ text: "Failed. Nothing changed", tone: "danger" });
    expect(resultWords(ROW({ outcome: "skipped", why: "paid_online" })).text).toBe("Paid online. Needs its tick");
    expect(resultWords(ROW({ outcome: "skipped", why: "new" })).text).toBe("Left alone");
  });

  it("🔴 never puts a failure under a green line", () => {
    expect(finishedWords([ROW({ outcome: "changed" })]).tone).toBe("ok");
    expect(finishedWords([ROW({ outcome: "changed" }), ROW({ outcome: "failed" })])).toEqual({
      text: "1 changed, 1 failed. Preview again for the rest.", tone: "danger",
    });
  });

  it("counts only the customers that change", () => {
    expect(willChange([ROW(), ROW({ outcome: "skipped" }), ROW({ outcome: "already_done" })])).toBe(1);
  });
});
