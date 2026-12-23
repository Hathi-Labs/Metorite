/**
 * `@cc/ui/maps`, the map part of a screen (STU-MAPS MAPS-1a D3 and D4, task 6291).
 *
 * Mutations, each turns a named case red:
 *   - map a token of the part to a `--cc-*` name that `FRAME_COLOUR_ALIASES` does not give it -> "reads the --cc-* partner".
 *   - read a 204 of the lane as an empty tile -> "reads a lane answer as a page reads a fetch".
 *   - drop the `code` of a lane refusal -> "a full lane is a 429 that keeps its code".
 *   - read every lane refusal as a fetch that threw -> "a full lane is a 429" and "a refusal of the lane reads as a page".
 *   - give the lane's network failure a status -> "a lane that cannot send reads as a page whose fetch threw".
 *   - fetch in the kit file -> "holds no network call and no second engine".
 *
 * STU-MAPS MAPS-2 D8 (task 6250), mutations run on 2026-12-13:
 *   - `RouteSummary` shows text of its own in place of `result.attribution` -> "shows the distance, the time and the credit".
 *   - `useRoute` reads a bad point as busy (drop the `BAD_KEY` answer) -> "the first state of a route".
 * A server render runs no effect, so the ask itself has its fence in `e2e/studio-map-route.spec.ts`.
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { afterEach, describe, expect, it, vi } from "vitest";

import { MAP_FETCH_REASON, MAP_REQUEST_REASON, MapRequestError } from "@/lib/maps/requests";
import { probeVerdict, retryDelay } from "@/lib/maps/tileLoader";
import { MAP_TOKENS, type MapRequest } from "@/lib/maps/types";
import { FRAME_COLOUR_ALIASES, refusedIn } from "@/lib/studio/frameRuntime";

import { ROUTE_WORDS } from "@/lib/maps/route";
import { screenDispatcher } from "@/app/build/apps/lib/ccBridge";
import type { RouteDoor } from "@/lib/maps/route";
import type { RouteRequest, RouteResult } from "@/lib/maps/types";
import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import { FRAME_MAP_TOKENS, LANE_BUSY_RETRY_MS, PlaceSearch, REPLACED_RETRIES, REPLACED_RETRY_MS, RouteSummary, askAgain, askRoute, laneBytes, laneError, laneTransport, mapLane, placeLane, placeMarker, routeLane, useRoute, type RouteState } from "./maps";

const TILE: MapRequest = { kind: "tile", z: 1, x: 0, y: 0 };

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the map part of a screen", () => {
  it("reads the --cc-* partner of each of the 19 tokens of the part, as the frame aliases it", () => {
    expect(MAP_TOKENS).toHaveLength(19);
    expect(Object.keys(FRAME_MAP_TOKENS).sort()).toEqual([...MAP_TOKENS].sort());
    for (const name of MAP_TOKENS) expect(FRAME_MAP_TOKENS[name], name).toBe(FRAME_COLOUR_ALIASES[`--${name}`]);
  });

  it("reads a lane answer as a page reads a fetch: bytes for 200, null for 204, the status for each other", () => {
    const bytes = new ArrayBuffer(4);
    expect(laneBytes(TILE, { status: 200, bytes })).toBe(bytes);
    expect(laneBytes(TILE, { status: 204 })).toBeNull();
    expect(() => laneBytes(TILE, { status: 404 })).toThrow(expect.objectContaining({ status: 404, kind: "tile" }));
    expect(() => laneBytes(TILE, { status: 400 })).toThrow(expect.objectContaining({ status: 400 }));
    // A 429 keeps its wait, so the tile loader asks once more after it.
    let err: unknown;
    try {
      laneBytes(TILE, { status: 429, retryAfterMs: 2000 });
    } catch (e) {
      err = e;
    }
    expect(retryDelay(err)).toBe(2000);
    // A 200 with no bytes, or no answer, is a bad gateway, never a tile.
    expect(() => laneBytes(TILE, { status: 200 })).toThrow(expect.objectContaining({ status: 502 }));
    expect(() => laneBytes(TILE, null)).toThrow(expect.objectContaining({ status: 502 }));
  });

  it("with no lane (the fact is off), each request fails with 404: maps are off for the company", async () => {
    vi.stubGlobal("window", {});
    expect(mapLane()).toBeNull();
    await expect(laneTransport(TILE, new AbortController().signal)).rejects.toMatchObject({ status: 404 });
  });

  /** A refusal as the SDK of the frame makes it: an Error with a `code`, a `reason` maybe, and no status. */
  const sdkError = (code: string, reason?: string) => Object.assign(new Error(code), { code, ...(reason ? { reason } : {}) });
  async function laneFails(err: unknown): Promise<unknown> {
    const tile = vi.fn(async () => {
      throw err;
    });
    vi.stubGlobal("window", { cc: { maps: { tile, openCredit: async () => true } } });
    const out = await laneTransport(TILE, new AbortController().signal).catch((e: unknown) => e);
    expect(tile).toHaveBeenCalledWith(TILE);
    return out;
  }

  // Fix round 1 of the review: a full lane read as a street map that is down, "Its server did not answer".
  it("a full lane is a 429 that keeps its code: the loader asks once more, and the probe says the map is busy", async () => {
    const err = await laneFails(sdkError("runtime_busy"));
    expect(err).toBeInstanceOf(MapRequestError);
    expect(err).toMatchObject({ status: 429, code: "runtime_busy", retryAfterMs: LANE_BUSY_RETRY_MS });
    expect(retryDelay(err)).toBe(400);
    expect(probeVerdict(err)).toBe("busy");
  });

  it("a refusal of the lane reads as the page answer of the same fault", async () => {
    // One answer past its cap: the server answered for this one tile, so the map stays.
    expect(probeVerdict(await laneFails(sdkError("limit_exceeded")))).toBe(probeVerdict(new MapRequestError(500, "tile")));
    expect(probeVerdict(await laneFails(sdkError("limit_exceeded")))).toBe("tile");
    // A request outside the closed set is a 400, a tile answer, never a down map.
    const bad = await laneFails(sdkError("door_refused", MAP_REQUEST_REASON));
    expect(bad).toMatchObject({ status: 400 });
    expect(probeVerdict(bad)).toBe("tile");
    expect(laneError(TILE, sdkError("timeout"))).toMatchObject({ code: "timeout" });
  });

  // The verifier of round 0: a network failure gives `door_refused` in a frame, and a TypeError on a page.
  it("a lane that cannot send reads as a page whose fetch threw: the map fails with the network words", async () => {
    const lane = await laneFails(sdkError("door_refused", MAP_FETCH_REASON));
    expect((lane as { status?: unknown }).status).toBeUndefined();
    const page = new TypeError("Failed to fetch");
    expect(probeVerdict(lane)).toBe("down");
    expect(probeVerdict(lane)).toBe(probeVerdict(page));
    // A timeout of the call is a probe that timed out on a page.
    expect(probeVerdict(await laneFails(sdkError("timeout")))).toBe("down");
  });

  it("the probe verdict follows the rule of 11c-b for each status", () => {
    const at = (status: number) => probeVerdict(new MapRequestError(status, "tile"));
    expect([404, 429, 401, 403, 502, 503, 504, 500, 413, 400].map(at)).toEqual(
      ["off", "busy", "auth", "auth", "down", "down", "down", "tile", "tile", "tile"],
    );
    expect(probeVerdict(new Error("abort"))).toBe("down");
  });

  it("drops an answer that no request waits for", async () => {
    const ctl = new AbortController();
    const tile = vi.fn(async () => {
      ctl.abort();
      return { status: 200, bytes: new ArrayBuffer(1) };
    });
    vi.stubGlobal("window", { cc: { maps: { tile, openCredit: async () => true } } });
    await expect(laneTransport(TILE, ctl.signal)).rejects.toMatchObject({ name: "AbortError" });
  });

  it("holds no network call and no second engine", () => {
    const src = readFileSync(path.join(__dirname, "maps.tsx"), "utf8");
    expect(refusedIn(src)).toEqual([]);
    expect(src).not.toMatch(/from\s*["']maplibre-gl|import\(\s*["']maplibre-gl|@\/lib\/maps\/host/);
    expect(src).toContain('import BaseMapView, { type MapViewProps as BaseMapViewProps } from "@/components/ui/MapView";');
  });
});

describe("the road route of a screen (MAPS-2 D8)", () => {
  const A = { lat: 12.975601, lng: 77.606543 };
  const B = { lat: 12.950743, lng: 77.584777 };
  const RESULT = {
    distance_m: 12_440, duration_s: 1_080, line: "", bbox: [0, 0, 1, 1] as [number, number, number, number], legs: [], steps: [],
    provider: "openrouteservice" as const, at: "2026-12-13T10:00:00Z",
    attribution: "Route by openrouteservice (HeiGIT), OpenStreetMap contributors",
  };

  /** The first state of `useRoute`, as a server render gives it: the effect does not run there. */
  function firstState(points: { lat: number; lng: number }[] | null): RouteState {
    let seen: RouteState | null = null;
    function Probe() {
      seen = useRoute(points);
      return null;
    }
    renderToStaticMarkup(h(Probe));
    return seen as unknown as RouteState;
  }

  it("shows the distance, the time and the credit of the gateway", () => {
    const html = renderToStaticMarkup(h(RouteSummary, { result: RESULT }));
    expect(html).toContain("12.4 km");
    expect(html).toContain("18 min");
    expect(html).toContain("Route by openrouteservice (HeiGIT), OpenStreetMap contributors");
    expect(html).toContain('data-route-provider="openrouteservice"');
    expect(renderToStaticMarkup(h(RouteSummary, { result: null }))).toBe("");
  });

  it("the first state of a route: idle under 2 points, the words of a bad point, busy, and off with no route fact", () => {
    const route = vi.fn(async () => RESULT);
    vi.stubGlobal("window", { cc: { maps: { tile: async () => ({ status: 204 }), openCredit: async () => true, route } } });
    expect(firstState(null)).toEqual({ result: null, error: null, busy: false });
    expect(firstState([A])).toEqual({ result: null, error: null, busy: false });
    expect(firstState([A, { lat: 99, lng: 0 }])).toEqual({ result: null, error: ROUTE_WORDS.bad, busy: false });
    expect(firstState([A, B])).toEqual({ result: null, error: null, busy: true });
    expect(route).not.toHaveBeenCalled();
    // With no route fact the SDK has no `route`, and the screen reads that routes are off.
    vi.stubGlobal("window", { cc: { maps: { tile: async () => ({ status: 204 }), openCredit: async () => true } } });
    expect(routeLane()).toBeNull();
    expect(firstState([A, B])).toEqual({ result: null, error: ROUTE_WORDS.off, busy: false });
  });

  it("routeLane calls cc.maps.route of the frame", async () => {
    const route = vi.fn(async () => RESULT);
    vi.stubGlobal("window", { cc: { maps: { tile: async () => ({ status: 204 }), openCredit: async () => true, route } } });
    await expect(routeLane()!({ points: [A, B] })).resolves.toEqual(RESULT);
    expect(route).toHaveBeenCalledWith({ points: [A, B] });
  });

  // Fix round 1 (P1). Mutation run on 2026-12-13: `askAgain` gives false -> red.
  it("asks again when a newer route of the screen took its place, and only a few times", () => {
    const replaced = new Error(ROUTE_WORDS.replaced);
    expect(askAgain(replaced, 0)).toBe(true);
    expect(askAgain(replaced, REPLACED_RETRIES - 1)).toBe(true);
    expect(askAgain(replaced, REPLACED_RETRIES)).toBe(false);
    expect(askAgain(new Error(ROUTE_WORDS.busy), 0)).toBe(false);
    expect(askAgain(new Error("This company has used all of its road routes for today. Try again tomorrow."), 0)).toBe(false);
    expect(askAgain(null, 0)).toBe(false);
  });

  it("asks again after runtime_busy too: an empty route bucket of the frame is not final (fix round 2)", () => {
    expect(askAgain(Object.assign(new Error("Try again in a few seconds."), { code: "runtime_busy" }), 0)).toBe(true);
    expect(askAgain(Object.assign(new Error("x"), { code: "door_refused", reason: ROUTE_WORDS.replaced }), 0)).toBe(true);
    expect(askAgain(Object.assign(new Error("x"), { code: "runtime_busy" }), REPLACED_RETRIES)).toBe(false);
  });

  // Fix round 2 (P2), with the REAL bucket of the lane (2 a second). Mutation run on 2026-12-13: `askAgain` gives
  // false for `runtime_busy` -> the third ask fails, and this case turns red.
  it("three asks in a burst each get their answer, through the real slot and the real bucket", async () => {
    let clock = 1_000_000;
    const asked: string[] = [];
    const door: StudioDataDoor & RouteDoor = {
      scope: "test",
      read: async () => [],
      run: async () => ({ ok: false }),
      route: async (r: RouteRequest) => {
        asked.push(String(r.profile));
        await new Promise((resolve) => setTimeout(resolve, 5));
        return { ...RESULT, provider: "openrouteservice", profile: r.profile } as unknown as RouteResult;
      },
    };
    const d = screenDispatcher({ door, navigate: () => undefined, maps: true, mapsRoute: true, now: () => clock });
    const lane = (r: RouteRequest) => d({ method: "maps.route", args: [r] }) as Promise<RouteResult>;
    // A wait moves the clock of the bucket by its length, and takes a little real time, as the 1 s of `useRoute` does.
    const wait = async (ms: number) => {
      clock += ms;
      await new Promise((resolve) => setTimeout(resolve, 20));
    };
    const live = () => true;
    const answers = await Promise.all((["car", "walk", "bike"] as const).map((profile) =>
      askRoute(lane, { points: [A, B], profile }, live, wait)));
    expect(answers.map((a) => (a as unknown as { profile: string }).profile)).toEqual(["car", "walk", "bike"]);
    expect([...asked].sort()).toEqual(["bike", "car", "walk"]);
    expect(REPLACED_RETRY_MS).toBe(1_000);
  });

  it("stops asking when the map goes, and throws the last answer", async () => {
    let calls = 0;
    const busy = async () => {
      calls += 1;
      throw Object.assign(new Error("Try again in a few seconds."), { code: "runtime_busy" });
    };
    let on = true;
    const wait = async () => {
      on = false;
    };
    await expect(askRoute(busy, { points: [A, B] }, () => on, wait)).rejects.toMatchObject({ code: "runtime_busy" });
    expect(calls).toBe(1);
  });
});

// MAPS-3b D6 (task 6452). The clicks have their fence in `e2e/studio-map-place.spec.ts`: a server render runs no event.
describe("the place search of a screen (MAPS-3b D6)", () => {
  it("draws a labelled field and one button, and no form, no choice and no credit before a search", () => {
    const html = renderToStaticMarkup(h(PlaceSearch, { onPick: () => undefined, label: "Site" }));
    const id = /<label for="([^"]+)"/.exec(html)?.[1];
    expect(id).toBeTruthy();
    expect(html).toContain(`id="${id}"`);
    expect(html).toContain("Site</label>");
    expect(html.match(/<button/g)).toHaveLength(1);
    expect(html).toContain("Find place");
    expect(html).not.toMatch(/<form|data-place-(choice|credit|error|picked)/);
  });

  it("placeLane calls cc.maps.place of the frame, and gives null off the fact", async () => {
    const place = vi.fn(async () => ({ matches: [], exact: true, country_named: false, names: [], longer: [] }));
    const base = { tile: async () => ({ status: 204 }), openCredit: async () => true };
    vi.stubGlobal("window", { cc: { maps: { ...base, place } } });
    await placeLane()!({ q: "Pune" });
    expect(place).toHaveBeenCalledWith({ q: "Pune" });
    vi.stubGlobal("window", { cc: { maps: { ...base, route: async () => RESULT_OFF } } });
    expect(placeLane()).toBeNull();
  });

  it("the kit file gives the marker rule of the part, and it writes nothing", () => {
    expect(placeMarker({ lat: 1, lng: 2, kind: "city" }).approximate).toBe(true);
    const src = readFileSync(path.join(__dirname, "maps.tsx"), "utf8");
    expect(src).not.toMatch(/door\.run|\.spend\(|\.ask\(/);
  });
});

const RESULT_OFF = null;
