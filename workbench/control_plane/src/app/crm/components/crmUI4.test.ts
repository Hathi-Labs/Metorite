// CRM-UI-4 (task 3708): "View all" on a related list opens the CRM list of
// exactly those records, and the address keeps the filter.
//
// The rule that matters: the filtered list sends the SAME filter as the
// related list. A link that opens an unfiltered or a differently filtered
// list is the worst outcome, so the tests compare the two requests.
//
// The runner has no DOM, so a click cannot run here. Each decision of a click
// lives in a pure function. A source check holds the wires in the page.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import * as api from "../lib/api";
import { activeFilterChips, anyFilter, filtersInForce, removeFilter } from "../lib/filterFields";
import { pruneFilters } from "../lib/filterBar";
import { exportQuery, listQuery } from "../lib/filters";
import { NO_RELATED, lastTouchedLine, relatedListView, relatedSections } from "../lib/related";
import {
  applyView,
  captureView,
  clearFilters,
  isFiltered,
  screenDirtyState,
  type SavedView,
} from "../lib/savedViews";
import { useCrmStore } from "../lib/store";
import {
  DEFAULT_VIEW,
  closeRecord,
  hasLinked,
  openRecord,
  parseView,
  selectLayout,
  selectTab,
  serializeView,
  viewHref,
  type CrmView,
} from "../lib/urlState";
import { readableId } from "../lib/useLinkedWords";
import { defaultViewOf } from "../lib/useViewActions";
import type { EntitySlug } from "../lib/types";
import FieldsPanel from "./FieldsPanel";
import FilterBar from "./FilterBar";
import RelatedLists from "./RelatedLists";

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf8");
const noop = () => undefined;

const ID = "11111111-2222-4333-8444-555555555555";

/** Each related list of a record page, and the filter its read sends. */
const PAIRS: ReadonlyArray<{ from: EntitySlug; to: EntitySlug; filter: "company_id" | "contact_id" }> = [
  { from: "organizations", to: "contacts", filter: "company_id" },
  { from: "organizations", to: "deals", filter: "company_id" },
  { from: "contacts", to: "deals", filter: "contact_id" },
];

const view = (from: EntitySlug, to: EntitySlug): CrmView => {
  const made = relatedListView(from, ID, to);
  if (!made) throw new Error(`no view for ${from} to ${to}`);
  return made;
};

/** A reload: the address, read again. */
const reload = (v: CrmView): CrmView => parseView(serializeView(v));

/** The filters of a request: all but the page, its size and the default order. */
function filtersOf(query: Record<string, unknown>): Record<string, unknown> {
  const out = { ...query };
  delete out.page;
  delete out.page_size;
  return out;
}

afterEach(() => vi.restoreAllMocks());

describe("the list holds exactly the records of the related list", () => {
  it.each(PAIRS)("$from to $to sends the filter of the related read", async ({ from, to, filter }) => {
    const spy = vi
      .spyOn(api, "listRecords")
      .mockResolvedValue({ rows: [], total: 0 } as never);
    await useCrmStore.getState().loadRelated(from, ID);
    const sent = spy.mock.calls.find(([entity]) => entity === to);
    expect(sent).toBeDefined();
    const related = filtersOf(sent![1] as Record<string, unknown>);
    expect(related).toEqual({ [filter]: ID });
    // The page adds the remembered pipeline to the view it loads. It must not
    // reach the request: the related list covers every pipeline.
    const loaded = { ...reload(view(from, to)), pipelineId: "p-remembered" };
    expect(filtersOf(listQuery(to, loaded))).toEqual(related);
    expect(filtersOf(exportQuery(to, loaded))).toEqual(related);
  });

  it("asks for no other related list than the three it can filter", async () => {
    const spy = vi
      .spyOn(api, "listRecords")
      .mockResolvedValue({ rows: [], total: 0 } as never);
    for (const entity of ["organizations", "contacts", "deals", "leads"] as const) {
      await useCrmStore.getState().loadRelated(entity, ID);
    }
    expect(spy.mock.calls).toHaveLength(PAIRS.length);
  });

  it("offers no list where the list route has no filter", () => {
    expect(relatedListView("deals", ID, "contacts")).toBeNull();
    expect(relatedListView("contacts", ID, "contacts")).toBeNull();
    expect(relatedListView("leads", ID, "deals")).toBeNull();
    expect(relatedListView("organizations", ID, "leads")).toBeNull();
    expect(relatedListView("organizations", "", "deals")).toBeNull();
  });

  it("matches the filters that the gateway takes", () => {
    const core = read("../../../../../../apps/services/gateway/gateway/routes/crm/core.py");
    expect(core).toContain('_COMPANY_FILTERABLE = frozenset({"contacts", "deals"})');
    expect(core).toContain("'?contact_id' filters deals only");
  });

  it("keeps no filter, owner, search or view of the screen before it", () => {
    const made = view("organizations", "deals");
    expect(made).toEqual({
      ...DEFAULT_VIEW,
      tab: "deals",
      layout: "list",
      linked: { company_id: ID },
    });
  });
});

describe("the address keeps the filter", () => {
  it.each(PAIRS)("$from to $to survives a reload", ({ from, to, filter }) => {
    const href = viewHref(view(from, to));
    expect(href).toContain(`${filter}=${ID}`);
    const again = reload(view(from, to));
    expect(again.tab).toBe(to);
    expect(again.layout).toBe("list");
    expect(again.linked).toEqual({ [filter]: ID });
    expect(again.record).toBeNull();
  });

  it("does not open a record: `contact` and `contact_id` are two names", () => {
    expect(parseView(`tab=deals&contact_id=${ID}`).record).toBeNull();
    expect(parseView(`tab=deals&contact=${ID}`).linked).toEqual({});
  });

  it("draws a list, never a board, which cannot filter by a relation", () => {
    expect(parseView(`company_id=${ID}`).layout).toBe("list");
    expect(parseView(`tab=deals&layout=board&company_id=${ID}`).layout).toBe("list");
    const filtered = view("organizations", "deals");
    expect(selectLayout(filtered, "board")).toBe(filtered);
  });

  it("sends a filter the list cannot take, so the server refuses it by name", () => {
    // Dropping it would show the whole list under a link that named one record.
    const odd = parseView(`tab=leads&company_id=${ID}`);
    expect(listQuery("leads", odd).company_id).toBe(ID);
    expect(parseView("tab=contacts&company_id=junk").linked).toEqual({ company_id: "junk" });
  });

  it("keeps the filter while a record is open over the list, and after", () => {
    const open = openRecord(view("organizations", "contacts"), "contact", "c1");
    expect(reload(open).linked).toEqual({ company_id: ID });
    expect(closeRecord(open).linked).toEqual({ company_id: ID });
  });

  it("drops the filter on a move to another list, and outside a list", () => {
    const filtered = view("organizations", "contacts");
    expect(hasLinked(selectTab(filtered, "deals"))).toBe(false);
    expect(hasLinked(selectTab(filtered, "reports"))).toBe(false);
    expect(parseView(`tab=reports&company_id=${ID}`).linked).toEqual({});
  });

  it("survives the prune of stale custom filters", () => {
    const stale = { ...view("organizations", "deals"), custom: { gone: ["x"] } };
    expect(pruneFilters(stale, [], false).view.linked).toEqual({ company_id: ID });
  });
});

describe("the chip says what is filtered, and removes it", () => {
  const deals = view("contacts", "deals");

  it("names the record", () => {
    const chips = activeFilterChips(deals, [], 2026, { contact_id: "Contact: Anitha Kumar" });
    expect(chips).toEqual([
      { id: "linked:contact_id", label: "Contact: Anitha Kumar", fixed: true },
    ]);
    expect(filtersInForce(deals, chips)).toBe(1);
  });

  it("shows before the name is read", () => {
    expect(activeFilterChips(deals, [], 2026)[0]?.label).toBe("Contact: …");
  });

  it("removes only its own filter", () => {
    const both = { ...deals, linked: { company_id: "a", contact_id: "b" }, owner: "me" };
    const next = removeFilter(both, "linked:contact_id");
    expect(next.linked).toEqual({ company_id: "a" });
    expect(next.owner).toBe("me");
    expect(removeFilter(next, "linked:company_id").linked).toEqual({});
  });

  it("counts as a filter, so Clear shows and removes it", () => {
    expect(anyFilter(deals)).toBe(true);
    expect(isFiltered(deals)).toBe(true);
    expect(hasLinked(clearFilters(deals))).toBe(false);
    expect(hasLinked(defaultViewOf(deals))).toBe(false);
    expect(listQuery("deals", defaultViewOf(deals)).contact_id).toBeUndefined();
  });

  it("draws in the filter row, with a remove button and no editor", () => {
    const html = renderToStaticMarkup(
      createElement(FilterBar, {
        entity: "deals",
        view: deals,
        onChange: noop,
        fieldDefs: [],
      }),
    );
    expect(html).toContain('aria-label="Remove Contact: …"');
    expect(html).toContain("Clear");
    expect(html).not.toContain("Change this filter");
  });
});

describe("a saved view never holds the filter", () => {
  const filtered = view("organizations", "deals");

  it("sends the server only the filter names that it takes", () => {
    const state = captureView({ ...filtered, owner: "me" }, null, "p1");
    expect(state.filters).toEqual({ owner: "me" });
    const views = read("../../../../../../apps/services/gateway/gateway/routes/crm/views.py");
    expect(views).not.toMatch(/"company_id"|"contact_id"/);
  });

  it("offers no save, so no view shows a list that the screen does not", () => {
    expect(screenDirtyState(null, { ...filtered, owner: "me" }, ["a"], null)).toBe("blank");
    expect(screenDirtyState(null, { ...DEFAULT_VIEW, owner: "me" }, null, null)).toBe("unsaved");
    const saved = {
      id: "v1",
      entity: "deals",
      name: "Mine",
      layout: "list",
      filters: { owner: "me" },
      sort: null,
      columns: null,
      pipeline_id: null,
    } as unknown as SavedView;
    const opened = applyView(saved);
    expect(hasLinked(opened)).toBe(false);
    expect(screenDirtyState(saved, { ...opened, q: "x" }, null, null)).toBe("changed");
    expect(screenDirtyState(saved, { ...opened, linked: filtered.linked }, null, null)).toBe("blank");
  });

  it("refuses a save or an update under the filter", () => {
    const hook = read("../lib/useViewActions.ts");
    expect(hook).toContain("screenDirtyState(active, view, columns, pipelineId)");
    expect(hook).toContain("if (!scope || cannotSave(view)) return;");
    expect(hook).toContain("if (!active || cannotSave(view)) return;");
  });
});

describe("the related lists of a record page", () => {
  const related = {
    ...NO_RELATED,
    contacts: [
      { id: "c1", first_name: "Anitha", last_activity_at: "2026-01-10T00:00:00Z" },
    ],
    contactsTotal: 1,
    deals: [{ id: "d1", name: "Bosch order", last_activity_at: null }],
    dealsTotal: 73,
  };
  const draw = (over: Record<string, unknown> = {}) =>
    renderToStaticMarkup(
      createElement(RelatedLists, {
        entity: "organizations",
        recordId: ID,
        related,
        onOpen: noop,
        onViewAll: noop,
        ...over,
      }),
    );

  it("gives each list a View all link with the filtered address", () => {
    const html = draw();
    expect(html).toContain(`href="/crm?tab=contacts&amp;company_id=${ID}"`);
    expect(html).toContain(`href="/crm?layout=list&amp;company_id=${ID}"`);
    expect(html).toContain('aria-label="View all contacts"');
    expect(html).toContain('aria-label="View all deals"');
  });

  it("keeps the count of each list", () => {
    const html = draw();
    expect(html).toContain(">73<");
    expect(html).toContain("Showing 1 of 73");
  });

  it("offers no link on an empty or a failed list", () => {
    expect(draw({ related: NO_RELATED })).not.toContain("View all");
    expect(draw({ related: { ...NO_RELATED, failed: true } })).not.toContain("View all");
  });

  it("offers no link on the contacts of a deal", () => {
    const html = renderToStaticMarkup(
      createElement(FieldsPanel, {
        entity: "deals",
        record: { id: ID, name: "Bosch order" },
        statuses: [],
        dealContacts: [{ contact: { id: "c1", first_name: "A" }, role: null, is_primary: true }],
        saving: false,
        part: "related",
        onPatch: noop,
        onConvert: noop,
        onSetPrimary: noop,
        onDetach: noop,
        onOpenContact: noop,
        onOpenRelated: noop,
        onViewAll: noop,
      } as never),
    );
    expect(html).not.toContain("View all");
  });

  it("says when the list was last touched, from its newest row", () => {
    const [contacts, deals] = relatedSections("organizations", related);
    const now = Date.parse("2026-01-13T00:00:00Z");
    expect(lastTouchedLine(contacts!.rows, now)).toBe("Last touched 3d ago");
    // No activity yet: no line, never a made-up date.
    expect(lastTouchedLine(deals!.rows, now)).toBeNull();
    expect(lastTouchedLine([], now)).toBeNull();
    expect(draw()).toMatch(/Last touched \w+ ago/);
  });
});

describe("the wires of the page", () => {
  const page = read("../page.tsx");

  it("reads the list again when the filter changes", () => {
    expect(page).toContain("view.linked?.company_id,");
    expect(page).toContain("view.linked?.contact_id,");
  });

  it("opens the list from the record page", () => {
    expect(page).toContain("onViewAll={openAlone}");
    const sheet = read("./RecordSheet.tsx");
    expect(sheet).toContain("onViewAll");
  });

  it("hides the controls that the filtered list cannot obey", () => {
    expect(page).toContain("const linked = hasLinked(view);");
    // The pipeline picker and the board switch. AH-5: `listOnly` holds the
    // relation filter and the deal filters of a CRM Home link.
    expect(page).toContain("const onlyList = listOnly(view);");
    expect(page).toContain("picker={onlyList ? null : picker}");
    expect(page).toContain("!onlyList && hasBoard(view.tab)");
    // The empty-slot suggestion.
    expect(page).toMatch(/isEntity\(view\.tab\) && !linked \? suggestionFor/);
  });
});

describe("CRM-UI-4 an id from the address never reaches a request path unchecked", () => {
  it("reads a name only for a record id", () => {
    expect(readableId("0b6f3f0a-1111-4222-8333-0123456789ab")).toBe(true);
    for (const bad of ["../../health/probe", "..%2F..%2Fhealth", " ", "", "abc", undefined]) {
      expect(readableId(bad)).toBe(false);
    }
  });

  it("gates the read key on that check", () => {
    const source = readFileSync(new URL("../lib/useLinkedWords.ts", import.meta.url), "utf-8");
    expect(source).toMatch(/const key = readableId\(id\) \? `crm:linked:/);
  });
});
