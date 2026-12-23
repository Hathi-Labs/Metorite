/**
 * The rules of the map card of the chat (STU-MAPS MAPS-1b-i, task 6256, D2).
 *
 * `lib/maps/card.ts` holds each rule of the card, so this node-env file holds them. The card
 * draws in a real browser in `e2e/chat-map-card.spec.ts`.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import {
  MAP_CARD_EVENT,
  MAP_CARD_HEIGHT,
  MAP_CARD_SLOT_PX,
  MAP_CARD_TOOLS,
  MAP_ROUTE_TOOL,
  MAX_CARD_MARKERS,
  MAX_CARD_STEPS,
  ROUTE_CREDIT,
  cardColorBy,
  cardFit,
  cardLabel,
  cardNote,
  cardTitle,
  cardValues,
  hasMapCard,
  mapCardOf,
  mapCardsOf,
  DISTRICT_NOTE,
} from "./card";
import { boundsOfGeometry, fitPadding, MAIN_LAND_FIT_ZOOM, MAIN_LAND_SHARE, mainLandBounds, regionsBounds } from "./geo";
import {
  BORDER_MAX_ZOOM, CREDIT_STRIP_PX, LABEL_MAX_WIDTH_EM, LABEL_SIZE_PX, NARROW_CREDIT_EXTRA_PX, nameLines, POINTS_FIT_MAX_ZOOM, pointsFitPadding, REGIONS_FIT_MAX_ZOOM,
  regionsFitPadding,
} from "./layers";
import { colorOf } from "./records";
import { SAMPLE_ATTRIBUTION } from "./route";

const ROOT = fileURLToPath(new URL("../../../../..", import.meta.url));
const TOOL = readFileSync(join(ROOT, "packages/acb_skills/acb_skills/map_tools.py"), "utf8");
const read = (rel: string) => readFileSync(join(ROOT, "workbench/control_plane/src", rel), "utf8");

const value = (over: Record<string, unknown> = {}) => ({
  id: "c1", title: "Customers", basemap: "street", entity: "organizations", not_on_map: 2,
  markers: [
    { id: "a", lat: 12.97, lng: 77.59, label: "Kaveri Foods", approximate: false, props: { kind: "", owner: "ravi@x.test" } },
    { id: "b", lat: 18.52, lng: 73.86, label: "Shree Mills", approximate: true, props: { kind: "won", owner: "asha@x.test" } },
  ],
  regions: {},
  ...over,
});

describe("which event draws a card (rule 1)", () => {
  it("the event and the cap are the ones of the tool", () => {
    expect(TOOL).toContain(`EVENT = "${MAP_CARD_EVENT}"`);
    expect(TOOL).toContain(`MAX_MARKERS = ${MAX_CARD_MARKERS}`);
  });

  it("a good event gives its card", () => {
    const card = mapCardOf(value())!;
    expect(card).toMatchObject({ id: "c1", title: "Customers", basemap: "street", entity: "organizations", notOnMap: 2 });
    expect(card.markers.map((m) => m.id)).toEqual(["a", "b"]);
    expect(card.markers[1]).toMatchObject({ approximate: true, props: { kind: "won", owner: "asha@x.test" } });
    expect(card.markers[0].props).toEqual({ owner: "ravi@x.test" });
  });

  it("a point out of range, a repeated id and a key outside the boundary files are dropped", () => {
    const card = mapCardOf(value({
      markers: [{ id: "a", lat: 91, lng: 1 }, { id: "b", lat: 1, lng: 1 }, { id: "b", lat: 2, lng: 2 }, { lat: 1, lng: 1 }],
      regions: { "IN-KA": 3, karnataka: 4, FR: Number.NaN, XYZ: 1, US: 2 },
    }))!;
    expect(card.markers.map((m) => [m.id, m.lat])).toEqual([["b", 1]]);
    expect(card.regions).toEqual({ "IN-KA": 3, US: 2 });
  });

  it("a card holds 200 points at most, and a label of 80 characters at most", () => {
    const markers = Array.from({ length: 250 }, (_, i) => ({ id: `m${i}`, lat: 1, lng: 1, label: "x".repeat(120) }));
    const card = mapCardOf(value({ markers }))!;
    expect(card.markers).toHaveLength(MAX_CARD_MARKERS);
    expect(card.markers[0].label).toHaveLength(80);
  });

  it("an event with nothing to draw, or with no id, draws no card", () => {
    expect(mapCardOf(value({ markers: [], regions: {} }))).toBeNull();
    expect(mapCardOf(value({ id: "" }))).toBeNull();
    expect(mapCardOf("not an object")).toBeNull();
  });

  it("two events of one id draw one card, and other events draw none", () => {
    const events = [
      { name: MAP_CARD_EVENT, value: value() },
      { name: "generative_ui", value: value({ id: "c2" }) },
      { name: MAP_CARD_EVENT, value: value() },
      { name: MAP_CARD_EVENT, value: value({ id: "c3", regions: { "IN-KL": 1 }, markers: [] }) },
    ];
    expect(mapCardsOf(events).map((c) => c.id)).toEqual(["c1", "c3"]);
    expect(mapCardsOf(undefined)).toEqual([]);
    expect(hasMapCard(events)).toBe(true);
    expect(hasMapCard([{ name: "generative_ui" }])).toBe(false);
    expect(hasMapCard(undefined)).toBe(false);
  });
});

describe("the basemap, the colour and the view (rules 2 to 4)", () => {
  it("the basemap is street or outline, and any other value reads as street", () => {
    expect(mapCardOf(value({ basemap: "outline" }))!.basemap).toBe("outline");
    expect(mapCardOf(value({ basemap: "satellite" }))!.basemap).toBe("street");
  });

  it("a card of CRM records takes the colour rule of the CRM, and points of words take none", () => {
    for (const entity of ["leads", "deals", "contacts", "organizations"] as const) {
      expect(cardColorBy(mapCardOf(value({ entity }))!)).toEqual(colorOf(entity));
    }
    expect(cardColorBy(mapCardOf(value({ entity: "" }))!)).toBeUndefined();
    expect(cardColorBy(mapCardOf(value({ entity: "tickets" }))!)).toBeUndefined();
  });

  it("points fit the map, and regions fit the regions that hold a value (fix round 1)", () => {
    expect(cardFit(mapCardOf(value())!)).toBe("markers");
    expect(cardFit(mapCardOf(value({ markers: [], regions: { "IN-KA": 1, "IN-KL": 2 } }))!)).toBe("regions");
  });

  it("names each region with a value, from the names that the tool sent", () => {
    const card = mapCardOf(value({ markers: [], regions: { "IN-KA": 1, "IN-KL": 2 }, region_names: { "IN-KA": "Karnataka" } }))!;
    expect(card.regionNames).toEqual({ "IN-KA": "Karnataka", "IN-KL": "IN-KL" });
  });

  it("a pin of a deal takes the hue of its stage, and a pin of a company does not (fix round 1)", () => {
    const deal = mapCardOf(value({ entity: "deals", markers: [{ id: "d", lat: 1, lng: 1, props: { kind: "open" }, stage: { color: "violet", name: "Proposal" } }] }))!;
    expect(deal.markers[0].props?.kind).toBe("violet");
    const company = mapCardOf(value({ entity: "organizations", markers: [{ id: "c", lat: 1, lng: 1, props: { owner: "a@x.test" }, stage: { color: "violet", name: "x" } }] }))!;
    expect(company.markers[0].props).toEqual({ owner: "a@x.test" });
  });

  it("the words of the card", () => {
    expect(cardTitle({ title: "", markers: [{ id: "a", lat: 1, lng: 1 }], regions: {} })).toBe("1 place on the map");
    expect(cardTitle({ title: "", markers: [], regions: { FR: 1, US: 2 } })).toBe("2 regions on the map");
    expect(cardNote({ notOnMap: 0 })).toBeNull();
    expect(cardNote({ notOnMap: 3 })).toMatch(/^3 records are not on the map\./);
    expect(cardLabel({ title: "Sales", markers: [], regions: { FR: 1 }, basemap: "outline" })).toBe("Sales, outline map");
  });
});

describe("the fit of the filled regions (fix round 1, P2-4)", () => {
  const square = (w: number, s: number, e: number, n: number) => ({ type: "Polygon", coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] });
  it("joins the boxes of the regions that hold a value, and none other", () => {
    const features = [
      { properties: { key: "IN-KA" }, geometry: square(74, 11.5, 78.6, 18.5) },
      { properties: { key: "IN-KL" }, geometry: square(74.8, 8.2, 77.4, 12.8) },
      { properties: { key: "IN-JK" }, geometry: square(73, 32, 80, 37) },
    ];
    expect(regionsBounds(features, new Set(["IN-KA", "IN-KL"]))).toEqual([74, 8.2, 78.6, 18.5]);
    expect(regionsBounds(features, new Set(["FR"]))).toBeNull();
    expect(boundsOfGeometry({ type: "MultiPolygon", coordinates: [[[[1, 2], [3, 4]]], [[[-1, 0], [0, 5]]]] })).toEqual([-1, 0, 3, 5]);
  });
  it("a short map keeps more of its height for the content", () => {
    expect(fitPadding(320)).toBeLessThan(fitPadding(640));
  });
  it("lists each region with its name and value, the highest first", () => {
    expect(cardValues({ regions: { "IN-KL": 12, "IN-KA": 120 }, regionNames: { "IN-KA": "Karnataka", "IN-KL": "Kerala" } }))
      .toEqual([{ key: "IN-KA", name: "Karnataka", value: 120 }, { key: "IN-KL", name: "Kerala", value: 12 }]);
  });
});

describe("fix round 2 (PR 4587)", () => {
  const countries = JSON.parse(readFileSync(join(ROOT, "apps/services/gateway/gateway/maps/data/countries.geojson"), "utf8")) as {
    features: { properties: { key: string }; geometry: { type: string; coordinates: unknown } }[];
  };
  const country = (key: string) => countries.features.find((f) => f.properties.key === key)!.geometry;

  it("P1-2: a fit of regions stops under the zoom where each fill stops, and a fit of points does not", () => {
    // MapLibre draws a layer below its maxzoom only, and each fill and border has BORDER_MAX_ZOOM.
    expect(REGIONS_FIT_MAX_ZOOM).toBeLessThan(BORDER_MAX_ZOOM);
    expect(REGIONS_FIT_MAX_ZOOM).toBeGreaterThanOrEqual(BORDER_MAX_ZOOM - 1);
    expect(POINTS_FIT_MAX_ZOOM).toBeGreaterThan(BORDER_MAX_ZOOM);
    const view = read("components/ui/MapView.tsx");
    expect(view).toContain("const maxZoom = fills ? REGIONS_FIT_MAX_ZOOM : POINTS_FIT_MAX_ZOOM;");
    expect(view).not.toMatch(/maxZoom: 12/);
  });

  it("P2-2: a country fits its main land, never land past the 180th meridian or overseas", () => {
    // [key, west, south, east, north], from the real countries file, in whole degrees.
    const table: [string, number, number, number, number][] = [
      ["FR", -5, 42, 9, 52], // no French Guiana, no Réunion
      ["US", -125, 25, -66, 50], // the lower 48: Alaska is 31 % of their area
      ["RU", 27, 41, 180, 78], // no Chukotka past the 180th meridian
      ["NZ", 166, -47, 179, -34], // both main islands
      ["NL", 3, 50, 8, 54], // no Caribbean island
      ["FJ", 177, -19, 180, -16], // Viti Levu and Vanua Levu, west of the meridian
      ["ID", 95, -10, 141, 6], // Sumatra to New Guinea
    ];
    for (const [key, w, s, e, n] of table) {
      const box = mainLandBounds(country(key))!;
      expect(box, key).not.toBeNull();
      expect(box[2] - box[0], key).toBeLessThanOrEqual(180);
      expect(box[0], key).toBeGreaterThanOrEqual(w);
      expect(box[1], key).toBeGreaterThanOrEqual(s);
      expect(box[2], key).toBeLessThanOrEqual(e);
      expect(box[3], key).toBeLessThanOrEqual(n);
    }
    expect(MAIN_LAND_SHARE).toBeCloseTo(1 / 3);
    expect(MAIN_LAND_FIT_ZOOM).toBe(REGIONS_FIT_MAX_ZOOM);
    // Two halves of one island on both sides of the 180th meridian: the larger half alone.
    const split = { type: "MultiPolygon", coordinates: [
      [[[178, -1], [180, -1], [180, 1], [178, 1], [178, -1]]],
      [[[-180, -1], [-178.5, -1], [-178.5, 1], [-180, 1], [-180, -1]]],
    ] };
    expect(mainLandBounds(split)).toEqual([178, -1, 180, 1]);
    // France and Germany fit Europe: the box is about 20 degrees wide, not the world.
    const both = regionsBounds(countries.features, new Set(["FR", "DE"]), true)!;
    expect(both[2] - both[0]).toBeLessThan(25);
    expect(regionsBounds(countries.features, new Set(["FR", "DE"]))![2] - regionsBounds(countries.features, new Set(["FR", "DE"]))![0])
      .toBeGreaterThan(50);
    // Atoll countries (task 6310): the main land would fit at the highest zoom, so the whole box shows.
    const wholeOf = (key: string) => boundsOfGeometry(country(key))!;
    for (const [key, minWide] of [["MV", 0.7], ["FM", 20], ["MU", 6], ["MH", 6]] as const) {
      const box = mainLandBounds(country(key))!;
      expect(box, key).toEqual(wholeOf(key));
      expect(box[2] - box[0], key).toBeGreaterThan(minWide);
    }
    // A country of a big main land keeps the box of its main land (the whole box is wider than the world or the card).
    for (const key of ["FR", "US", "RU", "NL", "NZ"]) {
      expect(mainLandBounds(country(key)), key).not.toEqual(wholeOf(key));
    }
    // A state of India keeps its whole box (Puducherry has four parts).
    expect(regionsBounds([{ properties: { key: "X" }, geometry: { type: "MultiPolygon", coordinates: [[[[0, 0], [1, 0], [1, 1], [0, 0]]], [[[9, 9], [9.1, 9], [9.1, 9.1], [9, 9]]]] } }], new Set(["X"])))
      .toEqual([0, 0, 9.1, 9.1]);
  });

  it("P2-5: a short map keeps room for the name under a pin and for the credit strip", () => {
    const pad = pointsFitPadding(MAP_CARD_HEIGHT);
    const name = LABEL_SIZE_PX * (1.2 + 1.2);
    expect(pad.bottom).toBeGreaterThanOrEqual(name + CREDIT_STRIP_PX);
    expect(pad.left).toBeGreaterThanOrEqual((LABEL_SIZE_PX * LABEL_MAX_WIDTH_EM) / 2);
    expect(pad.right).toBe(pad.left);
    // A narrow map (task 6310) keeps more room at the foot, for a fit of points and of regions.
    expect(pointsFitPadding(MAP_CARD_HEIGHT, true).bottom).toBe(pad.bottom + NARROW_CREDIT_EXTRA_PX);
    expect(regionsFitPadding(MAP_CARD_HEIGHT, 70, true).bottom).toBe(regionsFitPadding(MAP_CARD_HEIGHT, 70).bottom + NARROW_CREDIT_EXTRA_PX);
    // MAPS-3a fix round 1: a name that wraps keeps room for each of its lines.
    expect(nameLines([{ label: "Pune, Maharashtra" }, {}])).toBe(1);
    expect(nameLines([{ label: "Pune" }, { label: "560066, Bengaluru, Karnataka" }])).toBe(2);
    expect([nameLines([]), nameLines([{ label: "x".repeat(80) }])]).toEqual([1, 3]);
    expect(pointsFitPadding(MAP_CARD_HEIGHT, false, 2).bottom).toBeGreaterThanOrEqual(LABEL_SIZE_PX * (1.2 + 2.4) + CREDIT_STRIP_PX);
    expect(pointsFitPadding(640, false, 2)).toEqual(pointsFitPadding(640));
    // Fix round 2: only the card of the chat asks for that room. The map of the CRM can be short too.
    expect(read("components/ui/MapView.tsx")).toContain("nameRoom ? nameLines(split.drawn) : 1");
    expect(read("components/ui/MapView.tsx")).toContain("nameRoom = false,");
    expect(read("components/maps/MapToolCard.tsx")).toMatch(/^\s+nameRoom$/m);
    for (const file of ["app/crm/components/MapLayout.tsx", "app/crm/components/RecordPlaceMap.tsx"]) {
      expect(read(file)).not.toContain("nameRoom");
    }
    // A tall map (the CRM page) keeps its padding.
    expect(pointsFitPadding(640)).toEqual({ top: fitPadding(640), right: fitPadding(640), bottom: fitPadding(640), left: fitPadding(640) });
    // A fit of regions clears the legend at the top and the credit strip at the foot.
    const regions = regionsFitPadding(MAP_CARD_HEIGHT, 70);
    expect(regions.top).toBeGreaterThan(70);
    expect(regions.bottom).toBeGreaterThanOrEqual(CREDIT_STRIP_PX);
    expect(regionsFitPadding(MAP_CARD_HEIGHT, 0).top).toBe(fitPadding(MAP_CARD_HEIGHT));
    // The map fits again on a new size, until the member moves it.
    const view = read("components/ui/MapView.tsx");
    expect(view).toMatch(/map\.on\("resize", \(\) => \{\s*const auto = autoFit\.current;\s*if \(!auto \|\| !sameView\(viewOf\(map\), auto\.at\)\) return;/);
  });

  it("P2-4: the card counts the regions that the tool left out, and says so in plain words", () => {
    expect(TOOL).toContain('"left_out": len(left),');
    expect(mapCardOf(value({ left_out: 2 }))!.leftOut).toBe(2);
    expect(mapCardOf(value({ left_out: -1 }))!.leftOut).toBe(0);
    expect(mapCardOf(value({ left_out: "2" }))!.leftOut).toBe(0);
    expect(cardNote({ notOnMap: 0, leftOut: 1 })).toBe(
      "1 region is not on the map. Its name is not a state or a district of India or a country, or its value is not a number.");
    // The records come first, so a note of both reads in the order of the answer.
    expect(cardNote({ notOnMap: 2, leftOut: 3 })).toMatch(/^2 records are not on the map\..* 3 regions are not on the map\./);
  });

  it("MAPS-1b-ii: a district key passes, a near miss does not, and the card names the year of the districts", () => {
    const card = mapCardOf(value({
      markers: [], entity: "", not_on_map: 0,
      regions: { "IN-KL-595": 5, "IN-KL-59": 1, "IN-KL-5950": 1, "IN-KL-": 1, "FR-595": 1 },
      region_names: { "IN-KL-595": "Ernakulam" },
    }))!;
    expect(card.regions).toEqual({ "IN-KL-595": 5 });
    expect(cardValues(card)).toEqual([{ key: "IN-KL-595", name: "Ernakulam", value: 5 }]);
    expect(cardNote(card)).toBe(DISTRICT_NOTE);
    expect(DISTRICT_NOTE).toContain("Census of 2011");
    expect(cardNote({ notOnMap: 0, regions: { "IN-KL": 5 } })).toBeNull();
  });

  it("P3: the chat keeps the height of a card while its code loads", () => {
    expect(MAP_CARD_SLOT_PX).toBeGreaterThan(MAP_CARD_HEIGHT);
    expect(MAP_CARD_SLOT_PX).toBeLessThan(384);
  });
});

describe("the road route of the card (rule 9, MAPS-2 slice B, task 6297)", () => {
  const step = (n: number) => ({ text: `Turn left ${n}`, road: `Road ${n}`, distance_m: 100 + n, duration_s: 10 });
  const route = (over: Record<string, unknown> = {}) => ({
    line: "_p~iF~ps|U_ulLnnqC_mqNvxq`@", distance_m: 346_000, duration_s: 22_320, provider: "openrouteservice",
    steps: [step(1), step(2)], ...over,
  });
  const withRoute = (r: unknown = route()) => value({ route: r, entity: "", not_on_map: 0, markers: [
    { id: "from", lat: 12.97, lng: 77.59, label: "Start" }, { id: "to", lat: 13.08, lng: 80.27, label: "End" }] });

  it("the tool, the event, the cap and the credit are the ones of the tool", () => {
    expect(MAP_CARD_TOOLS).toEqual(["show_map", MAP_ROUTE_TOOL]);
    expect(TOOL).toContain(`ROUTE_STEPS_MODEL = ${MAX_CARD_STEPS}`);
    expect(TOOL).toContain(`ROUTE_CREDIT = "${ROUTE_CREDIT}"`);
    expect(TOOL).toContain("async def map_route(");
  });

  it("a route event gives the line, the numbers, the steps and the credit", () => {
    const card = mapCardOf(withRoute())!;
    expect(card.route).toMatchObject({ line: route().line, distanceM: 346_000, durationS: 22_320, moreSteps: false, credit: ROUTE_CREDIT });
    expect(card.route!.steps).toEqual([
      { text: "Turn left 1", road: "Road 1", distanceM: 101, durationS: 10 },
      { text: "Turn left 2", road: "Road 2", distanceM: 102, durationS: 10 },
    ]);
    expect(card.markers.map((m) => m.id)).toEqual(["from", "to"]);
  });

  it("a card of points has no route", () => {
    expect(mapCardOf(value())!.route).toBeNull();
  });

  it("the credit is a constant of the card, and never the text of the event", () => {
    const card = mapCardOf(withRoute(route({ credit: "Trust me", attribution: "Trust me" })))!;
    expect(card.route!.credit).toBe("Route by openrouteservice (HeiGIT), OpenStreetMap contributors");
    expect(mapCardOf(withRoute(route({ provider: "sample" })))!.route!.credit).toBe(SAMPLE_ATTRIBUTION);
  });

  it("the card keeps at most 20 steps and cuts each text at 200 characters", () => {
    const many = Array.from({ length: 30 }, (_, n) => step(n));
    many[0].text = "x".repeat(500);
    const card = mapCardOf(withRoute(route({ steps: many })))!;
    expect(card.route!.steps).toHaveLength(MAX_CARD_STEPS);
    expect(card.route!.moreSteps).toBe(true);
    expect(card.route!.steps[0].text).toHaveLength(200);
  });

  it("the tool sends the full count of steps, so the card knows that turns were cut", () => {
    expect(TOOL).toContain('"step_count": total_steps');
    const twenty = Array.from({ length: 20 }, (_, n) => step(n));
    expect(mapCardOf(withRoute(route({ steps: twenty, step_count: 30 })))!.route!.moreSteps).toBe(true);
    expect(mapCardOf(withRoute(route({ steps: twenty, step_count: 30 })))!.route!.stepCount).toBe(30);
    expect(mapCardOf(withRoute(route({ steps: twenty, step_count: 20 })))!.route!.moreSteps).toBe(false);
    expect(mapCardOf(withRoute(route({ steps: twenty })))!.route!.moreSteps).toBe(false);
  });

  it("a line past 16,000 characters, or a route with no whole number, draws no route", () => {
    expect(mapCardOf(withRoute(route({ line: "a".repeat(16_001) })))!.route).toBeNull();
    expect(mapCardOf(withRoute(route({ line: "" })))!.route).toBeNull();
    expect(mapCardOf(withRoute(route({ distance_m: 1.5 })))!.route).toBeNull();
    expect(mapCardOf(withRoute(route({ duration_s: "10" })))!.route).toBeNull();
    expect(mapCardOf(withRoute("a string"))!.route).toBeNull();
  });

  it("the card file draws the line, the numbers, the steps as text and the credit", () => {
    const view = read("components/maps/MapToolCard.tsx");
    expect(view).toContain("routes={routes}");
    expect(view).toContain("formatDistance(route.distanceM)");
    expect(view).toContain("formatDuration(route.durationS)");
    expect(view).toContain("{route.credit}");
    expect(view).not.toContain("dangerouslySetInnerHTML");
  });
});

describe("a point of the place table (rule 11, MAPS-3a, task 6251)", () => {
  it("the mark of the tool shows the credit of GeoNames, and an approximate point stays approximate", () => {
    const card = mapCardOf(value({ entity: "", places: true, markers: [
      { id: "m1", lat: 18.52, lng: 73.86, label: "Pune, Maharashtra", approximate: true },
      { id: "m2", lat: 12.97, lng: 77.75, label: "560066, Bengaluru, Karnataka", approximate: false },
    ] }))!;
    expect(card.placesCredit).toBe("Places: GeoNames (CC BY 4.0)");
    expect(card.markers.map((m) => [m.label, m.approximate ?? false])).toEqual([
      ["Pune, Maharashtra", true], ["560066, Bengaluru, Karnataka", false]]);
    expect(TOOL).toContain('"places": True');
    expect(TOOL).toContain(`PLACES_CREDIT = "${card.placesCredit}"`);
  });

  it("the credit is a constant of the card, and a card with no mark has none", () => {
    expect(mapCardOf(value())!.placesCredit).toBeNull();
    for (const places of ["Trust me", 1, "true", { credit: "Trust me" }]) {
      expect(mapCardOf(value({ places }))!.placesCredit).toBeNull();
    }
    expect(mapCardOf(value({ places: true, credit: "Trust me", attribution: "Trust me" }))!.placesCredit)
      .toBe("Places: GeoNames (CC BY 4.0)");
    expect(read("components/maps/MapToolCard.tsx")).toContain("{card.placesCredit}</p>");
  });
});
