/**
 * What the customer page says when a read fails, and the facts that it must
 * keep. The real page runs over a fake Console, and the real parts draw it.
 */
import { createElement as h, type ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("react", async (real) => ({ ...(await real<object>()), ...(await import("@/lib/draw.testkit")).hooks }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh() {}, push() {} }), redirect: (to: string) => { throw new Error(to); } }));
const SESSION = `cc_sess_${"a".repeat(12)}_${"b".repeat(43)}`;
vi.mock("next/headers", () => ({
  cookies: async () => ({ get: (name: string) => (name === "operator_session" ? { value: SESSION } : undefined) }),
}));

import { flat, mount, words } from "@/lib/draw.testkit";
import { Facts, Notice, PageHead } from "../../ui/Layout";
import { AccountDanger } from "./HeadActs";
import Overview from "./Overview";
import People from "./People";
import CustomerPage from "./page";

const ORG = {
  slug: "kite", name: "Kite", status: "active", subscription_status: "active", provider: "manual",
  trial_ends_at: null as string | null, current_period_end: "2031-01-15T00:00:00Z", export_until: null, credit_balance: "500",
  mrr_paise: 500_000, live_keys: 0, seats: [{ plan_slug: "core", purchased: 9, assigned: 2, available: 7, oversubscribed: false }],
};
const USE = {
  slug: "kite", name: "Kite", calls: 1234, credits: "2000", members: 1, costUsd: "2", balance: "500", lastSeen: null, marginRatio: null,
  runwayDays: 5, silent: false, refusals: 0, unbilledCalls: 0, unbilledTokens: 0, paidCredits: "2000", paidValueInr: "2000",
  unpricedPaidCredits: "0", freeCredits: "0", unbackedCredits: "0", costedShare: "0.5", creditsLast7Days: "700",
};
const usage = (rows: object[]) => ({ windowDays: 30, inrPerCredit: "1", usdToInr: "85", drawsSince: null, rows });
const MEMBERS = [{ email: "ana.rao@kite.example", role: "owner", status: "active", seats: ["core"] }];
const ACT = (actor: string) => ({ id: actor, actor, action: "org.lifecycle", created_at: "2026-12-27T08:30:00Z" });

/** The answer of each path: a body for 200, or a status, or raw text. */
let answers: Record<string, unknown>;
beforeEach(() => {
  answers = {
    "/orgs": { organizations: [ORG] },
    "/billing/catalog": { plans: [{ slug: "core", name: "Core", kind: "core", price_paise: 1, sort_order: 1 }] },
    "/billing/summary": { seats: ORG.seats, members: MEMBERS, tiers: [], credit_lots: [] },
    "/admin/usage/orgs": usage([USE]),
    "/admin/usage/daily": { days: [{ day: "2026-12-27", calls: 3, credits: "9" }] },
    "/activity": { activity: [ACT("asha@staff.example"), ACT("ana.rao@kite.example"), ACT("left@kite.example")] },
    "/operators": { operators: [{ email: "asha@staff.example" }] },
  };
  vi.stubEnv("OPERATOR_IDENTITY_ENABLED", "true");
  vi.stubEnv("CUSTOMER_CONSOLE_URL", "http://console.test");
  vi.stubEnv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "shared-token");
  vi.stubGlobal("document", { activeElement: null, body: null });
  vi.stubGlobal("fetch", async (url: string) => {
    const a = answers[new URL(url).pathname] ?? 404;
    if (a === "lost") throw new Error("reset");
    if (typeof a === "number") return new Response("{}", { status: a });
    return new Response(typeof a === "string" ? a : JSON.stringify(a), { status: 200 });
  });
});

type El = { type: unknown; props: Record<string, unknown> };
function elements(node: unknown): El[] {
  if (Array.isArray(node)) return node.flatMap(elements);
  if (!node || typeof node !== "object" || !("props" in node)) return [];
  const el = node as El;
  return [el, ...Object.values(el.props).flatMap(elements)];
}
/** Draw one part of the page: a component, or the name of one that the page keeps. */
async function part(type: unknown, tab = "overview", slug = "kite") {
  const page = await CustomerPage({ params: Promise.resolve({ slug }), searchParams: Promise.resolve({ tab }) });
  const el = elements(page).find((e) => e.type === type || (typeof e.type === "function" && e.type.name === type));
  if (!el) throw new Error("The page has no such part");
  return mount(() => h(el.type as never, el.props as never) as ReactNode);
}
type Screen = Awaited<ReturnType<typeof part>>;
const card = (p: Screen, title: string) =>
  words(p.all().find((d) => d.type === "section" && words(d.kids).startsWith(title))?.kids ?? []);
const tips = (p: Screen) => p.all().map((d) => d.props["data-tip"]).filter(Boolean);

describe("a read that fails", () => {
  it.each([["a page of a proxy", "<html>"], ["another shape", {}], ["null", "null"], ["no list", { organizations: 5 }]])(
    "🔴 the list of customers is %s: the page says so and stands", async (_, body) => {
      answers["/orgs"] = body;
      expect((await part(Notice)).text()).toMatch(/not readable|does not report/);
    });
  it.each([["a page of a proxy", "<html>"], ["another shape", {}]])(
    "🔴 the price list is %s: the Billing tab says so and stands", async (_, body) => {
      answers["/billing/catalog"] = body;
      expect((await part("Billing", "billing")).text()).toContain("The price list is not readable.");
    });
  it.each([["refused", 500], ["not readable", "<html>"], ["another shape", {}]])(
    "🔴 the daily use is %s: it is not known, and never none", async (_, body) => {
      answers["/admin/usage/daily"] = body;
      answers["/admin/usage/orgs"] = usage([]);
      const p = await part(Overview);
      expect(card(p, "Credits per day")).toContain("Not known");
      expect(card(p, "Money")).toContain("Not known");
      expect(card(p, "Money")).not.toContain("No AI use");
    });
  it("an empty daily use is none, and that is known", async () => {
    answers["/admin/usage/daily"] = { days: [] };
    answers["/admin/usage/orgs"] = usage([]);
    expect(card(await part(Overview), "Money")).toContain("No AI use");
  });
});

describe("the danger zone", () => {
  it("🔴 is the last part of the overview, once, and no other tab or head holds it", async () => {
    answers["/operators/session"] = { method: "breakglass" };
    const parts = async (tab: string) =>
      elements(await CustomerPage({ params: Promise.resolve({ slug: "kite" }), searchParams: Promise.resolve({ tab }) }));
    const all = await parts("overview");
    expect(all.filter((e) => e.type === AccountDanger)).toHaveLength(1);
    expect(all.at(-1)!.type).toBe(AccountDanger);
    for (const tab of ["billing", "people"]) expect((await parts(tab)).some((e) => e.type === AccountDanger)).toBe(false);
    const inHead = elements(all.find((e) => e.type === PageHead)!.props.children);
    expect(inHead.filter((e) => typeof e.type === "function").map((e) => (e.type as { name: string }).name)).toEqual(
      ["RenameAct", "Status", "HeadActs"]);
    // Only a part of the console may be a control there: no bare button.
    expect(inHead.filter((e) => typeof e.type === "string").map((e) => e.type)).toEqual(["span", "span"]);
  });
  const AS = (role: string) => ({ method: "session", actor: "asha@staff.example", role });
  it("🔴 follows the role that the Console gives, on the page and in a person", async () => {
    for (const [role, zone] of [["viewer", false], ["admin", true]] as const) {
      answers["/operators/session"] = AS(role);
      expect((await part("AccountDanger")).has("Suspend"), role).toBe(zone);
      const p = await part(People, "people");
      await p.press("ana.rao@kite.example");
      expect(p.has("Remove, ana.rao@kite.example"), role).toBe(zone);
    }
  });
  it.each([["refused", 500], ["not readable", "<html>"], ["another shape", {}], ["lost", "lost"]])(
    "🔴 a role read that is %s hides the acts and says so, and the page stands", async (_, body) => {
      answers["/operators/session"] = body;
      expect((await part("AccountDanger")).has("Suspend")).toBe(false);
      expect((await part(Notice)).text()).toContain("Your role is not known.");
      expect((await part(Overview)).text()).toContain("Money");
    });
});

describe("the activity of our staff", () => {
  it("🔴 never holds an act of the customer's own admin", async () => {
    const text = card(await part(Overview), "Activity");
    expect(text).toContain("asha@staff.example");
    expect(text).not.toContain("kite.example");
  });
  it.each(["/billing/summary", "/operators", "/activity"])("🔴 is not known when %s fails", async (path) => {
    answers[path] = 500;
    const text = card(await part(Overview), "Activity");
    expect(text).toContain("Not known");
    expect(text).not.toContain("example");
  });
});

describe("the facts", () => {
  it("🔴 the Money card counts the calls and the credits of the period", async () => {
    const text = card(await part(Overview), "Money");
    expect(text).toContain("AI calls1,234");
    expect(text).toContain("Credits used2,000");
  });
  it("🔴 an estimate says why, on the card and in the head", async () => {
    for (const t of [Overview, Facts]) expect(tips(await part(t))).toContain("No cost on some calls");
  });
  it("🔴 the credits say what a day uses", async () => {
    expect(tips(await part(Facts))).toContain("Uses 100 a day, over 7 days");
  });
  it.each([
    ["Below zero, still served", { balance: "-5" }],
    ["Blocked at zero", { balance: "0", calls: 0, refusals: 2 }],
    ["No AI use lately", { silent: true }],
  ])("🔴 the head says: %s", async (text, over) => {
    answers["/admin/usage/orgs"] = usage([{ ...USE, ...over }]);
    expect((await part(Facts)).text()).toContain(text);
  });
  it("🔴 the head names both dates of a trial with a paid period", async () => {
    answers["/orgs"] = { organizations: [{ ...ORG, status: "trial", trial_ends_at: "2031-01-02T00:00:00Z" }] };
    expect((await part(Facts)).text()).toMatch(/Ends2 Jan.*paid to 15 Jan/);
  });
  it("🔴 the seats of a deleted customer can change, and of a purged one not", async () => {
    const pencil = async (over: object) => {
      answers["/orgs"] = { organizations: [{ ...ORG, ...over }] };
      return (await part(Facts, "overview", { ...ORG, ...over }.slug)).has("Change the seats");
    };
    expect(await pencil({ status: "deleted" })).toBe(true);
    expect(await pencil({ status: "deleted", slug: "kite-purged-0a1b2c" })).toBe(false);
  });
  it("an address breaks after the @ or at a dot only", async () => {
    const p = await part(Overview);
    const mail = p.all().find((d) => String(d.props.className).includes("email"))!;
    expect(mail.kids.map((k) => (typeof k === "string" ? k : `<${k.type}>`)).join("")).toBe("ana<wbr>.rao@<wbr>kite<wbr>.example");
    expect(flat([mail]).filter((d) => d.type === "wbr")).toHaveLength(3);
  });
  it("🔴 an empty roster is an answer, so our acts show. A missing one is not", async () => {
    answers["/billing/summary"] = { seats: ORG.seats, members: [] };
    expect(card(await part(Overview), "Activity")).not.toContain("Not known");
    for (const members of [undefined, [{ email: 7 }]]) {
      answers["/billing/summary"] = { seats: ORG.seats, members };
      expect(card(await part(Overview), "Activity")).toContain("Not known");
    }
  });
  it("🔴 paid seats with an empty roster have no person", async () => {
    answers["/billing/summary"] = { seats: ORG.seats, members: [] };
    expect((await part(People, "people")).text()).toContain("2 seats have no person");
  });
});
