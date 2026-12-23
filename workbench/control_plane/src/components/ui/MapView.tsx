"use client";

/**
 * The one map part (STU-MAPS 11c, task 6242, CRX §18 rule 5).
 *
 * This is the ONE file of the app that imports MapLibre. `src/lib/theme/conformance.test.ts`
 * refuses each other import of `maplibre-gl`. A CRM layout, the chat card and the screen kit of
 * MAPS-1a draw a map with this part, and none of them adds a second one.
 *
 * - MapLibre loads on first use: `import("maplibre-gl")` runs when the first map mounts. A page
 *   that holds no map loads none of its code.
 * - Each URL of the style uses the `cc-map:` scheme. The part parses it into one request of a
 *   closed set (`lib/maps/requests.ts`) and gives it to the `transport` of the host. A page passes
 *   `fetchTransport`, so each call goes to our own host. A frame passes the lane of MAPS-1a.
 * - The colours come from the `tokens` of the host (`lib/maps/paint.ts`). The part reads them
 *   again when the mode, the density or the accent of the member changes.
 * - The street map draws no border of its own. The DataMeet outline of India is on top, and the
 *   credit names DataMeet, Natural Earth and OpenStreetMap, always (CRX rule 7).
 * - The part draws its own controls, card and states with the `ui/` primitives, so they take the
 *   one look: the zoom buttons, the credit, the card of the clicked point, and the states of
 *   loading, empty and failed with Try again (CRX rule 9).
 * - `basemap="outline"` (MAPS-1b-i) draws the boundary files with no street map. It asks for no
 *   tile and sends no probe of the street map. A boundary file that answers 404 means, as a tile
 *   404 does, that the company has no map flag.
 * - `still` (CRX 11e-b) draws a picture of a place inside a page that scrolls. The part owns what
 *   that needs, so no page reaches into the DOM of MapLibre.
 */
import "maplibre-gl/dist/maplibre-gl.css";

import type * as MapLibre from "maplibre-gl";
import { Fragment, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";

import Button from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";
import {
  boundsOf, clampHeight, clickPoint, hasDistricts, INDIA_VIEW, placeCard as cardPlace, regionsBounds, splitMarkers, splitNote, ViewEchoes,
} from "@/lib/maps/geo";
import {
  composeStyle, LAYERS, nameLines, pointsFitPadding, POINTS_FIT_MAX_ZOOM, regionLegend, REGIONS_FIT_MAX_ZOOM, regionsFitPadding, SOURCES,
  STREET_SOURCE,
} from "@/lib/maps/layers";
import { compactNumber } from "@/lib/numberFormat.mjs";
import { canvasResolver, mapPalette, type MapPalette } from "@/lib/maps/paint";
import { MAP_SCHEME, PAGE_WORKER_PATH, parseMapUrl } from "@/lib/maps/requests";
import { createTileLoader, probeVerdict, withRetry } from "@/lib/maps/tileLoader";
import { mapStyle } from "@/lib/maps/styles";
import type {
  MapBasemap,
  MapBounds,
  MapBubble,
  MapColorBy,
  MapFit,
  MapMarker,
  MapRegions,
  MapRequest,
  MapRoute,
  MapTokens,
  MapTransport,
  MapViewState,
  StyleSpec,
} from "@/lib/maps/types";
import { MAP_CREDITS, MAP_WORDS } from "@/lib/maps/words";

export interface MapViewProps {
  /** Gets the bytes of each map request. A page passes `fetchTransport` (`lib/maps/host.ts`). */
  transport: MapTransport;
  /** Reads a colour token. A page passes `shellTokens` (`lib/maps/host.ts`). */
  tokens: MapTokens;
  markers: readonly MapMarker[];
  /**
   * Bubbles that the server counted (CRX 11d, past `MAX_CLUSTERED` points). They draw as clusters
   * with their count, and never join. A press gives `onBubbleClick` with the id.
   */
  bubbles?: readonly MapBubble[];
  onBubbleClick?: (id: string) => void;
  /** Join near points into a cluster with its count. Default true. */
  cluster?: boolean;
  colorBy?: MapColorBy;
  /** A highlight ring on this point. */
  selectedId?: string | null;
  onMarkerClick?: (id: string) => void;
  /**
   * A click on the map, off each point and each cluster, with its place (STU-MAPS MAPS-2 D8). A screen that picks the
   * points of a route reads it. The place has 6 decimals, and its longitude is in -180 to 180. It comes
   * `MAP_CLICK_MS` after the click, and a double-click (which zooms) gives no place.
   */
  onMapClick?: (point: { lat: number; lng: number }) => void;
  /** The card of the clicked point, drawn in a slot of the map. */
  renderCard?: (id: string) => ReactNode;
  routes?: readonly MapRoute[];
  regions?: MapRegions;
  /**
   * A controlled view. The map goes to each new `view`, and it reports each move through
   * `onViewChange`. The contract (`ViewEchoes` in `lib/maps/geo.ts`):
   *
   * - A page may echo each report into `view`, exactly or rounded as an address rounds it: 4
   *   decimals of a degree and 2 of a zoom. An echo moves nothing, so it never stops an animation
   *   or a drag. An echo on `onMoveEnd` only is an echo too. Only an echo has this rounding.
   * - A page may also not echo. A draw with the same `view` and the same `viewKey` never moves the
   *   map, so the map does not jump back after a drag.
   * - Any other new `view` is a command, and the map goes there at once, when it is 1 px or more
   *   from the map or from the last prop. A view that the map showed before is a command too (Back).
   */
  view?: MapViewState;
  /**
   * A new value applies `view` again, the same view included. A page that does not echo sets a new
   * key with each command: then "Go to a place" twice works, and so does Back to a view that the
   * map showed since the last command.
   */
  viewKey?: string | number;
  /** Each move: of the member, of an animation and of a command. */
  onViewChange?: (view: MapViewState) => void;
  /** The end of a move, with the bounds in view. */
  onMoveEnd?: (end: { view: MapViewState; bounds: MapBounds }) => void;
  fit?: MapFit;
  /** In px, from 160 to 960. Default 360. */
  height?: number;
  /** The words of the "nothing to show" state. */
  emptyText?: string;
  /**
   * `street` (the default) draws our own street map. `outline` draws the land, the countries, the
   * states and the official outline of India only, and asks for no tile (MAPS-1b-i).
   */
  basemap?: MapBasemap;
  /** The accessible name of the map. */
  label: string;
  /**
   * Opens one credit link by its `name` (`MAP_CREDITS`), in place of the link itself. A screen frame has no
   * `allow-popups`, so the kit of MAPS-1a passes `cc.maps.openCredit`, and the parent opens the fixed `href`
   * (MAPS-1a D2). A page passes nothing, and each credit is a plain link.
   */
  openCredit?: (name: string) => void;
  /**
   * A map inside a scrolling page, such as a chat card (MAPS-1b-i fix round 1). A wheel scrolls the
   * page, and only Ctrl or ⌘ with the wheel zooms the map (MapLibre `cooperativeGestures`). On a
   * phone, one finger scrolls the page and two move the map. A full pane, such as the CRM map, keeps
   * the wheel.
   */
  cooperative?: boolean;
  /**
   * The fit of the points keeps room for each line of a name that wraps (MAPS-3a). The card of the chat
   * sets it. Without it, a fit keeps room for one line, as the map of the CRM has it.
   */
  nameRoom?: boolean;
  /**
   * A map that is a picture (CRX 11e-b), such as the place on a record page. The engine binds no
   * gesture and no key, and the canvas leaves the Tab order. The box takes no pointer, so a drag, a
   * pinch or the wheel scrolls the page. There are no zoom buttons. The canvas is hidden while the
   * part loads or fails. The credit links and Try again still take a press. Read at each new map.
   */
  still?: boolean;
}

type Engine = typeof MapLibre;

/**
 * The wait of a map click before `onMapClick`, in ms (STU-MAPS MAPS-2 D8, fix round 1). The `dblclick` of a double-click
 * comes right after its second click, so it cancels both clicks: a double-click zooms, and places no point.
 */
export const MAP_CLICK_MS = 250;
type Phase = "loading" | "ready" | "failed";
/** Why the map failed: the load, a street map that is down, or a company with no map flag. */
type FailKind = "load" | "tiles" | "off" | "busy" | "auth";

/** One transport for each document: the protocol of MapLibre is global. */
let documentTransport: MapTransport | null = null;
let enginePromise: Promise<Engine> | null = null;
let loadedEngine: Engine | null = null;

/**
 * The tiles of the document: one call for each z/x/y, aborted when no map needs it, and the retry
 * of `retryDelay` (`lib/maps/tileLoader.ts`).
 */
const tiles = createTileLoader(async (key, signal) => {
  const transport = documentTransport;
  if (!transport) throw new Error("MapView has no transport");
  const [z, x, y] = key.split("/").map(Number);
  return transport({ kind: "tile", z, x, y }, signal);
});

/**
 * The maps of the document. A tile answer of 404 means that the org has neither map flag (MAPS-1a
 * D6), so each map shows its failed state. The flags are the same for each map of one page.
 */
const refusedListeners = new Set<() => void>();

async function loadTile(request: Extract<MapRequest, { kind: "tile" }>, signal: AbortSignal): Promise<ArrayBuffer | null> {
  try {
    return await tiles.load(`${request.z}/${request.x}/${request.y}`, signal);
  } catch (err) {
    if ((err as { status?: unknown } | null)?.status !== 404) throw err;
    for (const listener of refusedListeners) listener();
    // A plain error, so MapLibre never reads this 404 as a tile that the file does not hold.
    throw new Error("MapView: the server refused the tiles (404): the org has no map flag");
  }
}

/**
 * One request of another kind, with the retry of `retryDelay` that a tile gets too. A boundary file
 * that answers 404 means that the org has neither map flag (MAPS-1a D10), as a tile 404 does. An
 * outline map asks for no tile, so this is how it learns it (MAPS-1b-i).
 */
async function loadOnce(request: MapRequest, signal: AbortSignal): Promise<ArrayBuffer | null> {
  const transport = documentTransport;
  if (!transport) throw new Error("MapView has no transport");
  try {
    return await withRetry(() => transport(request, signal), signal);
  } catch (err) {
    if (request.kind === "boundary" && (err as { status?: unknown } | null)?.status === 404) {
      for (const listener of refusedListeners) listener();
    }
    throw err;
  }
}

async function protocolLoad(params: MapLibre.RequestParameters, abort: AbortController) {
  const request = parseMapUrl(params.url);
  if (!request) throw new Error(`MapView refused a map URL outside the closed set: ${params.url}`);
  const bytes = request.kind === "tile" ? await loadTile(request, abort.signal) : await loadOnce(request, abort.signal);
  if (bytes === null) {
    // A tile that the street map file does not hold (204) is a 404 for MapLibre, never an empty
    // tile. The source is sparse, so on a 404 MapLibre draws the nearest ancestor that holds data:
    // past zoom 6 the world outside India comes from the tiles of zoom 6. An empty tile would count
    // as data and paint the land with the colour of the water. A 404 also fires no error event.
    if (request.kind === "tile" && loadedEngine) {
      throw new loadedEngine.AJAXError(404, "Not Found", params.url, new Blob());
    }
    return { data: new ArrayBuffer(0) };
  }
  if (params.type === "json") return { data: JSON.parse(new TextDecoder().decode(bytes)) as object };
  if (params.type === "string") return { data: new TextDecoder().decode(bytes) };
  return { data: bytes };
}

/** Load MapLibre once, on first use. A failed load may try again. */
function loadEngine(): Promise<Engine> {
  enginePromise ??= import("maplibre-gl")
    .then((ml) => {
      // A frame sets its own `blob:` worker first (MAPS-1a D3). A page loads the copy on our host.
      if (!ml.getWorkerUrl()) {
        ml.setWorkerUrl(new URL(`${PAGE_WORKER_PATH}?v=${ml.getVersion()}`, window.location.href).href);
      }
      loadedEngine = ml;
      ml.addProtocol(MAP_SCHEME, protocolLoad);
      return ml;
    })
    .catch((err: unknown) => {
      enginePromise = null;
      throw err;
    });
  return enginePromise;
}

const BOUNDARY_SOURCES: readonly string[] = [SOURCES.outline, SOURCES.states, SOURCES.districts, SOURCES.countries];
/** The sources that take the value of a region. The districts source exists only on a map of districts. */
const REGION_SOURCES: readonly string[] = [SOURCES.states, SOURCES.districts, SOURCES.countries];
const REGION_LAYERS = [LAYERS.districtsFill, LAYERS.statesFill, LAYERS.countriesFill, LAYERS.countriesFarFill];
const LOAD_TIMEOUT_MS = 20_000;

function viewOf(map: MapLibre.Map): MapViewState {
  const c = map.getCenter();
  return { lat: c.lat, lng: c.lng, zoom: map.getZoom() };
}

/** True when two cameras are one: a new size keeps the centre and the zoom of the map. */
function sameView(a: MapViewState, b: MapViewState): boolean {
  return Math.abs(a.lat - b.lat) < 1e-7 && Math.abs(a.lng - b.lng) < 1e-7 && Math.abs(a.zoom - b.zoom) < 1e-7;
}

function boundsOfMap(map: MapLibre.Map): MapBounds {
  const b = map.getBounds();
  return [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
}

/** An error of one tile of the street map. One tile that fails is not a failed map. */
function isTileError(e: { tile?: unknown; sourceId?: string }): boolean {
  return Boolean(e.tile) || e.sourceId === STREET_SOURCE;
}


/**
 * Before the first draw, when this many tile requests failed in a row, with no tile drawn between
 * them, the street map is down (a 503, or a refusal that gets no retry), and the map shows the
 * failed state. A small map asks for its parent tiles too, so it reaches this count.
 */
const TILE_FAILURES_TO_FAIL = 3;

/**
 * After the first draw, a short loss of the network must not fail the map: a pan during a 1 s loss
 * fails 3 tiles at once. The failed state shows only when the first failure is this old, in ms, and
 * the street map answers no probe. So an outage never leaves an empty sea.
 */
const OUTAGE_MS = 5_000;
/** The probe of the street map gives up after this long, in ms. A probe that times out has failed. */
const PROBE_TIMEOUT_MS = 8_000;
type TileId = { z: number; x: number; y: number };

/** The credit line shows each source in full when the map is at least this wide, in rem. */
const CREDIT_FULL_REM = 30;

/** Bump on each change of the mode, the density or the accent of the member. */
function useThemeTick(): number {
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (typeof MutationObserver === "undefined") return;
    let frame = 0;
    const obs = new MutationObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => setTick((t) => t + 1));
    });
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["class", "style", "data-look"] });
    return () => {
      cancelAnimationFrame(frame);
      obs.disconnect();
    };
  }, []);
  return tick;
}

export default function MapView({
  transport,
  tokens,
  markers,
  bubbles,
  onBubbleClick,
  cluster = true,
  colorBy,
  selectedId = null,
  onMarkerClick,
  onMapClick,
  renderCard,
  routes,
  regions,
  view,
  viewKey,
  onViewChange,
  onMoveEnd,
  fit = "markers",
  height,
  emptyText,
  label,
  basemap = "street",
  openCredit,
  cooperative = false,
  nameRoom = false,
  still = false,
}: MapViewProps) {
  const box = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  /** The legend of the regions, so a fit of regions keeps them clear of it (fix round 2). */
  const legendRef = useRef<HTMLDivElement>(null);
  /** True once the map fitted its markers. Each new map (Try again) fits again. */
  const fitted = useRef(false);
  /**
   * The fit, and the camera that it gave (fix round 2, P2-5). A card can settle its width after the
   * fit, so a new size fits again, until the member or the page moves the map.
   */
  const autoFit = useRef<{ go: () => void; at: MapViewState } | null>(null);
  const mapRef = useRef<MapLibre.Map | null>(null);
  /** The reports that the page may echo, and the last prop it sent (`ViewEchoes`). */
  const [echoes] = useState(() => new ViewEchoes());
  /** True while MapView itself moves the map (a command or the fit): such a move is no report. */
  const selfMoving = useRef(false);
  const [failKind, setFailKind] = useState<FailKind>("load");
  /** The camera of the map that Try again replaces, so the member keeps the place that they chose. */
  const lastCamera = useRef<MapViewState | null>(null);
  const [phase, setPhase] = useState<Phase>("loading");
  const [attempt, setAttempt] = useState(0);
  const [openId, setOpenId] = useState<string | null>(null);
  const [cardAt, setCardAt] = useState<{ x: number; y: number } | null>(null);
  /** A narrow map shows the short credit, and "More" opens the full one (`CREDIT_FULL_REM`). */
  const [narrow, setNarrow] = useState(false);
  const [creditOpen, setCreditOpen] = useState(false);
  const themeTick = useThemeTick();

  // The latest props, for the handlers that MapLibre holds. The sync effect below fills them.
  const latest = useRef({ onMarkerClick, onBubbleClick, onMapClick, onViewChange, onMoveEnd, regions, renderCard, basemap, cooperative, still });
  /** The region that the member pressed, with its value: the readout of the legend (fix round 1). */
  const [picked, setPicked] = useState<{ key: string; name: string } | null>(null);

  const split = useMemo(() => splitMarkers(markers, cluster), [markers, cluster]);
  useEffect(() => {
    const note = splitNote(split);
    if (note) console.warn(note);
  }, [split]);

  // eslint-disable-next-line react-hooks/exhaustive-deps -- themeTick re-reads the tokens
  const palette: MapPalette = useMemo(() => mapPalette(tokens, canvasResolver()), [tokens, themeTick]);
  const ringId = selectedId ?? openId;
  const ring = useMemo(() => split.drawn.find((m) => m.id === ringId) ?? null, [split, ringId]);
  const regionMax = regions ? Math.max(0, ...Object.values(regions.values).filter(Number.isFinite)) : null;
  const regionKeys = regions ? Object.keys(regions.values) : [];
  // Fix round 2 (P2-3): values under 1 (a win rate) have a legend too.
  const legend = regionMax !== null && regionMax > 0 ? regionLegend(palette, regionMax) : null;
  const formatValue = regions?.format ?? ((v: number) => compactNumber(v));
  const pickedValue = picked ? regions?.values[picked.key] : undefined;
  const statesOnly = regionKeys.length > 0 && regionKeys.every((k) => k.startsWith("IN-"));
  const districts = regions ? hasDistricts(regions.values) : false;

  const style: StyleSpec = useMemo(
    () =>
      composeStyle(mapStyle(palette.mode), {
        palette,
        markers: split.drawn,
        cluster,
        colorBy,
        ring,
        routes: routes ?? [],
        regionMax,
        bubbles,
        basemap,
        statesOnly,
        districts,
      }),
    [palette, split, cluster, colorBy, ring, routes, regionMax, bubbles, basemap, statesOnly, districts],
  );
  const styleRef = useRef(style);

  const applyRegions = useCallback((map: MapLibre.Map) => {
    const values = latest.current.regions?.values ?? {};
    for (const source of REGION_SOURCES) {
      if (!map.getSource(source)) continue;
      map.removeFeatureState({ source });
      for (const [key, v] of Object.entries(values)) {
        if (Number.isFinite(v)) map.setFeatureState({ source, id: key }, { v });
      }
    }
  }, []);

  const placeCard = useCallback((map: MapLibre.Map, id: string | null) => {
    const m = id ? split.drawn.find((x) => x.id === id) : null;
    if (!m) return setCardAt(null);
    const p = map.project([m.lng, m.lat]);
    setCardAt({ x: p.x, y: p.y });
  }, [split]);
  const placeCardRef = useRef(placeCard);
  const openRef = useRef(openId);

  // Keep the transport of the document and the refs of the handlers current. This effect comes
  // before the one that makes the map, so the map starts with the newest of each.
  useEffect(() => {
    documentTransport = transport;
    latest.current = { onMarkerClick, onBubbleClick, onMapClick, onViewChange, onMoveEnd, regions, renderCard, basemap, cooperative, still };
    styleRef.current = style;
    placeCardRef.current = placeCard;
    openRef.current = openId;
  });

  // Make the map. A retry makes it again.
  useEffect(() => {
    let gone = false;
    let failed = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    /** MAPS-2 D8 (fix round 1): the map clicks that wait, so a double-click places no point. */
    const clickTimers = new Set<ReturnType<typeof setTimeout>>();
    /** The tile requests that failed since the last tile that drew. */
    let failedInRow = 0;
    /** True once the map drew (its `load` event). Then the rule of `OUTAGE_MS` holds. */
    let drew = false;
    let outage: ReturnType<typeof setTimeout> | undefined;
    /** The tiles that failed and did not load since. MapLibre never asks for them again by itself. */
    const errored = new Map<string, TileId>();
    let probing: AbortController | undefined;
    /**
     * The failures lasted. Ask the street map for one tile that failed. The map fails only when the
     * street map is down: the fetch throws (no network, or the probe times out), or the answer is 502,
     * 503 or 504, or 429, 401 or 403 (the cap, or no session or access). A definite answer about this one tile (a 500, a 413) means that the server is up, so
     * the tile is missing and the map stays (a tile that fails is not a failed map). When the server
     * is up, the other tiles that failed load again: MapLibre keeps them errored until we ask.
     */
    const probe = async (map: MapLibre.Map, tile: TileId | undefined) => {
      outage = undefined;
      // An outline map draws no street map, so it never asks the street map server (MAPS-1b-i).
      if (gone || failed || latest.current.basemap === "outline") return;
      const ask = tile ?? { z: 0, x: 0, y: 0 };
      const controller = new AbortController();
      probing = controller;
      const stop = setTimeout(() => controller.abort(), PROBE_TIMEOUT_MS);
      let broken: string | null = null;
      try {
        await documentTransport?.({ kind: "tile", ...ask }, controller.signal);
      } catch (err) {
        // The one rule of a failed probe (`probeVerdict`), for a page and for a screen frame (MAPS-1a review).
        const verdict = probeVerdict(err);
        if (verdict === "off") return;
        // The session ended, access stopped, the cap is reached, or the street map is down: no tile will load, so say it.
        if (verdict !== "tile") {
          if (!gone) fail(err, verdict === "down" ? "tiles" : verdict);
          return;
        }
        broken = `${ask.z}/${ask.x}/${ask.y}`;
      } finally {
        clearTimeout(stop);
        if (probing === controller) probing = undefined;
      }
      if (gone || failed) return;
      failedInRow = 0;
      const again = [...errored].filter(([key]) => key !== broken).map(([, id]) => id);
      errored.clear();
      // Pass the ids: with none, MapLibre 6.22 reloads each tile and they hang at "loading".
      if (again.length) map.refreshTiles(STREET_SOURCE, again);
    };
    // Try again keeps the camera of the map that failed, so it never fits or jumps again.
    const resume = lastCamera.current;
    fitted.current = resume !== null;
    autoFit.current = null;
    // A new map starts at its first view, so no report of the old map is an echo.
    echoes.reset();
    const fail = (why: unknown, kind: FailKind = "load") => {
      if (gone || failed) return;
      failed = true;
      console.warn("MapView: the map did not load", why);
      setFailKind(kind);
      setPhase("failed");
    };
    const refused = () => fail("the server refused the tiles (404)", "off");
    refusedListeners.add(refused);
    loadEngine()
      .then((ml) => {
        if (gone || !box.current) return;
        const start = resume ?? view ?? INDIA_VIEW;
        const map = new ml.Map({
          container: box.current,
          style: styleRef.current as unknown as MapLibre.StyleSpecification,
          center: [start.lng, start.lat],
          zoom: start.zoom,
          minZoom: 1,
          maxZoom: 18,
          attributionControl: false,
          dragRotate: false,
          pitchWithRotate: false,
          touchPitch: false,
          cooperativeGestures: latest.current.cooperative,
          // A still map binds no gesture and no key, and its canvas takes `tabindex="-1"`.
          interactive: !latest.current.still,
          locale: {
            "CooperativeGesturesHandler.WindowsHelpText": MAP_WORDS.wheelHelp,
            "CooperativeGesturesHandler.MacHelpText": MAP_WORDS.wheelHelpMac,
            "CooperativeGesturesHandler.MobileHelpText": MAP_WORDS.touchHelp,
          },
        });
        map.touchZoomRotate.disableRotation();
        map.keyboard.disableRotation();
        mapRef.current = map;
        map.getCanvas().setAttribute("aria-label", label);
        timer = setTimeout(() => {
          if (!map.loaded()) fail("timeout");
        }, LOAD_TIMEOUT_MS);

        map.on("error", (event) => {
          const e = event as unknown as { error?: Error; tile?: unknown; sourceId?: string };
          if (isTileError(e)) {
            // One tile that fails is not a failed map. A row of them is (TILE_FAILURES_TO_FAIL). After
            // the first draw, only an outage that lasts is (OUTAGE_MS).
            failedInRow++;
            if (!drew) {
              if (failedInRow >= TILE_FAILURES_TO_FAIL) fail(e.error ?? e, "tiles");
            } else {
              const tile = (e.tile as { tileID?: { canonical?: TileId } } | undefined)?.tileID?.canonical;
              if (tile) errored.set(`${tile.z}/${tile.x}/${tile.y}`, tile);
              if (outage === undefined) outage = setTimeout(() => void probe(map, tile), OUTAGE_MS);
            }
            return;
          }
          if ((e.sourceId && BOUNDARY_SOURCES.includes(e.sourceId)) || !map.loaded()) fail(e.error ?? e);
        });
        map.on("load", () => {
          // A boundary file that failed stays failed until Try again makes the map again.
          if (gone || failed) return;
          clearTimeout(timer);
          drew = true;
          setPhase("ready");
          applyRegions(map);
        });
        map.on("sourcedata", (e: { sourceId?: string; isSourceLoaded?: boolean; tile?: unknown }) => {
          // A tile that drew: the server answered. A tile that failed fires this event too, so the state counts.
          // A tile that drew never clears the outage timer: a tile from the cache draws in an outage too.
          if (e.sourceId === STREET_SOURCE && (e.tile as { state?: string } | undefined)?.state === "loaded") {
            failedInRow = 0;
            const id = (e.tile as { tileID?: { canonical?: TileId } }).tileID?.canonical;
            if (id) errored.delete(`${id.z}/${id.x}/${id.y}`);
          }
          if (e.isSourceLoaded && e.sourceId && REGION_SOURCES.includes(e.sourceId)) applyRegions(map);
        });
        map.on("move", () => {
          const now = viewOf(map);
          if (!selfMoving.current) echoes.report(now);
          latest.current.onViewChange?.(now);
          placeCardRef.current(map, openRef.current);
        });
        map.on("moveend", () => latest.current.onMoveEnd?.({ view: viewOf(map), bounds: boundsOfMap(map) }));
        // Fix round 2 (P2-5): a new size keeps the camera, so the fit runs again while the camera is
        // the one of the fit. A fit that found no room (a canvas of no width yet) runs again too.
        map.on("resize", () => {
          const auto = autoFit.current;
          if (!auto || !sameView(viewOf(map), auto.at)) return;
          selfMoving.current = true;
          try {
            auto.go();
          } finally {
            selfMoving.current = false;
          }
          auto.at = viewOf(map);
        });

        map.on("click", LAYERS.clusters, (e) => {
          const f = e.features?.[0];
          const clusterId = f?.properties?.cluster_id as number | undefined;
          const source = map.getSource(SOURCES.markers) as MapLibre.GeoJSONSource | undefined;
          if (!f || clusterId === undefined || !source || f.geometry.type !== "Point") return;
          const center = f.geometry.coordinates as [number, number];
          void source.getClusterExpansionZoom(clusterId).then((zoom) => map.easeTo({ center, zoom }));
        });
        map.on("click", LAYERS.points, (e) => {
          const id = e.features?.[0]?.properties?.id as string | undefined;
          if (!id) return;
          latest.current.onMarkerClick?.(id);
          if (latest.current.renderCard) {
            setOpenId(id);
            placeCardRef.current(map, id);
          }
        });
        map.on("click", LAYERS.bubbles, (e) => {
          const id = e.features?.[0]?.properties?.id as string | undefined;
          if (id) latest.current.onBubbleClick?.(id);
        });
        map.on("click", REGION_LAYERS, (e) => {
          const props = e.features?.[0]?.properties;
          const key = props?.key as string | undefined;
          if (!key) return;
          // The readout of the legend names the region and its value (fix round 1).
          if (latest.current.regions?.values[key] !== undefined) setPicked({ key, name: String(props?.name ?? key) });
          latest.current.regions?.onRegionClick?.(key);
        });
        map.on("click", (e) => {
          // A layer that the style does not hold (no clusters) would make the query fail.
          const layers = [LAYERS.points, LAYERS.clusters, LAYERS.bubbles].filter((l) => map.getLayer(l));
          if (layers.length === 0 || map.queryRenderedFeatures(e.point, { layers }).length === 0) {
            setOpenId(null);
            // MAPS-2 D8: a click off each point is a place on the map. Fix round 1: it waits MAP_CLICK_MS, and the
            // `dblclick` of a double-click (which zooms) cancels both of its clicks, so a double-click places no point.
            // Two quick clicks far apart are no double-click, and each gives its place.
            if (!latest.current.onMapClick) return;
            const at = clickPoint(e.lngLat.lng, e.lngLat.lat);
            const wait = setTimeout(() => {
              clickTimers.delete(wait);
              if (!gone) latest.current.onMapClick?.(at);
            }, MAP_CLICK_MS);
            clickTimers.add(wait);
          }
        });
        map.on("dblclick", () => {
          for (const wait of clickTimers) clearTimeout(wait);
          clickTimers.clear();
        });
        for (const layer of [LAYERS.clusters, LAYERS.bubbles, LAYERS.points, ...REGION_LAYERS]) {
          map.on("mouseenter", layer, () => (map.getCanvas().style.cursor = "pointer"));
          map.on("mouseleave", layer, () => (map.getCanvas().style.cursor = ""));
        }
      })
      .catch(fail);
    return () => {
      gone = true;
      refusedListeners.delete(refused);
      clearTimeout(timer);
      for (const wait of clickTimers) clearTimeout(wait);
      clearTimeout(outage);
      probing?.abort();
      if (mapRef.current && drew) lastCamera.current = viewOf(mapRef.current);
      mapRef.current?.remove();
      mapRef.current = null;
    };
    // The map is made once for each attempt. Each prop below reaches it through its own effect.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attempt]);

  // A new style: new points, colours, ring, routes or regions.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || phase !== "ready") return;
    map.setStyle(style as unknown as MapLibre.StyleSpecification, { diff: true });
    applyRegions(map);
  }, [style, phase, applyRegions]);

  /** Move the map for a command or the fit. Such a move is no report, so it never comes back as an echo. */
  const moveSelf = useCallback((map: MapLibre.Map, go: () => void) => {
    selfMoving.current = true;
    try {
      go();
    } finally {
      selfMoving.current = false;
    }
  }, []);

  // The controlled view: the map goes to each view that the page commands (`ViewEchoes`).
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !view || phase !== "ready") return;
    if (echoes.take(view, viewKey, viewOf(map))) {
      moveSelf(map, () => map.jumpTo({ center: [view.lng, view.lat], zoom: view.zoom }));
    }
  }, [view, viewKey, phase, echoes, moveSelf]);

  // A view that the page commands ends the fit, so a new size never fits again.
  useEffect(() => {
    if (view) autoFit.current = null;
  }, [view]);

  // The fit, once the map is ready, when no view is set.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || phase !== "ready" || view || fitted.current || fit === "none") return;
    const h = clampHeight(height);
    // Fix round 2: a map that fills regions stops under BORDER_MAX_ZOOM (P1-2). A fit of points keeps
    // room for each name and for the credit strip (P2-5), and a fit of regions clears the legend and
    // the credit strip. The legend can wrap at a new size, so each fit reads it again.
    const fills = fit === "regions" || Object.keys(latest.current.regions?.values ?? {}).length > 0;
    const maxZoom = fills ? REGIONS_FIT_MAX_ZOOM : POINTS_FIT_MAX_ZOOM;
    const paddingNow = () => {
      const legendEl = legendRef.current;
      // A narrow map (a phone) keeps more room for the credit strip (task 6310).
      const rem = Number.parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
      const isNarrow = (frame.current?.clientWidth ?? Infinity) < CREDIT_FULL_REM * rem;
      return fit === "regions" ? regionsFitPadding(h, legendEl ? legendEl.offsetTop + legendEl.offsetHeight : 0, isNarrow) : pointsFitPadding(h, isNarrow, nameRoom ? nameLines(split.drawn) : 1);
    };
    const apply = (box2: MapBounds) => {
      fitted.current = true;
      const [w, s, e, n] = box2;
      const go = () => {
        if (w === e && s === n) map.jumpTo({ center: [w, s], zoom: Math.min(11, maxZoom) });
        else map.fitBounds([[w, s], [e, n]], { padding: paddingNow(), maxZoom, duration: 0 });
      };
      moveSelf(map, go);
      autoFit.current = { go, at: viewOf(map) };
    };
    if (fit === "regions") {
      // Fix round 1: the box of the regions that hold a value, from their boundary file. The states
      // file holds a state of India, the districts file a district, and the countries file a country.
      const keys = new Set(Object.keys(latest.current.regions?.values ?? {}));
      let cancelled = false;
      void Promise.all(REGION_SOURCES.map(async (id) => {
        const source = map.getSource(id) as { getData?: () => Promise<unknown> } | undefined;
        const data = (await source?.getData?.().catch(() => null)) as { features?: unknown[] } | null;
        return (data?.features ?? []) as Parameters<typeof regionsBounds>[0];
      })).then(([states, districtsOfIndia, countries]) => {
        if (cancelled || fitted.current) return;
        // P2-2: a country fits its main land, so France and Germany never fit the whole world.
        const box2 = regionsBounds(districtsOfIndia, keys) ?? regionsBounds(states, keys) ?? regionsBounds(countries, keys, true);
        if (box2) apply(box2);
      });
      return () => {
        cancelled = true;
      };
    }
    const box2: MapBounds | null = Array.isArray(fit) ? fit : boundsOf(split.drawn.map((m) => [m.lng, m.lat]));
    if (box2) apply(box2);
  }, [phase, view, fit, split, moveSelf, height, nameRoom]);

  // The card follows its point, and closes on Escape.
  useEffect(() => {
    const map = mapRef.current;
    if (map && phase === "ready") placeCard(map, openId);
  }, [openId, phase, placeCard]);
  useEffect(() => {
    if (!openId) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpenId(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [openId]);

  // The width of the map picks the form of the credit. The rem follows the density of the member,
  // so the theme tick measures again.
  useLayoutEffect(() => {
    const el = frame.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const measure = () => {
      const rem = Number.parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
      setNarrow(el.clientWidth < CREDIT_FULL_REM * rem);
    };
    const obs = new ResizeObserver(measure);
    obs.observe(el);
    measure();
    return () => obs.disconnect();
  }, [themeTick]);

  const empty = phase === "ready" && split.drawn.length === 0 && !(bubbles && bubbles.length) && !regions && !(routes && routes.length);
  const credits = narrow && !creditOpen ? MAP_CREDITS.filter((c) => c.short) : MAP_CREDITS;
  const card = openId && renderCard && cardAt ? renderCard(openId) : null;

  // The card stays inside the map box: above its point, below it near the top edge, and never past
  // a side edge (`placeCard` of lib/maps/geo.ts). It shows once it has its place.
  useLayoutEffect(() => {
    const el = cardRef.current;
    const outer = frame.current;
    if (!el || !outer || !cardAt) return;
    const at = cardPlace(cardAt, { width: el.offsetWidth, height: el.offsetHeight }, { width: outer.clientWidth, height: outer.clientHeight });
    el.style.left = `${at.left}px`;
    el.style.top = `${at.top}px`;
    el.style.maxHeight = `${at.maxHeight}px`;
    el.dataset.side = at.below ? "below" : "above";
    el.style.visibility = "visible";
  }, [cardAt, card]);

  return (
    <div
      ref={frame}
      role="region"
      aria-label={label}
      className={`relative w-full overflow-hidden rounded-lg border border-border bg-muted ${still ? "pointer-events-none" : ""}`}
      style={{ height: clampHeight(height) }}
      data-map-phase={phase}
    >
      {/* MapLibre makes this box `position: relative`, so it takes its size from the full height. */}
      {/* A still map hides it under a state, so no pin shows through the words. The class of this
          box stays fixed, because MapLibre adds its own classes to it. */}
      <div ref={box} className="absolute inset-0 h-full w-full" style={still && phase !== "ready" ? { visibility: "hidden" } : undefined} />

      {phase === "ready" && legend && (
        // The legend of the regions (fix round 1): each step of the ramp with its lowest value, and
        // the readout of the region that the member pressed. Colour is never the only signal.
        <div
          ref={legendRef}
          className="absolute left-2 top-2 z-10 max-w-[calc(100%-4rem)] rounded-lg border border-border bg-card px-2 py-1 text-xs text-foreground shadow-sm"
          data-map-legend=""
        >
          <p className="text-muted-foreground">{MAP_WORDS.legend}</p>
          <ul className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5" aria-label={MAP_WORDS.legend}>
            {legend.map((step) => (
              <li key={step.from} className="flex items-center gap-1">
                <span aria-hidden="true" className="inline-block h-2.5 w-3 rounded-sm border border-border" style={{ backgroundColor: step.color }} />
                <span>{formatValue(step.from)}{step.exact ? "" : "+"}</span>
              </li>
            ))}
          </ul>
          <p role="status" className="mt-0.5 text-muted-foreground" data-map-readout="">
            {picked && pickedValue !== undefined ? (
              <span className="text-foreground">
                {picked.name}: {formatValue(pickedValue)}
              </span>
            ) : (
              MAP_WORDS.pressRegion
            )}
          </p>
        </div>
      )}

      {phase === "ready" && !still && (
        <div className="absolute right-2 top-2 z-10 flex flex-col gap-0.5 rounded-lg border border-border bg-card p-0.5 shadow-sm">
          <Button variant="ghost" size="icon-sm" icon="Plus" aria-label={MAP_WORDS.zoomIn} onClick={() => mapRef.current?.zoomIn()} />
          <Button variant="ghost" size="icon-sm" icon="Minus" aria-label={MAP_WORDS.zoomOut} onClick={() => mapRef.current?.zoomOut()} />
        </div>
      )}

      {card && cardAt && (
        <div
          role="group"
          className="absolute z-20 w-72 max-w-[calc(100%-1rem)] overflow-auto rounded-xl border border-border bg-card p-3 text-sm text-foreground shadow-lg"
          ref={cardRef}
          style={{ left: 0, top: 0, visibility: "hidden" }}
          data-map-card=""
        >
          <div className="absolute right-1 top-1">
            <Button variant="ghost" size="icon-xs" icon="X" aria-label={MAP_WORDS.closeCard} onClick={() => setOpenId(null)} />
          </div>
          {card}
        </div>
      )}

      {empty && (
        <div className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center p-4">
          <p role="status" className="rounded-lg border border-border bg-card px-3 py-2 text-sm text-muted-foreground shadow-sm">
            {emptyText ?? MAP_WORDS.empty}
          </p>
        </div>
      )}

      {phase === "loading" && (
        <div className="absolute inset-0 z-30 flex flex-col items-center justify-center gap-3 bg-muted p-4">
          <Skeleton className="absolute inset-0 rounded-none" />
          <p role="status" className="relative text-sm text-muted-foreground">
            {MAP_WORDS.loading}
          </p>
        </div>
      )}

      {phase === "failed" && (
        <div role="alert" className="pointer-events-auto absolute inset-0 z-30 flex flex-col items-center justify-center gap-3 bg-muted p-4 text-center">
          <p className="max-w-sm text-sm text-foreground">
            {failKind === "off"
              ? MAP_WORDS.notOn
              : failKind === "busy"
                ? MAP_WORDS.busy
                : failKind === "auth"
                  ? MAP_WORDS.signedOut
                  : failKind === "tiles"
                    ? MAP_WORDS.tilesFailed
                    : MAP_WORDS.failed}
          </p>
          {/* No flag, no map: Try again would fail the same way, so the part offers a quiet check. */}
          <Button
            variant={failKind === "off" ? "ghost" : "secondary"}
            size="sm"
            icon="RotateCw"
            onClick={() => {
              // A tile that was missing before may hold data now (a new street map file).
              tiles.clearMisses();
              setPhase("loading");
              setAttempt((a) => a + 1);
            }}
          >
            {failKind === "off" ? MAP_WORDS.checkAgain : MAP_WORDS.retry}
          </Button>
        </div>
      )}

      {/* The band lets each press through to the map. Only a link and the button take the pointer. */}
      <p
        className={`pointer-events-none absolute bottom-1 right-1 z-10 max-w-[calc(100%-0.5rem)] rounded bg-card/85 px-1.5 py-0.5 text-right text-xs text-muted-foreground ${narrow && creditOpen ? "" : "whitespace-nowrap"}`}
        data-map-credit=""
        data-credit-form={narrow ? (creditOpen ? "open" : "short") : "full"}
      >
        {/* A link never breaks inside, so "©" stays with "OpenStreetMap" in the open form too. */}
        {credits.map((c, i) => (
          <Fragment key={c.name}>
            {i > 0 && " · "}
            <a
              href={c.href}
              target="_blank"
              rel="noopener noreferrer"
              title={c.licence}
              className="cc-link pointer-events-auto whitespace-nowrap hover:text-foreground hover:underline"
              onClick={
                openCredit
                  ? (e) => {
                      // The frame cannot open a page. The parent opens the fixed `href` of this name (MAPS-1a D2).
                      e.preventDefault();
                      openCredit(c.name);
                    }
                  : undefined
              }
            >
              {c.name}
            </a>
          </Fragment>
        ))}
        {narrow && (
          <Button
            variant="ghost"
            size="icon-xs"
            icon={creditOpen ? "ChevronRight" : "Info"}
            aria-label={creditOpen ? MAP_WORDS.fewerCredits : MAP_WORDS.moreCredits}
            aria-expanded={creditOpen}
            onClick={() => setCreditOpen((o) => !o)}
            className="pointer-events-auto ml-1 align-middle"
          />
        )}
      </p>
    </div>
  );
}
