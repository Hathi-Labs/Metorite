/**
 * `@cc/ui/maps`: the one map part for a screen (STU-MAPS MAPS-1a D3, task 6291).
 *
 * This is NOT a second map. It is `components/ui/MapView.tsx` of 11c, with the two readers of a screen frame:
 *
 * - **The transport is the lane** (MAPS-1a D4). The frame has `connect-src 'none'`, so it fetches nothing. Each
 *   tile, boundary file, glyph range and sprite goes to the parent through `cc.maps.tile(request)`. The parent checks
 *   the closed set of `lib/maps/requests.ts`, fetches the BFF path, and gives the bytes back by transfer. The answer
 *   holds the HTTP status, so a 204 is a missing tile, a 404 means that maps are off, and a 429 carries its wait, as
 *   on a page (`fetchTransport` of `lib/maps/host.ts`).
 * - **The colours are the `--cc-*` tokens** (DESIGN_SYSTEM §5). The frame aliases each app token to a `--cc-*`
 *   value (`FRAME_COLOUR_ALIASES` of `frameRuntime.ts`). `FRAME_MAP_TOKENS` names that partner for each of the 19
 *   tokens of the part, and `kitMaps.test.ts` holds the two equal. A category hue reads the muted ink in a frame,
 *   because the `--cc-*` contract has no category hue (task 4884).
 * - **A credit link opens through the parent** (MAPS-1a D2). The frame has no `allow-popups`, so the kit passes
 *   `cc.maps.openCredit(name)`. The parent opens only the fixed `href` of one of the 4 credits.
 * - **A road route comes from the parent** (MAPS-2 D6 and D8, task 6250). `useRoute(points)` calls
 *   `cc.maps.route({points, profile})`, which the SDK has only with the `studio_maps_route` fact. The parent sends only
 *   the two numbers of each point. `RouteSummary` shows the road distance, the drive time and who made the route.
 *   `formatDistance` and `formatDuration` come from `lib/maps/format.ts`, so the chat card reads the same words.
 *
 * The engine itself is the `maplibre-gl` entry of `SCREEN_VENDOR_IMPORTS`. Its vendor file sets the `blob:` worker
 * with the suffix `#.cjs` before this file runs, so MapView keeps that worker. The vendor build of this file reads
 * `maplibre-gl` from the frame, so the frame holds one copy of the engine.
 *
 * A kit part of `@cc/ui/blocks` imports no vendor library (`kit/charts.tsx`). So the map lives here, and never in
 * `@cc/ui/blocks`. This file holds no network call: the kit closure refuses one (`KIT_REFUSED_TEXT`).
 */
import { useEffect, useState } from "react";

import BaseMapView, { type MapViewProps as BaseMapViewProps } from "@/components/ui/MapView";
import { formatDistance, formatDuration } from "@/lib/maps/format";
import { decodeLine } from "@/lib/maps/geo";
import { MAP_FETCH_REASON, MapRequestError } from "@/lib/maps/requests";
import { ROUTE_WORDS, routeRequestOf } from "@/lib/maps/route";
import { mapStyle } from "@/lib/maps/styles";
import { abortError } from "@/lib/maps/tileLoader";
import type { MapRequest, MapToken, MapTransport, RoutePoint, RouteProfile, RouteRequest, RouteResult } from "@/lib/maps/types";
import { cx } from "./cx";

export { decodeLine, formatDistance, formatDuration, mapStyle };
export type {
  MapBounds,
  MapColorBy,
  MapFit,
  MapMarker,
  MapRegions,
  MapRoute,
  MapViewState,
  RouteLeg,
  RoutePoint,
  RouteProfile,
  RouteRequest,
  RouteResult,
  RouteStep,
} from "@/lib/maps/types";

/**
 * The `--cc-*` partner of each colour token of the part. The keys are the 19 names of `MAP_TOKENS`. Each value
 * is the alias of `--<name>` in `FRAME_COLOUR_ALIASES`, and `kitMaps.test.ts` fails when the two differ.
 */
export const FRAME_MAP_TOKENS: Readonly<Record<MapToken, string>> = Object.freeze({
  background: "--cc-bg",
  foreground: "--cc-fg",
  card: "--cc-card",
  "muted-foreground": "--cc-muted",
  border: "--cc-border",
  primary: "--cc-primary",
  info: "--cc-info",
  success: "--cc-success",
  warning: "--cc-warning",
  destructive: "--cc-danger",
  violet: "--cc-violet",
  "cat-1": "--cc-muted",
  "cat-2": "--cc-muted",
  "cat-3": "--cc-muted",
  "cat-4": "--cc-muted",
  "cat-5": "--cc-muted",
  "cat-6": "--cc-muted",
  "cat-7": "--cc-muted",
  "cat-8": "--cc-muted",
});

/** The tokens of a frame: the `--cc-*` value on `<html>`. A theme patch of the parent changes them in place. */
export function frameTokens(name: MapToken): string {
  if (typeof document === "undefined") return "";
  const cc = FRAME_MAP_TOKENS[name];
  return cc ? getComputedStyle(document.documentElement).getPropertyValue(cc).trim() : "";
}

/** One answer of the lane: the HTTP status of the BFF, the bytes of a 200, and the wait of a 429 in ms. */
export interface MapLaneAnswer {
  status: number;
  bytes?: ArrayBuffer;
  retryAfterMs?: number;
}

/** The map methods of the screen SDK. The SDK has them only with the `studio_maps` fact. */
export interface MapLane {
  tile(request: MapRequest): Promise<MapLaneAnswer>;
  openCredit(name: string): Promise<unknown>;
  /** MAPS-2 D6. Only with the `studio_maps_route` fact too. */
  route?(request: RouteRequest): Promise<RouteResult>;
}

/** The map methods of `window.cc`, or `null` when the org has no `studio_maps` fact. */
export function mapLane(): MapLane | null {
  if (typeof window === "undefined") return null;
  const maps = (window as unknown as { cc?: { maps?: Partial<MapLane> } }).cc?.maps;
  return maps && typeof maps.tile === "function" && typeof maps.openCredit === "function" ? (maps as MapLane) : null;
}

/**
 * The map answer of one lane answer: the bytes of a 200, `null` for a 204, and a `MapRequestError` with the status
 * for each other answer. So MapView reads a frame answer as it reads a page answer.
 */
export function laneBytes(request: MapRequest, answer: MapLaneAnswer | null | undefined): ArrayBuffer | null {
  const status = answer && typeof answer.status === "number" ? answer.status : 502;
  if (status === 200 && answer?.bytes instanceof ArrayBuffer) return answer.bytes;
  if (status === 204) return null;
  const wait = typeof answer?.retryAfterMs === "number" ? answer.retryAfterMs : undefined;
  throw new MapRequestError(status === 200 ? 502 : status, request.kind, wait);
}

/** The wait that the kit gives a busy lane, in ms. The tile loader asks once more after it (`retryDelay`). */
export const LANE_BUSY_RETRY_MS = 1_000;

/**
 * The error of a refusal of the lane, as MapView reads an answer of a page (fix round 1 of the review). The SDK gives
 * a refusal a `code` and no status, and the probe of MapView would read that as a street map that is down.
 *
 * - `runtime_busy` (the bucket, the queue or the window of the lane is full) is a 429 with a short wait. It keeps its
 *   code, so the tile loader asks once more, and the probe says that the map is busy (`probeVerdict`).
 * - `limit_exceeded` (one answer past its cap) is a 500: the server answered for this one tile, and the map stays.
 * - `door_refused` with `MAP_FETCH_REASON` is a fetch that threw: it keeps no status, as on a page. Each other
 *   `door_refused` is a request outside the closed set, a 400.
 * - Any other error (a `timeout` of the call) keeps no status, as a probe that timed out on a page.
 */
export function laneError(request: MapRequest, err: unknown): unknown {
  const e = err as { code?: unknown; reason?: unknown } | null;
  if (e?.code === "runtime_busy") return Object.assign(new MapRequestError(429, request.kind, LANE_BUSY_RETRY_MS), { code: "runtime_busy" });
  if (e?.code === "limit_exceeded") return new MapRequestError(500, request.kind);
  if (e?.code === "door_refused" && e.reason !== MAP_FETCH_REASON) return new MapRequestError(400, request.kind);
  return err;
}

/**
 * The transport of a frame. With no lane (the fact is off), each request fails with 404, which MapView reads as
 * "Maps are not turned on for this company". A refusal of the lane becomes the error of `laneError`.
 */
export const laneTransport: MapTransport = async (request, signal) => {
  if (signal.aborted) throw abortError();
  const lane = mapLane();
  if (!lane) throw new MapRequestError(404, request.kind);
  let answer: MapLaneAnswer;
  try {
    answer = await lane.tile(request);
  } catch (err) {
    throw laneError(request, err);
  }
  // The lane has no cancel. An answer that no request waits for goes nowhere.
  if (signal.aborted) throw abortError();
  return laneBytes(request, answer);
};

/** Open one credit through the parent. A refusal changes nothing on the screen: the credit stays in view. */
export function openCredit(name: string): void {
  const lane = mapLane();
  if (!lane) return;
  lane.openCredit(name).catch(() => undefined);
}

/** The props of the map of a screen: each prop of MapView, with no transport and no token reader. */
export type MapViewProps = Omit<BaseMapViewProps, "transport" | "tokens" | "openCredit">;

/**
 * The map of a screen. It draws records as points on our own street map, with the clusters, the card, the routes,
 * the regions and the credit of MapView. Each byte comes through the lane of the parent.
 */
export function MapView(props: MapViewProps) {
  return <BaseMapView {...props} transport={laneTransport} tokens={frameTokens} openCredit={openCredit} />;
}

/** The road route of the SDK (`cc.maps.route`), or `null` when the org has no `studio_maps_route` fact. */
export function routeLane(): ((request: RouteRequest) => Promise<RouteResult>) | null {
  const lane = mapLane();
  const route = lane?.route;
  return lane && typeof route === "function" ? (request) => route.call(lane, request) : null;
}

/** The state of one road route of a screen: the result, a plain sentence of a failure, and a busy mark. */
export interface RouteState {
  result: RouteResult | null;
  error: string | null;
  busy: boolean;
}

const IDLE: RouteState = { result: null, error: null, busy: false };
/** The key of a route request that is outside the grammar, so the screen says why. */
const BAD_KEY = "!";

/** The words of a failed route: the plain sentence of the parent, or the words of a route that did not come. */
function failureWords(err: unknown): string {
  const message = (err as { message?: unknown } | null)?.message;
  if (message === ROUTE_WORDS.replaced) return ROUTE_WORDS.busy;
  return typeof message === "string" && message.trim() && message.length <= 200 ? message : ROUTE_WORDS.failed;
}

/** How often a route that a newer route of the screen replaced asks again, and the wait before each ask. */
export const REPLACED_RETRIES = 5;
export const REPLACED_RETRY_MS = 1_000;

/**
 * True when a failed ask should ask again, at most {@link REPLACED_RETRIES} times (fix rounds 1 and 2). Two answers of
 * the parent are not final:
 * - a newer route of the screen took the place of this one in the one waiting slot;
 * - `runtime_busy`: the route bucket of the frame (2 a second) is empty, as for a third ask in a burst.
 */
export function askAgain(err: unknown, tries: number): boolean {
  if (tries >= REPLACED_RETRIES) return false;
  const e = err as { message?: unknown; reason?: unknown; code?: unknown } | null;
  return e?.code === "runtime_busy" || e?.reason === ROUTE_WORDS.replaced || e?.message === ROUTE_WORDS.replaced;
}

/**
 * One route, asked again while {@link askAgain} says so, with a wait of {@link REPLACED_RETRY_MS} before each new ask.
 * It stops when `live` gives false, and then throws the last error, which `useRoute` drops. So three maps on one
 * screen, or three asks in a burst, each get their answer.
 */
export async function askRoute(
  route: (request: RouteRequest) => Promise<RouteResult>,
  request: RouteRequest,
  live: () => boolean,
  wait: (ms: number) => Promise<void> = (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
): Promise<RouteResult> {
  for (let tries = 0; ; tries += 1) {
    try {
      return await route(request);
    } catch (err) {
      if (!live() || !askAgain(err, tries)) throw err;
      await wait(REPLACED_RETRY_MS);
      if (!live()) throw err;
    }
  }
}

/**
 * One road route between the points (MAPS-2 D8). With fewer than 2 points it asks nothing. A new set of points, or a
 * new profile, asks again, and an answer that comes after a newer ask is dropped. Each lookup goes through the parent,
 * which keeps only the two numbers of each point, and the gateway caps each member and each org. While a route of the
 * screen runs, the parent keeps the newest ask in one slot and runs it next (fix round 1).
 */
export function useRoute(points: readonly RoutePoint[] | null | undefined, profile: RouteProfile = "car"): RouteState {
  const list = points ?? [];
  const checked = list.length >= 2 ? routeRequestOf({ points: list, profile }) : null;
  const key = checked ? JSON.stringify(checked) : list.length >= 2 ? BAD_KEY : "";
  // Only the answer of the parent lives in state, keyed by its request. Each other state follows from the key.
  const [answer, setAnswer] = useState<{ key: string; result: RouteResult | null; error: string | null } | null>(null);
  useEffect(() => {
    if (key === "" || key === BAD_KEY) return;
    const route = routeLane();
    if (!route) return;
    let live = true;
    askRoute(route, JSON.parse(key) as RouteRequest, () => live).then(
      (result) => {
        if (live) setAnswer({ key, result, error: null });
      },
      (err: unknown) => {
        if (live) setAnswer({ key, result: null, error: failureWords(err) });
      },
    );
    return () => {
      live = false;
    };
  }, [key]);
  if (key === "") return IDLE;
  if (key === BAD_KEY) return { result: null, error: ROUTE_WORDS.bad, busy: false };
  if (!routeLane()) return { result: null, error: ROUTE_WORDS.off, busy: false };
  if (answer?.key !== key) return { result: null, error: null, busy: true };
  return { result: answer.result, error: answer.error, busy: false };
}

/**
 * The summary of a route: the road distance, the drive time and who made the route (MAPS-2 D8, done-when 13). The
 * credit line is the text of the gateway: "Route by openrouteservice (HeiGIT), OpenStreetMap contributors", or the
 * words of a sample line in a preview.
 */
export function RouteSummary({ result, className }: { result: RouteResult | null | undefined; className?: string }) {
  if (!result) return null;
  return (
    <div data-route-summary="" data-route-provider={result.provider} className={cx("flex flex-col gap-0.5", className)}>
      <p className="text-sm text-foreground">
        <span data-route-distance="" className="font-semibold">{formatDistance(result.distance_m)}</span>
        <span className="text-muted-foreground"> by road · </span>
        <span data-route-time="">{formatDuration(result.duration_s)}</span>
      </p>
      <p data-route-credit="" className="text-xs text-muted-foreground">
        {result.attribution}
      </p>
    </div>
  );
}

export default MapView;
