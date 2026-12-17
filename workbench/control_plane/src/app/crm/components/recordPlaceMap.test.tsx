// The place on a record page (CRX rung 11e, task 6244, `crm_complete.md` §18):
// the line under the record name, the small still map behind `CRM_MAP_ORGS`,
// and "Customers nearby".
//
// The one map part is a stub that records its props: the runner has no DOM and
// no WebGL. The part has its own tests (`e2e/map-view.spec.ts`).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const maps = vi.hoisted(() => ({ props: [] as Array<Record<string, unknown>> }));

vi.mock("@/components/ui/MapView", () => ({
  default: (props: Record<string, unknown>) => {
    maps.props.push(props);
    return null;
  },
}));

import { PLACE_ZOOM } from "../lib/map";
import { followNearby, nearbyHref, placePoint } from "../lib/recordMap";
import { placeOf } from "../lib/places";
import { parseView } from "../lib/urlState";
import RecordPlace from "./RecordPlace";
import RecordSheet from "./RecordSheet";

const WHITEFIELD = {
  country_code: "IN",
  state_code: "KA",
  state_name: "Karnataka",
  district: "Bengaluru Urban",
  city: "Whitefield",
  pin: "560066",
  lat: 12.9698,
  lng: 77.75,
  precision: "pin",
  source: "pin",
};
const LINE = "Whitefield, Karnataka 560066";
const HREF = "/crm?tab=organizations&layout=map&mv=12.9698%2C77.75%2C12";

type Row = Record<string, unknown>;

function group(record: Row, map: boolean, entity: "leads" | "deals" = "leads"): string {
  return renderToStaticMarkup(createElement(RecordPlace, { entity, record, saving: false, map, onPatch: vi.fn() }));
}

function sheet(entity: "leads" | "contacts" | "organizations" | "deals", record: Row, map = false): string {
  const nothing = vi.fn();
  return renderToStaticMarkup(
    createElement(RecordSheet, {
      entity,
      id: "1",
      record: { id: "1", ...record },
      statuses: [],
      timeline: [],
      dealContacts: [],
      saving: false,
      tab: "overview",
      map,
      order: null,
      onStep: nothing,
      onClose: nothing,
      onTab: nothing,
      onPatch: nothing,
      onMoveStatus: nothing,
      onLog: nothing,
      onToggleTask: nothing,
      onConvert: nothing,
      onSetPrimary: nothing,
      onDetach: nothing,
      onOpenContact: nothing,
    }),
  );
}

/** The words of the header line, or null when the header draws none. */
function headerLine(html: string): string | null {
  return html.match(/data-record-place-line=""[^>]*>([^<]*)</)?.[1] ?? null;
}

beforeEach(() => {
  maps.props = [];
});

describe("the place line under the record name", () => {
  it.each(["leads", "contacts", "organizations", "deals"] as const)("shows on %s with a place", (entity) => {
    // A deal's `place` is its company's, which the gateway reads at query time.
    const html = sheet(entity, { place: WHITEFIELD });
    expect(headerLine(html)).toBe(LINE);
    expect(html.indexOf("data-record-place-line")).toBeGreaterThan(html.indexOf("<h2"));
    expect(html.indexOf("data-record-place-line")).toBeLessThan(html.indexOf("</header>"));
  });

  it("is absent with no place, and the Place group keeps Add a place", () => {
    const html = sheet("leads", { place: null });
    expect(headerLine(html)).toBeNull();
    expect(html).toContain("Add a place");
  });

  it("is absent off the places flag, where the read holds no place key", () => {
    const html = sheet("leads", {});
    expect(headerLine(html)).toBeNull();
    expect(html).not.toContain("data-record-place");
  });
});

describe("the small map of the Place group", () => {
  it("draws one still pin at the point, at PLACE_ZOOM, on the flag", () => {
    const html = group({ id: "1", place: WHITEFIELD }, true);
    expect(html).toContain("data-record-place-map");
    expect(html).toContain("pointer-events-none");
    expect(maps.props).toHaveLength(1);
    expect(maps.props[0].markers).toEqual([{ id: "record", lat: 12.9698, lng: 77.75, approximate: false }]);
    expect(maps.props[0].view).toEqual({ lat: 12.9698, lng: 77.75, zoom: PLACE_ZOOM });
    expect(maps.props[0].cluster).toBe(false);
    expect(maps.props[0].label).toBe(`Map of ${LINE}`);
  });

  it("draws a hollow pin and the approximate words for a point that is not the PIN's", () => {
    const html = group({ id: "1", place: { ...WHITEFIELD, precision: "city" } }, true);
    expect(html).toContain("Near Whitefield");
    expect(maps.props[0].markers).toEqual([expect.objectContaining({ approximate: true })]);
  });

  it("draws on a deal with the point of its company", () => {
    group({ id: "1", company_id: "9", place: WHITEFIELD }, true, "deals");
    expect(maps.props).toHaveLength(1);
  });

  it("draws nothing off the map flag, and the group is the group of before", () => {
    const html = group({ id: "1", place: WHITEFIELD }, false);
    expect(maps.props).toHaveLength(0);
    expect(html).not.toContain("data-record-place-map");
    expect(html).not.toContain("Customers nearby");
    expect(html).toContain(LINE);
  });

  it("draws nothing for a place with no point, or for no place", () => {
    for (const place of [{ ...WHITEFIELD, lat: null, lng: null }, { ...WHITEFIELD, lng: null }, null]) {
      const html = group({ id: "1", place }, true);
      expect(html).not.toContain("Customers nearby");
    }
    expect(maps.props).toHaveLength(0);
  });

  it("reaches the group from the sheet only on the flag", () => {
    expect(sheet("organizations", { place: WHITEFIELD }, true)).toContain("Customers nearby");
    expect(sheet("organizations", { place: WHITEFIELD }, false)).not.toContain("Customers nearby");
  });

  it("the page gives the sheet the map flag, and draws none while the flag is not known", () => {
    const page = readFileSync(join(__dirname, "../page.tsx"), "utf-8");
    expect(page).toContain("map={mapFlag === true}");
  });
});

describe("Customers nearby", () => {
  it("opens the Companies list in the Map layout, centred on the point", () => {
    expect(nearbyHref({ lat: 12.9698, lng: 77.75 })).toBe(HREF);
    const view = parseView(HREF.slice(HREF.indexOf("?")));
    expect(view).toMatchObject({
      tab: "organizations",
      layout: "map",
      mapView: { lat: 12.9698, lng: 77.75, zoom: PLACE_ZOOM },
      record: null,
      // The filters of the list are cleared.
      q: "",
      owner: null,
      statusId: null,
      viewId: null,
    });
  });

  it("is a real link to that address under the map", () => {
    const html = group({ id: "1", place: WHITEFIELD }, true);
    expect(html).toContain(`href="${HREF.replaceAll("&", "&amp;")}"`);
    expect(html.indexOf("Customers nearby")).toBeGreaterThan(html.indexOf("data-record-place-still"));
  });

  it("tells the page after a plain click, and after no other click", () => {
    // The address is changed first, so the map that the page draws again reads it.
    const order: string[] = [];
    const history = { pushState: () => order.push("push"), replaceState: () => undefined };
    const told = () => order.push("told");
    const plain = { button: 0, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false, preventDefault: () => undefined };
    followNearby(plain, HREF, told, history);
    expect(order).toEqual(["push", "told"]);
    order.length = 0;
    followNearby({ ...plain, ctrlKey: true }, HREF, told, history);
    followNearby({ ...plain, button: 1 }, HREF, told, history);
    expect(order).toEqual([]);
  });

  it("the page draws the map again on that press", () => {
    // `MapLayout` reads its camera from the address once. Without a new key, a
    // press from a record over the Companies map moves nothing.
    const page = readFileSync(join(__dirname, "../page.tsx"), "utf-8");
    expect(page).toContain("onNearby={() => setMapJump((was) => ({ ...was, pending: true }))}");
    // In the render that closes the record, never in an effect: a later key
    // lets the old map write its camera back.
    expect(page).toContain("if (mapJump.pending && !view.record) setMapJump(");
    expect(page).toMatch(/<MapLayout[\s\S]{0,200}key=\{mapJump\.key\}/);
  });

  it("reads a place with half a point as no point", () => {
    expect(placePoint(placeOf({ place: { ...WHITEFIELD, lat: null } }))).toBeNull();
    expect(placePoint(placeOf({ place: WHITEFIELD }))).toEqual({ lat: 12.9698, lng: 77.75 });
  });
});
