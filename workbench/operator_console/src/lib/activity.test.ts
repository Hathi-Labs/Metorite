import { join } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ useRouter: () => ({}) }));

import Activity from "@/app/team/Activity";

import {
  SHARED_TOKEN,
  actIcon,
  activityQuery,
  actorChoices,
  actorWords,
  datesCross,
  detailWords,
  emergencyKeyWarning,
  istTime,
  targetChoices,
  targetNames,
  whenWindow,
} from "./activity";
import { ACTION_WORDS } from "./activityWords";
import { ICONS } from "./icons";
import { SRC, code } from "./walk.testkit";

const NOW = new Date("2026-12-28T06:00:00Z");

describe("the time of an act", () => {
  it("is in India", () => {
    expect(istTime("2026-12-27T08:30:00Z", NOW)).toBe("27 Dec, 14:00");
    // 20:00 UTC is the next day in India, and midnight is 00 and not 24.
    expect(istTime("2026-12-27T18:30:00Z", NOW)).toBe("28 Dec, 00:00");
  });
  it("says the year when it is another year", () => {
    expect(istTime("2025-09-01T08:30:00+00:00", NOW)).toBe("1 Sep 2025, 14:00");
  });
  it("shows what it cannot read, and never a guess", () => {
    expect(istTime("soon", NOW)).toBe("soon");
    expect(istTime(null, NOW)).toBe("—");
  });
});

describe("the icon of an act", () => {
  it("each known act has one", () => {
    for (const a of [...Object.keys(ACTION_WORDS), "brand.new_thing", "constructor"]) expect(ICONS, a).toHaveProperty(actIcon(a, {}));
  });
  it("a change of the account shows what the account became", () => {
    expect(actIcon("org.lifecycle", { to: "suspended" })).toBe("suspend");
    expect(actIcon("org.lifecycle", { to: "active" })).toBe("resume");
    expect(actIcon("org.lifecycle", null)).toBe("edit");
  });
});

describe("the detail of an act", () => {
  it("holds its times in IST too", () => {
    expect(detailWords("operator.elevate", { reason: "fix", expires_at: "2026-12-27T08:30:00.5+00:00" }, NOW)).toBe(
      "reason: fix · expires at: 27 Dec, 14:00",
    );
  });
  it("leaves another value as it is", () => {
    expect(detailWords("credits.grant", { ref: "2026-12-27", delta: "500" }, NOW)).toBe("reference: 2026-12-27 · credits: 500");
    expect(detailWords("x", null, NOW)).toBe("");
  });
});

describe("the red line of the emergency key", () => {
  it("says how many times, to a person who signed in by name", () => {
    expect(emergencyKeyWarning(true, 3)).toBe("The emergency key was used 3 times in the last 7 days.");
    expect(emergencyKeyWarning(true, 1)).toBe("The emergency key was used 1 time in the last 7 days.");
  });
  it("is not there with no use, or before the read", () => {
    expect(emergencyKeyWarning(true, 0)).toBeNull();
    expect(emergencyKeyWarning(true, null)).toBeNull();
  });
  it("🔴 is not there for a reader on the shared key", () => {
    expect(emergencyKeyWarning(false, 3)).toBeNull();
    // The page asks the session, and it does not guess.
    expect(code(join(SRC, "app/team/page.tsx"))).toContain("named={session.authToken !== undefined}");
  });
});

describe("the filters", () => {
  it("offer our staff, the names in the log, and the shared token", () => {
    expect(actorChoices(["b@x"], [{ actor: "a@y" }, { actor: "b@x" }, { actor: SHARED_TOKEN }], "")).toEqual(["a@y", "b@x", SHARED_TOKEN]);
    // The chosen name stays a choice when its rows are gone.
    expect(actorChoices([], [], "c@z")).toContain("c@z");
    expect(actorWords(SHARED_TOKEN)).toBe("Shared token");
  });
  it("send only what is set, under the names that the route lets through", () => {
    const none = { actor: "", action: "", org: "", target: "", when: { key: "", from: "", to: "" } } as const;
    expect(activityQuery(none, null, NOW)).toBe("/api/operator/activity");
    const all = { actor: "a+b@x", action: "key.issue", org: "acme", target: "model:v/x:free", when: { key: "custom", from: "2026-12-01", to: "2026-12-31" } } as const;
    const q = new URL(activityQuery(all, "c1", NOW), "http://x").searchParams;
    expect(Object.fromEntries(q)).toEqual({
      actor: "a+b@x",
      action: "key.issue",
      org_slug: "acme",
      target_kind: "model",
      target_id: "v/x:free",
      since: "2026-12-01T00:00:00+05:30",
      until: "2027-01-01T00:00:00+05:30",
      cursor: "c1",
    });
    // The allowlist of the route holds each name, or the filter does nothing.
    const route = code(join(SRC, "app/api/operator/activity/route.ts"));
    for (const name of q.keys()) expect(route, name).toContain(`"${name}"`);
    expect(new URL(activityQuery({ ...none, target: "tier" }, null, NOW), "http://x").search).toBe("?target_kind=tier");
  });
  it("cut the days in India", () => {
    // 20:00 UTC on the 27th is the 28th in India.
    const late = new Date("2026-12-27T20:00:00Z");
    const w = (key: "today" | "7d" | "30d") => whenWindow({ key, from: "", to: "" }, late).since;
    expect(w("today")).toBe("2026-12-28T00:00:00+05:30");
    expect(w("7d")).toBe("2026-12-22T00:00:00+05:30");
    expect(w("30d")).toBe("2026-11-29T00:00:00+05:30");
    expect(whenWindow({ key: "custom", from: "0002-12-01", to: "" }, late)).toEqual({ since: "", until: "" });
  });
  it("say when the first day is after the last day, and move no other day", () => {
    const w = { key: "custom", from: "2026-12-10", to: "2026-12-12" } as const;
    expect(datesCross(w)).toBe(false);
    expect(datesCross({ ...w, to: "2026-12-10" })).toBe(false);
    // The "1" of "15", on the way.
    expect(datesCross({ ...w, to: "2026-12-01" })).toBe(true);
    expect(datesCross({ ...w, to: "" })).toBe(false);
    expect(datesCross({ ...w, to: "0002-12-12" })).toBe(false);
    expect(datesCross({ ...w, key: "today", to: "2026-12-01" })).toBe(false);
    expect(code(join(SRC, "app/team/Activity.tsx"))).toContain("setWhen({ ...when, [end]: e.target.value })");
  });
  it("offer the targets of the rows, and the one that a stamp opened", () => {
    const rows = [
      { target_kind: "org", target_id: "0b6f2a11-aaaa", org_name: "Northwind" },
      { target_kind: "tier", target_id: "tier-fast", org_name: null },
      { target_kind: null, target_id: null, org_name: null },
      { target_kind: "new_kind", target_id: "x", org_name: null },
    ];
    const names = targetNames([{ slug: "tier-fast", label: "Quick", task: "chat" }], [{ id: "0b6f2a11-bbbb", name: "Kaveri" }, { name: "No id" }]);
    expect(targetChoices(rows, "tier:tier-old", names)).toEqual([
      { value: "org:0b6f2a11-aaaa", label: "Customer: Northwind" },
      { value: "tier:tier-old", label: "Tier: Old" },
      { value: "tier:tier-fast", label: "Tier: Quick" },
    ]);
    expect(targetChoices(rows, "org:0b6f2a11-aaaa", {})[0].label).toBe("Customer: Northwind");
    expect(targetChoices([], "tier", {})).toEqual([]);
    const one = (target: string) => targetChoices([], target, names)[0].label;
    expect(one("tier_rate:tier-fast/chat")).toBe("Tier price: Quick");
    expect(one("tier_rate:tier-fast/decide")).toBe("Tier price: Fast, decide");
    expect(one("org:0b6f2a11-bbbb")).toBe("Customer: Kaveri");
    expect(one("model:deepseek/deepseek-v4-pro")).toBe("Model: deepseek/deepseek-v4-pro");
    expect(one("provider_key:deepseek")).toBe("Vendor key: DeepSeek");
    const page = renderToStaticMarkup(createElement(Activity, { actions: [], staff: [], orgs: [], missing: [], named: true, start: "tier:tier-old" }));
    expect(page).toContain('<option value="tier:tier-old" selected="">');
  });
  it("say which list did not load, and nothing when all did", () => {
    const draw = (missing: string[]) =>
      renderToStaticMarkup(createElement(Activity, { actions: [], staff: [], orgs: [], missing, named: true })).replace(/<!-- -->/g, "");
    expect(draw(["staff", "customers"])).toContain("Filters not loaded: staff, customers");
    expect(draw([])).not.toContain("not loaded");
    const page = code(join(SRC, "app/team/page.tsx"));
    expect(page).toContain('staff === null && "staff"');
    expect(page).toContain('orgs === null && "customers"');
    expect(page).toContain("pick(JSON.parse(res.body) as never) : null");
  });
  it("a read that failed never says No acts", () => {
    expect(code(join(SRC, "app/team/Activity.tsx"))).toContain(
      'empty={rows?.length ? null : error || crossed ? "Not loaded" : rows === null ? "Loading" : "No acts"}',
    );
  });
  it("🔴 the cursor is never kept: a short miss would become a permanent one", () => {
    const src = code(join(SRC, "app/team/Activity.tsx"));
    expect(src).not.toMatch(/localStorage|sessionStorage|history\.|useSearchParams|useRouter|document\.cookie/);
  });
});
