// Explore (CRX 9a, task 6149): each choice is a parameter of `GET /crm/aggregate`, the address holds the
// report, two currencies never add up, a press opens the list with the same filters, and the newest read wins.
import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import fixture from "./__fixtures__/explore-params.json";
import {
  CHART_BARS,
  NO_SCOPE,
  NO_LINK_NONE,
  NO_LINK_UNKNOWN,
  clearForEmpty,
  clearRecordFilters,
  fitBucket,
  reloadReportsTab,
  backToReports,
  columnWord,
  drillScope,
  exploreHoldsReports,
  isRefusal,
  hasFilters,
  openExplore,
  startAgain,
  NO_LINK_PIPELINES,
  NO_LINK_UNSET,
  type DrillScope,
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
import { exportQuery } from "../lib/filters";
import { resolvePipeline } from "../lib/pipelines";
import { reportPipelineId } from "../lib/reportPipeline";
import { pruneFilters } from "../lib/filterBar";
import { DEFAULT_VIEW, parseView, selectTab, serializeView, viewHref, type CrmView } from "../lib/urlState";

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf-8");

const def = (key: string, type: string, extra: Partial<FieldDef> = {}): FieldDef => ({
  key, label: key.replace(/_/g, " "), type, options: null, position: 0, visible: true, source: "native", api_name: null, ...extra,
});
const DEFS = [
  def("Region", "select"), def("Budget", "currency"), def("Score", "number"), def("Signed_On", "date"),
  def("Notes", "textarea"), def("Tags", "multiselect"), def("Old", "select", { retired: true }),
];
const MANY: DrillScope = { many: true, unsetIn: null, unknown: false };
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
    // A number is a measure and never a group, and it says why. Text and several values are neither.
    expect(fields.left.map((f) => f.key)).toEqual(["Budget", "Score", "Notes", "Tags"]);
    expect(fields.left[0].why).toMatch(/Add it up or average it/);
    expect(fields.left[2].why).toMatch(/different value on nearly every record/);
    expect(fields.left[3].why).toMatch(/several values/);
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
    const none = drill(deals, base, "a@x.test", fields, MANY);
    expect(none.view).toBeNull();
    expect(none.why).toMatch(/more than one deal pipeline/);
    expect(drill(deals, base, undefined, fields, MANY).view).toBeNull();
    // One pipeline picked: the report and the list read the same one.
    const picked = drill(deals, { ...base, pipelineId: "p1" }, "a@x.test", fields, MANY).view;
    expect(picked).toMatchObject({ tab: "deals", pipelineId: "p1", owner: "a@x.test" });
    // The group is the pipeline: the key names it.
    expect(drill({ ...deals, group: "pipeline" }, base, "p2", fields, MANY).view?.pipelineId).toBe("p2");
    // Leads and the rest have no such rule.
    expect(drill(EXPLORE_START, base, "s1", fields, NO_SCOPE).view?.pipelineId).toBeNull();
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
    expect(exploreError(422, "Unknown group_by 'x'.")).toMatch(/cannot work this report out/);
    // A refusal is the same on each try, so it offers a new start and never the same request again.
    expect(isRefusal(422)).toBe(true);
    expect(isRefusal(503)).toBe(false);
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
    const on = viewOf({ explore: EXPLORE_START });
    expect(exploreHoldsReports(on, true)).toBe(true);
    expect(exploreHoldsReports(on, false)).toBe(false);
    expect(exploreHoldsReports(viewOf(), true)).toBe(false);
    expect(exploreHoldsReports({ ...on, tab: "leads" }, true)).toBe(false);
    // The page draws Explore from the same answer, and its Reports load stops on it.
    const page = read("../page.tsx");
    expect(page).toContain("exploring && view.explore ? (");
    expect(page).toContain("if (exploring) return;");
    expect(read("../lib/useCrmMode.ts")).toContain("useModeBody(enabled)?.explore === true");
  });

  it("reads a bare kind as the whole set of that kind", () => {
    expect(parseExplore(new URLSearchParams("x=leads"))).toEqual({ ...EXPLORE_START, group: null });
  });
});

// ── The bar and its list hold the same records ─────────────────────────────

const NOT_FILTERS = ["entity", "measure", "field", "group_by", "group_field", "bucket", "page", "page_size", "sort", "dir"];
const filtersOf = (q: Record<string, unknown>) =>
  Object.fromEntries(Object.entries(q).filter(([k, v]) => !NOT_FILTERS.includes(k) && v !== undefined && v !== ""));

const FIELDS = exploreFields(DEFS);
const KEYS: Record<string, string> = {
  status: "s1", owner: "a@x.test", pipeline: "p1", source: "form",
  created_month: "2026-03", updated_month: "2026-03", close_month: "2026-03",
};
const VIEWS: Partial<CrmView>[] = [
  {},
  { q: "Acme", owner: "me" },
  { ranges: { created_from: "2026-03-15" } },
  { ranges: { created_to: "2026-03-20" } },
  { ranges: { created_from: "2026-03-15", created_to: "2026-03-20", updated_from: "2026-03-10", updated_to: "2026-04-10" } },
  { ranges: { created_from: "2026-01-01", created_to: "2026-12-31", close_from: "2026-03-05", close_to: "2026-03-09" } },
  { ranges: { created_from: "2026-05-01" }, custom: { Region: ["North", "South"] }, source: "form" },
  { statusId: "s9" },
];
/** The filters that the route holds for one group value, worked out here by plain rules and not by the code. */
function expectedFor(group: string, key: string, f: Record<string, unknown>): Record<string, unknown> {
  if (group === "status") return { status_id: key };
  if (group === "owner") return { owner: key };
  if (group === "source") return { source: key };
  if (group === "pipeline") return { pipeline_id: key };
  const kind = group.replace("_month", "");
  const lo = `${key}-01`;
  const hi = key === "2026-03" ? "2026-03-31" : "";
  const had = (n: string) => f[`${kind}_${n}`] as string | undefined;
  const from = had("from") && (had("from") as string) > lo ? had("from") : lo;
  const to = had("to") && (had("to") as string) < hi ? had("to") : hi;
  return { [`${kind}_from`]: from, [`${kind}_to`]: to };
}

describe("a bar and its list hold the same records", () => {
  for (const entity of ["leads", "deals", "contacts", "organizations"] as const) {
    for (const group of groupOptions(entity).map((o) => o.value)) {
      for (const [n, partial] of VIEWS.entries()) {
        it(`${entity} by ${group}, view ${n}`, () => {
          const choice: ExploreChoice = { ...EXPLORE_START, entity, group: group as ExploreChoice["group"] };
          const view = viewOf({ ...partial, explore: choice, pipelineId: entity === "deals" ? "p1" : null });
          const key = KEYS[group];
          const asked = filtersOf(exploreQuery(choice, view));
          const { view: listed } = drill(choice, view, key, FIELDS, NO_SCOPE);
          expect(listed).not.toBeNull();
          const want = { ...asked, ...expectedFor(group, key, asked) };
          // A filter that this kind never sends (a stage on a contact) is not in either.
          for (const k of Object.keys(want)) if (want[k] === undefined) delete want[k];
          expect(filtersOf(exportQuery(entity, listed!))).toEqual(want);
        });
      }
    }
  }

  it("narrows a date filter of the same kind, and never widens it (created from the 15th)", () => {
    const choice: ExploreChoice = { ...EXPLORE_START, group: "created_month" };
    const view = viewOf({ explore: choice, ranges: { created_from: "2026-03-15" } });
    const ranges = drill(choice, view, "2026-03", FIELDS).view!.ranges;
    expect(ranges).toEqual({ created_from: "2026-03-15", created_to: "2026-03-31" });
    const late = viewOf({ explore: choice, ranges: { created_to: "2026-03-20" } });
    expect(drill(choice, late, "2026-03", FIELDS).view!.ranges).toEqual({ created_from: "2026-03-01", created_to: "2026-03-20" });
    // The same for the date of the change and the date to close.
    const upd = viewOf({ ranges: { updated_from: "2026-03-15" } });
    expect(drill({ ...choice, group: "updated_month" }, upd, "2026-03", FIELDS).view!.ranges.updated_from).toBe("2026-03-15");
    const close = viewOf({ ranges: { close_to: "2026-03-09" } });
    expect(drill({ ...choice, entity: "deals", group: "close_month" }, close, "2026-03", FIELDS).view!.ranges.close_to).toBe("2026-03-09");
  });

  it("opens no list from the All row of a pipeline group over two pipelines, nor from a row with no pipeline", () => {
    const choice: ExploreChoice = { ...EXPLORE_START, entity: "deals", group: "pipeline" };
    const view = viewOf({ explore: choice });
    const all = drill(choice, view, undefined, FIELDS, MANY);
    expect(all.view).toBeNull();
    expect(all.why).toBe(NO_LINK_PIPELINES);
    expect(drill(choice, view, null, FIELDS, MANY).view).toBeNull();
    // A row that names one pipeline opens that pipeline.
    expect(drill(choice, view, "p2", FIELDS, MANY).view?.pipelineId).toBe("p2");
    // Every other group has no link at all, whatever its row.
    for (const key of [undefined, "a@x.test"]) {
      expect(drill({ ...choice, group: "owner" }, view, key, FIELDS, MANY).view).toBeNull();
    }
  });

  it("opens no list from the default pipeline when deals with no pipeline are in the answer", () => {
    const pipes = [
      { id: "p1", name: "A", is_default: true, position: 0, stages: [] },
      { id: "p2", name: "B", is_default: false, position: 1, stages: [] },
    ];
    const choice: ExploreChoice = { ...EXPLORE_START, entity: "deals", group: "pipeline" };
    const body = (keys: (string | null)[]): AggregateBody => ({
      entity: "deals", measure: "count", group_by: "pipeline", total: 9, groups: keys.map((k) => ({ key: k, label: String(k), value: 3 })),
    });
    const withNone = drillScope(choice, viewOf(), pipes, body(["p1", "p2", null]));
    expect(withNone).toEqual({ many: true, unsetIn: "p1", unknown: false });
    const view = viewOf({ explore: choice });
    const def = drill(choice, view, "p1", FIELDS, withNone);
    expect(def.view).toBeNull();
    expect(def.why).toBe(NO_LINK_UNSET);
    expect(drill(choice, view, "p2", FIELDS, withNone).view?.pipelineId).toBe("p2");
    // No deal without a pipeline: the default pipeline opens as the bar counts it.
    const clean = drillScope(choice, viewOf(), pipes, body(["p1", "p2"]));
    expect(drill(choice, view, "p1", FIELDS, clean).view?.pipelineId).toBe("p1");
    // One pipeline and some deals with no pipeline: the list holds every deal, so the bar of p1 opens no list.
    const one = drillScope(choice, viewOf(), [pipes[0]], body(["p1", null]));
    expect(one).toEqual({ many: false, unsetIn: "p1", unknown: false });
    expect(drill(choice, view, "p1", FIELDS, one).view).toBeNull();
    // Two pipelines, the default picked: the list of p1 still holds the deals with no pipeline.
    const picked = drillScope(choice, viewOf({ pipelineId: "p1" }), pipes, body(["p1", null]));
    expect(picked).toEqual({ many: false, unsetIn: "p1", unknown: false });
    expect(drill(choice, viewOf({ pipelineId: "p1" }), "p1", FIELDS, picked).why).toBe(NO_LINK_UNSET);
    // The "(none)" row says it is the deals with no pipeline, whatever the scope.
    expect(drill(choice, view, null, FIELDS, withNone).why).toBe(NO_LINK_NONE);
    // No deal without a pipeline: one pipeline opens as the bar counts it.
    expect(drillScope(choice, viewOf(), [pipes[0]], body(["p1"]))).toEqual({ many: false, unsetIn: null, unknown: false });
  });
});

// ── Back, a new kind, and a link from somebody else ────────────────────────

describe("the filters of Explore never reach the Reports tab", () => {
  const filtered = viewOf({
    explore: { ...EXPLORE_START, entity: "deals" }, custom: { Region: ["North"] }, q: "Acme", owner: "a@x.test",
    statusId: "s1", source: "form", ranges: { created_from: "2026-03-15" }, pipelineId: "p1",
  });

  it("leaves an address on Back where the Reports load runs, with no filter in it", () => {
    // With the filters kept, the Reports tab has no field definitions to check a cf. filter, so its load waits for ever.
    expect(pruneFilters(filtered, null, false).unchecked).toBe(true);
    const back = backToReports(filtered);
    expect(pruneFilters(back, null, false).unchecked).toBe(false);
    const parsed = parseView(serializeView(back));
    expect(parsed).toMatchObject({ tab: "reports", explore: null, q: "", owner: null, statusId: null, source: null, pipelineId: "p1" });
    expect(parsed.ranges).toEqual({});
    expect(parsed.custom).toEqual({});
    expect(exploreHoldsReports(parsed, true)).toBe(false);
    // The pipeline that the member picked on Reports stays: the Reports tab reads it.
    expect(serializeView(back)).toBe("tab=reports&pipeline=p1");
  });

  it("opens Explore with no filter of the Reports tab, and gives it the start choice", () => {
    const open = openExplore(viewOf({ pipelineId: "p1", custom: { Region: ["North"] } }), EXPLORE_START);
    expect(open).toMatchObject({ explore: EXPLORE_START, pipelineId: "p1" });
    expect(open.custom).toEqual({});
    expect(serializeView(open)).toBe("tab=reports&x=leads&xg=status&pipeline=p1");
  });

  it("clears the filters of the old kind when the kind changes", () => {
    const next = withEntity(filtered, "leads");
    expect(next).toMatchObject({ statusId: null, source: null, pipelineId: null });
    expect(next.ranges).toEqual({});
    expect(next.custom).toEqual({});
    expect(next.explore).toMatchObject({ entity: "leads" });
    // The search and the owner are not fields of a kind, so they stay.
    expect(next).toMatchObject({ q: "Acme", owner: "a@x.test" });
  });

  it("starts again on the same kind with a count by owner, and no filter", () => {
    const again = startAgain(filtered, { ...EXPLORE_START, entity: "deals", measure: "sum", field: "Gone", group: null, groupField: "Region" });
    expect(again.explore).toEqual({ entity: "deals", measure: "count", field: null, group: "owner", groupField: null, bucket: null });
    expect(again).toMatchObject({ q: "" });
    expect(again.custom).toEqual({});
    expect(again.ranges).toEqual({});
    expect(hasFilters(clearForEmpty(again, again.explore!), "deals")).toBe(false);
    // A picked pipeline is a filter: the empty answer offers to clear it.
    expect(hasFilters(viewOf({ pipelineId: "p1" }), "deals")).toBe(true);
  });

  it("names the number column after the measure", () => {
    const c = { ...EXPLORE_START, entity: "deals" as const };
    expect(columnWord(c, null)).toBe("Count");
    expect(columnWord({ ...c, measure: "sum_amount" }, null)).toBe("Total amount");
    expect(columnWord({ ...c, measure: "avg", field: "Score" }, null, DEFS)).toBe("Average of Score");
  });
});

// ── A hand-edited address ──────────────────────────────────────────────────

describe("an address that the route would refuse", () => {
  const read = (q: string) => parseView(`tab=reports&${q}`).explore;
  it("reads a group that the kind has not as the owner", () => {
    expect(read("x=contacts&xg=status")).toMatchObject({ entity: "contacts", group: "owner" });
    expect(read("x=leads&xg=pipeline")).toMatchObject({ entity: "leads", group: "owner" });
    expect(read("x=organizations&xg=close_month")).toMatchObject({ group: "owner" });
  });
  it("reads an amount of a kind with none as a count", () => {
    expect(read("x=leads&xm=sum_amount&xg=owner")).toMatchObject({ measure: "count" });
    expect(read("x=contacts&xm=sum_amount")).toMatchObject({ measure: "count" });
  });
  it("keeps a choice that the kind has", () => {
    expect(read("x=deals&xm=sum_amount&xg=pipeline")).toMatchObject({ measure: "sum_amount", group: "pipeline" });
    expect(read("x=leads&xg=status")).toMatchObject({ group: "status" });
  });
  it("sends no request that the route refuses, for each choice that parse gives", () => {
    for (const x of ["leads", "deals", "contacts", "organizations"]) {
      for (const g of ["status", "owner", "pipeline", "source", "close_month", "created_month"]) {
        for (const m of ["count", "sum_amount"]) {
          const c = read(`x=${x}&xg=${g}&xm=${m}`)!;
          expect(c.group === null || groupOptions(c.entity).some((o) => o.value === c.group)).toBe(true);
          expect(c.measure === "sum_amount" ? c.entity === "deals" : true).toBe(true);
        }
      }
    }
  });
});

// ── The default pipeline, as the list and the route read it ────────────────

type Deal = { pid: string | null };
const DEALS: Deal[] = [{ pid: "p1" }, { pid: "p1" }, { pid: "p1" }, { pid: "p2" }, { pid: "p2" }, { pid: null }];
const PIPE = (id: string, def: boolean) => ({ id, name: id, is_default: def, position: def ? 0 : 1, stages: [] });

describe("a pipeline bar and its list hold the same deals", () => {
  // Models of `core.pipeline_takes_unset` (the default pipeline of two pipelines or more takes deals with no pipeline) and `resolvePipeline`.
  const rowsIn = (pipes: ReturnType<typeof PIPE>[], wanted: string | null) =>
    DEALS.filter((d) => d.pid === null || pipes.some((p) => p.id === d.pid)).filter((d) => {
      if (!wanted) return true;
      const takesUnset = pipes.length >= 2 && pipes.find((p) => p.is_default)?.id === wanted;
      return d.pid === wanted || (d.pid === null && takesUnset);
    });
  const configs = [[PIPE("p1", true)], [PIPE("p1", true), PIPE("p2", false)]];
  for (const pipes of configs) {
    for (const picked of [null, "p1", "p2"]) {
      it(`${pipes.length} pipeline(s), picked ${picked}`, () => {
        const choice: ExploreChoice = { ...EXPLORE_START, entity: "deals", group: "pipeline" };
        // The screen normalizes the pick before it asks and before it drills.
        const view = viewOf({ explore: choice, pipelineId: reportPipelineId(pipes, picked) });
        const asked = rowsIn(pipes, view.pipelineId);
        const keys = [...new Set(asked.map((d) => d.pid))];
        const body: AggregateBody = {
          entity: "deals", measure: "count", group_by: "pipeline", total: asked.length,
          groups: keys.map((k) => ({ key: k, label: String(k), value: asked.filter((d) => d.pid === k).length })),
        };
        const scope = drillScope(choice, view, pipes, body);
        const opened = (key: string | null | undefined) => {
          const v = drill(choice, view, key, FIELDS, scope).view;
          // The list: `resolvePipeline` gives the pipeline, and the list route reads it as the aggregate does.
          return v ? rowsIn(pipes, resolvePipeline(pipes, v.pipelineId, null)) : null;
        };
        for (const g of body.groups) {
          const list = opened(g.key);
          if (list !== null) expect(list.length, `row ${g.key}`).toBe(g.value);
        }
        const all = opened(undefined);
        if (all !== null) expect(all.length, "all").toBe(asked.length);
      });
    }
  }
  it("gives a link to a row in some configurations, so the loop above checks something", () => {
    const pipes = [PIPE("p1", true), PIPE("p2", false)];
    const choice: ExploreChoice = { ...EXPLORE_START, entity: "deals", group: "pipeline" };
    const view = viewOf({ explore: choice });
    const body: AggregateBody = { entity: "deals", measure: "count", total: 5, groups: [{ key: "p1", label: "p1", value: 3 }, { key: "p2", label: "p2", value: 2 }] };
    expect(drill(choice, view, "p2", FIELDS, drillScope(choice, view, pipes, body)).view?.pipelineId).toBe("p2");
  });
});

// ── Refresh while Explore is open ──────────────────────────────────────────

describe("Refresh and the live refresh", () => {
  const spy = () => {
    const calls: string[] = [];
    return { calls, act: { clearNotice: () => calls.push("notice"), loadReports: () => calls.push("reports") } };
  };
  it("loads no hidden Reports while Explore is open (the token still reads Explore again)", () => {
    const { calls, act } = spy();
    reloadReportsTab(viewOf({ explore: EXPLORE_START }), true, act);
    expect(calls).toEqual([]);
  });
  it("loads the Reports as before when Explore is closed or off", () => {
    const a = spy();
    reloadReportsTab(viewOf(), true, a.act);
    expect(a.calls).toEqual(["notice", "reports"]);
    const b = spy();
    reloadReportsTab(viewOf({ explore: EXPLORE_START }), false, b.act);
    expect(b.calls).toEqual(["notice", "reports"]);
  });
});

// ── A group field and its bucket ───────────────────────────────────────────

describe("the bucket of a group field", () => {
  const fields = exploreFields(DEFS);
  const base: ExploreChoice = { ...EXPLORE_START, group: null };
  it("gives a date field a month, and a value field none, so the route never refuses it", () => {
    expect(fitBucket({ ...base, groupField: "Signed_On", bucket: null }, fields).bucket).toBe("month");
    expect(fitBucket({ ...base, groupField: "Signed_On", bucket: "year" }, fields).bucket).toBe("year");
    expect(fitBucket({ ...base, groupField: "Region", bucket: "month" }, fields).bucket).toBeNull();
    expect(exploreQuery(fitBucket({ ...base, groupField: "Region", bucket: "month" }, fields), viewOf())).not.toHaveProperty("bucket");
    // Without definitions nothing is guessed.
    expect(fitBucket({ ...base, groupField: "Signed_On", bucket: null }, null).bucket).toBeNull();
  });
});

// ── The empty state, and a failed read of the pipelines ────────────────────

describe("the empty state", () => {
  const picked = viewOf({ pipelineId: "p2", explore: EXPLORE_START });
  it("names no filter for leads, because a pipeline filters deals only", () => {
    expect(hasFilters(picked, "leads")).toBe(false);
    expect(hasFilters(picked, "deals")).toBe(true);
    expect(hasFilters(viewOf({ q: "x" }), "leads")).toBe(true);
  });
  it("changes the view on Clear, so the button is never dead (a deal report over a pipeline with no deal)", () => {
    const deals: ExploreChoice = { ...EXPLORE_START, entity: "deals" };
    const view = viewOf({ pipelineId: "p2", explore: deals });
    expect(hasFilters(view, "deals")).toBe(true);
    const next = clearForEmpty(view, deals);
    expect(viewHref(next)).not.toBe(viewHref(view));
    expect(next.pipelineId).toBeNull();
    expect(hasFilters(next, "deals")).toBe(false);
  });
  it("keeps the pipeline on Back and on Start again", () => {
    expect(backToReports(picked).pipelineId).toBe("p2");
    expect(startAgain(picked, EXPLORE_START).pipelineId).toBe("p2");
  });
});

describe("a failed read of the pipelines", () => {
  const choice: ExploreChoice = { ...EXPLORE_START, entity: "deals", group: "pipeline" };
  const body: AggregateBody = { entity: "deals", measure: "count", total: 3, groups: [{ key: "p1", label: "p1", value: 3 }] };
  it("opens no list from any row of a deal report, and says why", () => {
    const view = viewOf({ explore: choice });
    const scope = drillScope(choice, view, null, body);
    expect(scope.unknown).toBe(true);
    for (const key of ["p1", undefined, null]) {
      const out = drill(choice, view, key, FIELDS, scope);
      expect(out.view).toBeNull();
      expect(out.why).toBe(NO_LINK_UNKNOWN);
    }
    // A report of another kind has no pipeline to know.
    expect(drillScope({ ...choice, entity: "leads", group: "status" }, view, null, body).unknown).toBe(false);
    expect(drillScope(choice, view, [PIPE("p1", true)], body).unknown).toBe(false);
  });
});
