// Explore (CRX 9a, task 6149): each choice is a parameter of `GET /crm/aggregate`, the address holds the
// report, two currencies never add up, a press opens the list with the same filters, and the newest read wins.
import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import fixture from "./__fixtures__/explore-params.json";
import {
  CHART_BARS,
  chartNote,
  currencies,
  drill,
  exploreCharts,
  exploreError,
  exploreFields,
  exploreKey,
  exploreQuery,
  exploreRows,
  exploreTitle,
  groupOptions,
  latestOnly,
  measureOptions,
  startFor,
  unfit,
  valueIn,
  withEntity,
  withGroup,
  withMeasure,
  whyNotGrouped,
  type AggregateBody,
  type ExploreChoice,
} from "../lib/explore";
import { EXPLORE_BUCKETS, EXPLORE_GROUPS, EXPLORE_MEASURES, EXPLORE_START, parseExplore } from "../lib/exploreUrl";
import type { FieldDef } from "../lib/fields";
import { DEFAULT_VIEW, parseView, selectTab, serializeView, viewHref, type CrmView } from "../lib/urlState";

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf-8");

const def = (key: string, type: string, extra: Partial<FieldDef> = {}): FieldDef => ({
  key, label: key.replace(/_/g, " "), type, options: null, position: 0, visible: true, source: "native", api_name: null, ...extra,
});
const DEFS = [
  def("Region", "select"), def("Budget", "currency"), def("Score", "number"), def("Signed_On", "date"),
  def("Notes", "textarea"), def("Tags", "multiselect"), def("Old", "select", { retired: true }),
];
const viewOf = (over: Partial<CrmView> = {}): CrmView => ({ ...DEFAULT_VIEW, tab: "reports", ...over });

// ── Point 3: each choice is a parameter that the route takes ───────────────

describe("the parameters of the route", () => {
  for (const c of fixture.cases) {
    it(`sends the wire of the fixture: ${c.name}`, () => {
      const view = viewOf(c.view as Partial<CrmView>);
      expect(exploreQuery(c.choice as ExploreChoice, view)).toEqual(c.wire);
    });
  }

  it("sends no sort, no page, no pipeline of the Reports tab and no filter of a Home link", () => {
    const view = viewOf({ sort: "name", dir: "asc", pipelineId: "p1", state: "open", closed: { closed_from: "2026-01-01" }, linked: { company_id: "c1" }, includeConverted: true });
    const q = exploreQuery({ ...EXPLORE_START, entity: "deals", group: "owner" }, view);
    // The deals list narrows to a pipeline, so a picked pipeline narrows the report. A lead list does not.
    expect(Object.keys(q).sort()).toEqual(["entity", "group_by", "measure", "pipeline_id"]);
    expect(Object.keys(exploreQuery(EXPLORE_START, view)).sort()).toEqual(["entity", "group_by", "measure"]);
  });

  it("sends a picklist filter as the list does", () => {
    const q = exploreQuery(EXPLORE_START, viewOf({ custom: { Region: ["North", "East"] }, source: "Expo" }));
    expect(q).toMatchObject({ "custom.Region.in": "North,East", source: "Expo" });
  });

  it("gives one key to one report, whatever the order of the keys", () => {
    expect(exploreKey({ b: "2", a: "1" })).toBe(exploreKey({ a: "1", b: "2" }));
  });

  it("uses only values that aggregate.py takes", () => {
    // The names of the route: `aggregate.GROUPS`, `MEASURES` + `FIELD_MEASURES`, `field_sql.BUCKETS`.
    expect([...EXPLORE_GROUPS]).toEqual(["status", "owner", "pipeline", "source", "created_month", "updated_month", "close_month"]);
    expect([...EXPLORE_MEASURES]).toEqual(["count", "sum_amount", "sum", "avg"]);
    expect([...EXPLORE_BUCKETS]).toEqual(["month", "quarter", "year"]);
  });

  it("builds the filters with the one builder of the list", () => {
    const src = read("../lib/explore.ts");
    expect(src).toContain("exportQuery(choice.entity, clean)");
    // No second grammar: no `custom.` or `created_from` literal of its own.
    expect(src).not.toMatch(/["'`]custom\./);
    expect(src).not.toMatch(/["'`]created_from["'`]\s*:/);
  });
});

// ── Point 3: the address holds the report ──────────────────────────────────

describe("the address of the page", () => {
  it("round trips each case of the fixture, filters and all", () => {
    for (const c of fixture.cases) {
      const view = viewOf({ ...(c.view as Partial<CrmView>), explore: c.choice as ExploreChoice });
      const back = parseView(serializeView(view));
      expect(back.tab).toBe("reports");
      expect(back.explore).toEqual(c.choice);
      expect(exploreQuery(back.explore!, back)).toEqual(c.wire);
    }
  });

  it("holds the report in the link", () => {
    const href = viewHref(viewOf({ explore: { ...EXPLORE_START, measure: "avg", field: "Score", group: null, groupField: "Signed_On", bucket: "year" } }));
    expect(href).toBe("/crm?tab=reports&x=leads&xm=avg&xf=Score&xgf=Signed_On&xb=year");
  });

  it("opens no Explore from an address with none, and writes none for another tab", () => {
    expect(parseView("tab=reports").explore).toBeNull();
    expect(parseView("tab=leads&x=leads").explore).toBeNull();
    expect(serializeView({ ...viewOf({ explore: EXPLORE_START }), tab: "leads" })).not.toContain("x=");
  });

  it("reads a hand-edited address as the nearest report that the route takes", () => {
    expect(parseView("tab=reports&x=widgets").explore).toBeNull();
    expect(parseView("tab=reports&x=deals&xm=avg").explore).toMatchObject({ measure: "count", field: null });
    expect(parseView("tab=reports&x=deals&xm=median&xg=owner").explore).toMatchObject({ measure: "count", group: "owner" });
    expect(parseView("tab=reports&x=deals&xg=colour").explore).toMatchObject({ group: null });
    expect(parseView("tab=reports&x=deals&xg=owner&xgf=Region&xb=week").explore).toMatchObject({ group: null, groupField: "Region", bucket: null });
    expect(parseView("tab=reports&x=deals&xg=owner&xb=month").explore).toMatchObject({ group: "owner", bucket: null });
  });

  it("closes Explore when the tab changes", () => {
    expect(selectTab(viewOf({ explore: EXPLORE_START }), "leads").explore).toBeNull();
  });
});

// ── The choices ────────────────────────────────────────────────────────────

describe("the choices", () => {
  const fields = exploreFields(DEFS);

  it("offers a number field to add up, and a picklist or a date to group", () => {
    expect(fields.numbers.map((d) => d.key)).toEqual(["Budget", "Score"]);
    expect(fields.groups.map((d) => d.key)).toEqual(["Region", "Signed_On"]);
  });

  it("leaves a field out, with the reason in plain words, and never a retired one", () => {
    expect(fields.left.map((f) => f.key)).toEqual(["Notes", "Tags"]);
    expect(fields.left[0].why).toMatch(/different value on nearly every record/);
    expect(fields.left[1].why).toMatch(/several values/);
    expect(whyNotGrouped(def("Amount2", "number"))).toMatch(/Add it up or average it/);
  });

  it("offers a total amount for a deal only, and a number measure only with a number field", () => {
    expect(measureOptions("deals", fields).map((o) => o.value)).toEqual(["count", "sum_amount", "sum", "avg"]);
    expect(measureOptions("leads", fields).map((o) => o.value)).toEqual(["count", "sum", "avg"]);
    expect(measureOptions("leads", exploreFields([])).map((o) => o.value)).toEqual(["count"]);
  });

  it("offers the groups that the route takes for a kind of record", () => {
    const keys = (e: ExploreChoice["entity"]) => groupOptions(e).map((o) => o.value);
    expect(keys("deals")).toEqual(["status", "owner", "pipeline", "source", "created_month", "updated_month", "close_month"]);
    expect(keys("leads")).toEqual(["status", "owner", "source", "created_month", "updated_month"]);
    expect(keys("contacts")).toEqual(["owner", "source", "created_month", "updated_month"]);
    expect(keys("organizations")).not.toContain("status");
    expect(groupOptions("leads")[0].label).toBe("Status");
    expect(groupOptions("deals")[0].label).toBe("Stage");
  });

  it("offers no week, because the route has none", () => {
    expect(["month", "quarter", "year"]).toEqual(EXPLORE_BUCKETS.slice());
  });

  it("starts a date field on months, and drops the bucket of a value group", () => {
    const date = withGroup(EXPLORE_START, "field:Signed_On", fields);
    expect(date).toMatchObject({ group: null, groupField: "Signed_On", bucket: "month" });
    expect(withGroup(date, "field:Region", fields)).toMatchObject({ groupField: "Region", bucket: null });
    expect(withGroup(date, "owner", fields)).toMatchObject({ group: "owner", groupField: null, bucket: null });
    expect(withGroup(date, "field:Notes", fields)).toMatchObject({ group: null, groupField: null });
  });

  it("starts a measure on a number field, and a count when there is none", () => {
    expect(withMeasure(EXPLORE_START, "sum", fields)).toMatchObject({ measure: "sum", field: "Budget" });
    expect(withMeasure(EXPLORE_START, "sum", exploreFields([]))).toMatchObject({ measure: "count", field: null });
    expect(withMeasure({ ...EXPLORE_START, measure: "sum", field: "Score" }, "count", fields)).toMatchObject({ field: null });
    expect(withMeasure({ ...EXPLORE_START, entity: "leads" }, "sum_amount", fields).measure).toBe("count");
  });

  it("moves to another kind of record with no filter of the old kind", () => {
    const view = viewOf({ explore: { ...EXPLORE_START, entity: "deals", measure: "sum_amount", group: "pipeline" }, statusId: "s1", custom: { Region: ["N"] }, ranges: { close_from: "2026-01-01" }, owner: "a@x.test" });
    const next = withEntity(view, "contacts");
    expect(next.explore).toMatchObject({ entity: "contacts", measure: "count", group: "owner" });
    expect(next).toMatchObject({ statusId: null, custom: {}, ranges: {}, owner: "a@x.test" });
    expect(startFor("leads", { ...EXPLORE_START, entity: "deals", group: "status" }).group).toBe("status");
  });

  it("says in words when the number field or the group field is gone", () => {
    expect(unfit({ ...EXPLORE_START, measure: "sum", field: "Gone" }, fields)).toMatch(/number field of this report is gone/);
    expect(unfit({ ...EXPLORE_START, group: null, groupField: "Gone" }, fields)).toMatch(/groups by is gone/);
    expect(unfit({ ...EXPLORE_START, measure: "sum", field: "Score" }, fields)).toBeNull();
    expect(unfit({ ...EXPLORE_START, groupField: "Gone" }, null)).toBeNull();
  });
});

// ── Point 5: two currencies never add up ───────────────────────────────────

const MONEY: AggregateBody = {
  entity: "deals", measure: "sum_amount", group_by: "owner", currency: "INR",
  groups: [
    { key: "a@x.test", label: "A", value: 1000, others: [{ currency: "USD", value: 50 }] },
    { key: "b@x.test", label: "B", value: 0, others: [{ currency: "USD", value: 30 }] },
    { key: "c@x.test", label: "C", value: 500 },
  ],
  total: 1500, other: 0, others: [{ currency: "USD", total: 80, other: 0 }], omitted: 0, records: 9,
};

describe("money in several currencies", () => {
  it("keeps each currency in its own column, and adds nothing across", () => {
    const { rows, total, heads } = exploreRows(MONEY);
    expect(currencies(MONEY)).toEqual(["INR", "USD"]);
    expect(heads).toEqual(["INR", "USD"]);
    expect(rows[0].cells.map((c) => c.text)).toEqual(["₹1,000", "$50"]);
    expect(rows[1].cells.map((c) => c.text)).toEqual(["₹0", "$30"]);
    // A group with no USD has a zero there, never a blank and never the INR number.
    expect(rows[2].cells.map((c) => c.text)).toEqual(["₹500", "$0"]);
    expect(total.cells.map((c) => c.text)).toEqual(["₹1,500", "$80"]);
    expect(valueIn(MONEY, MONEY.groups[2], "USD")).toBe(0);
  });

  it("draws one chart for each currency, named by its code", () => {
    const charts = exploreCharts(MONEY);
    expect(charts.map((c) => c.currency)).toEqual(["INR", "USD"]);
    expect(charts[0].spec).toMatchObject({ type: "bar", labels: ["A", "B", "C"], values: [1000, 0, 500] });
    expect(charts[1].spec).toMatchObject({ values: [50, 30, 0] });
    // The card names the report, and a caption names the currency: the chart holds no title of its own.
    expect(charts[1].spec).not.toHaveProperty("title");
  });

  it("shows a plain count and a plain field with no currency", () => {
    const body: AggregateBody = { entity: "leads", measure: "count", group_by: "owner", groups: [{ key: "a", label: "A", value: 4 }], total: 4, records: 4 };
    expect(currencies(body)).toEqual([]);
    expect(exploreRows(body).heads).toEqual([null]);
    expect(exploreCharts(body)).toHaveLength(1);
    expect(exploreRows({ ...body, measure: "avg", total: 2.456, groups: [{ key: "a", label: "A", value: 2.456 }] }).total.cells[0].text).toBe("2.46");
  });

  it("names the Other row and the groups it holds", () => {
    const { other } = exploreRows({ ...MONEY, omitted: 3, other: 40, others: [{ currency: "USD", total: 80, other: 5 }] });
    expect(other?.label).toBe("Other (3 more groups)");
    expect(other?.cells.map((c) => c.text)).toEqual(["₹40", "$5"]);
  });

  it("cuts the chart to the bars that kinds.mjs takes, and says so", () => {
    const groups = Array.from({ length: CHART_BARS + 5 }, (_, i) => ({ key: `k${i}`, label: `G${i}`, value: i }));
    const body: AggregateBody = { entity: "leads", measure: "count", group_by: "source", groups, total: 99, records: 99 };
    expect((exploreCharts(body)[0].spec.labels as string[]).length).toBe(CHART_BARS);
    expect(chartNote(body)).toBe("The chart shows the first 30 of 35 groups. The table has all of them.");
    expect(chartNote({ ...body, groups: groups.slice(0, 5) })).toBeNull();
  });
});

// ── Point 4: a press opens the records behind it ───────────────────────────

describe("the records behind a number", () => {
  const fields = exploreFields(DEFS);
  const base = viewOf({ q: "Acme", owner: "me", custom: { Region: ["North"] }, ranges: { created_from: "2026-01-01" } });
  const go = (choice: ExploreChoice, key: string | null | undefined) => drill(choice, base, key, fields);

  it("opens the list of the kind, with the filters of the report", () => {
    const { view } = go({ ...EXPLORE_START, entity: "deals", group: "owner" }, "ana@x.test");
    expect(view).toMatchObject({ tab: "deals", layout: "list", q: "Acme", owner: "ana@x.test", custom: { Region: ["North"] } });
    expect(viewHref(view!)).toMatch(/^\/crm\?layout=list&q=Acme&owner=ana%40x\.test/);
  });

  it("opens the whole report when no group is named", () => {
    expect(go(EXPLORE_START, undefined).view).toMatchObject({ tab: "leads", owner: "me", q: "Acme" });
  });

  it("maps each fixed group to the filter that gives the same rows", () => {
    expect(go({ ...EXPLORE_START, group: "status" }, "s1").view?.statusId).toBe("s1");
    expect(go({ ...EXPLORE_START, group: "source" }, "form").view?.source).toBe("form");
    expect(go({ ...EXPLORE_START, entity: "deals", group: "pipeline" }, "p1").view?.pipelineId).toBe("p1");
    expect(go({ ...EXPLORE_START, group: "created_month" }, "2026-02").view?.ranges).toMatchObject({ created_from: "2026-02-01", created_to: "2026-02-28" });
    expect(go({ ...EXPLORE_START, group: "created_month" }, "2024-02").view?.ranges?.created_to).toBe("2024-02-29");
    expect(go({ ...EXPLORE_START, group: "updated_month" }, "2026-12").view?.ranges).toMatchObject({ updated_from: "2026-12-01", updated_to: "2026-12-31" });
    expect(go({ ...EXPLORE_START, entity: "deals", group: "close_month" }, "2026-04").view?.ranges).toMatchObject({ close_from: "2026-04-01", close_to: "2026-04-30" });
  });

  it("opens no list for a deal report over two pipelines, because the list shows one", () => {
    const deals = { ...EXPLORE_START, entity: "deals" as const, group: "owner" as const };
    const none = drill(deals, base, "a@x.test", fields, true);
    expect(none.view).toBeNull();
    expect(none.why).toMatch(/more than one deal pipeline/);
    expect(drill(deals, base, undefined, fields, true).view).toBeNull();
    // One pipeline picked: the report and the list read the same one.
    const picked = drill(deals, { ...base, pipelineId: "p1" }, "a@x.test", fields, true).view;
    expect(picked).toMatchObject({ tab: "deals", pipelineId: "p1", owner: "a@x.test" });
    // The group is the pipeline: the key names it.
    expect(drill({ ...deals, group: "pipeline" }, base, "p2", fields, true).view?.pipelineId).toBe("p2");
    // Leads and the rest have no such rule.
    expect(drill(EXPLORE_START, base, "s1", fields, false).view?.pipelineId).toBeNull();
  });

  it("keeps the date range of the report beside the month of a group of another date", () => {
    expect(go({ ...EXPLORE_START, group: "updated_month" }, "2026-03").view?.ranges).toMatchObject({ created_from: "2026-01-01", updated_from: "2026-03-01" });
  });

  it("opens a picklist group through the custom filter, and says why for the rest", () => {
    expect(go({ ...EXPLORE_START, group: null, groupField: "Region" }, "South").view?.custom).toEqual({ Region: ["South"] });
    const date = go({ ...EXPLORE_START, group: null, groupField: "Signed_On", bucket: "month" }, "2026-02");
    expect(date.view).toBeNull();
    expect(date.why).toMatch(/cannot filter by this field/);
  });

  it("opens no list for the group of records with no value, and says why", () => {
    const none = go({ ...EXPLORE_START, group: "owner" }, null);
    expect(none.view).toBeNull();
    expect(none.why).toMatch(/no value/);
  });

  it("drops the filters of the report that do not belong to a list of this kind", () => {
    const { view } = drill({ ...EXPLORE_START, entity: "contacts", group: "owner" }, viewOf({ statusId: "s1" }), "a@x.test");
    expect(view?.statusId).toBeNull();
  });

  it("says the same words that the list gives for a lead of a status", () => {
    expect(exploreTitle({ ...EXPLORE_START, group: "status" }, null)).toBe("Leads: number of records, by status");
    expect(exploreTitle({ ...EXPLORE_START, entity: "deals", measure: "sum", field: "Score", group: null, groupField: "Region" }, null, DEFS)).toBe("Deals: total of Score, by Region");
  });
});

// ── Point 7: states, and the newest choice wins ────────────────────────────

describe("the states", () => {
  it("drops an answer that comes back after a newer choice", () => {
    const gate = latestOnly();
    const first = gate.next();
    const second = gate.next();
    expect(gate.isNewest(first)).toBe(false);
    expect(gate.isNewest(second)).toBe(true);
  });

  it("says each failure in plain words", () => {
    expect(exploreError(503, "")).toMatch(/took too long/);
    expect(exploreError(403, "")).toMatch(/cannot read/);
    expect(exploreError(422, "Unknown group_by 'x'.")).toBe("Unknown group_by 'x'.");
    expect(exploreError(undefined, "")).toMatch(/did not answer/);
  });

  it("is wired: the screen dims the old numbers, aborts a stale read, and keeps one filter bar and one chart", () => {
    const screen = read("./ExploreScreen.tsx");
    expect(screen).toContain("opacity-60");
    expect(screen).toContain("new AbortController()");
    expect(screen).toContain("gate.current.isNewest(ticket)");
    expect(screen).toContain('from "./FilterBar"');
    expect(screen).toContain('from "@/components/LiveChart"');
    expect(screen).toContain("Try again");
    expect(screen).toContain("No record matches these filters.");
    // No colour, no second renderer, no second query grammar.
    expect(screen).not.toMatch(/#[0-9a-fA-F]{3,6}\b/);
    expect(screen).not.toMatch(/echarts|<canvas|<svg/);
    expect(screen).not.toContain("fetch(");
  });

  it("reads the route through the one call of the CRM, and the route is the aggregate", () => {
    const api = read("../lib/api.ts");
    expect(api).toMatch(/call<AggregateBody>\(`\/aggregate\$\{reportParams\(query\)\}`/);
  });

  it("shows only for an org on the flag", () => {
    const page = read("../page.tsx");
    expect(page).toContain("view.tab === \"reports\" && exploreFlag && view.explore");
    expect(page).toContain("exploreFlag ? (");
    expect(read("../lib/useCrmMode.ts")).toContain("useModeBody(enabled)?.explore === true");
  });

  it("reads a bare kind as the whole set of that kind", () => {
    expect(parseExplore(new URLSearchParams("x=leads"))).toEqual({ ...EXPLORE_START, group: null });
  });
});
