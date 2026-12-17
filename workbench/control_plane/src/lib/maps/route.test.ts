// The pure rules of a road route, the page fetch of a route, and the words of a distance and a time
// (STU-MAPS MAPS-2 D3, D4, D6 and D8, task 6250).
//
// Mutations run on 2026-12-13, each one turned a named case red:
//  - `routeRequestOf` passes each key of a point -> "keeps only the two numbers of each point".
//  - `straightRoute` gives `provider: "openrouteservice"` -> "a sample route is a straight line".
//  - `fetchRoute` shows the raw text of a 500 -> "a refusal keeps the plain sentence of the gateway".
//  - `formatDistance` drops the decimal under 100 km -> "a distance reads in metres or kilometres".
import { describe, expect, it } from "vitest";

import { formatDistance, formatDuration } from "./format";
import { decodeLine } from "./geo";
import { fetchRoute } from "./host";
import {
  MapRouteError,
  ROUTE_MAX_POINTS,
  ROUTE_WORDS,
  SAMPLE_ATTRIBUTION,
  routeRequestOf,
  routeResultOf,
  sampleRoute,
  straightRoute,
} from "./route";

const A = { lat: 12.975601, lng: 77.606543 };
const B = { lat: 12.950743, lng: 77.584777 };
const C = { lat: 12.934533, lng: 77.610116 };
const RESULT = {
  distance_m: 4301, duration_s: 603, line: "_p~iF~ps|U", bbox: [77.58, 12.95, 77.61, 12.98],
  legs: [{ distance_m: 4301, duration_s: 603 }],
  steps: [{ text: "Head south on MG Road", road: "MG Road", distance_m: 410, duration_s: 61 }],
  provider: "openrouteservice", at: "2026-12-13T10:00:00Z",
  attribution: "Route by openrouteservice (HeiGIT), OpenStreetMap contributors",
};

/** The words that the screen SDK reads as a reason for the author (`DEV_REASON_SOURCE`). */
const DEV_WORDS = /\b(actions?|args?|sources?|calls?|door|bridge|method|manifest|schema|sdk|handler|nonce)\b|object:|["`]|\bcc\./i;

describe("routeRequestOf (D3)", () => {
  it("keeps only the two numbers of each point, at 6 decimals, and the profile", () => {
    const named = { lat: 12.9756014, lng: 77.6065439, id: "r1", label: "Acme site", address: "1 MG Road" };
    expect(routeRequestOf({ points: [named, B] })).toEqual({ points: [{ lat: 12.975601, lng: 77.606544 }, B], profile: "car" });
    expect(routeRequestOf({ points: [A, B, C], profile: "bike" })?.profile).toBe("bike");
    expect(routeRequestOf({ points: Array(ROUTE_MAX_POINTS).fill(A) })?.points).toHaveLength(25);
  });

  it("refuses a request outside the grammar", () => {
    for (const bad of [
      null, [], "A to B", { points: [A] }, { points: Array(26).fill(A) }, { points: [A, { lat: 91, lng: 0 }] },
      { points: [A, { lat: 0, lng: 181 }] }, { points: [A, { lat: "1", lng: 2 }] }, { points: [A, { lat: Number.NaN, lng: 2 }] },
      { points: [A, B], profile: "plane" }, { points: [A, null] }, { points: "A,B" },
    ]) expect(routeRequestOf(bad), JSON.stringify(bad)).toBeNull();
  });
});

describe("routeResultOf (D4)", () => {
  it("takes the result of D4, and refuses another shape", () => {
    expect(routeResultOf(RESULT)).toEqual(RESULT);
    expect(routeResultOf({ ...RESULT, line: "x".repeat(16_001) })).toBeNull();
    expect(routeResultOf({ ...RESULT, provider: "google" })).toBeNull();
    expect(routeResultOf({ ...RESULT, distance_m: -1 })).toBeNull();
    expect(routeResultOf({ ...RESULT, bbox: [1, 2, 3] })).toBeNull();
    expect(routeResultOf({ ...RESULT, legs: [{ distance_m: "1" }] })).toBeNull();
    expect(routeResultOf(null)).toBeNull();
  });
});

describe("the sample route of a preview (D6)", () => {
  it("a sample route is a straight line through the points, with provider sample and no step", () => {
    const r = straightRoute({ points: [A, B, C], profile: "car" }, new Date("2026-12-13T10:00:00.123Z"));
    expect(r.provider).toBe("sample");
    expect(r.attribution).toBe(SAMPLE_ATTRIBUTION);
    expect(r.legs).toHaveLength(2);
    expect(r.steps).toEqual([]);
    expect(decodeLine(r.line)).toEqual([[77.60654, 12.9756], [77.58478, 12.95074], [77.61012, 12.93453]]);
    // A to B is about 3.6 km in a straight line, at 40 km/h about 5 minutes.
    expect(r.legs[0].distance_m).toBeGreaterThan(3_500);
    expect(r.legs[0].distance_m).toBeLessThan(3_700);
    expect(r.distance_m).toBe(r.legs[0].distance_m + r.legs[1].distance_m);
    expect(r.at).toBe("2026-12-13T10:00:00Z");
    expect(r.bbox).toEqual([77.584777, 12.934533, 77.610116, 12.975601]);
    expect(routeResultOf(r)).toEqual(r);
  });

  it("checks the request as the parent does", async () => {
    await expect(sampleRoute({ points: [A] })).rejects.toBeInstanceOf(MapRouteError);
    await expect(sampleRoute({ points: [A, B], profile: "walk" })).resolves.toMatchObject({ provider: "sample" });
  });
});

describe("fetchRoute, the page fetch of a route (D6)", () => {
  function server(status: number, body: unknown) {
    const seen: { url: string; init: RequestInit }[] = [];
    const impl = (async (url: string, init: RequestInit) => {
      seen.push({ url, init });
      return new Response(typeof body === "string" ? body : JSON.stringify(body), { status });
    }) as unknown as typeof fetch;
    return { impl, seen };
  }

  it("posts the two numbers of each point and the profile to /api/maps/route", async () => {
    const { impl, seen } = server(200, RESULT);
    await expect(fetchRoute({ points: [A, B], profile: "walk" }, impl)).resolves.toEqual(RESULT);
    expect(seen[0].url).toBe("/api/maps/route");
    expect(seen[0].init.method).toBe("POST");
    expect(seen[0].init.credentials).toBe("same-origin");
    expect(JSON.parse(String(seen[0].init.body))).toEqual({ points: [A, B], profile: "walk" });
  });

  it("a refusal keeps the plain sentence of the gateway, and a 404 says that routes are off", async () => {
    const cap = { detail: { code: "maps_daily_cap", message: "This company has used all of its road routes for today. Try again tomorrow." } };
    await expect(fetchRoute({ points: [A, B] }, server(429, cap).impl)).rejects.toMatchObject({ status: 429, code: "maps_daily_cap", message: cap.detail.message });
    await expect(fetchRoute({ points: [A, B] }, server(404, { detail: "Not Found" }).impl)).rejects.toMatchObject({ status: 404, message: ROUTE_WORDS.off });
    await expect(fetchRoute({ points: [A, B] }, server(500, "Internal Server Error at /maps/route").impl)).rejects.toMatchObject({ status: 500, message: ROUTE_WORDS.failed });
    await expect(fetchRoute({ points: [A, B] }, server(200, { routes: [] }).impl)).rejects.toMatchObject({ status: 502, message: ROUTE_WORDS.failed });
    const down = (async () => { throw new TypeError("Failed to fetch"); }) as unknown as typeof fetch;
    await expect(fetchRoute({ points: [A, B] }, down)).rejects.toMatchObject({ status: 0, message: ROUTE_WORDS.failed });
  });

  it("each word of a failed route is a plain sentence that the screen shows", () => {
    for (const words of Object.values(ROUTE_WORDS)) expect(words, words).not.toMatch(DEV_WORDS);
  });
});

describe("the words of a distance and a time (D8)", () => {
  it("a distance reads in metres or kilometres, with Indian grouping by default", () => {
    expect(formatDistance(0)).toBe("0 m");
    expect(formatDistance(849.6)).toBe("850 m");
    expect(formatDistance(1_000)).toBe("1 km");
    expect(formatDistance(12_440)).toBe("12.4 km");
    expect(formatDistance(99_960)).toBe("100 km");
    expect(formatDistance(1_240_400)).toBe("1,240 km");
    expect(formatDistance(123_456_789)).toBe("1,23,457 km");
    expect(formatDistance(123_456_789, "international")).toBe("123,457 km");
    for (const bad of [-1, Number.NaN, "12", null, undefined]) expect(formatDistance(bad)).toBe("");
  });

  it("a time reads in seconds, minutes, hours or days", () => {
    expect(formatDuration(45)).toBe("45 s");
    expect(formatDuration(603)).toBe("10 min");
    expect(formatDuration(3_600)).toBe("1 h");
    expect(formatDuration(7_500)).toBe("2 h 5 min");
    expect(formatDuration(97_200)).toBe("1 d 3 h");
    expect(formatDuration(86_400)).toBe("1 d");
    for (const bad of [-1, Number.NaN, "12", null]) expect(formatDuration(bad)).toBe("");
  });
});
