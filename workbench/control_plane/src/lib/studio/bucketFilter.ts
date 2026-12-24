/**
 * The group of a chart tile as list conditions (STU-LY-7c-2, `studio_layouts.md` §5 L4). Pure: no React, no I/O.
 *
 * A click on a bar, a slice or a point of a dashboard chart opens the list of that group. The URL holds the group
 * as one `bucket` key (`PageState.bucket`): `e` for the group with no value, or `v.` and the key of the group. The
 * list page builds the conditions again from the manifest: the field and the grain come from the `group_by` of the
 * tile source, never from the URL.
 *
 * **The rules match the store (`objects_store.aggregate_records`).** The group with no value is `is_empty`. A text,
 * an email, a relation and a select are `eq`. A number is `eq` only when its text goes to a number and back with no
 * change. A date or a datetime groups by the UTC day or month, and the store reads a day value as the whole UTC day
 * (`acb_common/studio_query.py`, `_time`). So a day is `gte` and `lte` that day, and a month is `gte` its first day
 * and `lte` its last day. A checkbox with no value joins the "No" group, and `eq false` matches a record with no
 * value too. `test_studio_chart_bucket_r8.py` runs each case of `__fixtures__/bucketCases.json` on a real database.
 *
 * **No link.** The "Other" group, a group that the chart does not draw, and the kinds that draw no group as one
 * mark (scatter, box, heatmap, radar, waterfall) get no link. A key that this module cannot turn into conditions
 * gets no link either. Fence: `bucketFilter.test.ts`.
 */
import { keyLabel } from "./aggregateModel";
import { isBucket } from "./pageState";

/** The chart kinds whose marks are groups of the aggregate, one mark for each label. */
export const LINK_KINDS: ReadonlySet<string> = new Set([
  "bar", "line", "area", "donut", "progress", "funnel", "calendar", "gantt",
]);

/**
 * True: the "No" group of a checkbox gets a link. The store adds a record with no value to the "No" group, and
 * `eq false` matches that record too. `test_studio_chart_bucket_r8.py` holds this on a real database.
 */
export const CHECKBOX_NO_LINKS = true;

/** The types that a group may read (`studio_query.GROUP_TYPES`). */
const GROUP_TYPES = new Set(["text", "email", "select", "relation", "number", "checkbox", "date", "datetime"]);

export type Grain = "day" | "month" | null;

export interface BucketField {
  key: string;
  type: string;
  label?: string | null;
  options?: readonly unknown[] | null;
  hot?: boolean;
  many?: boolean;
}

/** The group of a chart source: the field, and the grain of a date or a datetime. */
export interface ChartGroup {
  field: BucketField;
  grain: Grain;
}

export interface BucketCondition {
  field: string;
  op: "eq" | "gte" | "lte" | "is_empty";
  value: unknown;
}

const DAY = /^\d{4}-\d{2}-\d{2}$/;
const MONTH = /^\d{4}-\d{2}$/;

/**
 * The group of a chart source, from its `group_by` and the fields of the read object. `null` when the source has no
 * group, or the group is not a hot field of one value of a type that the store groups by.
 */
export function chartGroupOf(groupBy: unknown, fields: readonly BucketField[] | null | undefined): ChartGroup | null {
  if (!groupBy || typeof groupBy !== "object" || Array.isArray(groupBy)) return null;
  const g = groupBy as { field?: unknown; bucket?: unknown };
  const key = typeof g.field === "string" ? g.field
    : g.field && typeof g.field === "object" && typeof (g.field as { key?: unknown }).key === "string" ? (g.field as { key: string }).key : null;
  const field = key ? (fields ?? []).find((f) => f.key === key) : undefined;
  if (!field || !GROUP_TYPES.has(field.type) || field.hot !== true || field.many === true) return null;
  if (field.type === "date" || field.type === "datetime") {
    if (g.bucket !== undefined && g.bucket !== null && g.bucket !== "day" && g.bucket !== "month") return null;
    return { field, grain: g.bucket === "month" ? "month" : "day" };
  }
  return g.bucket === undefined || g.bucket === null ? { field, grain: null } : null;
}

/** The `bucket` value of a group key, or `null` when the key has no plain form. */
export function encodeBucket(key: unknown): string | null {
  if (key === null || key === undefined) return "e";
  let text: string | null = null;
  if (typeof key === "boolean") text = key ? "true" : "false";
  else if (typeof key === "number" && Number.isFinite(key)) text = String(key);
  else if (typeof key === "string" && key !== "") text = key;
  const out = text === null ? null : `v.${text}`;
  return out && isBucket(out) ? out : null;
}

/** A real calendar day, as `YYYY-MM-DD`. The text is a calendar day, so no clock or zone reads it. */
function realDay(s: string): boolean {
  if (!DAY.test(s)) return false;
  const y = Number(s.slice(0, 4));
  const m = Number(s.slice(5, 7));
  const d = Number(s.slice(8, 10));
  return m >= 1 && m <= 12 && d >= 1 && d <= daysIn(y, m);
}

/** The count of days in the month `m` (1 to 12) of the year `y`. */
function daysIn(y: number, m: number): number {
  return new Date(Date.UTC(y, m, 0)).getUTCDate();
}

/** The last day of a month `YYYY-MM`. */
function lastDay(month: string): string {
  return `${month}-${String(daysIn(Number(month.slice(0, 4)), Number(month.slice(5, 7)))).padStart(2, "0")}`;
}

/**
 * The conditions that keep the records of one group, or `null` when the group gets no link. The read of the list
 * adds them after the tile filter and the period (`tileListFilter`).
 */
export function bucketConditions(group: ChartGroup | null, bucket: unknown): BucketCondition[] | null {
  if (!group || !isBucket(bucket)) return null;
  const { key, type, options } = group.field;
  if (bucket === "e") return type === "checkbox" ? null : [{ field: key, op: "is_empty", value: true }];
  const v = bucket.slice(2);
  switch (type) {
    case "text":
    case "email":
    case "relation":
      return [{ field: key, op: "eq", value: v }];
    case "select":
      return Array.isArray(options) && options.includes(v) ? [{ field: key, op: "eq", value: v }] : null;
    case "number": {
      const n = Number(v);
      return Number.isFinite(n) && String(n) === v ? [{ field: key, op: "eq", value: n }] : null;
    }
    case "checkbox":
      if (v === "true") return [{ field: key, op: "eq", value: true }];
      return v === "false" && CHECKBOX_NO_LINKS ? [{ field: key, op: "eq", value: false }] : null;
    case "date":
    case "datetime":
      if (group.grain === "day" && realDay(v)) return [{ field: key, op: "gte", value: v }, { field: key, op: "lte", value: v }];
      if (group.grain === "month" && MONTH.test(v) && realDay(`${v}-01`)) {
        return [{ field: key, op: "gte", value: `${v}-01` }, { field: key, op: "lte", value: lastDay(v) }];
      }
      return null;
    default:
      return null;
  }
}

/** The words of one group for the list chip: "Stage: Won", "Due: Oct 2026", "Paid: No", "Owner: (none)". */
export function bucketWords(group: ChartGroup | null, bucket: unknown): string | null {
  if (!bucketConditions(group, bucket)) return null;
  const name = group!.field.label?.trim() || group!.field.key;
  const raw = (bucket as string) === "e" ? null : (bucket as string).slice(2);
  const key = group!.field.type === "checkbox" ? raw === "true" : raw;
  return `${name}: ${keyLabel(key)}`;
}
