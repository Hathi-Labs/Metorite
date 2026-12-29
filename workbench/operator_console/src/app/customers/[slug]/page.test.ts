/**
 * The WIRING of the customer page to the seat tiers (PLN-5b): the real page runs
 * over a fake Console, and the test reads what it hands to `People`.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const SESSION = `cc_sess_${"a".repeat(12)}_${"b".repeat(43)}`;
vi.mock("next/headers", () => ({
  cookies: async () => ({ get: (name: string) => (name === "operator_session" ? { value: SESSION } : undefined) }),
}));

import type { CustomerMoney } from "@/lib/money";
import People from "./People";
import CustomerDetailPage from "./page";
import CallsTab from "./Calls";
import Overview from "./Overview";
import Usage from "./Usage";

const seat = (plan_slug: string, purchased: number) => ({
  plan_slug, purchased, assigned: 1, available: purchased - 1, oversubscribed: false,
});
let paidBy: string | null = "manual";
const org = (slug: string, seats: object[]) => ({
  slug, name: slug, status: "active", subscription_status: "active", provider: paidBy,
  trial_ends_at: null, current_period_end: "2099-01-15", export_until: null, credit_balance: "0",
  mrr_paise: 500_000, live_keys: 0, seats,
});
const SUMMARY = {
  seats: [seat("core", 10), seat("pro", 5)],
  members: [{ email: "ana@kite.example", role: "member", status: "active", seats: ["pro"] }],
  tiers: [
    { plan_slug: "core", display_name: "Standard", rank: 1 },
    { plan_slug: "pro", display_name: "Pro", rank: 2 },
  ],
  tier_changes: [], tier_offers: [], credit_lots: [], credit_balance: "0",
};

let orgSeats: object[];
let asked: string[];
/** Another answer for the window before, when a test sets one. */
let useBefore: (() => Response) | null = null;
/** What the Console says to the read of the real use. */
let useActive: () => Response;
const USE = {
  windowDays: 30, people: 2, people7: 1, people30: 2, knownFrom: null,
  days: [{ day: "2026-12-28", people: 2 }], modules: [{ module: "crm", people: 2, calls: 9 }],
};
const ACTIVE = {
  windowDays: 30, tracking: "never", since: null, lastDay: null, unmeasuredDays: null, minutes: null,
  active: [1, 7, 30].map((days) => ({ days, people: null, before: null, unmeasured: null, atLeast: false })), days: [], modules: [], acts: [],
};
/** What the Console says to the Usage read. A throw is a lost answer. */
let usePeople: () => Response;
const CALLS = { orgSlug: "kite", windowDays: 30, tiers: [], models: [], calls: [], nextCursor: null };
let sayCalls: () => Response;
beforeEach(() => {
  sayCalls = () => new Response(JSON.stringify(CALLS));
  usePeople = () => new Response(JSON.stringify(USE));
  useActive = () => new Response(JSON.stringify(ACTIVE));
  orgSeats = SUMMARY.seats;
  paidBy = "manual";
  asked = [];
  vi.stubEnv("OPERATOR_IDENTITY_ENABLED", "true");
  vi.stubEnv("CUSTOMER_CONSOLE_URL", "http://console.test");
  vi.stubEnv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "shared-token");
  vi.stubGlobal("fetch", async (url: string) => {
    asked.push(url.replace("http://console.test", ""));
    const path = new URL(url).pathname;
    const say = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
    if (path === "/orgs") return say({ organizations: [org("other", []), org("kite", orgSeats)] });
    if (path === "/billing/catalog") return say({ plans: [] });
    if (path === "/billing/summary") return say(SUMMARY);
    if (path === "/admin/usage/orgs") {
      return say({ windowDays: 30, inrPerCredit: "1", usdToInr: "85", drawsSince: null, rows: [{
        slug: "kite", name: "kite", calls: 1, credits: "0", members: 1, costUsd: "0", balance: "0",
        paidCredits: "0", paidValueInr: "0", unpricedPaidCredits: "0", freeCredits: "0", unbackedCredits: "0",
        costedShare: "1", lastSeen: null }] });
    }
    if (path === "/admin/usage/people" && useBefore && asked.at(-1)!.includes("?from=")) return useBefore();
    if (path === "/admin/usage/active") return useActive();
    if (path === "/admin/usage/people" || path === "/admin/usage/status") return usePeople();
    if (path === "/admin/usage/calls") return sayCalls();
    return say({}, 404);
  });
});

type El = { type: unknown; props: Record<string, unknown> };
/** Every element that the page made. The components below it do not run. */
function elements(node: unknown): El[] {
  if (Array.isArray(node)) return node.flatMap(elements);
  if (!node || typeof node !== "object" || !("props" in node)) return [];
  const el = node as El;
  return [el, ...Object.values(el.props).flatMap(elements)];
}
const page = async (tab: string, more: Record<string, string> = {}) =>
  elements(await CustomerDetailPage({
    params: Promise.resolve({ slug: "kite" }), searchParams: Promise.resolve({ tab, ...more }),
  }));

describe("the customer page", () => {
  it("hands the seats, the tiers and the roster of the summary read to the People tab", async () => {
    const people = (await page("people")).find((e) => e.type === People)!;
    expect(asked).toContain("/billing/summary?org_slug=kite");
    expect(people.props).toMatchObject({
      slug: "kite",
      picture: { seats: SUMMARY.seats, members: SUMMARY.members, tiers: SUMMARY.tiers },
    });
  });
  it("says a price per seat only when one plan holds seats", async () => {
    const how = async () => {
      const shown = (await page("overview")).find((e) => e.props.money)!;
      return (shown.props.money as CustomerMoney).seats.how;
    };
    expect(await how()).toMatch(/^₹5,000 a month/);
    orgSeats = [seat("core", 10)];
    expect(await how()).toMatch(/^10 seats × ₹500 a month/);
  });
  it("🔴 an active customer with no payment on record earns no seat money", async () => {
    const money = async () =>
      ((await page("overview")).find((e) => e.props.money)!.props.money as CustomerMoney).charged.value;
    expect(await money()).toBe(5000);
    paidBy = null;
    expect(await money()).toBe(0);
  });
});

describe("the Usage tab", () => {
  const links = (els: El[]) =>
    (els.find((e) => Array.isArray(e.props.tabs))!.props.tabs as { label: string }[]).map((t) => t.label);
  const saying = (status: number, body: string) => () => new Response(body, { status });

  it("hands the counts of the chosen period to the tab", async () => {
    const els = await page("usage");
    expect(asked).toContain("/admin/usage/people?days=30&org_slug=kite");
    expect(links(els)).toEqual(["Overview", "Billing", "People", "Usage", "Calls"]);
    expect(els.find((e) => e.type === Usage)!.props.use).toEqual({
      value: { ...USE, before: { people: 2, perDay: 2, calls: 9 } }, error: null,
    });
    // The same read for the window before, of the same length.
    expect(asked.filter((a) => a.startsWith("/admin/usage/people?from="))).toHaveLength(1);
  });
  it("🔴 compares with nothing when the start date cuts the window before", async () => {
    const change = async (more = {}) =>
      ((await page("usage", more)).find((e) => e.type === Usage)!.props.use as { value: { before: unknown } }).value.before;
    useBefore = () => new Response(JSON.stringify({ ...USE, countsFrom: "2026-12-29" }));
    expect(await change()).toBeNull();
    // With the older records counted, both windows ask for them.
    useBefore = () => new Response(JSON.stringify({ ...USE, countsFrom: null }));
    expect(await change({ older: "1" })).toMatchObject({ people: 2 });
    expect(asked.filter((a) => a.startsWith("/admin/usage/people?") && a.includes("older=true"))).toHaveLength(2);
  });
  it.each([
    ["an error", saying(500, "{}")],
    ["a page of a proxy", saying(200, "<html>")],
    ["no answer", () => { throw new Error("reset"); }],
  ])("🔴 %s for the window before shows no change, and the counts stay", async (_n, answer) => {
    useBefore = answer;
    const els = await page("usage");
    useBefore = null;
    expect(els.find((e) => e.type === Usage)!.props.use).toEqual({ value: { ...USE, before: null }, error: null });
  });
  it("🔴 the real use and the AI use fail alone, and an older Console shows the AI use only", async () => {
    const tab = async (more = {}) => (await page("usage", more)).find((e) => e.type === Usage)!.props as { use: { error: unknown }; active: unknown };
    expect((await tab()).active).toEqual({ value: ACTIVE, error: null });
    expect(asked).toContain("/admin/usage/active?days=30&org_slug=kite");
    await tab({ older: "1" });
    expect(asked).toContain("/admin/usage/active?days=30&older=true&org_slug=kite");
    const log = vi.spyOn(console, "warn").mockImplementation(() => {});
    useActive = saying(500, "{}");
    expect(await tab()).toMatchObject({ use: { error: null }, active: { value: null, error: "The Console answered 500." } });
    // The page has no status code, so the log says it, with no customer in it.
    expect(log.mock.calls).toEqual([['operator.usage_read_failed read=active why="The Console answered 500."']]);
    useActive = () => { throw new Error("reset"); };
    expect(await tab()).toMatchObject({ use: { error: null }, active: { value: null, error: "The Console did not answer." } });
    useActive = saying(404, '{"detail":"Not Found"}');
    expect((await tab()).active).toBeNull();
    useActive = () => new Response(JSON.stringify(ACTIVE));
    usePeople = saying(500, "{}");
    expect(await tab()).toMatchObject({ use: { value: null }, active: { error: null } });
    log.mockRestore();
  });
  it("🔴 another tab asks for the status only, and never for the counts", async () => {
    for (const tab of ["overview", "billing", "people"]) {
      asked = [];
      expect(links(await page(tab))).toContain("Usage");
      expect(asked.filter((a) => /usage\/(people|status)/.test(a))).toEqual(["/admin/usage/status"]);
      usePeople = saying(404, '{"detail":"usage_off"}');
      expect(links(await page(tab))).not.toContain("Usage");
      usePeople = saying(500, "{}");
      expect(links(await page(tab))).toContain("Usage");
      usePeople = saying(200, '{"on":true}');
    }
  });
  it.each([
    ["off", saying(404, '{"detail":"usage_off"}')],
    ["from before the route", saying(404, '{"detail":"Not Found"}')],
  ])("🔴 a Console that is %s gives no tab, and its address opens the overview", async (_n, answer) => {
    usePeople = answer;
    const els = await page("usage");
    expect(links(els)).toEqual(["Overview", "Billing", "People", "Calls"]);
    expect(els.some((e) => e.type === Usage)).toBe(false);
    expect(els.some((e) => e.type === Overview)).toBe(true);
  });
  it.each([
    ["an error", saying(500, "{}"), "The Console answered 500."],
    ["a page of a proxy", saying(200, "<html>"), "The answer was not readable."],
    ["a missing count", saying(200, '{"people":2}'), "This Console does not report it."],
    ["no answer", () => { throw new Error("reset"); }, "The Console did not answer."],
  ])("🔴 %s keeps the tab and says so, and the rest of the page stays", async (_n, answer, error) => {
    usePeople = answer;
    const els = await page("usage");
    expect(links(els)).toContain("Usage");
    expect(els.find((e) => e.type === Usage)!.props.use).toEqual({ value: null, error });
  });
});

describe("the Calls tab", () => {
  const tab = (els: El[]) => els.find((e) => e.type === CallsTab);
  it("🔴 reads the calls only while it is open, with the filter of the address", async () => {
    for (const t of ["overview", "billing", "people", "usage"]) await page(t);
    expect(asked.filter((a) => a.includes("/usage/calls"))).toEqual([]);
    const els = elements(await CustomerDetailPage({
      params: Promise.resolve({ slug: "kite" }),
      searchParams: Promise.resolve({ tab: "calls", range: "7d", tier: "tier-fast", cursor: "abc" }),
    }));
    expect(asked).toContain("/admin/usage/calls?days=7&tier=tier-fast&cursor=abc&org_slug=kite");
    expect(tab(els)!.props.got).toEqual({ value: CALLS, error: null });
  });
  it.each([
    ["an old Console", () => new Response('{"detail":"Not Found"}', { status: 404 }), "The Console answered 404."],
    ["no answer", () => { throw new Error("reset"); }, "The Console did not answer."],
    ["a wrong shape", () => new Response('{"calls":{}}'), "This Console does not report it."],
  ])("🔴 %s says so, and the rest of the page stays", async (_n, answer, error) => {
    sayCalls = answer;
    expect(tab(await page("calls"))!.props.got).toEqual({ value: null, error });
  });
});
