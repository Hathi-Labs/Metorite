// The Map layout (CRX rung 11d, task 6243, `crm_complete.md` section 18).
// The runner has no DOM and no WebGL, so these are the pure rules: the address, the points
// of the view, the money of a view, the places to go to, and the fences of the layout.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { boundsOfGeometry } from "@/lib/maps/geo";
import { pointColor } from "@/lib/maps/paint";
import { colorOf, isApproximate } from "@/lib/maps/records";

import { exportQuery, queryString } from "../lib/filters";
import {
  MAP_WORDS,
  actsOf,
  approxWords,
  boundsOfView,
  cardActs,
  cardPlaceLine,
  mapMoney,
  colorByMode,
  colorModes,
  legendOf,
  dotOf,
  inBounds,
  mapPath,
  placeAsk,
  pointsInView,
  stateBounds,
  toMarkers,
  totalsByCurrency,
  totalsLines,
  viewForBounds,
  type MapPointWire,
} from "../lib/map";
import {
  DEFAULT_VIEW,
  formatMapView,
  isBoardView,
  parseMapView,
  parseView,
  selectLayout,
  selectTab,
  serializeView,
  viewHref,
  withMap,
} from "../lib/urlState";
import { makeMapIo, type MapApi } from "../lib/mapIo";
import { abbreviate, bubbleData, bubbleLayer, composeStyle, markerData, pointLayer } from "@/lib/maps/layers";
import { mapStyle } from "@/lib/maps/styles";

const point = (id: string, lat: number, lng: number, extra: Partial<MapPointWire> = {}): MapPointWire => ({
  id,
  name: id,
  lat,
  lng,
  precision: "pin",
  kind: "open",
  status_id: null,
  owner: null,
  ...extra,
});

describe("the layout and the address (rule 1)", () => {
  it("opens Map on each list of records, and keeps the board of Leads and Deals", () => {
    for (const tab of ["leads", "contacts", "organizations", "deals"] as const) {
      const view = parseView(`tab=${tab}&layout=map`);
      expect(view.layout, tab).toBe("map");
      expect(isBoardView(view)).toBe(false);
    }
    expect(parseView("tab=deals").layout).toBe("board");
    expect(parseView("tab=leads&layout=board").layout).toBe("board");
    expect(parseView("tab=settings&layout=map").layout).toBe("list");
  });

  it("writes layout=map, and drops the map view when the layout is not the map", () => {
    const view = { ...parseView("tab=contacts&layout=map"), mapView: { lat: 12.97, lng: 77.59, zoom: 9.5 } };
    const href = viewHref(view);
    expect(new URLSearchParams(href.split("?")[1]).get("layout")).toBe("map");
    expect(href).toContain("mv=12.97%2C77.59%2C9.5");
    expect(parseView(href.split("?")[1]).mapView).toEqual({ lat: 12.97, lng: 77.59, zoom: 9.5 });
    expect(serializeView({ ...view, layout: "list" })).not.toContain("mv=");
  });

  it("keeps the filters of the list when the layout changes, both ways", () => {
    const filtered = parseView("tab=leads&q=pune&owner=a%40b.c&status=s1&place.state=Karnataka");
    const map = selectLayout(filtered, "map");
    expect(map.layout).toBe("map");
    const qs = new URLSearchParams(serializeView(map));
    expect([qs.get("q"), qs.get("owner"), qs.get("status"), qs.get("place.state")]).toEqual(["pune", "a@b.c", "s1", "Karnataka"]);
    expect(selectLayout(map, "list").layout).toBe("list");
    // Contacts have no board, and Back to List still works.
    const contacts = selectLayout(parseView("tab=contacts&q=x"), "map");
    expect(selectLayout(contacts, "list").layout).toBe("list");
    expect(selectLayout(contacts, "board").layout).toBe("map");
  });

  it("changes nothing for a tab that is no list of records", () => {
    expect(selectLayout({ ...DEFAULT_VIEW, tab: "settings" }, "map").layout).not.toBe("map");
  });

  it("starts a new tab on its default layout, with no map view", () => {
    const view = selectTab({ ...parseView("tab=leads&layout=map&mv=1,2,3"), mapView: { lat: 1, lng: 2, zoom: 3 } }, "deals");
    expect(view.layout).toBe("board");
    expect(view.mapView).toBeNull();
    expect(serializeView(selectLayout(view, "map"))).not.toContain("mv=");
  });

  it("opens the list when the org is off the flag, and waits while the flag is not known", () => {
    const link = parseView("tab=deals&layout=map&mv=12,77,9");
    expect(withMap(link, false).layout).toBe("list");
    expect(withMap(link, false).mapView).toBeUndefined();
    expect(withMap(link, true).layout).toBe("map");
    expect(withMap(link, null).layout).toBe("map");
    expect(withMap(parseView("tab=deals"), false).layout).toBe("board");
  });
});

describe("the view in the address (item 6)", () => {
  it("reads and writes the view rounded as the map part echoes it", () => {
    expect(formatMapView({ lat: 12.971599, lng: 77.594566, zoom: 9.456 })).toBe("12.9716,77.5946,9.46");
    expect(parseMapView("12.9716,77.5946,9.46")).toEqual({ lat: 12.9716, lng: 77.5946, zoom: 9.46 });
  });
  it("opens a link past the deepest zoom of the map at that zoom", () => {
    expect(parseMapView("12,77,21")).toEqual({ lat: 12, lng: 77, zoom: 18 });
  });
  it("refuses a view that is not on the earth", () => {
    for (const bad of [null, "", "1,2", "a,b,c", "91,0,3", "0,181,3", "0,0,23", "0,0,-1", ",,", "1,2,3,4"]) {
      expect(parseMapView(bad), String(bad)).toBeNull();
    }
  });
  it("is in the address of a link that a member shares", () => {
    const href = viewHref({ ...parseView("tab=deals&layout=map"), mapView: { lat: 19.07, lng: 72.87, zoom: 11 } });
    expect(parseView(href.split("?")[1])).toMatchObject({ tab: "deals", layout: "map", mapView: { lat: 19.07, lng: 72.87, zoom: 11 } });
  });
});

describe("the same records as the list (rules 2 and 4)", () => {
  it("sends the filters of the list, and none of its page or order", () => {
    const view = parseView("tab=leads&q=pune&owner=a%40b.c&sort=lead_name&dir=asc&place.state=Karnataka");
    const filters = queryString({ ...exportQuery("leads", view), sort: undefined, dir: undefined });
    const path = mapPath("leads", filters, { bbox: [72.1234567, 8, 80, 20], zoom: 5.678 });
    const url = new URL(path, "http://x");
    expect(url.pathname).toBe("/map/leads");
    expect(url.searchParams.get("q")).toBe("pune");
    expect(url.searchParams.get("owner")).toBe("a@b.c");
    expect(url.searchParams.get("place.state")).toBe("Karnataka");
    expect(url.searchParams.get("bbox")).toBe("72.1235,8,80,20");
    expect(url.searchParams.get("zoom")).toBe("5.68");
    for (const gone of ["sort", "dir", "page", "page_size"]) expect(url.searchParams.has(gone), gone).toBe(false);
  });
  it("asks for the records with no point on the same filters", () => {
    const url = new URL(mapPath("deals", "?pipeline_id=p1", { unplaced: true }), "http://x");
    expect(url.searchParams.get("pipeline_id")).toBe("p1");
    expect(url.searchParams.get("unplaced")).toBe("true");
  });
  it("has one path for each of the four lists", () => {
    for (const e of ["leads", "contacts", "organizations", "deals"] as const) expect(mapPath(e, "")).toBe(`/map/${e}`);
  });
});

describe("the points of the view (items 4 and 5)", () => {
  const pts = [point("pune", 18.5, 73.8), point("blr", 12.97, 77.59), point("dxb", 25.2, 55.27), point("none", 0, 0, { lat: null, lng: null })];
  it("lists the records inside the box, and all of them with no box", () => {
    expect(pointsInView(pts, [70, 10, 80, 20]).map((p) => p.id)).toEqual(["pune", "blr"]);
    expect(pointsInView(pts, null)).toHaveLength(4);
  });
  it("holds a box across the antimeridian", () => {
    expect(inBounds(10, 179.5, [170, 0, -170, 20])).toBe(true);
    expect(inBounds(10, -179.5, [170, 0, -170, 20])).toBe(true);
    expect(inBounds(10, 0, [170, 0, -170, 20])).toBe(false);
  });
  it("draws a marker for each point with a place, and none for the rest", () => {
    expect(toMarkers(pts).map((m) => m.id)).toEqual(["pune", "blr", "dxb"]);
  });
  it("colours leads and deals by the stage type, and the others by the owner", () => {
    expect(colorOf("deals")).toEqual({ key: "kind", scale: "status" });
    expect(colorOf("leads").key).toBe("kind");
    expect(colorOf("contacts")).toEqual({ key: "ownerRank", scale: "rank", fallback: "owner" });
  });
});

describe("an approximate point (item 9)", () => {
  it("is exact for a PIN code only", () => {
    expect(isApproximate("pin")).toBe(false);
    for (const p of ["city", "state", "country", null, undefined, ""]) expect(isApproximate(p), String(p)).toBe(true);
  });
  it("marks the marker, and the layer draws it hollow with its own colour as the ring", () => {
    const [exact, rough] = toMarkers([point("a", 1, 1), point("b", 2, 2, { precision: "city" })]);
    expect(exact.approximate).toBe(false);
    expect(rough.approximate).toBe(true);
    const palette = { point: "#111", halo: "#fff", ring: "#000", token: () => "#123", ramp: ["#1", "#2", "#3", "#4"], rampInk: ["#a", "#b", "#c", "#d"], mode: "light" } as never;
    const data = markerData([exact, rough], undefined, palette);
    expect(data.features.map((f) => f.properties.a)).toEqual([undefined, 1]);
    const paint = pointLayer(palette).paint as Record<string, unknown[]>;
    expect(JSON.stringify(paint["circle-color"])).toContain('"a"');
    expect(JSON.stringify(paint["circle-stroke-color"])).toContain('"a"');
  });
});

describe("two currencies are never added (item 3)", () => {
  it("keeps one total for each currency", () => {
    const totals = totalsByCurrency([
      { amount: 100, currency: "INR" },
      { amount: 50, currency: "inr" },
      { amount: 7, currency: "USD" },
      { amount: null, currency: "EUR" },
      { amount: 3, currency: null },
    ]);
    expect(totals).toEqual({ INR: 153, USD: 7 });
  });
  it("prints a line for each, and never one number for both", () => {
    const lines = totalsLines({ INR: 15_000_000, USD: 7 });
    expect(lines).toHaveLength(2);
    expect(lines[0]).toContain("₹");
    expect(lines[1]).toContain("USD");
  });
});

describe("bubbles from the server (item 3)", () => {
  it("draws a bubble with its count, on a source of its own and never in the clusters", () => {
    const data = bubbleData([{ id: "b1:2", lat: 12, lng: 77, count: 1234 }]);
    expect(data.features[0].properties).toMatchObject({ id: "b1:2", n: 1234, t: "1.2k" });
    expect(bubbleLayer({ ramp: ["a", "b", "c", "d"], halo: "h" } as never).source).toBe("cc-bubbles");
  });
  it("abbreviates counts", () => {
    expect([950, 1000, 1200, 20000, 1_500_000].map(abbreviate)).toEqual(["950", "1k", "1.2k", "20k", "1.5M"]);
  });
  it("adds the bubble layers only when bubbles come", () => {
    const palette = { point: "#111", halo: "#fff", ring: "#000", token: () => "#123", ramp: ["#1", "#2", "#3", "#4"], rampInk: ["#a", "#b", "#c", "#d"], mode: "light" } as never;
    const base = { palette, markers: [], cluster: false, ring: null, routes: [], regionMax: null };
    const none = composeStyle(mapStyle("light"), base);
    const some = composeStyle(mapStyle("light"), { ...base, bubbles: [{ id: "b", lat: 1, lng: 1, count: 3 }] });
    expect(none.layers.some((l) => l.id === "cc-bubbles")).toBe(false);
    expect(some.layers.map((l) => l.id)).toEqual(expect.arrayContaining(["cc-bubbles", "cc-bubble-count"]));
    expect(some.sources["cc-bubbles"]).toBeDefined();
  });
});

describe("Go to a place (item 7)", () => {
  it("reads a PIN, a state of India and a city", () => {
    expect(placeAsk("560 066")).toEqual({ kind: "pin", pin: "560066" });
    expect(placeAsk("Karnataka")).toEqual({ kind: "state", name: "Karnataka" });
    expect(placeAsk("andaman and nicobar")).toEqual({ kind: "state", name: "Andaman & Nicobar" });
    expect(placeAsk("Pune")).toEqual({ kind: "city", q: "Pune" });
    expect(placeAsk("  ")).toBeNull();
    expect(placeAsk("x")).toBeNull();
  });
  it("fits a state in the map from the boundary file", () => {
    const geojson = JSON.stringify({
      features: [{ properties: { name: "Goa" }, geometry: { type: "Polygon", coordinates: [[[73.6, 14.9], [74.3, 14.9], [74.3, 15.8], [73.6, 15.8], [73.6, 14.9]]] } }],
    });
    expect(stateBounds(geojson, "Goa")).toEqual([73.6, 14.9, 74.3, 15.8]);
    expect(stateBounds(geojson, "Nowhere")).toBeNull();
    expect(stateBounds("not json", "Goa")).toBeNull();
    expect(boundsOfGeometry(null)).toBeNull();
  });
  it("gives a zoom that holds the box", () => {
    const small = viewForBounds([73.6, 14.9, 74.3, 15.8], { width: 800, height: 500 });
    const wide = viewForBounds([68, 8, 97, 35], { width: 800, height: 500 });
    expect(small.zoom).toBeGreaterThan(wide.zoom);
    expect(small.lat).toBeCloseTo(15.35, 2);
    expect(wide.zoom).toBeGreaterThanOrEqual(1);
  });
});

describe("the card (item 4)", () => {
  it("offers Call and Email when the record has a phone or an email, by the guards of the list", () => {
    expect(actsOf({ phone: "+91 98000 10151", email: "a@b.c" })).toEqual({ call: "tel:+919800010151", email: "mailto:a@b.c" });
    expect(actsOf({ mobile: "98000 10151" }).call).toBe("tel:9800010151");
    expect(actsOf({ phone: " ", email: null })).toEqual({ call: null, email: null });
    expect(actsOf({ phone: "12", email: "nope" })).toEqual({ call: null, email: null });
    expect(actsOf(null)).toEqual({ call: null, email: null });
  });

  it("gives a deal with no phone of its own the Call of its contact, else of its company", () => {
    // DealModel has no phone, no mobile and no email.
    const deal = { id: "d1", name: "Two printers", amount: 5, currency: "INR" };
    const contact = { phone: "+91 98000 10151", email: "ravi@example.test" };
    const company = { phone: "+91 20 5550 0100", email: "info@example.test" };
    expect(actsOf(deal)).toEqual({ call: null, email: null });
    expect(cardActs("deals", deal, contact, company)).toEqual({ call: "tel:+919800010151", email: "mailto:ravi@example.test" });
    // A contact with no phone: the company phone answers, and each act falls back alone.
    expect(cardActs("deals", deal, { email: "ravi@example.test" }, company)).toEqual({ call: "tel:+912055500100", email: "mailto:ravi@example.test" });
    expect(cardActs("deals", deal, null, company)).toEqual({ call: "tel:+912055500100", email: "mailto:info@example.test" });
    expect(cardActs("deals", deal, null, null)).toEqual({ call: null, email: null });
  });

  it("uses the own phone of a lead, a contact and a company, and reads no other record for them", () => {
    const own = { phone: "98000 10151" };
    for (const entity of ["leads", "contacts", "organizations"] as const) {
      expect(cardActs(entity, own, { phone: "11111 11111" }, { phone: "22222 22222" }).call).toBe("tel:9800010151");
    }
  });

  it("names the middle of the place, never a PIN beside a point that is not the PIN", () => {
    const place = { city: "Pune", state_name: "Maharashtra", country_code: "IN", pin: "411001" } as never;
    expect(approxWords("city", place)).toBe("Approximate: the centre of Pune");
    expect(approxWords("state", place)).toBe("Approximate: the centre of Maharashtra");
    expect(approxWords("pin", place)).toBe("Exact to the PIN code");
    // 11a round 4 adds the precision `district`: it is approximate too.
    expect(isApproximate("district")).toBe(true);
    expect(approxWords("district", { ...(place as object), district: "Pune" } as never)).toBe("Approximate: the centre of Pune");
    expect(cardPlaceLine(place, "city")).toBe("Pune, Maharashtra");
    expect(cardPlaceLine(place, "pin")).toBe("Pune, Maharashtra 411001");
  });
});

describe("one formatter for money, with the system of each currency", () => {
  it("groups rupees as lakhs and any other currency as thousands", () => {
    expect(mapMoney(900000, "INR")).toBe("₹9,00,000");
    expect(mapMoney(500000, "USD")).toBe("USD 500,000");
    expect(mapMoney(100_000_000, "USD", true)).toBe("USD 100M");
    expect(mapMoney(796_000_000, "INR", true)).toContain("Cr");
    expect(mapMoney(null, "INR")).toBe("—");
  });
});

describe("the box of a view that the address holds", () => {
  it("wraps across the antimeridian", () => {
    // lng 179 at zoom 3 in a map of 800 by 500 px: 35.16 degrees each side.
    const [west, south, east, north] = boundsOfView({ lat: 0, lng: 179, zoom: 3 }, { width: 800, height: 500 });
    expect(west).toBeCloseTo(143.84, 1);
    expect(east).toBeCloseTo(-145.84, 1);
    expect(south).toBeCloseTo(-21.45, 0);
    expect(north).toBeCloseTo(21.45, 0);
    expect(inBounds(5, 179.5, [west, south, east, north])).toBe(true);
    expect(inBounds(5, -170, [west, south, east, north])).toBe(true);
    expect(inBounds(5, 0, [west, south, east, north])).toBe(false);
  });
  it("is narrower than the world at a street zoom, and holds the centre", () => {
    const box = boundsOfView({ lat: 18.52, lng: 73.86, zoom: 11 }, { width: 800, height: 500 });
    expect(box[0]).toBeLessThan(73.86);
    expect(box[2]).toBeGreaterThan(73.86);
    expect(box[2] - box[0]).toBeLessThan(1);
    expect(inBounds(18.52, 73.86, box)).toBe(true);
    expect(inBounds(12.97, 77.59, box)).toBe(false);
  });
  it("holds the whole world at zoom 0", () => {
    const box = boundsOfView({ lat: 0, lng: 0, zoom: 0 }, { width: 1600, height: 600 });
    expect([box[0], box[2]]).toEqual([-180, 180]);
  });
});

describe("the page reads the points of the list (acceptance 2, the page half)", () => {
  const calls: string[] = [];
  const api: MapApi = {
    getMapPoints: async (path) => {
      calls.push(path);
      return {} as never;
    },
    getRecord: async () => ({}) as never,
    lookupPlace: async () => ({}),
    states: async () => "",
  };
  it("sends the filters of the list with each read", async () => {
    const view = parseView("tab=deals&layout=map&q=pune&owner=a%40b.c&pipeline=p1");
    const filters = queryString({ ...exportQuery("deals", view), sort: undefined, dir: undefined });
    const io = makeMapIo("deals", filters, api);
    await io.points({ zoom: 4 }, new AbortController().signal);
    const url = new URL(calls[0], "http://x");
    expect(url.pathname).toBe("/map/deals");
    expect(url.searchParams.get("q")).toBe("pune");
    expect(url.searchParams.get("owner")).toBe("a@b.c");
  });
  it("is built by the page from the filters of the list, and from nothing else", () => {
    const page = readFileSync(new URL("../page.tsx", import.meta.url), "utf8");
    expect(page).toMatch(/makeMapIo\(listEntity \?\? "leads", bulkQuery,/);
    expect(page).toMatch(/const bulkQuery = listEntity\s*\?\s*queryString\(\{ \.\.\.exportQuery\(listEntity, loadView\)/);
  });
  it("gives a pin the hue of the stage that the list draws, and a row the same dot", () => {
    const point = { ...({ id: "a", name: "A", lat: 1, lng: 2, precision: "pin", kind: "won", status_id: "s1", owner: null } as MapPointWire) };
    expect(toMarkers([point], () => "violet")[0].props?.kind).toBe("violet");
    expect(toMarkers([point])[0].props?.kind).toBe("won");
  });
});

describe("the words and the fences of the layout (rules 1, 5 and 9)", () => {
  const read = (file: string) => readFileSync(new URL(file, import.meta.url), "utf8");
  it("says how many have no place", () => {
    expect(MAP_WORDS.noPlace(1)).toBe("1 has no place");
    expect(MAP_WORDS.noPlace(1840)).toBe("1,840 have no place");
  });
  it("draws the map with the one map part, and imports no engine", () => {
    const layout = read("./MapLayout.tsx");
    expect(layout).toContain('from "@/components/ui/MapView"');
    expect(layout).not.toMatch(/from "maplibre-gl"|from "lucide-react"/);
  });
  it("adds no nav entry, no app bar, no palette and no assistant rail (rule 1, D89)", () => {
    const layout = read("./MapLayout.tsx");
    for (const banned of ["AppTopBar", "NotificationBell", "AgentChat", "CommandPalette", "keydown"]) expect(layout, banned).not.toContain(banned);
  });
  it("draws the layout in the one switch beside the others, behind the flag", () => {
    const page = read("../page.tsx");
    expect(page).toContain("useMapFlagKnown");
    expect(page).toContain('view.layout === "map"');
    expect(read("./CrmViewBar.tsx")).toContain('id: "map" as const, icon: "Map"');
  });
  it("has a state for loading, empty, failed with Try again, a phone and a keyboard", () => {
    const layout = read("./MapLayout.tsx");
    expect(layout).toContain("Skeleton");
    expect(layout).toContain("MAP_WORDS.empty");
    expect(layout).toContain("MAP_WORDS.tryAgain");
    expect(layout).toContain("map-sheet");
    expect(layout).toContain('aria-label="Records in view"');
  });
  it("renders the empty and the failed words to markup", () => {
    const html = renderToStaticMarkup(createElement("p", null, MAP_WORDS.failed));
    expect(html).toContain("did not load");
  });
});


const MAP_LAYOUT = () => readFileSync(new URL("./MapLayout.tsx", import.meta.url), "utf8");

// ── CRX 11d-b: the in-view page, the legend, the selected mark ──────────────

describe("CRX 11d-b", () => {
  const stageOf = (id: string | null) => (id === "s1" ? { name: "New", dot: "bg-info" } : id === "s2" ? { name: "Won", dot: "bg-success" } : null);
  const pts = [
    point("a", 1, 1, { status_id: "s1", owner: "asha@x.test", owner_rank: 0, lead_source: "Web", source_rank: 1 }),
    point("b", 2, 2, { status_id: "s1", owner: "asha@x.test", owner_rank: 0 }),
    point("c", 3, 3, { status_id: "s2", owner: "ravi@x.test", owner_rank: 1, lead_source: "web ", source_rank: 1 }),
  ];

  it("asks the server for a page of the view with the filters of the bubbles", () => {
    const path = mapPath("leads", "?owner=a&page=3", { bbox: [70, 8, 80, 20], zoom: 4, inview: true, offset: 200 });
    expect(path).toBe("/map/leads?owner=a&bbox=70%2C8%2C80%2C20&zoom=4&inview=true&offset=200");
  });

  it("offers stage, owner and source on leads and deals, and owner only elsewhere", () => {
    expect(colorModes("leads")).toEqual(["stage", "owner", "source"]);
    expect(colorModes("deals")).toEqual(["stage", "owner", "source"]);
    expect(colorModes("contacts")).toEqual(["owner"]);
    expect(colorByMode("stage")).toEqual({ key: "kind", scale: "status" });
    expect(colorByMode("source")).toEqual({ key: "sourceRank", scale: "rank" });
    expect(colorByMode("owner")).toEqual({ key: "ownerRank", scale: "rank" });
  });

  it("counts a legend by stage, most common first, with the dot of the stage", () => {
    const { items, other } = legendOf("stage", pts, stageOf);
    expect(items.map((i) => [i.label, i.dot])).toEqual([["New", "bg-info"], ["Won", "bg-success"]]);
    expect(other).toBe(0);
  });

  it("joins sources that differ in case and space, and names a blank one None", () => {
    const { items } = legendOf("source", pts, stageOf);
    expect(items.map((i) => i.label)).toEqual(["Web", "None"]);
    expect(items[0].dot).toMatch(/^bg-cat-\d+$/);
  });

  // CRX 11d-d (task 6316). Fence: a colour follows the person, never a hash of the email.
  it("two owners in one view never share a slot while the org has 6 or fewer", () => {
    const six = Array.from({ length: 6 }, (_, i) => point(`p${i}`, i, i, { owner: `o${i}@x.test`, owner_rank: i }));
    const { items, other } = legendOf("owner", six, stageOf);
    expect(new Set(items.map((i) => i.dot)).size).toBe(6);
    expect(other).toBe(0);
    // Never the green of "Won" (slot 3) or the red of "Lost" (slot 5).
    for (const i of items) expect(i.dot).not.toMatch(/^bg-cat-(3|5)$/);
    // The pins and the rows use the same six colours.
    const seen: string[] = [];
    const palette = { point: "#111", token: (name: string) => (seen.push(name), name) } as never;
    const pins = toMarkers(six).map((m) => pointColor(m, colorByMode("owner"), palette));
    expect(pins.map((c) => `bg-${c}`)).toEqual(six.map((p) => dotOf("owner", p, stageOf)));
    expect(pins.map((c) => `bg-${c}`).sort()).toEqual(items.map((i) => i.dot).sort());
  });

  it("keeps the colour of a person when the view holds other people", () => {
    const meera = point("m", 1, 1, { owner: "meera@x.test", owner_rank: 4 });
    const alone = legendOf("owner", [meera], stageOf).items[0].dot;
    const many = legendOf("owner", [point("a", 2, 2, { owner: "a@x.test", owner_rank: 0 }), meera, meera], stageOf);
    expect(many.items[0].dot).toBe(alone);
  });

  it("folds each owner past the six slots into one Other line, which comes last", () => {
    const many = Array.from({ length: 11 }, (_, i) => point(`p${i}`, i, i, { owner: `o${i}@x.test`, owner_rank: i }));
    const { items, other } = legendOf("owner", many, stageOf);
    expect(items).toHaveLength(7);
    expect(items[6]).toMatchObject({ label: MAP_WORDS.legendRest, dot: "bg-muted-foreground" });
    expect(other).toBe(0);
    expect(dotOf("owner", many[7], stageOf)).toBe("bg-muted-foreground");
    const both = legendOf("owner", [...many, point("n", 1, 1, { owner: null })], stageOf);
    expect(both.items.at(-1)?.label).toBe(MAP_WORDS.legendOtherOrNone);
  });

  it("gives a row the dot of its stage in the mode Stage", () => {
    expect(dotOf("stage", pts[0], stageOf)).toBe("bg-info");
    expect(dotOf("stage", pts[2], stageOf)).toBe("bg-success");
    expect(MAP_LAYOUT()).toContain("dotOf(shownMode, p, stage)");
  });

  it("caps the legend of the stages and counts the rest", () => {
    const many = Array.from({ length: 11 }, (_, i) => point(`p${i}`, i, i, { status_id: `x${i}` }));
    const { items, other } = legendOf("stage", many, (id) => ({ name: String(id), dot: "bg-info" }));
    expect(items).toHaveLength(8);
    expect(other).toBe(3);
  });

  it("marks the ticked points and no others", () => {
    const [a, b] = toMarkers(pts, undefined, new Set(["a"]));
    expect(a.selected).toBe(true);
    expect(b.selected).toBeUndefined();
    expect(toMarkers(pts)[0].selected).toBeUndefined();
  });

  it("draws a ticked point larger, with a ring of the ink colour", () => {
    const palette = { point: "#111", halo: "#fff", ring: "#000", token: () => "#123", ramp: ["#1", "#2", "#3", "#4"], rampInk: ["#a", "#b", "#c", "#d"], mode: "light" } as never;
    const data = markerData(toMarkers(pts, undefined, new Set(["a"])), undefined, palette);
    expect(data.features.map((f) => f.properties.s)).toEqual([1, undefined, undefined]);
    expect(JSON.stringify(pointLayer(palette).paint)).toContain('"s"');
  });

  it("carries the source on the marker, so the map part can colour by it", () => {
    expect(toMarkers(pts)[0].props?.sourceRank).toBe("1");
    expect(toMarkers(pts)[1].props?.sourceRank).toBe("");
  });
});
