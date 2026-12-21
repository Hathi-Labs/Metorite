// States and countries on the Map layout (CRX rung 11f, task 6245, `crm_complete.md` section 18).
// The runner has no DOM and no WebGL, so these are the pure rules: the query of a read, the fill
// key of each region, the list filter of a region, the two reads of `makeMapIo`, and the list.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { AggregateBody } from "../lib/explore";
import { makeMapIo, type MapApi } from "../lib/mapIo";
import { REGION_WORDS, regionFilter, regionQuery, regionsOf } from "../lib/mapRegions";
import { RegionList } from "./MapRegions";

const OUTLINES = JSON.stringify({
  type: "FeatureCollection",
  features: [
    { type: "Feature", properties: { key: "IN-KA", name: "Karnataka", kind: "state" }, geometry: null },
    { type: "Feature", properties: { key: "IN-MH", name: "Maharashtra", kind: "state" }, geometry: null },
    { type: "Feature", properties: { key: "IN-JK", name: "Jammu & Kashmir", kind: "state" }, geometry: null },
  ],
});

const body = (groups: AggregateBody["groups"]): AggregateBody => ({ entity: "leads", measure: "count", groups, total: null });

describe("regionQuery", () => {
  it("keeps the filters of the list and drops the page and the order", () => {
    const q = regionQuery("deals", "?q=acme&owner=a%40b.test&page=3&sort=name&dir=asc&place.country=IN", "state");
    expect(q).toEqual({ q: "acme", owner: "a@b.test", "place.country": "IN", entity: "deals", group_by: "state", measure: "count" });
  });

  it("takes no filters", () => {
    expect(regionQuery("leads", "", "country")).toEqual({ entity: "leads", group_by: "country", measure: "count" });
  });
});

describe("regionsOf", () => {
  const answer = {
    states: body([
      { key: "karnataka", label: "Karnataka", value: 5 },
      { key: "maharashtra", label: "Maharashtra", value: 2 },
      { key: "jammu & kashmir", label: "Jammu & Kashmir", value: 1 },
      { key: "california", label: "California", value: 3 },
      { key: null, label: "(none)", value: 9 },
    ]),
    countries: body([
      { key: "IN", label: "IN", value: 8 },
      { key: "US", label: "US", value: 3 },
      { key: null, label: "(none)", value: 9 },
    ]),
  };

  it("fills each state by its boundary key, and each country by its code", () => {
    const view = regionsOf(answer, OUTLINES);
    expect(view.values).toEqual({ "IN-KA": 5, "IN-MH": 2, "IN-JK": 1, IN: 8, US: 3 });
  });

  it("keeps a state with no outline in the list, with no fill", () => {
    const view = regionsOf(answer, OUTLINES);
    const cal = view.rows.find((r) => r.name === "California");
    expect(cal).toMatchObject({ key: "state:california", count: 3, drawn: false, filter: { state: "California" } });
    expect(view.values).not.toHaveProperty("state:california");
  });

  it("lists the states, then the countries, each by count, with no group of 'none'", () => {
    const view = regionsOf(answer, OUTLINES);
    expect(view.rows.map((r) => `${r.kind}:${r.name}:${r.count}`)).toEqual([
      "state:Karnataka:5",
      "state:California:3",
      "state:Maharashtra:2",
      "state:Jammu & Kashmir:1",
      "country:India:8",
      "country:United States:3",
    ]);
  });

  it("gives the list filter of a region: the state by its DataMeet name, the country by its code", () => {
    const view = regionsOf(answer, OUTLINES);
    expect(regionFilter(view, "IN-KA")).toEqual({ state: "Karnataka" });
    expect(regionFilter(view, "IN-JK")).toEqual({ state: "Jammu & Kashmir" });
    expect(regionFilter(view, "US")).toEqual({ country: "US" });
    expect(regionFilter(view, "IN-TN")).toBeNull();
    expect(regionFilter(null, "IN-KA")).toBeNull();
  });

  it("still lists every state when the outlines do not read", () => {
    const view = regionsOf(answer, "not json");
    expect(view.rows.filter((r) => r.kind === "state")).toHaveLength(4);
    expect(view.values).toEqual({ IN: 8, US: 3 });
  });
});

describe("makeMapIo regions", () => {
  const base: MapApi = {
    getMapPoints: async () => {
      throw new Error("not used");
    },
    getRecord: async () => {
      throw new Error("not used");
    },
    lookupPlace: async () => ({}),
    states: async () => OUTLINES,
  };

  it("reads the two groups with the filters of the list", async () => {
    const asked: Record<string, string>[] = [];
    const io = makeMapIo("deals", "?q=acme", {
      ...base,
      getAggregate: async (query) => {
        asked.push(query);
        return body([]);
      },
    });
    await io.regions!(new AbortController().signal);
    expect(asked.map((q) => q.group_by).sort()).toEqual(["country", "state"]);
    expect(asked.every((q) => q.entity === "deals" && q.q === "acme")).toBe(true);
  });

  it("offers no regions with no aggregate read", () => {
    expect(makeMapIo("leads", "", base).regions).toBeUndefined();
  });
});

describe("RegionList", () => {
  const view = regionsOf(
    { states: body([{ key: "karnataka", label: "Karnataka", value: 2 }]), countries: body([{ key: "IN", label: "IN", value: 2 }]) },
    OUTLINES,
  );
  const draw = (load: Parameters<typeof RegionList>[0]["load"]) =>
    renderToStaticMarkup(createElement(RegionList, { load, onPick: () => undefined, onRetry: () => undefined }));

  it("names each region with its count, as a button that opens its list", () => {
    const html = draw({ state: "ready", view });
    expect(html).toContain(REGION_WORDS.states);
    expect(html).toContain(REGION_WORDS.countries);
    expect(html).toContain(`aria-label="${REGION_WORDS.open("Karnataka", 2)}"`);
    expect(html).toContain("India");
    expect(html).not.toContain("map-regions-unlisted");
  });

  it("says how many records are in the regions past the groups of the answer", () => {
    const past = regionsOf(
      {
        states: { ...body([{ key: "karnataka", label: "Karnataka", value: 2 }]), other: 0 },
        countries: { ...body([{ key: "IN", label: "IN", value: 2 }, { key: "US", label: "US", value: 1 }]), other: 7, omitted: 3 },
      },
      OUTLINES,
    );
    expect(past.unlisted).toBe(7);
    const html = draw({ state: "ready", view: past });
    expect(html).toContain('data-testid="map-regions-unlisted"');
    expect(html).toContain(REGION_WORDS.unlisted(7));
    expect(REGION_WORDS.unlisted(1)).toBe("1 more record is in a region that this list does not show.");
  });

  it("draws the loading, the failed and the empty states", () => {
    expect(draw({ state: "loading" })).toContain("animate-pulse");
    expect(draw({ state: "failed" })).toContain(REGION_WORDS.failed);
    expect(draw({ state: "failed" })).toContain("Try again");
    expect(draw({ state: "ready", view: { values: {}, rows: [], unlisted: 0 } })).toContain(REGION_WORDS.none);
  });
});
