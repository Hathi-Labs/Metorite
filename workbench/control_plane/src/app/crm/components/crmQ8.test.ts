// Filters and saved views in the CRM UI (WS-53 CRM-Q8, spec section 18.5).
// The runner has no DOM, so each component is rendered to a string.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import type { FieldDef } from "../lib/fields";
import { extraQuery, listQuery } from "../lib/filters";
import {
  ME,
  activeCount,
  dateFilters,
  optionsOf,
  ownerOptions,
  picklistDefs,
  pruneFilters,
  setCustom,
  setRange,
} from "../lib/filterBar";
import {
  activeSavedView,
  applyView,
  canEditView,
  captureView,
  clearFilters,
  deleteCopy,
  resolveBareLink,
  stateOf,
  viewDiverges,
  type SavedView,
} from "../lib/savedViews";
import { DEFAULT_VIEW, parseView, serializeView, selectTab, type CrmView } from "../lib/urlState";
import { orderViews } from "@/lib/savedViews";
import CrmRail from "./CrmRail";
import FilterBar from "./FilterBar";
import RecordList from "./RecordList";

const noop = () => undefined;

const saved = (over: Partial<SavedView> = {}): SavedView => ({
  id: "v1",
  entity: "deals",
  name: "Mine",
  owner_email: "ann@x.test",
  shared: false,
  layout: "board",
  filters: { owner: "me", custom: { Region: ["North"] } },
  sort: { key: "amount", dir: "desc" },
  columns: ["Region"],
  pipeline_id: null,
  position: 0,
  mine: true,
  ...over,
});

const region: FieldDef = {
  key: "Region",
  label: "Region",
  type: "select",
  options: [
    { label: "North", value: "North" },
    { label: "South", value: "South" },
  ],
  position: 1,
  visible: true,
  source: "zoho",
  api_name: "Region",
};

// ── The URL grammar ────────────────────────────────────────────────────────

describe("the URL carries the filters and the view", () => {
  it("round trips source, ranges, custom picklists and ?view=", () => {
    const view: CrmView = {
      ...DEFAULT_VIEW,
      tab: "deals",
      layout: "list",
      source: "email",
      ranges: { created_from: "2026-01-01", close_to: "2026-03-01" },
      custom: { Region: ["North", "East"] },
      viewId: "abc",
    };
    const qs = serializeView(view);
    expect(qs).toContain("view=abc");
    expect(qs).toContain("source=email");
    expect(qs).toContain("created_from=2026-01-01");
    expect(qs).toContain("cf.Region=North%2CEast");
    expect(parseView(qs)).toMatchObject({
      source: "email",
      ranges: { created_from: "2026-01-01", close_to: "2026-03-01" },
      custom: { Region: ["North", "East"] },
      viewId: "abc",
    });
  });

  it("drops a hand-edited date, so a bad link cannot become a 422", () => {
    expect(parseView("created_from=tomorrow&close_to=2026-02-30x").ranges).toEqual({});
  });

  it("clears the field filters and the view when the tab changes", () => {
    const next = selectTab(
      { ...DEFAULT_VIEW, source: "email", custom: { Region: ["N"] }, viewId: "abc", owner: "me" },
      "leads",
    );
    expect(next).toMatchObject({ source: null, custom: {}, ranges: {}, viewId: null, owner: "me" });
  });
});

// ── The request ────────────────────────────────────────────────────────────

describe("the list request carries the new filters", () => {
  const view: CrmView = {
    ...DEFAULT_VIEW,
    owner: ME,
    source: "agent",
    ranges: { updated_to: "2026-02-01", close_from: "2026-05-01" },
    custom: { Region: ["North", "East"] },
  };

  it("sends owner=me, the dates and custom.<key>.in", () => {
    expect(listQuery("deals", view)).toMatchObject({
      owner: "me",
      source: "agent",
      updated_to: "2026-02-01",
      close_from: "2026-05-01",
      "custom.Region.in": "North,East",
    });
  });

  it("never sends a close date for an entity without one", () => {
    expect(extraQuery("leads", view)).not.toHaveProperty("close_from");
    expect(extraQuery("leads", view)).toHaveProperty("updated_to");
  });
});

// ── The bar's choices ──────────────────────────────────────────────────────

describe("the filter bar choices", () => {
  it("offers Anyone, Me, the owners of the list and a chosen one that left", () => {
    // CRM-X1: the owners come from `GET /crm/owners`, not from the rows.
    const options = ownerOptions(
      [
        { email: "b@x.test", name: null, member: false },
        { email: "B@x.test", name: null, member: false },
      ],
      "gone@x.test",
    );
    expect(options.map((o) => o.value)).toEqual(["", ME, "b@x.test", "gone@x.test"]);
  });

  it("offers close dates on deals only", () => {
    expect(dateFilters("deals").map((d) => d.label)).toEqual(["Created", "Updated", "Closing"]);
    expect(dateFilters("contacts").map((d) => d.label)).toEqual(["Created", "Updated"]);
  });

  it("lists only picklists that carry options", () => {
    const text: FieldDef = { ...region, key: "T", type: "text", options: null };
    const empty: FieldDef = { ...region, key: "E", options: [] };
    expect(picklistDefs([region, text, empty]).map((d) => d.key)).toEqual(["Region"]);
    expect(optionsOf(region)).toEqual([
      { value: "North", label: "North" },
      { value: "South", label: "South" },
    ]);
  });

  it("sets and clears a picklist, a range and the count", () => {
    let view = setCustom(DEFAULT_VIEW, "Region", "South");
    view = setRange(view, "created_from", "2026-01-01");
    expect(view.custom).toEqual({ Region: ["South"] });
    expect(activeCount(view)).toBe(2);
    view = setRange(setCustom(view, "Region", ""), "created_from", "");
    expect(activeCount(view)).toBe(0);
  });

  it("renders the bar with its controls", () => {
    const html = renderToStaticMarkup(
      createElement(FilterBar, {
        entity: "deals",
        view: DEFAULT_VIEW,
        onChange: noop,
        owners: [{ email: "a@x.test", name: null, member: true }],
        fieldDefs: [region],
      }),
    );
    // CRM-U8: Owner and "+ Filter" at rest. The fields sit in the panel, and
    // the save controls moved to row 1 (`ViewChips`).
    for (const word of ["Owner", "Filter"]) {
      expect(html).toContain(word);
    }
    expect(html).not.toContain("Region");
    expect(html).not.toContain("Created from");
    expect(html).not.toContain("Save view");
  });

  it("draws a chip for a filter in force, with a remove button", () => {
    const html = renderToStaticMarkup(
      createElement(FilterBar, {
        entity: "deals",
        view: { ...DEFAULT_VIEW, source: "email" },
        onChange: noop,
        owners: [],
        fieldDefs: [region],
      }),
    );
    for (const word of ["Source: Email", 'aria-label="Remove Source: Email"', "Clear"]) {
      expect(html).toContain(word);
    }
  });
});

// ── Saving and applying a view ─────────────────────────────────────────────

describe("saving and applying a view", () => {
  it("captures the screen and opens the same screen again", () => {
    const screen: CrmView = {
      ...DEFAULT_VIEW,
      tab: "deals",
      layout: "list",
      owner: ME,
      q: " acme ",
      source: "email",
      ranges: { created_from: "2026-01-01" },
      custom: { Region: ["North"] },
      sort: "amount",
      dir: "asc",
    };
    const state = captureView(screen, ["Region"], "p1");
    expect(state).toMatchObject({
      layout: "list",
      sort: { key: "amount", dir: "asc" },
      columns: ["Region"],
      pipeline_id: "p1",
      filters: { q: "acme", owner: "me", source: "email", created_from: "2026-01-01" },
    });
    const opened = applyView(saved({ ...state, id: "v9", entity: "deals", pipeline_id: "p1" }));
    expect(opened).toMatchObject({
      tab: "deals",
      layout: "list",
      owner: "me",
      q: "acme",
      sort: "amount",
      dir: "asc",
      pipelineId: "p1",
      viewId: "v9",
      custom: { Region: ["North"] },
    });
    // Opening a view and typing the same thing give one request.
    expect(listQuery("deals", opened)).toEqual(listQuery("deals", { ...screen, pipelineId: "p1" }));
  });

  it("knows when the screen has moved away from the view", () => {
    const view = saved();
    const same = captureView(applyView(view), ["Region"], null);
    expect(viewDiverges(view, same)).toBe(false);
    expect(viewDiverges(view, { ...same, columns: null })).toBe(true);
    expect(viewDiverges(view, captureView({ ...applyView(view), source: "email" }, ["Region"], null))).toBe(true);
    expect(stateOf(view).columns).toEqual(["Region"]);
  });

  it("clears filters and keeps the layout", () => {
    const cleared = clearFilters({ ...applyView(saved()), source: "x", q: "y" });
    expect(cleared).toMatchObject({ owner: null, source: null, q: "", custom: {}, layout: "board" });
  });

  it("opens a link that carries only the view id", () => {
    const views = [saved({ id: "v7", entity: "leads", layout: "list" })];
    expect(resolveBareLink("view=v7", views)).toMatchObject({ tab: "leads", viewId: "v7" });
    expect(resolveBareLink("view=v7&tab=deals", views)).toBeNull();
    expect(resolveBareLink("view=nope", views)).toBeNull();
    expect(resolveBareLink("", views)).toBeNull();
  });

  it("finds the view in effect and orders the chips", () => {
    const views = [saved({ id: "b", shared: true, position: 0 }), saved({ id: "a", position: 5 })];
    expect(orderViews(views).map((v) => v.id)).toEqual(["a", "b"]);
    expect(activeSavedView(views, "b")?.id).toBe("b");
    expect(activeSavedView(views, "zzz")).toBeNull();
  });

  it("lets the owner or an admin change a view", () => {
    expect(canEditView(saved({ mine: false }), false)).toBe(false);
    expect(canEditView(saved({ mine: false }), true)).toBe(true);
    expect(canEditView(saved({ mine: true }), false)).toBe(true);
  });

  it("warns that a shared view goes away for everyone", () => {
    expect(deleteCopy(saved({ shared: true })).body).toContain("shared");
    expect(deleteCopy(saved()).title).toContain("Mine");
  });
});

// ── The rail ───────────────────────────────────────────────────────────────

describe("the rail no longer nests saved views (CRM-U8)", () => {
  it("draws the entity rows and no view row, and takes no `saved` prop", () => {
    const html = renderToStaticMarkup(createElement(CrmRail, { tab: "deals", onSelect: noop }));
    for (const word of ["Leads", "Contacts", "Companies", "Deals", "Reports", "CRM settings"]) {
      expect(html).toContain(word);
    }
    expect(html).not.toContain("Bookmark");
    expect(html).not.toContain("Rename");
    expect(readFileSync(new URL("./CrmRail.tsx", import.meta.url), "utf-8")).not.toContain("onRenameView");
  });

  it("marks the entity row of the tab on screen, even with a view in effect", () => {
    const html = renderToStaticMarkup(createElement(CrmRail, { tab: "deals", onSelect: noop }));
    expect(html.match(/aria-current="page"/g)?.length).toBe(1);
  });
});

// ── The columns ────────────────────────────────────────────────────────────

describe("the column chooser follows the saved view", () => {
  it("shows the view's columns instead of the browser's", () => {
    const html = renderToStaticMarkup(
      createElement(RecordList, {
        entity: "deals",
        rows: [{ id: "1", name: "A", custom: { Region: "North" } }],
        total: 1,
        loading: false,
        sort: null,
        direction: "desc",
        onSort: noop,
        onOpen: noop,
        fieldDefs: [region],
        columnKeys: ["Region"],
        onColumnsChange: noop,
      }),
    );
    expect(html).toContain("<th");
    expect(html).toContain("North");
  });

  it("leaves the extra column out when the view chose none", () => {
    const html = renderToStaticMarkup(
      createElement(RecordList, {
        entity: "deals",
        rows: [{ id: "1", name: "A", custom: { Region: "North" } }],
        total: 1,
        loading: false,
        sort: null,
        direction: "desc",
        onSort: noop,
        onOpen: noop,
        fieldDefs: [region],
        columnKeys: [],
        onColumnsChange: noop,
      }),
    );
    expect(html).not.toContain("North");
  });
});

// ── Filters the gateway would refuse (review) ──────────────────────────────

describe("a stale filter is dropped before the request", () => {
  const stale: CrmView = {
    ...DEFAULT_VIEW,
    custom: { Region: ["North"], Gone: ["x"] },
    ranges: { created_from: "2026-01-01", updated_to: "2026-02-01" },
  };

  it("drops a custom key that the definitions no longer list", () => {
    const { view, removed } = pruneFilters(stale, [region], false);
    expect(view.custom).toEqual({ Region: ["North"] });
    expect(removed).toEqual(["Gone"]);
    expect(listQuery("deals", view)).not.toHaveProperty("custom.Gone.in");
  });

  it("keeps every custom key when the definitions failed to load", () => {
    const out = pruneFilters(stale, null, false);
    expect(out.view.custom).toEqual({ Region: ["North"], Gone: ["x"] });
    expect(out.removed).toEqual([]);
    expect(out.unchecked).toBe(true);
  });

  it("drops a key that a successful load does not list, even when the list is empty", () => {
    const out = pruneFilters(stale, [], false);
    expect(out.view.custom).toEqual({});
    expect(out.unchecked).toBe(false);
  });

  it("is not unchecked when no custom filter is set", () => {
    expect(pruneFilters(DEFAULT_VIEW, null, false).unchecked).toBe(false);
  });

  it("says that the custom filters could not be checked", () => {
    const html = renderToStaticMarkup(
      createElement(FilterBar, {
        entity: "deals", view: DEFAULT_VIEW, onChange: noop, owners: [], fieldDefs: null,
        unchecked: true,
      }),
    );
    expect(html).toContain("Could not check the custom filters. Reload to try again.");
  });

  it("drops the created range in Mirror mode and keeps the updated range", () => {
    const { view, removed } = pruneFilters(stale, [region], true);
    expect(view.ranges).toEqual({ updated_to: "2026-02-01" });
    expect(removed).toContain("Created");
  });

  it("returns the same view when nothing is stale", () => {
    const clean: CrmView = { ...DEFAULT_VIEW, custom: { Region: ["North"] } };
    const out = pruneFilters(clean, [region], false);
    expect(out.view).toBe(clean);
    expect(out.removed).toEqual([]);
  });

  it("hides the Created range in Mirror mode", () => {
    expect(dateFilters("deals", true).map((d) => d.label)).toEqual(["Updated", "Closing"]);
  });

  it("tells the member that a filter was removed", () => {
    const html = renderToStaticMarkup(
      createElement(FilterBar, {
        entity: "deals",
        view: DEFAULT_VIEW,
        onChange: noop,
        owners: [],
        fieldDefs: [region],
        mirror: true,
        removed: ["Gone"],
      }),
    );
    expect(html).toContain("A filter was removed: Gone");
    expect(html).not.toContain("Created from");
  });
});

describe("the page wiring of the filter checks", () => {
  const page = readFileSync(new URL("../page.tsx", import.meta.url), "utf-8");

  it("shows no removal note while the definitions load", () => {
    // CRM-UI-1 adds the skipped words of a saved view after the pruned names.
    expect(page).toMatch(/removed=\{\s*waitingForDefs\s*\?\s*\[\]\s*:\s*\[\s*\.\.\.pruned\.removed,/);
  });

  it("fetches nothing while the custom filters cannot be checked", () => {
    // CRM-UI-1: a view with a filter word also waits for the layout.
    expect(page).toContain("const listHeld = waitingForDefs || waitingForLayout || unchecked;");
    expect(page).toContain("if (listHeld) return;");
  });
});
