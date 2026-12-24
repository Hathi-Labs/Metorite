/**
 * STU-LY-7c-2 fence: one group of a chart tile as list conditions (`studio_layouts.md` LY-7, task 5113).
 *
 * `__fixtures__/bucketCases.json` holds the cases. This file holds the TS module to each case, and
 * `tests/unit/test_studio_chart_bucket_r8.py` runs each case on a real database (R8).
 *
 * Mutation 1: give a month its first day only. "each case of the fixture" turns red.
 * Mutation 2: link a select value that is not an option. "a select value that is no option" turns red.
 * Mutation 3: set `CHECKBOX_NO_LINKS` to false. "each case of the fixture" turns red on the "No" case.
 * Mutation 4: add `scatter` to `LINK_KINDS`. "the kinds" turns red.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import {
  LINK_KINDS, bucketConditions, bucketWords, chartGroupOf, encodeBucket, type BucketField,
} from "./bucketFilter";

interface Case { field: string; grain: "day" | "month" | null; key: unknown; bucket: string; conditions: unknown[] | null }
const FIXTURE = JSON.parse(readFileSync(resolve(__dirname, "__fixtures__/bucketCases.json"), "utf8")) as {
  fields: BucketField[]; groups: { field: string; bucket?: string }[]; cases: Case[];
};
const fieldOf = (key: string) => FIXTURE.fields.find((f) => f.key === key)!;

describe("each case of the fixture", () => {
  it.each(FIXTURE.cases.map((c) => [`${c.field} ${c.grain ?? ""} ${JSON.stringify(c.key)}`, c] as const))("%s", (_name, c) => {
    expect(encodeBucket(c.key)).toBe(c.bucket);
    const group = chartGroupOf({ field: c.field, ...(c.grain === "month" ? { bucket: "month" } : {}) }, FIXTURE.fields);
    expect(group).not.toBeNull();
    expect(group!.grain).toBe(c.grain);
    expect(bucketConditions(group, c.bucket)).toEqual(c.conditions);
  });
  it("covers each field kind that a chart groups by, the group with no value, and both checkbox states", () => {
    const kinds = new Set(FIXTURE.cases.filter((c) => c.conditions).map((c) => fieldOf(c.field).type));
    expect([...kinds].sort()).toEqual(["checkbox", "date", "datetime", "email", "number", "relation", "select", "text"]);
    expect(FIXTURE.cases.some((c) => c.bucket === "e" && c.conditions)).toBe(true);
    expect(FIXTURE.cases.filter((c) => c.field === "paid").map((c) => c.bucket).sort()).toEqual(["v.false", "v.true"]);
  });
});

describe("the group of a chart source", () => {
  const F: BucketField[] = [
    { key: "stage", type: "select", options: ["a"], hot: true },
    { key: "cold", type: "text" },
    { key: "tags", type: "select", hot: true, many: true },
    { key: "fee", type: "money", hot: true },
    { key: "at", type: "datetime", hot: true },
  ];
  it("takes a hot field of one value of a group type, by key or by an object with a key", () => {
    expect(chartGroupOf({ field: "stage" }, F)?.field.key).toBe("stage");
    expect(chartGroupOf({ field: { key: "stage" } }, F)?.grain).toBeNull();
    expect(chartGroupOf({ field: "at" }, F)?.grain).toBe("day");
    expect(chartGroupOf({ field: "at", bucket: "month" }, F)?.grain).toBe("month");
  });
  it("gives null for no group, a cold field, a many field, money, a bad bucket, or a bucket on a text", () => {
    for (const g of [null, undefined, "stage", [], { field: "nope" }, { field: "cold" }, { field: "tags" }, { field: "fee" },
      { field: "at", bucket: "week" }, { field: "stage", bucket: "day" }]) {
      expect(chartGroupOf(g, F)).toBeNull();
    }
  });
});

describe("the bucket value", () => {
  it("a key with no plain form, an empty text, or a text over 200 characters has no bucket", () => {
    expect(encodeBucket("")).toBeNull();
    expect(encodeBucket({})).toBeNull();
    expect(encodeBucket(Number.NaN)).toBeNull();
    expect(encodeBucket("x".repeat(201))).toBeNull();
    expect(encodeBucket("x".repeat(200))).toBe(`v.${"x".repeat(200)}`);
    expect(encodeBucket("a\u0007b")).toBeNull();
  });
  it("a hostile bucket builds nothing", () => {
    const g = chartGroupOf({ field: "name" }, FIXTURE.fields);
    for (const b of ["", "v.", "x", "ee", 3, null, "v.a\u0000"]) expect(bucketConditions(g, b)).toBeNull();
    expect(bucketConditions(null, "v.a")).toBeNull();
  });
  it("a select value that is no option builds nothing, so the list read is never refused", () => {
    expect(bucketConditions(chartGroupOf({ field: "stage" }, FIXTURE.fields), "v.gone")).toBeNull();
  });
  it("a number links only when its text goes to a number and back with no change", () => {
    const g = chartGroupOf({ field: "qty" }, FIXTURE.fields);
    expect(bucketConditions(g, "v.10")).toEqual([{ field: "qty", op: "eq", value: 10 }]);
    for (const b of ["v.1e3", "v.1.50", "v.12345678901234567890", "v.abc"]) expect(bucketConditions(g, b)).toBeNull();
  });
  it("a checkbox has no group with no value, and a date needs a real day or month", () => {
    expect(bucketConditions(chartGroupOf({ field: "paid" }, FIXTURE.fields), "e")).toBeNull();
    const day = chartGroupOf({ field: "due" }, FIXTURE.fields);
    expect(bucketConditions(day, "v.2026-02-30")).toBeNull();
    expect(bucketConditions(day, "v.2026-02")).toBeNull();
    const month = chartGroupOf({ field: "due", bucket: "month" }, FIXTURE.fields);
    expect(bucketConditions(month, "v.2026-13")).toBeNull();
    expect(bucketConditions(month, "v.2024-02")).toEqual([
      { field: "due", op: "gte", value: "2024-02-01" }, { field: "due", op: "lte", value: "2024-02-29" }]);
  });
});

describe("the words of the chip", () => {
  it("names the field and the group in the words of the chart", () => {
    expect(bucketWords(chartGroupOf({ field: "stage" }, FIXTURE.fields), "v.won")).toBe("Stage: won");
    expect(bucketWords(chartGroupOf({ field: "due", bucket: "month" }, FIXTURE.fields), "v.2026-10")).toBe("Due: Oct 2026");
    expect(bucketWords(chartGroupOf({ field: "paid" }, FIXTURE.fields), "v.false")).toBe("Paid: No");
    expect(bucketWords(chartGroupOf({ field: "paid" }, FIXTURE.fields), "v.true")).toBe("Paid: Yes");
    expect(bucketWords(chartGroupOf({ field: "name" }, FIXTURE.fields), "e")).toBe("Name: (none)");
    expect(bucketWords(chartGroupOf({ field: "stage" }, FIXTURE.fields), "v.gone")).toBeNull();
  });
});

describe("the kinds", () => {
  it("a kind that draws one mark for each group links, and scatter, box, heatmap, radar and waterfall do not", () => {
    expect([...LINK_KINDS].sort()).toEqual(["area", "bar", "calendar", "donut", "funnel", "gantt", "line", "progress"]);
    for (const k of ["scatter", "box", "heatmap", "radar", "waterfall"]) expect(LINK_KINDS.has(k)).toBe(false);
  });
});
