/**
 * GET /api/maps/tiles/{z}/{x}/{y} and GET /api/maps/boundary/{name} (STU-MAPS MAPS-1a D5, task 6249), and
 * POST /api/maps/route (STU-MAPS MAPS-2 D6, task 6250), and POST /api/maps/place (STU-MAPS MAPS-3b D4, task 6452).
 *
 * The one transport of the map. A CRM page and the chat fetch these two paths (`src/lib/maps/host.ts`),
 * and the lane of a screen frame fetches them from its parent page (MAPS-1a D4). The proxy sends each
 * call to the gateway `/maps/*` (`gateway/routes/maps.py`) with the session of the member.
 *
 * The checks, in this order (MAPS-1a D10):
 *  1. A request that is not from a page of this origin (`sameOrigin`) gets 403.
 *  2. A request with no session gets 401.
 *  3. A path or a part outside the closed set gets 400 `bad_map_request`, never 404, and no gateway call
 *     runs. A tile part is a plain decimal integer with no leading zero, and `validTile` of `requests.ts`
 *     holds the zoom bound (`TILE_MAX_ZOOM`, D8), so zoom 16 is a 400. A boundary name is one of
 *     `BOUNDARY_NAMES`. The query never goes on.
 *
 * 404 means only that the org has neither map flag: `host.ts` then shows that maps are off for the company.
 *
 * The answers of the gateway pass back as they are:
 *  - 204, a tile that the file does not hold, with no body.
 *  - 404, an org on neither map flag, with its body.
 *  - 429 `maps_busy` and 503, with their bodies and `Retry-After`.
 *  - 200, the bytes (`res.arrayBuffer()`, never a JSON parse), with `Content-Type`, `Cache-Control` and `ETag`.
 *  - 304, with no body, and with `Cache-Control` and `ETag`.
 * No other header of the gateway passes. The one header of the browser that goes on is `If-None-Match`, so
 * the browser checks a tile again after `max-age` with no new download.
 *
 * The gateway holds the real checks: the flag, the cap of the member and the org of the session (R5).
 *
 * POST /api/maps/route takes one road route `{points, profile}` (MAPS-2). It checks the origin and the session, as GET
 * does. A body past 4 KiB, or outside the grammar of D3 (`routeRequestOf`), gets 400 `bad_map_request` and no gateway
 * call. Only the two numbers of each point and the profile go on. The answer of the gateway passes back with its
 * status, its JSON body, `Content-Type` and `Retry-After`, and with `Cache-Control: no-store`.
 *
 * POST /api/maps/place takes one place lookup `{q}` (MAPS-3b) with the same checks and the same answer headers. Only the
 * text `q` goes on (`placeRequestOf`). ⚠️ It goes in the body, never in a URL, and this file logs nothing. The query
 * string of the request is never read.
 */
import { NextRequest, NextResponse } from "next/server";
import { sameOrigin } from "@/lib/accountsServer";
import { GATEWAY_URL, gatewayFetch, gatewayHeaders, requireIdentity } from "@/lib/gateway";
import { PLACE_WORDS, placeRequestOf } from "@/lib/maps/place";
import { validTile } from "@/lib/maps/requests";
import { ROUTE_WORDS, routeRequestOf } from "@/lib/maps/route";
import { BOUNDARY_NAMES } from "@/lib/maps/types";
import { fileHeaders } from "@/lib/fileHeaders";

export const dynamic = "force-dynamic";

/** The refusal of a path outside the closed set (MAPS-1a D10). Never a 404, which means "maps are off". */
const BAD = {
  detail: { code: "bad_map_request", message: "The map asked for a tile or a file outside its closed set." },
};

/** One part of a tile path: `0`, or a digit 1 to 9 and at most 4 more digits (MAPS-1a D9). */
const PART = /^(?:0|[1-9][0-9]{0,4})$/;

/** The longest `If-None-Match` that goes on. A real one holds a few tags of 40 characters. */
const MAX_IF_NONE_MATCH = 512;

/** The headers of the gateway that pass back. */
const PASSED = ["Content-Type", "Cache-Control", "ETag", "Retry-After"] as const;

/** The gateway path of a path of this route, or `null` for a path outside the closed set. */
function gatewayPath(path: string[]): string | null {
  if (path.length === 4 && path[0] === "tiles" && path.slice(1).every((p) => PART.test(p))) {
    const [z, x, y] = path.slice(1).map(Number);
    return validTile(z, x, y) ? `tiles/${z}/${x}/${y}` : null;
  }
  if (path.length === 2 && path[0] === "boundary" && (BOUNDARY_NAMES as readonly string[]).includes(path[1])) {
    return `boundary/${path[1]}`;
  }
  return null;
}

export async function GET(
  req: NextRequest,
  ctx: { params: Promise<{ path?: string[] }> },
): Promise<NextResponse> {
  if (!sameOrigin(req)) {
    return NextResponse.json(
      { detail: { code: "cross_origin", message: "Open the map from a page of this app." } },
      { status: 403 },
    );
  }
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  const { path = [] } = await ctx.params;
  const rel = gatewayPath(path);
  if (!rel) return NextResponse.json(BAD, { status: 400 });
  let res: Response;
  try {
    // A refused connect and a stale socket are retried inside `gatewayFetch` (H-194).
    const ifNoneMatch = req.headers.get("if-none-match");
    const extra: Record<string, string> =
      ifNoneMatch && ifNoneMatch.length <= MAX_IF_NONE_MATCH ? { "If-None-Match": ifNoneMatch } : {};
    res = await gatewayFetch(`${GATEWAY_URL}/maps/${rel}`, {
      method: "GET",
      headers: await gatewayHeaders(extra),
      signal: AbortSignal.timeout(30_000),
    });
  } catch (err) {
    return NextResponse.json({ error: String(err) }, { status: 502 });
  }
  if (res.status === 204) return new NextResponse(null, { status: 204 });
  const headers = new Headers({ "X-Content-Type-Options": "nosniff" });
  for (const name of PASSED) {
    const value = res.headers.get(name);
    if (value) headers.set(name, value);
  }
  // A 304 has no body: the browser keeps its own copy of the tile.
  if (res.status === 304) return new NextResponse(null, { status: 304, headers });
  return new NextResponse(await res.arrayBuffer(), { status: res.status, headers: fileHeaders(headers) });
}

/** The largest body of a route (MAPS-2 D6) and of a place. 25 points need about 1 KiB, and 200 characters less. */
const MAX_POST_BODY = 4_096;

/** The refusal of a route outside the grammar of D3, in the words of a route. Never a 404. */
const BAD_ROUTE = { detail: { code: "bad_map_request", message: ROUTE_WORDS.bad } };

/** The refusal of a place lookup outside the grammar of MAPS-3a D2. */
const BAD_PLACE = { detail: { code: "bad_map_request", message: PLACE_WORDS.bad } };

/** The two posts of this route: the check, which gives the only body that goes on, and the refusal of a bad body. */
const POSTS: Readonly<Record<"route" | "place", { check: (raw: unknown) => object | null; bad: object }>> = {
  route: {
    check: (raw) => {
      const asked = routeRequestOf(raw);
      return asked ? { points: asked.points, profile: asked.profile } : null;
    },
    bad: BAD_ROUTE,
  },
  place: { check: placeRequestOf, bad: BAD_PLACE },
};

/** The headers of the gateway that pass back for a route and for a place. */
const POST_PASSED = ["Content-Type", "Retry-After"] as const;

export async function POST(
  req: NextRequest,
  ctx: { params: Promise<{ path?: string[] }> },
): Promise<NextResponse> {
  if (!sameOrigin(req)) {
    return NextResponse.json(
      { detail: { code: "cross_origin", message: "Open the map from a page of this app." } },
      { status: 403 },
    );
  }
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  const { path = [] } = await ctx.params;
  const name = path.length === 1 && (path[0] === "route" || path[0] === "place") ? path[0] : null;
  if (!name) return NextResponse.json(BAD_ROUTE, { status: 400 });
  const { check, bad } = POSTS[name];
  const text = await req.text();
  let asked: object | null = null;
  if (new TextEncoder().encode(text).byteLength <= MAX_POST_BODY) {
    try {
      asked = check(JSON.parse(text));
    } catch {
      asked = null;
    }
  }
  if (!asked) return NextResponse.json(bad, { status: 400 });
  let res: Response;
  try {
    res = await gatewayFetch(`${GATEWAY_URL}/maps/${name}`, {
      method: "POST",
      headers: await gatewayHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify(asked),
      signal: AbortSignal.timeout(30_000),
    });
  } catch (err) {
    return NextResponse.json({ error: String(err) }, { status: 502 });
  }
  const headers = new Headers({ "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store" });
  for (const header of POST_PASSED) {
    const value = res.headers.get(header);
    if (value) headers.set(header, value);
  }
  return new NextResponse(await res.text(), { status: res.status, headers: fileHeaders(headers) });
}
