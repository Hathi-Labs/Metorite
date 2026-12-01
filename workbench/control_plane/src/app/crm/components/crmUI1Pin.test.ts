// CRM-UI-1 (task 3705), acceptance 2: with `words_on` absent, each request
// is the request of main, to the byte.
//
// The pins below were written by the code of main (`9493ed4fb`), before the
// operator editors. A change to the list, board, lane, export or save body of
// a view with no filter word turns this file red.
import { describe, expect, it } from "vitest";

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { customFilters, pruneFilters } from "../lib/filterBar";
import { activeFilterChips, filterFields, removeFilter } from "../lib/filterFields";
import type { FieldDef } from "../lib/fields";
import { exportQuery, extraQuery, listQuery, queryString } from "../lib/filters";
import { captureView, clearFilters, isFiltered } from "../lib/savedViews";
import { DEFAULT_VIEW, parseView, serializeView, type CrmView } from "../lib/urlState";

/** One view with each filter of today: search, stage, owner, source, ranges, picks. */
const FIXTURE: CrmView = {
  ...DEFAULT_VIEW,
  tab: "leads",
  layout: "list",
  q: "acme",
  statusId: "st-1",
  includeConverted: true,
  owner: "me",
  sort: "created_at",
  dir: "asc",
  source: "email",
  ranges: { created_from: "2026-10-01", created_to: "2026-10-31", close_from: "2026-11-01" },
  custom: { region: ["North", "East"], score: ["12"], due: ["2026-12-01"], paid: ["true"] },
};

const DEALS: CrmView = { ...FIXTURE, tab: "deals", layout: "board", pipelineId: "p-1" };

describe("with no word, each request is the request of main", () => {
  it("the list", () => {
    expect(queryString(listQuery("leads", FIXTURE))).toMatchInlineSnapshot(`"?page=1&page_size=50&q=acme&status_id=st-1&owner=me&source=email&created_from=2026-10-01&created_to=2026-10-31&custom.region.in=North%2CEast&custom.score.in=12&custom.due.in=2026-12-01&custom.paid.in=true&include_converted=true&sort=created_at&dir=asc"`);
    expect(queryString(listQuery("deals", DEALS, 2))).toMatchInlineSnapshot(`"?page=2&page_size=50&q=acme&status_id=st-1&owner=me&source=email&created_from=2026-10-01&created_to=2026-10-31&close_from=2026-11-01&custom.region.in=North%2CEast&custom.score.in=12&custom.due.in=2026-12-01&custom.paid.in=true&pipeline_id=p-1"`);
  });

  it("the deal board and the lead lanes", () => {
    expect(queryString(extraQuery("deals", DEALS))).toMatchInlineSnapshot(`"?source=email&created_from=2026-10-01&created_to=2026-10-31&close_from=2026-11-01&custom.region.in=North%2CEast&custom.score.in=12&custom.due.in=2026-12-01&custom.paid.in=true"`);
    expect(queryString({ ...listQuery("leads", FIXTURE, 1, 50), status_id: "st-2" })).toMatchInlineSnapshot(`"?page=1&page_size=50&q=acme&status_id=st-2&owner=me&source=email&created_from=2026-10-01&created_to=2026-10-31&custom.region.in=North%2CEast&custom.score.in=12&custom.due.in=2026-12-01&custom.paid.in=true&include_converted=true&sort=created_at&dir=asc"`);
  });

  it("the export", () => {
    expect(queryString(exportQuery("leads", FIXTURE))).toMatchInlineSnapshot(`"?q=acme&status_id=st-1&owner=me&source=email&created_from=2026-10-01&created_to=2026-10-31&custom.region.in=North%2CEast&custom.score.in=12&custom.due.in=2026-12-01&custom.paid.in=true&include_converted=true&sort=created_at&dir=asc"`);
  });

  it("the save body", () => {
    expect(JSON.stringify(captureView(FIXTURE, ["region"], null))).toMatchInlineSnapshot(`"{"layout":"list","filters":{"q":"acme","status":"st-1","owner":"me","source":"email","converted":true,"created_from":"2026-10-01","created_to":"2026-10-31","close_from":"2026-11-01","custom":{"region":["North","East"],"score":["12"],"due":["2026-12-01"],"paid":["true"]}},"sort":{"key":"created_at","dir":"asc"},"columns":["region"],"pipeline_id":null}"`);
    expect(JSON.stringify(captureView(DEALS, null, "p-1"))).toMatchInlineSnapshot(`"{"layout":"board","filters":{"q":"acme","status":"st-1","owner":"me","source":"email","converted":true,"created_from":"2026-10-01","created_to":"2026-10-31","close_from":"2026-11-01","custom":{"region":["North","East"],"score":["12"],"due":["2026-12-01"],"paid":["true"]}},"sort":{"key":"created_at","dir":"asc"},"columns":null,"pipeline_id":"p-1"}"`);
  });

  it("the URL", () => {
    expect(serializeView(FIXTURE)).toMatchInlineSnapshot(`"tab=leads&q=acme&status=st-1&converted=1&owner=me&sort=created_at&dir=asc&source=email&created_from=2026-10-01&created_to=2026-10-31&close_from=2026-11-01&cf.region=North%2CEast&cf.score=12&cf.due=2026-12-01&cf.paid=true"`);
    expect(parseView(serializeView(FIXTURE))).toEqual(FIXTURE);
  });
});

// ── Verify round 3: the old filters take the path of main ─────────────────
//
// Each pin below was written by running this file on a copy of origin/main
// (`vitest -u`), before CRM-UI-1. The page gives the bar, the empty state and
// the saved-view controller the view of the URL. For a view with no word,
// `wordView` gives that same view back.

const REGION = {
  key: "region",
  label: "Region",
  type: "select",
  options: ["North", "East"],
  position: 0,
  visible: true,
  source: "native",
  is_system: false,
} as unknown as FieldDef;

/** A pick of a field that is gone, a Created range (dropped in Mirror) and a live pick. */
const DROPPED: CrmView = parseView(
  "tab=leads&layout=list&q=acme&cf.gone=x&cf.region=North&created_from=2026-10-01&close_from=2026-11-01",
);

describe("with no word, a dropped pick and a Mirror Created range take the path of main", () => {
  const fields = filterFields("leads", customFilters([REGION], false), true);

  it("the prune of the page", () => {
    const pruned = pruneFilters(DROPPED, [REGION], true);
    expect(pruned.removed).toMatchInlineSnapshot(`
      [
        "gone",
        "Created",
      ]
    `);
    expect(pruned.unchecked).toBe(false);
    expect(queryString(listQuery("leads", pruned.view))).toMatchInlineSnapshot(`"?page=1&page_size=50&q=acme&custom.region.in=North"`);
  });

  it("the chips and the count of the bar", () => {
    expect(activeFilterChips(DROPPED, fields, 2026)).toMatchInlineSnapshot(`
      [
        {
          "id": "range:created",
          "label": "Created: from 1 Oct",
        },
        {
          "id": "range:close",
          "label": "Closing: from 1 Nov",
        },
        {
          "id": "custom:gone",
          "label": "gone: x",
        },
        {
          "id": "custom:region",
          "label": "Region: North",
        },
      ]
    `);
    expect(serializeView(removeFilter(DROPPED, "custom:gone"))).toMatchInlineSnapshot(`"tab=leads&q=acme&created_from=2026-10-01&close_from=2026-11-01&cf.region=North"`);
  });

  it("the bar draws the chips and the note of main", async () => {
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const FilterBar = (await import("./FilterBar")).default;
    const html = renderToStaticMarkup(
      createElement(FilterBar, {
        entity: "leads",
        view: DROPPED,
        onChange: () => undefined,
        owners: [],
        fieldDefs: [REGION],
        mirror: true,
        removed: pruneFilters(DROPPED, [REGION], true).removed,
        count: 4,
      }),
    );
    const said = (html.match(/(?:Remove [^"]+|A filter was removed:[^<]*|Clear)/g) ?? []).join(" | ");
    expect(said).toMatchInlineSnapshot(`"Remove Created: from 1 Oct | Remove Closing: from 1 Nov | Remove gone: x | Remove Region: North | Clear | A filter was removed: gone, Created is not available here."`);
  });

  it("the Clear of the bar and of the empty state", () => {
    expect(isFiltered(DROPPED)).toBe(true);
    expect(serializeView(clearFilters(DROPPED))).toMatchInlineSnapshot(`"tab=leads"`);
  });

  it("the body of Save view and of Update view", () => {
    expect(JSON.stringify(captureView(DROPPED, null, null))).toMatchInlineSnapshot(`"{"layout":"list","filters":{"q":"acme","created_from":"2026-10-01","close_from":"2026-11-01","custom":{"gone":["x"],"region":["North"]}},"sort":null,"columns":null,"pipeline_id":null}"`);
    expect(JSON.stringify(captureView({ ...DROPPED, viewId: "v1" }, ["region"], "p-1"))).toMatchInlineSnapshot(`"{"layout":"list","filters":{"q":"acme","created_from":"2026-10-01","close_from":"2026-11-01","custom":{"gone":["x"],"region":["North"]}},"sort":null,"columns":["region"],"pipeline_id":null}"`);
    expect(JSON.stringify(captureView(clearFilters({ ...DROPPED, viewId: "v1" }), null, null))).toMatchInlineSnapshot(`"{"layout":"list","filters":{},"sort":null,"columns":null,"pipeline_id":null}"`);
  });

  it("the page gives the bar, the empty state and the controller the view of the page", () => {
    const here = fileURLToPath(new URL(".", import.meta.url));
    const page = readFileSync(`${here}../page.tsx`, "utf8");
    const bar = page.slice(page.indexOf("<FilterBar"), page.indexOf("/>", page.indexOf("<FilterBar")));
    expect(bar).toContain("view={view}");
    expect(bar).toContain("onChange={go}");
    expect(bar).toContain("removed={waitingForDefs ? [] : pruned.removed}");
    expect(page).toContain("onClearFilters={() => go(clearFilters(view))}");
    expect(page).toContain("if (waitingForDefs || unchecked) return;");
    const call = page.slice(page.indexOf("useViewActions({"), page.indexOf("const activeSaved"));
    expect(call).toMatch(/\n\s+view,\n/);
  });
});
