// `/api/maps/[[...path]]` (STU-MAPS MAPS-1a D5, D8 and D10, task 6249): the one transport of the map.
// Done-when 7 and 14 of `ai_studio_rows/STU-MAPS.md`.
//
// Mutations run on 2026-12-13, each one turned a named case red:
//  - drop the `sameOrigin` check -> "refuses a request from another site with 403".
//  - take a leading zero (`/^[0-9]{1,5}$/`) -> "a part outside the closed set gets 400".
//  - answer a bad part with 404 -> "a part outside the closed set gets 400".
//  - check the zoom with a number of its own (`z <= 16`) -> "holds the one zoom bound".
//  - answer a 204 with `res.json()` -> "passes a 204 with no body".
//  - drop `Retry-After` from the passed headers -> "passes a 429 with its Retry-After".
//  - parse a 200 as JSON -> "passes the bytes of a 200".
//  - drop the If-None-Match header (fix round 1) -> "forwards If-None-Match only, and passes a 304".
//  - send the 304 with the body path -> "forwards If-None-Match only, and passes a 304".
//
// STU-MAPS MAPS-2 D6 (task 6250), the POST of a route. Mutations run on 2026-12-13:
//  - drop the `sameOrigin` check of POST -> "a route from another site gets 403".
//  - send the body as it came (`text`) -> "sends only the two numbers of each point".
//  - drop `Retry-After` from the route headers -> "passes the answer of the gateway".
import { beforeEach, describe, expect, it } from "vitest";
import { vi } from "vitest";
import { NextRequest, NextResponse } from "next/server";
import { TILE_MAX_ZOOM } from "@/lib/maps/requests";
import { PLACE_WORDS } from "@/lib/maps/place";
import { ROUTE_WORDS } from "@/lib/maps/route";

const state: { identity: unknown; fail: boolean } = { identity: { email: "a@example.com" }, fail: false };
const seen: { url: string; init: RequestInit }[] = [];
let reply: () => Response = () => new Response(new Uint8Array([1, 2, 3]), { status: 200 });

vi.mock("@/auth", () => ({ auth: async () => null, isAuthEnabled: false }));
vi.mock("@/lib/gateway", async (importActual) => ({
  ...(await importActual<typeof import("@/lib/gateway")>()),
  GATEWAY_URL: "http://gw.test",
  requireIdentity: async () =>
    state.identity ?? NextResponse.json({ error: "Sign in to continue" }, { status: 401 }),
  gatewayHeaders: async (extra: Record<string, string> = {}) => ({ Authorization: "Bearer internal", ...extra }),
  gatewayFetch: async (url: string, init: unknown) => {
    seen.push({ url, init: init as RequestInit });
    if (state.fail) throw new Error("connect ECONNREFUSED");
    return reply();
  },
}));

import { GET, POST } from "./route";

const SAME_ORIGIN = { "sec-fetch-site": "same-origin" };
const ctx = (path?: string[]) => ({ params: Promise.resolve({ path }) });
const get = (path: string[], headers: Record<string, string> = SAME_ORIGIN, query = "") =>
  GET(new NextRequest(`http://x/api/maps/${path.join("/")}${query}`, { headers }), ctx(path));

beforeEach(() => {
  seen.length = 0;
  state.identity = { email: "a@example.com" };
  state.fail = false;
  reply = () => new Response(new Uint8Array([1, 2, 3]), { status: 200 });
});

describe("/api/maps proxy", () => {
  it("sends a tile and a boundary GET to the gateway /maps, with the session and no query", async () => {
    await get(["tiles", "12", "2930", "1899"], { ...SAME_ORIGIN, cookie: "a=b", "x-user-email": "evil@x" }, "?org=x");
    await get(["boundary", "india-outline"]);
    await get(["boundary", "india-districts"]);
    expect(seen.map((s) => s.url)).toEqual([
      "http://gw.test/maps/tiles/12/2930/1899",
      "http://gw.test/maps/boundary/india-outline",
      "http://gw.test/maps/boundary/india-districts",
    ]);
    expect(seen[0].init.method).toBe("GET");
    expect(seen[0].init.headers).toEqual({ Authorization: "Bearer internal" });
  });

  it("refuses a request from another site with 403, and no gateway call runs", async () => {
    const others: Record<string, string>[] = [{}, { "sec-fetch-site": "cross-site" }, { "sec-fetch-site": "same-site" }];
    for (const headers of others) {
      const res = await get(["tiles", "0", "0", "0"], headers);
      expect(res.status).toBe(403);
    }
    expect(seen).toEqual([]);
  });

  it("answers 401 with no session, and no gateway call runs", async () => {
    state.identity = null;
    const res = await get(["tiles", "0", "0", "0"]);
    expect(res.status).toBe(401);
    expect(seen).toEqual([]);
  });

  // 404 means only "maps are off for this company" (host.ts of 11c-b), so a bad path is a 400.
  it("a part outside the closed set gets 400, never 404, and no gateway call runs", async () => {
    const bad: string[][] = [
      [], ["tiles"], ["tiles", "0", "0"], ["tiles", "0", "0", "0", "0"], ["tiles", "01", "0", "0"],
      ["tiles", "0", "00", "0"], ["tiles", "-1", "0", "0"], ["tiles", "1e3", "0", "0"], ["tiles", "+1", "0", "0"],
      ["tiles", "1", "2", "0"], ["tiles", "1", "0", "2"], ["tiles", "..", "0", "0"], ["tiles", "%2e", "0", "0"],
      ["tiles", "0", "0", "0.pbf"], ["tiles", " 1", "0", "0"], ["boundary"], ["boundary", "../countries"],
      ["boundary", "COUNTRIES"], ["boundary", "countries.geojson"], ["boundary", "india"], ["boundary", "india-cities"], ["boundary", "india-districts.geojson"],
      ["boundary", "countries", "x"], ["glyphs", "Noto Sans Regular", "0-255.pbf"], ["sprites", "light.json"],
    ];
    for (const path of bad) {
      const res = await get(path);
      expect(res.status, path.join("/")).toBe(400);
      expect((await res.json()).detail.code).toBe("bad_map_request");
    }
    expect(seen).toEqual([]);
  });

  it("holds the one zoom bound of requests.ts (D8)", async () => {
    expect(TILE_MAX_ZOOM).toBe(15);
    expect((await get(["tiles", String(TILE_MAX_ZOOM), "0", "0"])).status).toBe(200);
    const max = String(2 ** TILE_MAX_ZOOM - 1);
    expect((await get(["tiles", String(TILE_MAX_ZOOM), max, max])).status).toBe(200);
    expect(seen).toHaveLength(2);
    expect((await get(["tiles", String(TILE_MAX_ZOOM + 1), "0", "0"])).status).toBe(400);
    expect((await get(["tiles", String(TILE_MAX_ZOOM), String(2 ** TILE_MAX_ZOOM), "0"])).status).toBe(400);
    expect(seen).toHaveLength(2);
  });

  it("passes the bytes of a 200 with Content-Type, Cache-Control and ETag only", async () => {
    // A gzip magic and a byte order mark: a text decode or a JSON parse would change them.
    const bytes = new Uint8Array([0x1f, 0x8b, 0xef, 0xbb, 0xbf, 0x00, 0xff, 0x7b]);
    reply = () => new Response(bytes, {
      status: 200,
      headers: {
        "Content-Type": "application/vnd.mapbox-vector-tile",
        "Cache-Control": "private, max-age=86400",
        ETag: '"sm-abc"',
        "Set-Cookie": "s=1",
        "X-Other": "1",
      },
    });
    const res = await get(["tiles", "0", "0", "0"]);
    expect(res.status).toBe(200);
    expect(new Uint8Array(await res.arrayBuffer())).toEqual(bytes);
    expect(res.headers.get("content-type")).toBe("application/vnd.mapbox-vector-tile");
    expect(res.headers.get("cache-control")).toBe("private, max-age=86400");
    expect(res.headers.get("etag")).toBe('"sm-abc"');
    expect(res.headers.get("x-content-type-options")).toBe("nosniff");
    expect(res.headers.get("set-cookie")).toBeNull();
    expect(res.headers.get("x-other")).toBeNull();
  });

  it("passes a 204 with no body", async () => {
    reply = () => new Response(null, { status: 204 });
    const res = await get(["tiles", "3", "0", "0"]);
    expect(res.status).toBe(204);
    expect((await res.arrayBuffer()).byteLength).toBe(0);
  });

  it("passes the 404 of a flag that is off, with its body", async () => {
    reply = () => new Response(JSON.stringify({ detail: "Not Found" }), {
      status: 404, headers: { "Content-Type": "application/json" },
    });
    const res = await get(["tiles", "0", "0", "0"]);
    expect(res.status).toBe(404);
    expect(await res.json()).toEqual({ detail: "Not Found" });
    expect(res.headers.get("cache-control")).toBeNull();
  });

  it("passes a 429 with its Retry-After and its body", async () => {
    const body = { detail: { code: "maps_busy", message: "wait" } };
    reply = () => new Response(JSON.stringify(body), {
      status: 429, headers: { "Content-Type": "application/json", "Retry-After": "17" },
    });
    const res = await get(["boundary", "countries"]);
    expect(res.status).toBe(429);
    expect(res.headers.get("retry-after")).toBe("17");
    expect(await res.json()).toEqual(body);
  });

  it("passes a 503 and a 500 with their bodies", async () => {
    for (const [status, code] of [[503, "street_map_missing"], [503, "store_busy"], [500, "tile_too_large"]] as const) {
      const body = { detail: { code, message: "m" } };
      reply = () => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
      const res = await get(["tiles", "0", "0", "0"]);
      expect(res.status).toBe(status);
      expect(await res.json()).toEqual(body);
    }
  });

  it("forwards If-None-Match only, and passes a 304 with no body", async () => {
    reply = () => new Response(null, {
      status: 304, headers: { ETag: '"sm-abc"', "Cache-Control": "private, max-age=86400", "X-Other": "1" },
    });
    const res = await get(["tiles", "0", "0", "0"], { ...SAME_ORIGIN, "if-none-match": '"sm-abc"', "if-match": "x" });
    expect(seen[0].init.headers).toEqual({ Authorization: "Bearer internal", "If-None-Match": '"sm-abc"' });
    expect(res.status).toBe(304);
    expect((await res.arrayBuffer()).byteLength).toBe(0);
    expect(res.headers.get("etag")).toBe('"sm-abc"');
    expect(res.headers.get("cache-control")).toBe("private, max-age=86400");
    expect(res.headers.get("x-other")).toBeNull();
    // A header past the cap does not go on.
    await get(["tiles", "0", "0", "0"], { ...SAME_ORIGIN, "if-none-match": "x".repeat(513) });
    expect(seen[1].init.headers).toEqual({ Authorization: "Bearer internal" });
  });

  it("answers 502 when the gateway does not answer", async () => {
    state.fail = true;
    const res = await get(["tiles", "0", "0", "0"]);
    expect(res.status).toBe(502);
  });
});

describe("POST /api/maps/route (STU-MAPS MAPS-2 D6)", () => {
  const A = { lat: 12.975601, lng: 77.606543 };
  const B = { lat: 12.950743, lng: 77.584777 };
  const post = (path: string[], body: unknown, headers: Record<string, string> = SAME_ORIGIN) =>
    POST(new NextRequest(`http://x/api/maps/${path.join("/")}`, {
      method: "POST", headers: { ...headers, "content-type": "application/json" },
      body: typeof body === "string" ? body : JSON.stringify(body),
    }), ctx(path));

  it("sends only the two numbers of each point and the profile to the gateway, with the session", async () => {
    reply = () => new Response(JSON.stringify({ distance_m: 4301 }), { status: 200, headers: { "Content-Type": "application/json" } });
    const res = await post(["route"], { points: [{ ...A, label: "Acme site", id: "r1" }, B], profile: "bike" });
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ distance_m: 4301 });
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(seen.map((s) => s.url)).toEqual(["http://gw.test/maps/route"]);
    expect(seen[0].init.method).toBe("POST");
    expect(seen[0].init.headers).toEqual({ Authorization: "Bearer internal", "Content-Type": "application/json" });
    expect(JSON.parse(String(seen[0].init.body))).toEqual({ points: [A, B], profile: "bike" });
  });

  it("a route from another site gets 403, and no session gets 401, and no gateway call runs", async () => {
    const others: Record<string, string>[] = [{}, { "sec-fetch-site": "cross-site" }];
    for (const headers of others) {
      expect((await post(["route"], { points: [A, B] }, headers)).status).toBe(403);
    }
    state.identity = null;
    expect((await post(["route"], { points: [A, B] })).status).toBe(401);
    expect(seen).toEqual([]);
  });

  it("a body outside the grammar, or past 4 KiB, gets 400 and never 404, and no gateway call runs", async () => {
    const bad: unknown[] = [
      "not json", { points: [A] }, { points: [A, { lat: 91, lng: 0 }] }, { points: [A, B], profile: "plane" },
      { points: [A, B], pad: "x".repeat(5000) }, [A, B],
    ];
    for (const body of bad) {
      const res = await post(["route"], body);
      expect(res.status, JSON.stringify(body).slice(0, 40)).toBe(400);
      expect((await res.json()).detail).toEqual({ code: "bad_map_request", message: ROUTE_WORDS.bad });
    }
    for (const path of [[], ["route", "x"], ["tiles"], ["routes"]]) expect((await post(path, { points: [A, B] })).status).toBe(400);
    expect(seen).toEqual([]);
  });

  it("passes the answer of the gateway with its status, its body and Retry-After", async () => {
    for (const [status, code] of [[404, null], [422, "no_route"], [429, "maps_daily_cap"], [502, "maps_upstream"], [503, "maps_route_unavailable"]] as const) {
      const body = code ? { detail: { code, message: "words" } } : { detail: "Not Found" };
      reply = () => new Response(JSON.stringify(body), {
        status, headers: { "Content-Type": "application/json", "Retry-After": "60", "X-Other": "1" },
      });
      const res = await post(["route"], { points: [A, B] });
      expect(res.status).toBe(status);
      expect(await res.json()).toEqual(body);
      expect(res.headers.get("retry-after")).toBe("60");
      expect(res.headers.get("x-other")).toBeNull();
    }
    state.fail = true;
    expect((await post(["route"], { points: [A, B] })).status).toBe(502);
  });
});

describe("POST /api/maps/place (STU-MAPS MAPS-3b D4, task 6452)", () => {
  const QUERY = "Zanzibar Lane 77";
  const post = (path: string[], body: unknown, headers: Record<string, string> = SAME_ORIGIN, search = "") =>
    POST(new NextRequest(`http://x/api/maps/${path.join("/")}${search}`, {
      method: "POST", headers: { ...headers, "content-type": "application/json" },
      body: typeof body === "string" ? body : JSON.stringify(body),
    }), ctx(path));

  // Mutation run on 2026-12-22: pass `JSON.parse(text)` on in place of the check -> red.
  it("sends only the text to the gateway, in the body, and logs nothing", async () => {
    const logs = (["log", "warn", "error", "info", "debug"] as const).map((k) => vi.spyOn(console, k).mockImplementation(() => undefined));
    reply = () => new Response(JSON.stringify({ matches: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
    const res = await post(["place"], { q: `  ${QUERY} `, organization_id: "other", email: "x@y.z" }, SAME_ORIGIN, "?q=Elsewhere");
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ matches: [] });
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(seen.map((s) => s.url)).toEqual(["http://gw.test/maps/place"]);
    expect(seen[0].init.headers).toEqual({ Authorization: "Bearer internal", "Content-Type": "application/json" });
    expect(JSON.parse(String(seen[0].init.body))).toEqual({ q: QUERY });
    state.fail = true;
    const down = await post(["place"], { q: QUERY });
    expect(down.status).toBe(502);
    expect(await down.text()).not.toContain("Zanzibar");
    for (const log of logs) {
      expect(log).not.toHaveBeenCalled();
      log.mockRestore();
    }
  });

  it("a lookup from another site gets 403, and no session gets 401, and no gateway call runs", async () => {
    const others: Record<string, string>[] = [{}, { "sec-fetch-site": "cross-site" }];
    for (const headers of others) expect((await post(["place"], { q: "Pune" }, headers)).status).toBe(403);
    state.identity = null;
    expect((await post(["place"], { q: "Pune" })).status).toBe(401);
    expect(seen).toEqual([]);
  });

  it("a body outside the grammar, or past 4 KiB, gets 400 with the words of a place, and no gateway call runs", async () => {
    for (const body of ["not json", {}, { q: "" }, { q: 5 }, { q: "a\nb" }, { q: "x".repeat(201) }, { q: "Pune", pad: "x".repeat(5000) }, ["Pune"]]) {
      const res = await post(["place"], body);
      expect(res.status, JSON.stringify(body).slice(0, 40)).toBe(400);
      expect((await res.json()).detail).toEqual({ code: "bad_map_request", message: PLACE_WORDS.bad });
    }
    for (const path of [["place", "x"], ["places"], ["constructor"]]) expect((await post(path, { q: "Pune" })).status).toBe(400);
    expect(seen).toEqual([]);
  });

  it("passes a 404, a 429 and a 503 with the body and Retry-After", async () => {
    for (const [status, code] of [[404, null], [429, "maps_busy"], [503, "store_busy"]] as const) {
      const body = code ? { detail: { code, message: "words" } } : { detail: "Not Found" };
      reply = () => new Response(JSON.stringify(body), {
        status, headers: { "Content-Type": "application/json", "Retry-After": "17", "X-Other": "1" },
      });
      const res = await post(["place"], { q: "Pune" });
      expect(res.status).toBe(status);
      expect(await res.json()).toEqual(body);
      expect(res.headers.get("retry-after")).toBe("17");
      expect(res.headers.get("x-other")).toBeNull();
    }
  });
});
