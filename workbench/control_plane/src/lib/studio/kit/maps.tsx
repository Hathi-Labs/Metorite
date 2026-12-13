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
 *
 * The engine itself is the `maplibre-gl` entry of `SCREEN_VENDOR_IMPORTS`. Its vendor file sets the `blob:` worker
 * with the suffix `#.cjs` before this file runs, so MapView keeps that worker. The vendor build of this file reads
 * `maplibre-gl` from the frame, so the frame holds one copy of the engine.
 *
 * A kit part of `@cc/ui/blocks` imports no vendor library (`kit/charts.tsx`). So the map lives here, and never in
 * `@cc/ui/blocks`. This file holds no network call: the kit closure refuses one (`KIT_REFUSED_TEXT`).
 */
import BaseMapView, { type MapViewProps as BaseMapViewProps } from "@/components/ui/MapView";
import { decodeLine } from "@/lib/maps/geo";
import { MAP_FETCH_REASON, MapRequestError } from "@/lib/maps/requests";
import { mapStyle } from "@/lib/maps/styles";
import { abortError } from "@/lib/maps/tileLoader";
import type { MapRequest, MapToken, MapTransport } from "@/lib/maps/types";

export { decodeLine, mapStyle };
export type {
  MapBounds,
  MapColorBy,
  MapFit,
  MapMarker,
  MapRegions,
  MapRoute,
  MapViewState,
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

export default MapView;
