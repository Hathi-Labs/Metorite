/**
 * The Money page, DRAWN: the real page runs over a fake Console, and the test
 * reads the words of the HTML.
 *
 * 🔴 `fleet.test.ts` proves each rule. It cannot see that a page stopped
 * drawing the answer, and a fact that nobody draws is a fact that is lost.
 */
import { createElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const SESSION = `cc_sess_${"a".repeat(12)}_${"b".repeat(43)}`;
vi.mock("next/headers", () => ({
  cookies: async () => ({ get: (name: string) => (name === "operator_session" ? { value: SESSION } : undefined) }),
}));
vi.mock("next/navigation", () => ({
  redirect: (to: string) => {
    throw new Error(`redirect ${to}`);
  },
  useRouter: () => ({ push() {}, refresh() {} }),
}));
// The shell reads the session again, and a static render cannot wait for it.
vi.mock("../ui/Page", () => ({
  default: ({ note, children }: { note?: string; children: ReactNode }) => createElement("main", null, note, children),
  Unconfigured: () => null,
}));

import MoneyPage from "./page";

const org = (slug: string) => ({
  slug, name: slug.toUpperCase(), status: "active", subscription_status: "active", provider: "manual",
  trial_ends_at: null, current_period_end: null, export_until: null, credit_balance: "40",
  mrr_paise: 0, live_keys: 0, seats: [],
});
const usage = (slug: string, over: object = {}) => ({
  slug, name: slug, calls: 10, credits: "100", members: 1, costUsd: "1", balance: "500", lastSeen: null,
  marginRatio: null, runwayDays: 90, silent: false, refusals: 0, unbilledCalls: 0, unbilledTokens: 0,
  paidCredits: "100", paidValueInr: "100", unpricedPaidCredits: "0", freeCredits: "0", unbackedCredits: "0",
  costedShare: "1", creditsLast7Days: "70", ...over,
});

let orgs: string[];
let view: Record<string, unknown>;
let spend: object[];
beforeEach(() => {
  orgs = ["clean"];
  view = { windowDays: 30, inrPerCredit: "1", usdToInr: "85", drawsSince: null, rows: [usage("clean")] };
  spend = [];
  vi.stubEnv("OPERATOR_IDENTITY_ENABLED", "true");
  vi.stubEnv("CUSTOMER_CONSOLE_URL", "http://console.test");
  vi.stubEnv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "shared-token");
  vi.stubGlobal("fetch", async (url: string) => {
    const path = new URL(url).pathname;
    const say = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
    if (path === "/orgs") return say({ organizations: orgs.map(org) });
    if (path === "/admin/usage/orgs") return say(view);
    if (path === "/admin/usage/daily") return say({ days: [], spikes: [] });
    if (path === "/providers/spend") return say({ days: 30, providers: spend });
    return say({}, 404);
  });
});

/** The words that a person sees. A tip is an attribute, so it is not one. */
const words = (html: string) => html.replace(/<[^>]*>/g, "|").replace(/\|+/g, "|");
async function draw(params: Record<string, string> = {}) {
  const html = renderToStaticMarkup(await MoneyPage({ searchParams: Promise.resolve(params) }));
  /** The visible words of the one table row that holds `name`. */
  const row = (name: string) => words(html.match(/<tr[^>]*>[^]*?<\/tr>/g)!.find((r) => r.includes(`>${name}<`))!);
  return { html, row, above: words(html.slice(0, html.indexOf("<table"))) };
}

describe("the facts line under the four figures", () => {
  it("🔴 draws each fact of the fleet", async () => {
    orgs = ["clean", "owes", "loses", "quiet", "gone"];
    view = {
      ...view,
      unbilledOrgs: 1, unbilledCallsTotal: 12, unbilledTokensTotal: 40, silentSlugs: ["quiet"],
      rows: [
        usage("clean"),
        usage("owes", { balance: "-120" }),
        usage("loses", { costUsd: "10", costedShare: "0.5" }),
        usage("quiet", { credits: "200", freeCredits: "100" }),
      ],
    };
    const { above } = await draw();
    for (const fact of [
      "12 calls not billed", "₹120 owed", "1 losing money", "1 silent", "1 customer left out", "Profit is an estimate", "given away",
    ])
      expect(above).toContain(fact);
  });

  it("draws none of them when there is nothing to say", async () => {
    const { above } = await draw();
    expect(above).not.toMatch(/not billed|owed|losing|silent|left out|estimate|given away/);
  });

  it("says the rupees for a dollar on the AI cost", async () => {
    expect((await draw()).html).toContain("What the AI vendors billed us at ₹85 per $");
  });
});

describe("the row of a customer", () => {
  it("🔴 draws Blocked, not billed, Silent and Estimate as words", async () => {
    orgs = ["clean", "a", "b", "c", "d"];
    view.rows = [
      usage("clean"),
      usage("a", { calls: 0, refusals: 4 }),
      usage("b", { unbilledCalls: 3 }),
      usage("c", { silent: true }),
      usage("d", { costedShare: "0.5" }),
    ];
    const { row } = await draw();
    expect(row("A")).toContain("|Blocked|");
    expect(row("B")).toContain("|3 not billed|");
    expect(row("C")).toContain("|Silent|");
    expect(row("D")).toContain("|Estimate|");
    expect(row("CLEAN")).not.toMatch(/Blocked|billed|Silent|Estimate/);
  });

  it("🔴 a customer outside the usage read is Not known, and never ₹0", async () => {
    orgs = ["clean", "gone"];
    const { row } = await draw();
    expect(row("GONE")).toContain("|Not known|");
    expect(row("GONE")).not.toContain("₹");
    // It still has its credits, from the customer list.
    expect(row("GONE")).toContain("|40|");
  });
});

describe("the row of a vendor", () => {
  it("🔴 a cost of zero is Not known, and a vendor that states none says None", async () => {
    spend = [
      { provider: "groq", calls: 96, measured_calls: 0, cost_usd: "0", measured_usd: "0" },
      { provider: "deepseek", calls: 10, measured_calls: 0, cost_usd: "9.42", measured_usd: "0" },
    ];
    const { row, html } = await draw({ by: "vendor" });
    expect(row("Groq")).toContain("|Not known|");
    expect(row("Groq")).not.toContain("$");
    expect(row("DeepSeek")).toContain("|$9.42|None|$9.42|");
    expect(words(html)).toContain("1 not known");
  });
});
