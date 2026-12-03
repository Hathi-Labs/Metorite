// CRM-UI-1a (task 4600): several values of one picklist filter, and the
// date presets of a range filter.
//
// The runner has no DOM, so a click cannot run here. Each decision of a click
// lives in a pure function, and this file tests it there. A source check
// holds the wire that a pure test cannot see: the editor in `FilterBar.tsx`.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

import { setCustom, toggleCustom } from "@/lib/filterModel";

import type { FieldDef } from "../lib/fields";
import {
  DATE_PRESETS,
  applyDatePreset,
  datePresetRange,
  pickInOptionOrder,
} from "../lib/filterBar";
import { activeFilterChips, filterFields, rangeText } from "../lib/filterFields";
import { listQuery } from "../lib/filters";
import { applyView, captureView, type SavedView } from "../lib/savedViews";
import { DEFAULT_VIEW, parseView, serializeView, type CrmView } from "../lib/urlState";

const REGION: FieldDef = {
  key: "region",
  label: "Region",
  type: "select",
  options: ["North", "East", "South"],
  position: 0,
  visible: true,
  is_system: false,
} as unknown as FieldDef;

const LEADS: CrmView = { ...DEFAULT_VIEW, tab: "leads", layout: "list" };

describe("several values of one picklist filter (item 1)", () => {
  it("two picks keep both values, in the order of the picks", () => {
    const one = toggleCustom(LEADS, "region", "North");
    const two = toggleCustom(one, "region", "East");
    expect(two.custom.region).toEqual(["North", "East"]);
    expect(LEADS.custom).toEqual({});
  });

  it("a second pick of a value removes it, and the last removal drops the key", () => {
    const two = toggleCustom(toggleCustom(LEADS, "region", "North"), "region", "East");
    expect(toggleCustom(two, "region", "North").custom.region).toEqual(["East"]);
    const none = toggleCustom(toggleCustom(two, "region", "North"), "region", "East");
    expect(Object.hasOwn(none.custom, "region")).toBe(false);
  });

  it("refuses a value with a comma, because the wire splits on commas", () => {
    const view = toggleCustom(LEADS, "region", "North, West");
    expect(view).toBe(LEADS);
  });

  it("leaves setCustom as it was: one value, for AI Studio", () => {
    const two = toggleCustom(toggleCustom(LEADS, "region", "North"), "region", "East");
    expect(setCustom(two, "region", "South").custom.region).toEqual(["South"]);
    expect(Object.hasOwn(setCustom(two, "region", "").custom, "region")).toBe(false);
  });

  it("two picks send custom.<key>.in=A,B", () => {
    const two = toggleCustom(toggleCustom(LEADS, "region", "North"), "region", "East");
    expect(listQuery("leads", two)["custom.region.in"]).toBe("North,East");
  });

  it("the chip names both values", () => {
    const two = toggleCustom(toggleCustom(LEADS, "region", "North"), "region", "East");
    const fields = filterFields("leads", [{ def: REGION, kind: "options" }]);
    const chip = activeFilterChips(two, fields).find((c) => c.id === "custom:region");
    expect(chip?.label).toBe("Region: North, East");
  });

  it("a saved view keeps both values, and so does the URL", () => {
    const two = toggleCustom(toggleCustom(LEADS, "region", "North"), "region", "East");
    const state = captureView(two, null, null);
    const saved = {
      id: "v1",
      name: "Two regions",
      shared: false,
      mine: true,
      position: 0,
      entity: "leads",
      owner_email: "asha@kite.co",
      ...state,
    } as SavedView;
    expect(applyView(saved).custom.region).toEqual(["North", "East"]);
    expect(parseView(serializeView(two)).custom.region).toEqual(["North", "East"]);
  });

  it("the picklist editor ticks house checkboxes through toggleCustom", () => {
    const src = readFileSync(fileURLToPath(new URL("./FilterBar.tsx", import.meta.url)), "utf-8");
    expect(src).toMatch(/from "@\/components\/ui\/Checkbox"/);
    // Task 4638: `pickInOptionOrder` calls `toggleCustom`, then orders the values.
    expect(src).toMatch(/pickInOptionOrder\(view, def\.key, /);
    expect(src).not.toMatch(/type="checkbox"/);
    // The picklist editor no longer reads only the first value.
    expect(src).not.toMatch(/value=\{chosen\[0\] \?\? ANY\}\s*options=\{\[\s*\{ value: ANY, label: `Any \$\{def\.label/);
  });
});

describe("the date presets (item 2)", () => {
  // Wednesday 19 November 2026, 10:00 local time.
  const NOW = new Date(2026, 10, 19, 10, 0, 0);

  it("offers Today, This week, This month and Last 30 days", () => {
    expect(DATE_PRESETS.map((p) => p.label)).toEqual([
      "Today",
      "This week",
      "This month",
      "Last 30 days",
    ]);
  });

  it("no name says that the range rolls, because a saved view keeps fixed dates", () => {
    for (const p of DATE_PRESETS) {
      expect(p.label).not.toMatch(/roll|moving|always|auto|relative/i);
    }
  });

  it("each preset gives a From and a To in the member's local date", () => {
    expect(datePresetRange("today", NOW)).toEqual({ from: "2026-11-19", to: "2026-11-19" });
    // The week starts on Monday, as the Calendar's `startOfWeek` does.
    expect(datePresetRange("week", NOW)).toEqual({ from: "2026-11-16", to: "2026-11-22" });
    expect(datePresetRange("month", NOW)).toEqual({ from: "2026-11-01", to: "2026-11-30" });
    expect(datePresetRange("last30", NOW)).toEqual({ from: "2026-10-21", to: "2026-11-19" });
  });

  it("a Sunday is the last day of its week", () => {
    const sunday = new Date(2026, 10, 22, 23, 30);
    expect(datePresetRange("week", sunday)).toEqual({ from: "2026-11-16", to: "2026-11-22" });
  });

  it("the date is local, not UTC, near midnight", () => {
    const late = new Date(2026, 0, 1, 0, 15);
    expect(datePresetRange("today", late)).toEqual({ from: "2026-01-01", to: "2026-01-01" });
    expect(datePresetRange("month", late)).toEqual({ from: "2026-01-01", to: "2026-01-31" });
  });

  it("a preset fills both dates, and the chip shows them", () => {
    const view = applyDatePreset(LEADS, "created_from", "created_to", "month", NOW);
    expect(view.ranges).toEqual({ created_from: "2026-11-01", created_to: "2026-11-30" });
    const chip = activeFilterChips(view, filterFields("leads", []), 2026).find(
      (c) => c.id === "range:created",
    );
    expect(chip?.label).toBe(`Created: ${rangeText("2026-11-01", "2026-11-30", 2026)}`);
    expect(chip?.label).toBe("Created: 1 Nov–30 Nov");
  });

  it("the date editor draws one button for each preset", () => {
    const src = readFileSync(fileURLToPath(new URL("./FilterBar.tsx", import.meta.url)), "utf-8");
    expect(src).toMatch(/DATE_PRESETS\.map\(/);
    expect(src).toMatch(/applyDatePreset\(/);
  });
});

describe("the follow-ups of the review of task 4600 (task 4638)", () => {
  const SRC = () =>
    readFileSync(fileURLToPath(new URL("./FilterBar.tsx", import.meta.url)), "utf-8");
  const OPTIONS = ["North", "East", "South"];

  it("a pick keeps the values in option order, so a saved view stays the same", () => {
    const two = pickInOptionOrder(LEADS, "region", "South", OPTIONS);
    const three = pickInOptionOrder(two, "region", "North", OPTIONS);
    expect(three.custom.region).toEqual(["North", "South"]);
    // Untick and tick again: the order does not change.
    const off = pickInOptionOrder(three, "region", "North", OPTIONS);
    const on = pickInOptionOrder(off, "region", "North", OPTIONS);
    expect(on.custom.region).toEqual(["North", "South"]);
    expect(serializeView(on)).toBe(serializeView(three));
  });

  it("a value that the field no longer lists goes last, in its old order", () => {
    const old: CrmView = { ...LEADS, custom: { region: ["West", "Central", "South"] } };
    const next = pickInOptionOrder(old, "region", "North", OPTIONS);
    expect(next.custom.region).toEqual(["North", "South", "West", "Central"]);
  });

  it("the last untick still drops the key", () => {
    const one = pickInOptionOrder(LEADS, "region", "East", OPTIONS);
    const none = pickInOptionOrder(one, "region", "East", OPTIONS);
    expect(Object.hasOwn(none.custom, "region")).toBe(false);
  });

  it("toggleCustom removes a comma value that the view already holds", () => {
    const old: CrmView = { ...LEADS, custom: { region: ["North, West", "East"] } };
    expect(toggleCustom(old, "region", "North, West").custom.region).toEqual(["East"]);
    // Adding one stays refused.
    expect(toggleCustom(LEADS, "region", "North, West")).toBe(LEADS);
  });

  it("the picklist editor orders each pick, and shows the comma reason as text", () => {
    const src = SRC();
    expect(src).toMatch(/pickInOptionOrder\(view, def\.key, /);
    expect(src).toMatch(/A value with a comma cannot be a filter\./);
    // The reason is visible text, not only a tip on a box that is off.
    expect(src).not.toMatch(/title=\{comma \?/);
    expect(src).toMatch(/disabled=\{comma && !ticked\}/);
  });

  it("the date editor says that a day is a day in the CRM's time zone", () => {
    expect(SRC()).toMatch(/Days count in the CRM&apos;s time zone\.|Days count in the CRM's time zone\./);
  });
});
