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
  MAX_CARD_MARKERS,
  cardColorBy,
  cardFit,
  cardLabel,
  cardNote,
  cardTitle,
  cardValues,
  hasMapCard,
  mapCardOf,
  mapCardsOf,
} from "./card";
import { boundsOfGeometry, fitPadding, regionsBounds } from "./geo";
import { colorOf } from "./records";

const ROOT = fileURLToPath(new URL("../../../../..", import.meta.url));
const TOOL = readFileSync(join(ROOT, "packages/acb_skills/acb_skills/map_tools.py"), "utf8");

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
