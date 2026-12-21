/**
 * AH-5 fence: the rules of the CRM Home (`navigation_shell.md` §4.6.9a) and
 * the deal filters of its links.
 *
 * - Each tile links to the list of exactly its set: the deal list takes
 *   `state`, `close_*` and `closed_*` from the URL and sends each one, over
 *   every pipeline, as the read counts it.
 * - The header and a pipeline tile name two different open rules.
 * - A hidden part (Mirror mode, an overlaid slot) draws no tile and no row,
 *   never a zero.
 * - Money never adds two currencies.
 * - The CRM's names of its records apply.
 *
 * Mutations, each turns a case red:
 *   - drop `state` from `listQuery` -> "the deal list sends the filters of the link".
 *   - send the remembered pipeline with a Home filter -> "covers every pipeline".
 *   - draw the won tile when `won_this_month` is null -> "Mirror mode hides".
 *   - label the tile with `open_deals_types` -> "two open rules".
 *   - test `hasLinked` in `screenDirtyState`, or in the save and update of
 *     `useViewActions` -> "offers no Save view".
 *   - test `hasLinked` in `countTargets` -> "shows no view counts".
 *   - drop `hasHomeFilter` from `isFiltered` -> "reads as filtered".
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { exportQuery, listQuery } from "./filters";
import { pruneFilters } from "./filterBar";
import { activeFilterChips, anyFilter, removeFilter } from "./filterFields";
import { clearFilters, captureFilters, isFiltered, screenDirtyState, type SavedView } from "./savedViews";
import {
  CRM_HOME_HREF,
  HOME_OFF,
  closingHref,
  crmHomeKey,
  homeNumbers,
  homeSentence,
  isEmptyCrm,
  isHomeOff,
  monthEnd,
  moneyWords,
  needsRows,
  pipelineHref,
  placeTiles,
  placesFilledLines,
  recentEmpty,
  recentRows,
  recordHref,
  wonHref,
  type CrmHomeBody,
  type HomeWords,
} from "./crmHome";
import { DEFAULT_VIEW, listOnly, parseView, selectLayout, selectTab, serializeView } from "./urlState";
import { countTargets, type CountContext } from "./viewCounts";

const words: HomeWords = {
  money: (amount, currency = "INR") => `${currency === "INR" ? "₹" : `${currency} `}${amount}`,
  labels: null,
};

function body(over: Partial<CrmHomeBody> = {}): CrmHomeBody {
  return {
    mode: "native",
    hidden: [],
    overlays: {},
    zone: "Asia/Kolkata",
    crm_zone: "Asia/Kolkata",
    today: "2026-12-05",
    crm_today: "2026-12-05",
    month_start: "2026-12-01",
    header: { open_deals: 18, open_deals_types: ["open", "ongoing"], pipelines: 2 },
    numbers: {
      open: { count: 18, currency: "INR", amount: 4200, weighted: 1500, others: [{ currency: "USD", amount: 70, weighted: 30 }] },
      closing_this_month: { count: 6, currency: "INR", amount: 900, others: [] },
      won_this_month: { count: 3, currency: "INR", amount: 400, others: [], closed_without_date: 1 },
      my_overdue_followups: 4,
    },
    places: {
      pipelines: [
        {
          id: "p1", name: "Sales", is_default: true, scoped: true, open_count: 20, currency: "INR", amount: 4500, others: [],
          stages: [
            { status_id: "s1", name: "Qualify", type: "open", count: 12 },
            { status_id: "s2", name: "Paused", type: "on_hold", count: 2 },
            { status_id: "s3", name: "Won", type: "won", count: 5 },
          ],
        },
        { id: "p2", name: "Partners", is_default: false, scoped: true, open_count: 0, currency: "INR", amount: 0, others: [], stages: [] },
      ],
      pipelines_total: 2,
      open_count_excludes: ["won", "lost"],
      leads: 11,
      contacts: 1,
      companies: 9,
    },
    needs_me: {
      overdue_deals: [{ kind: "deal", record_id: "d1", name: "Pump order", stage: "Qualify", at: "2026-11-01T00:00:00Z", limit_days: 14 }],
      close_passed_deals: [
        { kind: "deal", record_id: "d1", name: "Pump order", stage: "Qualify", at: "2026-11-30" },
        { kind: "deal", record_id: "d2", name: "", stage: null, at: "2026-12-02" },
      ],
      due_today: [{ kind: "contact", record_id: "c1", name: "Ana", subject: "Call back" }],
      new_leads: [{ kind: "lead", record_id: "l1", name: "Ravi", at: "2026-12-04T10:00:00Z" }],
      more: { overdue_deals: false, close_passed_deals: false, due_today: false, new_leads: false },
    },
    recent: {
      items: [
        { kind: "won", record_id: "d3", name: "Valve", from: "Proposal", to: "Won", at: "2026-12-05T08:00:00Z" },
        { kind: "stage_move", record_id: "d4", name: "Tank", from: "Qualify", to: "Proposal", at: "2026-12-04T08:00:00Z" },
        { kind: "lead", record_id: "l1", name: "Ravi", at: "2026-12-04T10:00:00Z" },
      ],
      more: false,
    },
    ...over,
  };
}

describe("the deal list takes the filters of a Home link (AH-4 repair)", () => {
  const link = closingHref(body());
  const view = parseView(link.split("?")[1]);

  it("Closing this month opens the open deals of the month, as a list", () => {
    expect(link.startsWith("/crm?tab=deals&")).toBe(true);
    expect(view.tab).toBe("deals");
    expect(view.layout).toBe("list");
    expect(view.state).toBe("open");
    expect(view.ranges).toEqual({ close_from: "2026-12-01", close_to: "2026-12-31" });
  });

  it("Won this month opens the won deals from the month start to today in the CRM zone", () => {
    const won = parseView(wonHref(body())!.split("?")[1]);
    expect(won.state).toBe("won");
    expect(won.closed).toEqual({ closed_from: "2026-12-01", closed_to: "2026-12-05" });
    expect(won.layout).toBe("list");
    // A gateway with no `crm_today` gives no link, never a link to another set.
    expect(wonHref({ month_start: "2026-12-01" })).toBeNull();
  });

  it("the deal list sends the filters of the link, and the export sends the same", () => {
    const won = parseView(wonHref(body())!.split("?")[1]);
    const q = listQuery("deals", won);
    expect(q).toMatchObject({ state: "won", closed_from: "2026-12-01", closed_to: "2026-12-05" });
    expect(exportQuery("deals", won)).toMatchObject({ state: "won", closed_from: "2026-12-01", closed_to: "2026-12-05" });
    expect(listQuery("deals", view)).toMatchObject({ state: "open", close_from: "2026-12-01", close_to: "2026-12-31" });
  });

  it("covers every pipeline, as the tile does: the remembered pipeline does not narrow it", () => {
    expect(listOnly(view)).toBe(true);
    expect(listQuery("deals", { ...view, pipelineId: "p1" }).pipeline_id).toBeUndefined();
    // Without a Home filter, the pipeline narrows the list as before.
    expect(listQuery("deals", { ...view, state: null, ranges: {}, pipelineId: "p1" }).pipeline_id).toBe("p1");
  });

  it("no other list takes them, and a tab change drops them", () => {
    const leads = parseView("tab=leads&state=open&closed_from=2026-12-01");
    expect(leads.state).toBeNull();
    expect(leads.closed).toEqual({});
    expect(listQuery("leads", { ...view, tab: "leads" }).state).toBeUndefined();
    const moved = selectTab(view, "contacts");
    expect(moved.state).toBeNull();
    expect(moved.closed).toEqual({});
  });

  it("a bad value parses as none, and the URL round trip keeps a good one", () => {
    expect(parseView("tab=deals&state=maybe&closed_from=12/1/2026").state).toBeNull();
    expect(parseView("tab=deals&closed_from=12/1/2026").closed).toEqual({});
    const won = parseView(wonHref(body())!.split("?")[1]);
    expect(parseView(serializeView(won))).toMatchObject({ state: "won", closed: won.closed, layout: "list" });
  });

  it("the board is refused while a Home filter is in force", () => {
    expect(selectLayout(view, "board")).toBe(view);
  });

  it("each filter shows as a fixed chip that the member can remove, and Clear drops them", () => {
    const won = parseView(wonHref(body())!.split("?")[1]);
    const chips = activeFilterChips(won, [], 2026);
    expect(chips.map((c) => c.label)).toEqual(["Won", "Closed: 1 Dec–5 Dec"]);
    expect(chips.every((c) => c.fixed)).toBe(true);
    expect(activeFilterChips(view, [], 2026)[0].label).toBe("Not won or lost");
    expect(anyFilter(won)).toBe(true);
    expect(removeFilter(won, chips[0].id).state).toBeNull();
    expect(removeFilter(won, chips[1].id).closed).toEqual({});
    expect(clearFilters(won)).toMatchObject({ state: null, closed: {} });
  });

  it("a saved view never stores them: the gateway refuses them (views.FILTER_KEYS)", () => {
    const won = parseView(wonHref(body())!.split("?")[1]);
    const stored = captureFilters(won);
    expect(stored).not.toHaveProperty("state");
    expect(stored).not.toHaveProperty("closed_from");
  });

  it("Mirror mode drops a closed range before the fetch: the gateway refuses it (closed_range_mirror)", () => {
    const won = parseView(wonHref(body())!.split("?")[1]);
    const pruned = pruneFilters(won, [], true);
    expect(pruned.removed).toContain("Closed");
    expect(pruned.view.closed).toEqual({});
    expect(pruned.view.state).toBe("won");
    expect(pruneFilters(won, [], false).view).toBe(won);
  });
});

describe("where each part goes", () => {
  it("the month end of a month start", () => {
    expect(monthEnd("2026-02-01")).toBe("2026-02-28");
    expect(monthEnd("2028-02-01")).toBe("2028-02-29");
    expect(monthEnd("2026-12-01")).toBe("2026-12-31");
  });

  it("a pipeline tile opens the board of its pipeline, and a whole-board tile opens the board", () => {
    expect(parseView(pipelineHref({ id: "p1", scoped: true }).split("?")[1])).toMatchObject({ tab: "deals", layout: "board", pipelineId: "p1" });
    const whole = pipelineHref({ id: null, scoped: false });
    expect(whole).toBe("/crm?tab=deals");
  });

  it("a record opens over its list, and a follow-up opens on the Timeline", () => {
    expect(recordHref("deal", "d1")).toBe("/crm?tab=deals&deal=d1");
    expect(recordHref("organization", "o1")).toBe("/crm?tab=organizations&organization=o1");
    expect(recordHref("contact", "c1", true)).toBe("/crm?tab=contacts&contact=c1&rtab=timeline");
  });

  it("the cache key holds the member and the organization, and starts with crm:", () => {
    expect(crmHomeKey("ana@x.test|org-1")).toBe("crm:home:ana@x.test|org-1");
    expect(crmHomeKey(null)).toBeNull();
    expect(CRM_HOME_HREF).toBe("/crm/home");
  });

  it("the off answer is told apart from a body", () => {
    expect(isHomeOff(HOME_OFF)).toBe(true);
    expect(isHomeOff(body())).toBe(false);
    expect(isHomeOff(undefined)).toBe(false);
  });
});

describe("the figures (§4.6.3 rule 1)", () => {
  it("money never adds two currencies", () => {
    expect(moneyWords(words, { currency: "INR", amount: 4200, others: [{ currency: "USD", amount: 70 }] })).toBe("₹4200 + USD 70");
  });

  it("the header names the rule of its count, and the tile names its own", () => {
    expect(homeSentence(body(), words)).toBe("₹4200 + USD 70 in 18 open or ongoing deals. 6 close this month.");
    const sales = placeTiles(body(), words)[0];
    expect(sales.line).toBe("20 not won or lost · ₹4500");
    expect(sales.line).not.toContain("ongoing");
  });

  it("CRX 9c: the sentence says the target, the four tiles stay, and no key says nothing", () => {
    const line = {
      id: "t1", owner_email: null, pipeline_id: null, currency: "INR", amount: 500,
      won_amount: 310, won_deals: 2, percent: 62, apart: [],
    };
    const targets = { month_start: "2026-12-01", quarter_start: "2026-10-01", month: [line], quarter: [] };
    expect(homeNumbers(body({ targets }), words).map((t) => t.key)).toEqual(["open", "closing", "won", "followups"]);
    expect(homeSentence(body({ targets }), words)).toBe(
      `${homeSentence(body(), words)} 62% of target, ₹310 of ₹500, this month.`,
    );
    const none = homeSentence(body({ targets: { ...targets, month: [] } }), words);
    expect(none.endsWith("No target this month.")).toBe(true);
    expect(homeSentence(body(), words)).not.toContain("target");
    // S3: a win in another currency adds nothing to the percent, and the sentence says it.
    const usd = { ...line, apart: [{ currency: "USD", amount: 40, deals: 1 }] };
    const apart = homeSentence(body({ targets: { ...targets, month: [usd] } }), words);
    expect(apart.endsWith("62% of target, ₹310 of ₹500, this month. Also won USD 40, not counted.")).toBe(true);
  });

  it("the four tiles, each with the list of its set", () => {
    const tiles = homeNumbers(body(), words);
    expect(tiles.map((t) => t.key)).toEqual(["open", "closing", "won", "followups"]);
    expect(tiles[0]).toMatchObject({ value: "₹1500 + USD 30", unit: "of ₹4200 + USD 70", href: "/crm?tab=reports" });
    expect(tiles[1]).toMatchObject({ value: 6, href: closingHref(body()) });
    expect(tiles[2]).toMatchObject({ value: 3, href: wonHref(body()) });
    expect(tiles[3]).toMatchObject({ value: 4, href: "/" });
  });

  it("Mirror mode hides won this month, the stage moves and my overdue deals, and shows no zero", () => {
    const mirror = body({
      mode: "mirror",
      hidden: ["numbers.won_this_month", "needs_me.overdue_deals", "recent.stage_moves", "recent.won_lost"],
      numbers: { ...body().numbers, won_this_month: null },
      needs_me: { ...body().needs_me, overdue_deals: null },
      recent: { items: [], more: false },
    });
    expect(homeNumbers(mirror, words).map((t) => t.key)).toEqual(["open", "closing", "followups"]);
    expect(needsRows(mirror, words).some((r) => r.key.startsWith("overdue:"))).toBe(false);
    expect(recentEmpty(mirror, null).message).toBe("No new leads in the last 7 days.");
    expect(recentEmpty(body(), null).message).toBe("Nothing changed in the last 7 days.");
  });

  it("an overlaid deal slot draws no deal figure and no pipeline tile", () => {
    const overlaid = body({
      hidden: ["header.open_deals", "header.pipelines", "numbers.open", "numbers.closing_this_month", "numbers.won_this_month", "places.pipelines", "places.pipelines_total", "needs_me.overdue_deals", "needs_me.close_passed_deals", "recent.stage_moves", "recent.won_lost"],
      header: { open_deals: null, open_deals_types: ["open", "ongoing"], pipelines: null },
      numbers: { open: null, closing_this_month: null, won_this_month: null, my_overdue_followups: 2 },
      places: { ...body().places, pipelines: null, pipelines_total: null },
      needs_me: { ...body().needs_me, overdue_deals: null, close_passed_deals: null },
    });
    expect(homeNumbers(overlaid, words).map((t) => t.key)).toEqual(["followups"]);
    expect(placeTiles(overlaid, words).map((t) => t.key)).toEqual(["leads", "contacts", "companies"]);
    expect(homeSentence(overlaid, words)).toBe("2 of your follow-ups are overdue.");
    expect(isEmptyCrm(overlaid)).toBe(false);
  });

  it("an overlaid lead slot draws no Leads tile and no new lead", () => {
    const overlaid = body({
      hidden: ["places.leads", "needs_me.new_leads", "recent.leads"],
      places: { ...body().places, leads: null },
      needs_me: { ...body().needs_me, new_leads: null },
    });
    expect(placeTiles(overlaid, words).some((t) => t.key === "leads")).toBe(false);
    expect(needsRows(overlaid, words).some((r) => r.key.startsWith("lead:"))).toBe(false);
  });

  it("a new CRM teaches, and draws no row of zeros", () => {
    const fresh = body({
      header: { open_deals: 0, open_deals_types: ["open", "ongoing"], pipelines: 1 },
      numbers: {
        open: { count: 0, currency: "INR", amount: 0, weighted: 0, others: [] },
        closing_this_month: { count: 0, currency: "INR", amount: 0, others: [] },
        won_this_month: { count: 0, currency: "INR", amount: 0, others: [], closed_without_date: 0 },
        my_overdue_followups: 0,
      },
      places: { ...body().places, pipelines: [{ id: null, name: "Deals", is_default: true, scoped: false, open_count: 0, currency: "INR", amount: 0, others: [], stages: [] }], leads: 0, contacts: 0, companies: 0 },
      recent: { items: [], more: false },
    });
    expect(isEmptyCrm(fresh)).toBe(true);
    expect(homeNumbers(fresh, words)).toEqual([]);
    expect(placeTiles(fresh, words)).toEqual([]);
    expect(homeSentence(fresh, words)).toContain("No deals yet");
  });
});

describe("the rows", () => {
  it("Needs me: close date passed, then over the stage limit, then due today, then new leads, each deal once", () => {
    const rows = needsRows(body(), words, Date.parse("2026-12-05T10:00:00Z"));
    expect(rows.map((r) => r.key)).toEqual(["passed:d1", "passed:d2", "due:contact:c1", "lead:l1"]);
    expect(rows[0]).toMatchObject({ meta: "Close date 30 Nov", href: "/crm?tab=deals&deal=d1" });
    expect(rows[1].title).toBe("Deal with no name");
    expect(rows[2]).toMatchObject({ title: "Call back", sub: "Ana", meta: "Due today", href: "/crm?tab=contacts&contact=c1&rtab=timeline" });
    expect(rows[3]).toMatchObject({ title: "Ravi", meta: "1d ago" });
  });

  it("Recent: won, moved and new leads, each to its record", () => {
    const rows = recentRows(body(), words, Date.parse("2026-12-05T10:00:00Z"));
    expect(rows.map((r) => r.sub)).toEqual(["Won · Won", "Moved to Proposal from Qualify", "New lead"]);
    expect(rows[2].href).toBe("/crm?tab=leads&lead=l1");
  });

  it("the CRM's names of its records apply (D238.6)", () => {
    const named: HomeWords = { ...words, labels: { contacts: { label: "Patients", singular_label: "Patient" }, deals: { label: "Cases", singular_label: "Case" } } };
    expect(placeTiles(body(), named).find((t) => t.key === "contacts")?.title).toBe("Patients");
    expect(homeSentence(body(), named)).toContain("open or ongoing cases");
    expect(needsRows(body(), named)[1].title).toBe("Case with no name");
  });
});

describe("AH-5 a list from a Home link is not a saved view", () => {
  const won = () => parseView(wonHref(body())!.split("?")[1]);
  const closedOnly = () => parseView("tab=deals&closed_from=2026-12-01&closed_to=2026-12-05");
  const savedDeals: SavedView = {
    id: "v1",
    entity: "deals",
    name: "Mine",
    owner_email: "ann@x.test",
    shared: false,
    mine: true,
    position: 0,
    layout: "list",
    filters: { owner: "me" },
    sort: null,
    columns: null,
    pipeline_id: null,
  };

  it("offers no Save view and no update, because a view cannot hold the filters", () => {
    expect(screenDirtyState(null, won(), null, null)).toBe("blank");
    expect(screenDirtyState(null, closedOnly(), null, null)).toBe("blank");
    expect(screenDirtyState(savedDeals, { ...won(), viewId: "v1", owner: "me" }, null, null)).toBe("blank");
    const hook = readFileSync(join(__dirname, "useViewActions.ts"), "utf-8");
    expect(hook).toContain("if (!scope || cannotSave(view)) return;");
    expect(hook).toContain("if (!active || cannotSave(view)) return;");
  });

  it("shows no view counts, because no chip is the list on screen", () => {
    const ctx: CountContext = {
      mirror: false,
      defs: [],
      defsLoading: false,
      pipelines: null,
      pipelinesLoading: false,
      remembered: null,
    };
    const input = (view: ReturnType<typeof won>) =>
      countTargets({ scope: "deals", memberScope: "ann@x.test|org-a", views: [savedDeals], activeId: null, view, me: "ann@x.test", ctx });
    expect(input({ ...DEFAULT_VIEW, tab: "deals", layout: "list" }).length).toBeGreaterThan(0);
    expect(input(won())).toEqual([]);
    expect(input(closedOnly())).toEqual([]);
  });

  it("reads as filtered, so an empty list offers Clear", () => {
    expect(isFiltered(won())).toBe(true);
    expect(isFiltered(closedOnly())).toBe(true);
    expect(isFiltered(parseView("tab=deals&state=open"))).toBe(true);
    expect(isFiltered(clearFilters(won()))).toBe(false);
  });
});

describe("the Places filled line (CRX 11b-1)", () => {
  const filled = {
    companies: { with_place: 312, total: 763 },
    leads: { with_place: 0, total: 1 },
    contacts: { with_place: 0, total: 0 },
  };

  it("draws no line without the key of the read", () => {
    expect(placesFilledLines(body(), words)).toEqual([]);
  });

  it("says N of M, and skips a list with no record", () => {
    expect(placesFilledLines(body({ places_filled: filled }), words).map((l) => l.text)).toEqual([
      "312 of 763 companies have a place",
      "0 of 1 lead has a place",
    ]);
  });

  it("skips a null list and a hidden list", () => {
    const b = body({ places_filled: { ...filled, leads: null }, hidden: ["places.companies"] });
    expect(placesFilledLines(b, words)).toEqual([]);
  });
});
