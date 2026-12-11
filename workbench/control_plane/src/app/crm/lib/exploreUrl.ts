// ── The choices of the Explore screen, as the address of the page (CRX 9a) ──
//
// Each choice is the name and the value of one parameter of `GET /crm/aggregate`:
// `entity`, `measure`, `field`, `group_by`, `group_field` and `bucket`. So the
// address of the page holds the report, and 9b can store the same object as it
// is. The object holds KEYS and never labels, so a rename of a field does not
// break a saved report.
//
// This file imports no other file of the CRM but `types.ts`, because `urlState.ts`
// imports it (a cycle there is a fence: `crmQ6b.test.ts`). The filters are NOT
// here: they are the filters of the view (`q`, `owner`, `cf.*`, the ranges), and
// `serializeView` writes them for each tab.

import { ENTITIES, type EntitySlug } from "./types";

export const EXPLORE_MEASURES = ["count", "sum_amount", "sum", "avg"] as const;
export type ExploreMeasure = (typeof EXPLORE_MEASURES)[number];

/** The buckets of `field_sql.BUCKETS`. The route has no week. */
export const EXPLORE_BUCKETS = ["month", "quarter", "year"] as const;
export type ExploreBucket = (typeof EXPLORE_BUCKETS)[number];

/** The keys of `aggregate.GROUPS`. A deal has all of them, and the rest have fewer (`aggregate._check`). */
export const EXPLORE_GROUPS = [
  "status",
  "owner",
  "pipeline",
  "source",
  "created_month",
  "updated_month",
  "close_month",
] as const;
export type ExploreGroup = (typeof EXPLORE_GROUPS)[number];

export type ExploreChoice = {
  entity: EntitySlug;
  measure: ExploreMeasure;
  /** The number field of a `sum` or an `avg`. Null for the other measures. */
  field: string | null;
  /** A fixed group of the route (`group_by`). At most one of `group` and `groupField`. */
  group: ExploreGroup | null;
  /** A field of the company (`group_field`). */
  groupField: string | null;
  /** The bucket of a date `groupField`. Null for a value group. */
  bucket: ExploreBucket | null;
};

/** What a member sees when Explore opens: the leads of each stage. */
export const EXPLORE_START: ExploreChoice = {
  entity: "leads",
  measure: "count",
  field: null,
  group: "status",
  groupField: null,
  bucket: null,
};

/** The names of the parameters in the address of the page. */
export const EXPLORE_PARAMS = ["x", "xm", "xf", "xg", "xgf", "xb"] as const;

function oneOf<T extends string>(list: readonly T[], value: string | null): T | null {
  return value !== null && (list as readonly string[]).includes(value) ? (value as T) : null;
}

/**
 * The choice of an address, or null when it names no Explore. Tolerant: an
 * address is shared, and somebody edits it by hand. A choice that cannot be a
 * request becomes the nearest one that can, and never a 422.
 */
export function parseExplore(params: URLSearchParams): ExploreChoice | null {
  const entity = oneOf(ENTITIES, params.get("x"));
  if (!entity) return null;
  let measure = oneOf(EXPLORE_MEASURES, params.get("xm")) ?? "count";
  const field = params.get("xf") || null;
  // A `sum` or an `avg` of nothing is a 422 of the route, so it reads as a count.
  if ((measure === "sum" || measure === "avg") && !field) measure = "count";
  const groupField = params.get("xgf") || null;
  const group = groupField ? null : oneOf(EXPLORE_GROUPS, params.get("xg"));
  return {
    entity,
    measure,
    field: measure === "sum" || measure === "avg" ? field : null,
    group,
    groupField,
    // Only a field has a bucket, and the route refuses a bucket with `group_by`.
    bucket: groupField ? oneOf(EXPLORE_BUCKETS, params.get("xb")) : null,
  };
}

/** The choice as parameters of the address. Defaults are written too: a report is a full sentence. */
export function writeExplore(params: URLSearchParams, choice: ExploreChoice): void {
  params.set("x", choice.entity);
  if (choice.measure !== "count") params.set("xm", choice.measure);
  if (choice.field && (choice.measure === "sum" || choice.measure === "avg")) params.set("xf", choice.field);
  if (choice.groupField) {
    params.set("xgf", choice.groupField);
    if (choice.bucket) params.set("xb", choice.bucket);
  } else if (choice.group) {
    params.set("xg", choice.group);
  }
}

/** True when two choices are one report. */
export function sameExplore(a: ExploreChoice | null | undefined, b: ExploreChoice | null | undefined): boolean {
  if (!a || !b) return !a && !b;
  return (
    a.entity === b.entity && a.measure === b.measure && a.field === b.field &&
    a.group === b.group && a.groupField === b.groupField && a.bucket === b.bucket
  );
}
