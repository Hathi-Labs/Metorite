// STU-MAPS MAPS-2 done-when 8 (task 6250): a preview gives a straight sample route and calls no provider.
//
// Each preview door answers `route` with a straight line and `provider: "sample"`: the sample door of the block and
// screen previews (`makeSampleDoor`), the test door of the app pane of the IDE (`makeTestDoor`), the door of the
// author check (`makeRefusingDoor`) and the live preview door over a test door (`createLivePreviewDoor`). The global
// `fetch` throws in each case, so a door that asks the network fails the case. Only the real door of a live app asks
// the BFF (`ccBridge.test.ts`, "the real door posts the route to the BFF").
//
// Mutations run on 2026-12-13, each one turned a named case red:
//  - `makeTestDoor` passes `fetchRoute` as its route -> "the test door of the IDE pane".
//  - `createLivePreviewDoor` drops `route` -> "the live preview door passes the route of its base door".
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { decodeLine } from "@/lib/maps/geo";
import { SAMPLE_PLACE_ATTRIBUTION, type PlaceDoor } from "@/lib/maps/place";
import { SAMPLE_ATTRIBUTION, type RouteDoor } from "@/lib/maps/route";
import type { RouteRequest } from "@/lib/maps/types";
import type { StudioDataDoor } from "./dataDoor";
import { emptyDoor } from "./layoutProbe";
import { createDoorKeeper, createLivePreviewDoor } from "./realDoor";
import { makeSampleDoor } from "./sampleDoor";
import { makeRefusingDoor, makeTestDoor } from "./sampleRows";

const REQUEST: RouteRequest = { points: [{ lat: 12.975601, lng: 77.606543 }, { lat: 12.950743, lng: 77.584777 }], profile: "car" };
const OBJECTS = { fibre_route: [{ key: "length_m", type: "number", label: "Length" }] } as const;
const PACKAGE = "123e4567-e89b-12d3-a456-426614174000";

let fetched = 0;
beforeEach(() => {
  fetched = 0;
  vi.stubGlobal("fetch", vi.fn(async () => {
    fetched += 1;
    throw new Error("a preview door asked the network");
  }));
});
afterEach(() => {
  vi.unstubAllGlobals();
});

async function expectSample(door: StudioDataDoor & RouteDoor & PlaceDoor): Promise<void> {
  expect(typeof door.route).toBe("function");
  const r = await door.route!(REQUEST);
  expect(r.provider).toBe("sample");
  expect(r.attribution).toBe(SAMPLE_ATTRIBUTION);
  expect(decodeLine(r.line)).toEqual([[77.60654, 12.9756], [77.58478, 12.95074]]);
  expect(r.legs).toHaveLength(1);
  expect(r.distance_m).toBeGreaterThan(3_500);
  expect(r.steps).toEqual([]);
  // MAPS-3b D5 (task 6452): one marked sample place, with no network.
  const p = await door.place!({ q: "Pune" });
  expect(p.matches).toHaveLength(1);
  expect(p.matches[0]).toMatchObject({ provider: "sample", attribution: SAMPLE_PLACE_ATTRIBUTION });
  expect(fetched).toBe(0);
}

describe("a preview spends no lookup (STU-MAPS MAPS-2 D6)", () => {
  it("the sample door of the previews", async () => {
    await expectSample(makeSampleDoor(undefined, undefined, 0));
    await expectSample(makeSampleDoor(undefined, undefined, 0, true));
  });

  it("the test door of the IDE pane", async () => {
    await expectSample(makeTestDoor("pkg:abc", OBJECTS as never, { codeFirst: true }));
  });

  it("the door of the author check", async () => {
    await expectSample(makeRefusingDoor("pkg:abc", OBJECTS as never, { codeFirst: true }));
  });

  it("the live preview door passes the route of its base door", async () => {
    const base = makeTestDoor("pkg:abc", OBJECTS as never, { codeFirst: true });
    const live = createLivePreviewDoor({ packageId: PACKAGE, base, actions: [], onLive: () => undefined });
    expect(live.route).toBe(base.route);
    expect(live.place).toBe(base.place);
    await expectSample(live);
  });

  it("a sample route checks the request as the parent does", async () => {
    await expect(makeSampleDoor().route!({ points: [REQUEST.points[0]] })).rejects.toMatchObject({ code: "bad_map_request" });
    expect(fetched).toBe(0);
  });
});

describe("only the live door of an app asks the route service (STU-MAPS MAPS-2 D6)", () => {
  it("the door of the live app posts the route to /api/maps/route, and the layout probe gives no route", async () => {
    const posted: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      posted.push(String(url));
      return new Response(JSON.stringify({
        distance_m: 1, duration_s: 1, line: "", bbox: [0, 0, 0, 0], legs: [], steps: [], provider: "openrouteservice", at: "t", attribution: "a",
      }), { status: 200 });
    }));
    // `LiveApp.tsx` gives this door, through `AppFrame` and `CodeScreenCell`, to `CustomScreen`.
    const live = createDoorKeeper()(PACKAGE, [], true) as StudioDataDoor & RouteDoor;
    await expect(live.route!(REQUEST)).resolves.toMatchObject({ provider: "openrouteservice" });
    expect(posted).toEqual(["/api/maps/route"]);
    // `?probe=1` of the layout check draws on an empty door: it reads nothing and routes nothing.
    expect((emptyDoor(live) as StudioDataDoor & RouteDoor).route).toBeUndefined();
    expect((emptyDoor(live) as StudioDataDoor & PlaceDoor).place).toBeUndefined();
  });

  it("the door of the live app posts a place to /api/maps/place (MAPS-3b D5)", async () => {
    const posted: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      posted.push(String(url));
      return new Response(JSON.stringify({ matches: [], exact: true, country_named: false, names: [], longer: [] }), { status: 200 });
    }));
    const live = createDoorKeeper()(PACKAGE, [], true) as StudioDataDoor & PlaceDoor;
    await expect(live.place!({ q: "Pune" })).resolves.toMatchObject({ matches: [] });
    expect(posted).toEqual(["/api/maps/place"]);
  });
});
