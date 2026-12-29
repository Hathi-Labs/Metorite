/** One-time rules in the Rules UI (task 7002). Spec: email_app_master_plan.md §27.4. */
import { describe, expect, it } from "vitest";
import { dayFrom, endDay, onceBadge, onceBlocked, withOnce } from "./ruleOnce";
import type { AutomationRule } from "./types";

const NOW = new Date(2026, 11, 28, 12);
const rule = (over: Partial<AutomationRule> = {}): AutomationRule => ({
  id: "r1", account_id: "a", name: "Bank", enabled: true, automated: true,
  run_on_threads: false, conditional_operator: "AND", actions: [{ type: "STAR" }], ...over,
});
const LATER = "2027-01-27T18:30:00+00:00";
const PAST = "2026-12-20T18:30:00+00:00";

describe("onceBadge", () => {
  it("shows Once, Done and Ended, and nothing for a standing rule", () => {
    expect(onceBadge(rule(), NOW)).toBeNull();
    expect(onceBadge(rule({ expires_at: LATER }), NOW)).toBeNull();
    expect(onceBadge(rule({ one_time: true, expires_at: LATER }), NOW)?.text).toBe("Once");
    expect(onceBadge(rule({ one_time: true, enabled: false, used_at: PAST }), NOW)?.text).toBe("Done");
    expect(onceBadge(rule({ expires_at: PAST, enabled: false }), NOW)?.text).toBe("Ended");
  });
  it("reads Done before Ended, and Once while an email holds the rule", () => {
    const used = { one_time: true, used_at: PAST, expires_at: PAST };
    expect(onceBadge(rule({ ...used, enabled: false }), NOW)?.text).toBe("Done");
    expect(onceBadge(rule({ ...used, expires_at: LATER }), NOW)?.text).toBe("Once");
  });
});

describe("withOnce", () => {
  it("sends the end date only when it changed", () => {
    const opened = rule({ one_time: true, expires_at: PAST, ends_on: "2026-12-20", enabled: false });
    const same = withOnce(opened, { ...opened, name: "New" }, "2026-12-20");
    expect(same).not.toHaveProperty("expires_on");
    expect(same.enabled_was).toBe(false);
    expect(withOnce(opened, opened, "2027-01-05").expires_on).toBe("2027-01-05");
    expect(withOnce(opened, opened, "").expires_on).toBeNull();
  });
  it("sends no field of an open editor for a new rule", () => {
    const fresh = rule({ id: undefined });
    expect(withOnce(fresh, fresh, "")).not.toHaveProperty("enabled_was");
    expect(withOnce(fresh, fresh, "")).not.toHaveProperty("expires_on");
    // A member who clears the date of a new one-time rule gets no end date.
    expect(withOnce(fresh, { ...fresh, one_time: true }, "").expires_on).toBeNull();
  });
});

it("reads the last day, and says why a rule cannot run once", () => {
  expect(dayFrom(NOW, 30)).toBe("2027-01-27");
  expect(endDay(rule({ expires_at: LATER, ends_on: "2027-01-27" }))).toBe("2027-01-27");
  expect(endDay(rule())).toBe("");
  expect(onceBlocked(rule())).toBeNull();
  expect(onceBlocked(rule({ automated: false }))).toMatch(/asks you first/);
  expect(onceBlocked(rule({ system_type: "RECEIPT" }))).toMatch(/built-in/);
});
