// ── Explore: build your own number (CRX 9a, task 6149) ─────────────────────
//
// `GET /crm/aggregate` answers one measure, by one group, over the filters. This
// file turns the choices of a member into the parameters of that route, and the
// answer into rows, charts and links. ⚠️ **It computes no figure.** Each number
// is the one of the route, and two currencies never add up: the route gives the
// money of each currency apart, and this file keeps them apart.
//
// One query grammar: the filters are `exportQuery(entity, view)` of `filters.ts`,
// the builder of the list. So the total here counts the rows of the list with the
// same filters, and a press opens that list. The chat tool `crm_aggregate` sends
// the same parameters (`tests/unit/test_crm_explore.py` compares them).
//
// Pure, so the wording and the parameters have tests without a browser.
// Fence: `components/crmExplore.test.ts`.

import { exportQuery } from "./filters";
import { money } from "./format";
import { pickable, type FieldDef } from "./fields";
import { groupFits, type ExploreBucket, type ExploreChoice, type ExploreGroup } from "./exploreUrl";
import { defaultDeal } from "./pipelines";
import type { DealPipeline } from "./types";
import { DEFAULT_VIEW, type CrmView } from "./urlState";
import type { EntitySlug } from "./types";

export { EXPLORE_START, parseExplore, sameExplore, writeExplore } from "./exploreUrl";
export type { ExploreBucket, ExploreChoice, ExploreGroup, ExploreMeasure } from "./exploreUrl";

// ── What the route answers ─────────────────────────────────────────────────

export type CurrencyValue = { currency: string; value: number | null };
export type CurrencyTotal = { currency: string; total: number | null; other: number | null };

export type AggregateGroup = {
  key: string | null;
  label: string;
  value: number | null;
  /** The value in each currency that is not the primary one. Absent with one currency. */
  others?: CurrencyValue[];
};

export type AggregateBody = {
  entity: string;
  measure: string;
  group_by?: string | null;
  group_field?: string | null;
  field?: string | null;
  field_type?: string | null;
  field_label?: string | null;
  group_field_label?: string | null;
  group_field_type?: string | null;
  bucket?: string | null;
  groups: AggregateGroup[];
  total: number | null;
  other?: number | null;
  /** The currency of `total` and of each `value`: for `sum_amount` on deals only. */
  currency?: string | null;
  others?: CurrencyTotal[];
  omitted?: number;
  zone?: string;
  values?: number | null;
  records?: number | null;
};

// ── The words of the choices ───────────────────────────────────────────────

export const ENTITY_WORDS: Record<EntitySlug, string> = {
  leads: "Leads",
  deals: "Deals",
  contacts: "Contacts",
  organizations: "Companies",
};

/** The fixed groups of the route, with the kinds of record that have each one (`aggregate._check`). */
const GROUP_WORDS: Record<ExploreGroup, { label: string }> = {
  status: { label: "Stage" },
  owner: { label: "Owner" },
  pipeline: { label: "Pipeline" },
  source: { label: "Source" },
  created_month: { label: "Month created" },
  updated_month: { label: "Month changed" },
  close_month: { label: "Month to close" },
};

export type Option = { value: string; label: string };

export function entityOptions(): Option[] {
  return (Object.keys(ENTITY_WORDS) as EntitySlug[]).map((value) => ({ value, label: ENTITY_WORDS[value] }));
}

/** The stage word of a kind: a lead has a status, and a deal has a stage. */
export function stageWord(entity: EntitySlug): string {
  return entity === "leads" ? "Status" : "Stage";
}

/** The types of a field that a `sum` or an `avg` reads (`field_sql.MEASURE_TYPES`). */
const NUMBER_TYPES = ["number", "decimal", "currency", "percent"] as const;
/** The types that group by value (`field_sql.VALUE_GROUP_TYPES`). */
const VALUE_TYPES = ["select", "boolean", "lookup"] as const;
/** The types that group by a bucket (`field_sql.DATE_TYPES`). */
const DATE_TYPES = ["date", "datetime"] as const;

const isNumber = (d: FieldDef) => (NUMBER_TYPES as readonly string[]).includes(d.type);
const isValue = (d: FieldDef) => (VALUE_TYPES as readonly string[]).includes(d.type);
const isDate = (d: FieldDef) => (DATE_TYPES as readonly string[]).includes(d.type);

export type Fields = {
  /** The number fields: a `sum` or an `avg` reads one. */
  numbers: FieldDef[];
  /** The fields that group by value, and the dates that group by a bucket. */
  groups: FieldDef[];
  /** Each field that cannot be a group, with the reason in plain words. A number is still a measure. */
  left: { key: string; label: string; why: string }[];
};

/** The reason a field cannot group. Plain words, with the cause. */
export function whyNotGrouped(def: FieldDef): string {
  switch (def.type) {
    case "multiselect":
      return "It takes several values, so one record would count in several groups.";
    case "text":
    case "textarea":
    case "email":
    case "phone":
    case "url":
      return "Free text has a different value on nearly every record, so each group would hold one record.";
    default:
      return isNumber(def)
        ? "It is a number, so each record would fall in a group of its own. Add it up or average it instead."
        : "This kind of field cannot be grouped.";
  }
}

/** The reason a field cannot be added up or averaged. */
export function whyNotNumber(def: FieldDef): string {
  return `It holds ${def.type === "date" || def.type === "datetime" ? "dates" : "words, not numbers"}, so it cannot be added up or averaged.`;
}

/** The fields of one kind of record that Explore offers, and each one that it leaves out. */
export function exploreFields(defs: FieldDef[] | null | undefined): Fields {
  const numbers: FieldDef[] = [];
  const groups: FieldDef[] = [];
  const left: Fields["left"] = [];
  for (const def of pickable(defs)) {
    if (isNumber(def)) numbers.push(def);
    if (isValue(def) || isDate(def)) groups.push(def);
    // A number is added up or averaged, never grouped. A field of another kind is neither.
    if (isNumber(def)) left.push({ key: def.key, label: def.label, why: whyNotGrouped(def) });
    else if (!isValue(def) && !isDate(def)) {
      left.push({ key: def.key, label: def.label, why: `${whyNotGrouped(def)} ${whyNotNumber(def)}` });
    }
  }
  return { numbers, groups, left };
}

/** The fixed groups that a kind of record has, in the order of the route. */
export function groupOptions(entity: EntitySlug): Option[] {
  return (Object.keys(GROUP_WORDS) as ExploreGroup[])
    .filter((g) => groupFits(entity, g))
    .map((g) => ({ value: g, label: g === "status" ? stageWord(entity) : GROUP_WORDS[g].label }));
}

/** The measures that a kind of record has. A `sum_amount` needs a deal (`aggregate._check`). */
export function measureOptions(entity: EntitySlug, fields: Fields): Option[] {
  const out: Option[] = [{ value: "count", label: "How many" }];
  if (entity === "deals") out.push({ value: "sum_amount", label: "Total amount" });
  if (fields.numbers.length > 0) {
    out.push({ value: "sum", label: "Total of a number field" }, { value: "avg", label: "Average of a number field" });
  }
  return out;
}

/** The buckets of a date field. The route has month, quarter and year, and no week. */
export const BUCKET_OPTIONS: Option[] = [
  { value: "month", label: "By month" },
  { value: "quarter", label: "By quarter" },
  { value: "year", label: "By year" },
];

/** The value of the group picker for a choice: a fixed group, or `field:<key>`. */
export function groupValue(choice: ExploreChoice): string {
  return choice.groupField ? `field:${choice.groupField}` : (choice.group ?? "");
}

/** The choice after the member picks a group. A date field starts on months. */
export function withGroup(choice: ExploreChoice, value: string, fields: Fields): ExploreChoice {
  if (value.startsWith("field:")) {
    const key = value.slice("field:".length);
    const def = fields.groups.find((d) => d.key === key);
    if (!def) return { ...choice, group: null, groupField: null, bucket: null };
    return { ...choice, group: null, groupField: key, bucket: isDate(def) ? (choice.bucket ?? "month") : null };
  }
  const known = groupOptions(choice.entity).some((o) => o.value === value);
  return { ...choice, group: known ? (value as ExploreGroup) : null, groupField: null, bucket: null };
}

/** The choice after the member picks a measure. A number field starts on the first one. */
export function withMeasure(choice: ExploreChoice, value: string, fields: Fields): ExploreChoice {
  if (value === "sum" || value === "avg") {
    const field = fields.numbers.some((d) => d.key === choice.field) ? choice.field : (fields.numbers[0]?.key ?? null);
    return field ? { ...choice, measure: value, field } : { ...choice, measure: "count", field: null };
  }
  const measure = value === "sum_amount" && choice.entity === "deals" ? "sum_amount" : "count";
  return { ...choice, measure, field: null };
}

/**
 * The choice for another kind of record. A field of the old kind means nothing
 * on the new one, so the measure falls back to a count, and a field group falls
 * back to the owner. A fixed group stays when the new kind has it.
 */
export function startFor(entity: EntitySlug, from: ExploreChoice): ExploreChoice {
  const keeps = from.group !== null && groupOptions(entity).some((o) => o.value === from.group);
  return {
    entity,
    measure: from.measure === "sum_amount" && entity === "deals" ? "sum_amount" : "count",
    field: null,
    group: keeps ? from.group : "owner",
    groupField: null,
    bucket: null,
  };
}

/**
 * The view with none of the filters that a record list holds. The pipeline stays: the Reports tab reads it. Explore starts
 * from it, goes back to Reports through it, and "Start again" uses it. A filter of one kind
 * of record means nothing to another kind, and the Reports tab has no field definitions to
 * check a `cf.` filter, so it would wait for them and read nothing.
 */
export function clearRecordFilters(view: CrmView): CrmView {
  return {
    ...view,
    q: "",
    statusId: null,
    includeConverted: false,
    owner: null,
    sort: null,
    dir: "desc",
    source: null,
    ranges: {},
    custom: {},
    linked: {},
    state: null,
    closed: {},
  };
}

/** The view after "Clear the filters" of an empty answer: every filter goes, the picked pipeline too. */
export function clearForEmpty(view: CrmView, choice: ExploreChoice): CrmView {
  return { ...clearRecordFilters(view), pipelineId: null, explore: choice };
}

/** The view that a member sees on Back: the Reports tab, with no Explore and no record filter. */
export function backToReports(view: CrmView): CrmView {
  return { ...clearRecordFilters(view), explore: null };
}

/** The view that Explore opens on: the start choice, with no record filter. */
export function openExplore(view: CrmView, start: ExploreChoice): CrmView {
  return { ...clearRecordFilters(view), explore: start };
}

/** True while the Explore screen holds the Reports tab: the Reports tab reads nothing then. */
export function exploreHoldsReports(view: Pick<CrmView, "tab" | "explore">, flag: boolean): boolean {
  return view.tab === "reports" && flag && Boolean(view.explore);
}

/**
 * What Refresh and the live refresh load on the Reports tab, besides the token that the funnel and Explore read
 * again by (the caller bumps it). While Explore is open they load no hidden Reports: a failed hidden read would
 * put a banner over Explore.
 */
export function reloadReportsTab(
  view: Pick<CrmView, "tab" | "explore">,
  flag: boolean,
  act: { clearNotice: () => void; loadReports: () => void },
): void {
  if (exploreHoldsReports(view, flag)) return;
  act.clearNotice();
  act.loadReports();
}

/** The choice with a bucket that the group field takes: a date has one (month at first), and a value field has none. */
export function fitBucket(choice: ExploreChoice, fields: Fields | null): ExploreChoice {
  if (!choice.groupField || !fields) return choice;
  const def = fields.groups.find((d) => d.key === choice.groupField);
  if (!def) return choice;
  const bucket = isDate(def) ? (choice.bucket ?? "month") : null;
  return bucket === choice.bucket ? choice : { ...choice, bucket };
}

/** The view after a new kind of record: the choice, and no filter that names a field of the old kind. */
export function withEntity(view: CrmView, entity: EntitySlug): CrmView {
  const old = view.explore;
  if (!old || old.entity === entity) return view;
  return {
    ...view,
    explore: startFor(entity, old),
    statusId: null,
    source: null,
    ranges: {},
    custom: {},
    sort: null,
    includeConverted: false,
    pipelineId: null,
  };
}

/** Does the choice still make sense with these fields? Returns the reason in plain words, or null. */
export function unfit(choice: ExploreChoice, fields: Fields | null): string | null {
  if (!fields) return null;
  if ((choice.measure === "sum" || choice.measure === "avg") && !fields.numbers.some((d) => d.key === choice.field)) {
    return "The number field of this report is gone or is not a number, so the report cannot be worked out.";
  }
  if (choice.groupField && !fields.groups.some((d) => d.key === choice.groupField)) {
    return "The field that this report groups by is gone or cannot be grouped, so the report cannot be worked out.";
  }
  return null;
}

// ── The request ────────────────────────────────────────────────────────────

/**
 * The parameters of `GET /crm/aggregate` for a choice and the filters of a view.
 *
 * The filters are the ones of the list (`exportQuery`), so the total counts the
 * rows of the list. The sort and the page are not filters of a report, so they
 * never go. The pipeline goes for deals only, as the list narrows by it.
 */
export function exploreQuery(choice: ExploreChoice, view: CrmView): Record<string, string> {
  const clean: CrmView = {
    ...view,
    // Only the deals list narrows to a pipeline (`resolvePipeline`). A lead list covers every one.
    pipelineId: choice.entity === "deals" ? view.pipelineId : null,
    sort: null,
    linked: {},
    state: null,
    closed: {},
    // Leads that became deals stay out, as they stay out of the list (`filters.ts`).
    includeConverted: false,
  };
  const filters: Record<string, string | number | boolean | undefined> = { ...exportQuery(choice.entity, clean) };
  delete filters.sort;
  delete filters.dir;
  const query: Record<string, string> = {};
  for (const [k, v] of Object.entries(filters)) if (v !== undefined && v !== "") query[k] = String(v);
  query.entity = choice.entity;
  query.measure = choice.measure;
  if (choice.field && (choice.measure === "sum" || choice.measure === "avg")) query.field = choice.field;
  if (choice.groupField) {
    query.group_field = choice.groupField;
    if (choice.bucket) query.bucket = choice.bucket;
  } else if (choice.group) {
    query.group_by = choice.group;
  }
  return query;
}

/** The text after `?`. The keys sit in one order, so one report has one key. */
export function exploreKey(query: Record<string, string>): string {
  return Object.keys(query)
    .sort()
    .map((k) => `${k}=${query[k]}`)
    .join("&");
}

/**
 * The newest choice wins over a late answer. Each read takes a ticket, and an
 * answer that comes back with an old ticket is dropped. Pure, so it has a test
 * (a vitest run has no DOM).
 */
export function latestOnly(): { next: () => number; isNewest: (ticket: number) => boolean } {
  let latest = 0;
  return { next: () => ++latest, isNewest: (ticket) => ticket === latest };
}

/** What a member reads when a read fails. The words of the route when it sends some. */
export function exploreError(status: number | undefined, _message = ""): string {
  if (status === 503) return "The CRM took too long to work this out. Narrow the filters, or group by something with fewer values, and try again.";
  if (status === 403) return "You cannot read these records.";
  if (status === 422) return "The CRM cannot work this report out with these choices or filters.";
  if (status === 404) return "The CRM could not find this kind of record.";
  return "The CRM did not answer. Try again.";
}

/**
 * True when the route refused the request itself (422). The same request would be refused
 * again, so the screen offers "Start again" and never "Try again".
 */
export function isRefusal(status: number | undefined): boolean {
  return status === 422;
}

/** The choice that "Start again" opens: a count by owner of the same kind of record, with no filter. */
export function startAgain(view: CrmView, choice: ExploreChoice): CrmView {
  return openExplore(view, { entity: choice.entity, measure: "count", field: null, group: "owner", groupField: null, bucket: null });
}

// ── The answer, in rows and charts ─────────────────────────────────────────

/** The word of a measure, for a title: "Total amount", "Average of Score". */
export function measureWords(choice: ExploreChoice, body: AggregateBody | null, defs?: FieldDef[] | null): string {
  if (choice.measure === "sum_amount") return "Total amount";
  if (choice.measure === "count") return "Number of records";
  const label = body?.field_label || defs?.find((d) => d.key === choice.field)?.label || choice.field || "a field";
  return `${choice.measure === "avg" ? "Average" : "Total"} of ${label}`;
}

/** The head of the number column of an answer with no money: the measure, short ("Count", "Total amount"). */
export function columnWord(choice: ExploreChoice, body: AggregateBody | null, defs?: FieldDef[] | null): string {
  if (choice.measure === "count") return "Count";
  return measureWords(choice, body, defs);
}

/** The group, in words: "owner", "Region by month". */
export function groupWords(choice: ExploreChoice, body: AggregateBody | null, defs?: FieldDef[] | null): string | null {
  if (choice.groupField) {
    const label = body?.group_field_label || defs?.find((d) => d.key === choice.groupField)?.label || choice.groupField;
    return choice.bucket ? `${label} by ${choice.bucket}` : label;
  }
  if (!choice.group) return null;
  return (choice.group === "status" ? stageWord(choice.entity) : GROUP_WORDS[choice.group].label).toLowerCase();
}

/** The one line that says what the screen shows: "Deals: total amount, by owner". */
export function exploreTitle(choice: ExploreChoice, body: AggregateBody | null, defs?: FieldDef[] | null): string {
  const by = groupWords(choice, body, defs);
  const measure = measureWords(choice, body, defs);
  return `${ENTITY_WORDS[choice.entity]}: ${measure.charAt(0).toLowerCase()}${measure.slice(1)}${by ? `, by ${by}` : ""}`;
}

/** True when the answer holds money that the route keeps by currency. */
export function isMoney(body: AggregateBody): boolean {
  return Boolean(body.currency);
}

/** The codes of the currencies of an answer, the primary first. Empty when the answer is no money. */
export function currencies(body: AggregateBody): string[] {
  if (!body.currency) return [];
  const seen = new Set<string>([body.currency]);
  for (const t of body.others ?? []) seen.add(t.currency);
  for (const g of body.groups) for (const o of g.others ?? []) seen.add(o.currency);
  return [...seen];
}

/** The number of a group in one currency, or the plain value when the answer is no money. */
export function valueIn(body: AggregateBody, g: AggregateGroup, currency: string | null): number | null {
  if (!currency || currency === body.currency) return g.value;
  return g.others?.find((o) => o.currency === currency)?.value ?? 0;
}

/** The total in one currency. */
export function totalIn(body: AggregateBody, currency: string | null): number | null {
  if (!currency || currency === body.currency) return body.total;
  return body.others?.find((t) => t.currency === currency)?.total ?? 0;
}

/** A number as a member reads it: money with its code, a count with grouping, a field with two decimals at most. */
export function shown(value: number | null | undefined, body: AggregateBody, currency: string | null): string {
  if (value === null || value === undefined) return "No value";
  if (currency) return money(value, currency);
  const fraction = body.measure === "count" || Number.isInteger(value) ? 0 : 2;
  return new Intl.NumberFormat("en-IN", { maximumFractionDigits: fraction }).format(value);
}

export type ExploreRow = {
  key: string | null;
  label: string;
  /** One number for each currency of the answer. With no money, one number. */
  cells: { currency: string | null; text: string }[];
};

/** The rows of the table: each group, then "Other", then the total. Each currency has its own cell. */
export function exploreRows(body: AggregateBody): { rows: ExploreRow[]; other: ExploreRow | null; total: ExploreRow; heads: (string | null)[] } {
  const codes = currencies(body);
  const heads: (string | null)[] = codes.length > 0 ? codes : [null];
  const cells = (pick: (code: string | null) => number | null) =>
    heads.map((code) => ({ currency: code, text: shown(pick(code), body, code) }));
  const rows = body.groups.map((g) => ({ key: g.key, label: g.label || "(none)", cells: cells((c) => valueIn(body, g, c)) }));
  const left = body.omitted ?? 0;
  const other: ExploreRow | null =
    left > 0
      ? {
          key: null,
          label: `Other (${left} more ${left === 1 ? "group" : "groups"})`,
          cells: cells((c) => (!c || c === body.currency ? (body.other ?? 0) : (body.others?.find((t) => t.currency === c)?.other ?? 0))),
        }
      : null;
  const total: ExploreRow = { key: null, label: "All", cells: cells((c) => totalIn(body, c)) };
  return { rows, other, total, heads };
}

/** The most bars of a chart. `kinds.mjs` takes 31 labels, and the table holds the rest. */
export const CHART_BARS = 30;

export const CHART_SCALE = 0.5;

export type ExploreChart = { currency: string | null; spec: Record<string, unknown>; shownGroups: number };

/**
 * One bar chart for each currency of the answer, or one chart for an answer with
 * no money. The chart is the one renderer (`kinds.mjs`): this builds its spec.
 * The spec holds no title: the card names the report, and a caption names the currency.
 * A group with no value in a currency is a zero bar there, and the table says "No value" only for an average.
 */
export function exploreCharts(body: AggregateBody): ExploreChart[] {
  const groups = body.groups.slice(0, CHART_BARS);
  if (groups.length === 0) return [];
  const codes = currencies(body);
  return (codes.length > 0 ? codes : [null]).map((currency) => ({
    currency,
    shownGroups: groups.length,
    spec: {
      type: "bar",
      labels: groups.map((g) => g.label || "(none)"),
      values: groups.map((g) => valueIn(body, g, currency) ?? 0),
    },
  }));
}

/** The line under a chart that cut its bars, or null. */
export function chartNote(body: AggregateBody): string | null {
  const n = body.groups.length;
  if (n <= CHART_BARS) return null;
  return `The chart shows the first ${CHART_BARS} of ${n} groups. The table has all of them.`;
}

/** The line that says the route held back groups, or null. */
export function omittedNote(body: AggregateBody): string | null {
  const left = body.omitted ?? 0;
  if (left <= 0) return null;
  return `${left} more ${left === 1 ? "group is" : "groups are"} in the Other row. Add a filter to see them one by one.`;
}

/** The line about money in more than one currency, or null. */
export function currencyNote(body: AggregateBody): string | null {
  const codes = currencies(body);
  if (codes.length < 2) return null;
  return `This report holds ${codes.join(" and ")}. They are never added together, so each has its own chart and column.`;
}

/** The line about records that have no value in the number field, or null. */
export function emptyFieldNote(body: AggregateBody): string | null {
  if ((body.measure === "avg" || body.measure === "sum") && body.values === 0) {
    return "No record has a value in this field, so there is no number to show.";
  }
  return null;
}

/** True when the answer holds no record at all. */
export function isEmpty(body: AggregateBody): boolean {
  return (body.records ?? (body.total ?? 0)) === 0 && body.groups.every((g) => !g.value);
}

// ── The records behind a number ────────────────────────────────────────────

/** The last day of `YYYY-MM`. */
function monthEnd(month: string): string {
  const [y, m] = month.split("-").map(Number);
  return new Date(Date.UTC(y, m, 0)).toISOString().slice(0, 10);
}

const MONTH = /^\d{4}-\d{2}$/;

/** What a press on a group cannot open, said in plain words. */
export const NO_LINK_OTHER = "The Other row holds many groups, so it has no one list. Add a filter to see them.";
export const NO_LINK_NONE = "This group holds the records with no value, and the list cannot filter on an empty value yet.";
export const NO_LINK_PIPELINES =
  "This company has more than one deal pipeline, and the list shows one at a time. Pick a pipeline above to open these records.";
export const NO_LINK_FIELD = "The list cannot filter by this field yet, so the records of this group do not open.";

/** The filters of a view that a press carries to the list. A kind of record does not take another kind's filters. */
function carry(view: CrmView, entity: EntitySlug): CrmView {
  return {
    ...DEFAULT_VIEW,
    tab: entity,
    layout: "list",
    pipelineId: entity === "deals" ? view.pipelineId : null,
    q: view.q,
    owner: view.owner,
    statusId: entity === "leads" || entity === "deals" ? view.statusId : null,
    source: view.source,
    ranges: view.ranges,
    custom: view.custom,
    // The aggregate counts the leads that the list shows, so a press opens the same list.
    includeConverted: false,
  };
}

/** What the screen knows about the pipelines of the company, for the rows that name one. */
export type DrillScope = {
  /** True for a deal report over two pipelines or more with none picked. */
  many: boolean;
  /** The default pipeline, when deals with no pipeline exist in the answer and the list adds them to it. Else null. */
  unsetIn: string | null;
  /** True for a deal report when the pipelines could not be read: no row can say which list it opens. */
  unknown: boolean;
};

export const NO_SCOPE: DrillScope = { many: false, unsetIn: null, unknown: false };

export const NO_LINK_UNKNOWN = "The pipelines could not be read, so this bar cannot open its list.";

export const NO_LINK_UNSET =
  "Deals with no pipeline show in this pipeline's list, so this bar cannot open alone.";

/** The scope of a deal report: the pipelines of the company and the answer. */
export function drillScope(
  choice: ExploreChoice,
  view: Pick<CrmView, "pipelineId">,
  pipelines: readonly DealPipeline[] | null | undefined,
  body: AggregateBody | null,
): DrillScope {
  const many = choice.entity === "deals" && !!pipelines && pipelines.length >= 2 && !view.pipelineId;
  // The group by pipeline keeps the deals with no pipeline apart, as a "(none)" bar. The list of the default
  // pipeline holds them (`core.pipeline_takes_unset`, with two pipelines or more), or the list holds every
  // deal (one pipeline: `resolvePipeline` gives none). So the bar of the default pipeline opens no list alone.
  const hasNone = body?.groups.some((g) => g.key === null || g.key === "") ?? false;
  const unsetIn = choice.entity === "deals" && choice.group === "pipeline" && hasNone && pipelines ? (defaultDeal(pipelines)?.id ?? null) : null;
  return { many, unsetIn, unknown: choice.entity === "deals" && !pipelines };
}

/** A range of days, narrowed by another: the later start and the earlier end. */
function narrow(
  ranges: CrmView["ranges"],
  fromKey: "created_from" | "updated_from" | "close_from",
  toKey: "created_to" | "updated_to" | "close_to",
  from: string,
  to: string,
): CrmView["ranges"] {
  const has = ranges[fromKey];
  const hasTo = ranges[toKey];
  // ISO days sort as text. The bar counts the records in BOTH the filter and the group.
  return {
    ...ranges,
    [fromKey]: has && has > from ? has : from,
    [toKey]: hasTo && hasTo < to ? hasTo : to,
  };
}

/**
 * The list behind one group: the same filters, and the group as one more filter. A date
 * group NARROWS the date filter of the same kind, never replaces it.
 * Null (with the reason in `why`) for a row that the list cannot show as the bar counts it.
 * `key` null is the group of records with no value, and `undefined` is the "All" row.
 */
export function drill(
  choice: ExploreChoice,
  view: CrmView,
  key: string | null | undefined,
  fields?: Fields | null,
  scope: DrillScope = NO_SCOPE,
): { view: CrmView | null; why: string | null } {
  const base = carry(view, choice.entity);
  // With no pipelines read, the list narrows by a pipeline that this screen cannot name, so no row is safe.
  if (scope.unknown) return { view: null, why: NO_LINK_UNKNOWN };
  // The deals list of a company with two pipelines or more shows one pipeline. Only a row that names one pipeline has a list.
  // No pick opens only the deals with no pipeline, so that row says so and not "pick a pipeline".
  if (choice.group === "pipeline" && (key === null || key === "")) return { view: null, why: NO_LINK_NONE };
  const namesOne = choice.group === "pipeline" && typeof key === "string" && key !== "";
  if (scope.many && !view.pipelineId && !namesOne) return { view: null, why: NO_LINK_PIPELINES };
  if (key === undefined) return { view: base, why: null };
  if (key === null || key === "") return { view: null, why: NO_LINK_NONE };
  const done = (next: CrmView) => ({ view: next, why: null });
  if (choice.groupField) {
    const def = fields?.groups.find((d) => d.key === choice.groupField);
    if (def && (def.type === "select" || def.type === "boolean")) {
      return done({ ...base, custom: { ...base.custom, [def.key]: [key] } });
    }
    return { view: null, why: NO_LINK_FIELD };
  }
  switch (choice.group) {
    case "status":
      return done({ ...base, statusId: key });
    case "owner":
      return done({ ...base, owner: key });
    case "source":
      return done({ ...base, source: key });
    case "pipeline":
      if (scope.unsetIn !== null && key === scope.unsetIn) return { view: null, why: NO_LINK_UNSET };
      return done({ ...base, pipelineId: key });
    case "created_month":
    case "updated_month":
    case "close_month": {
      if (!MONTH.test(key)) return { view: null, why: NO_LINK_FIELD };
      const from = `${key}-01`;
      const to = monthEnd(key);
      const ranges =
        choice.group === "created_month" ? narrow(base.ranges, "created_from", "created_to", from, to)
        : choice.group === "updated_month" ? narrow(base.ranges, "updated_from", "updated_to", from, to)
        : narrow(base.ranges, "close_from", "close_to", from, to);
      return done({ ...base, ranges });
    }
    default:
      return { view: null, why: NO_LINK_FIELD };
  }
}

// ── The filters of the view ────────────────────────────────────────────────

/** True when a view holds a filter that a report reads. For the "Clear" line and the empty answer. */
export function hasFilters(view: CrmView, entity: EntitySlug): boolean {
  // Only the deals list narrows by a pipeline, so no other kind has one as a filter.
  return Boolean(view.q.trim() || view.owner || view.statusId || view.source || (entity === "deals" && view.pipelineId) || Object.keys(view.ranges).length || Object.keys(view.custom).length);
}

export type { EntitySlug, ExploreBucket as Bucket };
