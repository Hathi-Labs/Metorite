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
 */
import "maplibre-gl/dist/maplibre-gl.css";

import type * as MapLibre from "maplibre-gl";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";

import Button from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";
import { boundsOf, clampHeight, INDIA_VIEW, placeCard as cardPlace, splitMarkers, splitNote, viewMoved } from "@/lib/maps/geo";
import { composeStyle, LAYERS, SOURCES } from "@/lib/maps/layers";
import { canvasResolver, mapPalette, type MapPalette } from "@/lib/maps/paint";
import { MAP_SCHEME, PAGE_WORKER_PATH, parseMapUrl } from "@/lib/maps/requests";
import { mapStyle } from "@/lib/maps/styles";
import type {
  MapBounds,
  MapColorBy,
  MapFit,
  MapMarker,
  MapRegions,
  MapRoute,
  MapTokens,
  MapTransport,
  MapViewState,
  StyleSpec,
} from "@/lib/maps/types";
import { MAP_WORDS } from "@/lib/maps/words";

export interface MapViewProps {
  /** Gets the bytes of each map request. A page passes `fetchTransport` (`lib/maps/host.ts`). */
  transport: MapTransport;
  /** Reads a colour token. A page passes `shellTokens` (`lib/maps/host.ts`). */
  tokens: MapTokens;
  markers: readonly MapMarker[];
  /** Join near points into a cluster with its count. Default true. */
  cluster?: boolean;
  colorBy?: MapColorBy;
  /** A highlight ring on this point. */
  selectedId?: string | null;
  onMarkerClick?: (id: string) => void;
  /** The card of the clicked point, drawn in a slot of the map. */
  renderCard?: (id: string) => ReactNode;
  routes?: readonly MapRoute[];
  regions?: MapRegions;
  /** A controlled view. */
  view?: MapViewState;
  /** Each move. */
  onViewChange?: (view: MapViewState) => void;
  /** The end of a move, with the bounds in view. */
  onMoveEnd?: (end: { view: MapViewState; bounds: MapBounds }) => void;
  fit?: MapFit;
  /** In px, from 160 to 960. Default 360. */
  height?: number;
  /** The words of the "nothing to show" state. */
  emptyText?: string;
  /** The accessible name of the map. */
  label: string;
}

type Engine = typeof MapLibre;
type Phase = "loading" | "ready" | "failed";

/** One transport for each document: the protocol of MapLibre is global. */
let documentTransport: MapTransport | null = null;
let enginePromise: Promise<Engine> | null = null;
let loadedEngine: Engine | null = null;

async function protocolLoad(params: MapLibre.RequestParameters, abort: AbortController) {
  const request = parseMapUrl(params.url);
  if (!request) throw new Error(`MapView refused a map URL outside the closed set: ${params.url}`);
  const transport = documentTransport;
  if (!transport) throw new Error("MapView has no transport");
  const bytes = await transport(request, abort.signal);
  if (bytes === null) {
    // A tile that the street map file does not hold (204) is a 404 for MapLibre, never an empty
    // tile. On a 404 MapLibre asks for the parent tile, and the next one up, until one holds data:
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

const BOUNDARY_SOURCES: readonly string[] = [SOURCES.outline, SOURCES.states, SOURCES.countries];
const REGION_LAYERS = [LAYERS.statesFill, LAYERS.countriesFill, LAYERS.countriesFarFill];
const LOAD_TIMEOUT_MS = 20_000;

function viewOf(map: MapLibre.Map): MapViewState {
  const c = map.getCenter();
  return { lat: c.lat, lng: c.lng, zoom: map.getZoom() };
}

function boundsOfMap(map: MapLibre.Map): MapBounds {
  const b = map.getBounds();
  return [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
}

/** A tile that fails is not a failed map. */
function isTileError(e: { tile?: unknown; sourceId?: string }): boolean {
  return Boolean(e.tile) || e.sourceId === "protomaps";
}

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
  cluster = true,
  colorBy,
  selectedId = null,
  onMarkerClick,
  renderCard,
  routes,
  regions,
  view,
  onViewChange,
  onMoveEnd,
  fit = "markers",
  height,
  emptyText,
  label,
}: MapViewProps) {
  const box = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  /** True once the map fitted its markers. Each new map (Try again) fits again. */
  const fitted = useRef(false);
  const mapRef = useRef<MapLibre.Map | null>(null);
  /** The recent views that the map reported through `onViewChange`. */
  const reported = useRef<MapViewState[]>([]);
  const [phase, setPhase] = useState<Phase>("loading");
  const [attempt, setAttempt] = useState(0);
  const [openId, setOpenId] = useState<string | null>(null);
  const [cardAt, setCardAt] = useState<{ x: number; y: number } | null>(null);
  const themeTick = useThemeTick();

  // The latest props, for the handlers that MapLibre holds. The sync effect below fills them.
  const latest = useRef({ onMarkerClick, onViewChange, onMoveEnd, regions, renderCard });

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
      }),
    [palette, split, cluster, colorBy, ring, routes, regionMax],
  );
  const styleRef = useRef(style);

  const applyRegions = useCallback((map: MapLibre.Map) => {
    const values = latest.current.regions?.values ?? {};
    for (const source of [SOURCES.states, SOURCES.countries]) {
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
    latest.current = { onMarkerClick, onViewChange, onMoveEnd, regions, renderCard };
    styleRef.current = style;
    placeCardRef.current = placeCard;
    openRef.current = openId;
  });

  // Make the map. A retry makes it again.
  useEffect(() => {
    let gone = false;
    let failed = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    fitted.current = false;
    const fail = (why: unknown) => {
      if (gone || failed) return;
      failed = true;
      console.warn("MapView: the map did not load", why);
      setPhase("failed");
    };
    loadEngine()
      .then((ml) => {
        if (gone || !box.current) return;
        const start = view ?? INDIA_VIEW;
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
          if (isTileError(e)) return;
          if ((e.sourceId && BOUNDARY_SOURCES.includes(e.sourceId)) || !map.loaded()) fail(e.error ?? e);
        });
        map.on("load", () => {
          // A boundary file that failed stays failed until Try again makes the map again.
          if (gone || failed) return;
          clearTimeout(timer);
          setPhase("ready");
          applyRegions(map);
        });
        map.on("sourcedata", (e: { sourceId?: string; isSourceLoaded?: boolean }) => {
          if (e.isSourceLoaded && (e.sourceId === SOURCES.states || e.sourceId === SOURCES.countries)) applyRegions(map);
        });
        map.on("move", () => {
          const now = viewOf(map);
          reported.current.push(now);
          if (reported.current.length > 60) reported.current.shift();
          latest.current.onViewChange?.(now);
          placeCardRef.current(map, openRef.current);
        });
        map.on("moveend", () => latest.current.onMoveEnd?.({ view: viewOf(map), bounds: boundsOfMap(map) }));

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
        map.on("click", REGION_LAYERS, (e) => {
          const key = e.features?.[0]?.properties?.key as string | undefined;
          if (key) latest.current.regions?.onRegionClick?.(key);
        });
        map.on("click", (e) => {
          // A layer that the style does not hold (no clusters) would make the query fail.
          const layers = [LAYERS.points, LAYERS.clusters].filter((l) => map.getLayer(l));
          if (layers.length === 0 || map.queryRenderedFeatures(e.point, { layers }).length === 0) setOpenId(null);
        });
        for (const layer of [LAYERS.clusters, LAYERS.points, ...REGION_LAYERS]) {
          map.on("mouseenter", layer, () => (map.getCanvas().style.cursor = "pointer"));
          map.on("mouseleave", layer, () => (map.getCanvas().style.cursor = ""));
        }
      })
      .catch(fail);
    return () => {
      gone = true;
      clearTimeout(timer);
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

  // The controlled view. A view that the map itself reported is an echo of a move, so it moves
  // nothing: the echo of an older frame must not pull an animation back.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !view || phase !== "ready") return;
    if (reported.current.some((r) => !viewMoved(r, view))) return;
    if (viewMoved(viewOf(map), view)) map.jumpTo({ center: [view.lng, view.lat], zoom: view.zoom });
  }, [view, phase]);

  // The fit, once the map is ready, when no view is set.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || phase !== "ready" || view || fitted.current || fit === "none") return;
    const box2: MapBounds | null = Array.isArray(fit) ? fit : boundsOf(split.drawn.map((m) => [m.lng, m.lat]));
    if (!box2) return;
    fitted.current = true;
    const [w, s, e, n] = box2;
    if (w === e && s === n) map.jumpTo({ center: [w, s], zoom: 11 });
    else map.fitBounds([[w, s], [e, n]], { padding: 48, maxZoom: 12, duration: 0 });
  }, [phase, view, fit, split]);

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

  const empty = phase === "ready" && split.drawn.length === 0 && !regions && !(routes && routes.length);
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
    el.dataset.side = at.below ? "below" : "above";
    el.style.visibility = "visible";
  }, [cardAt, card]);

  return (
    <div
      ref={frame}
      role="region"
      aria-label={label}
      className="relative w-full overflow-hidden rounded-lg border border-border bg-muted"
      style={{ height: clampHeight(height) }}
      data-map-phase={phase}
    >
      {/* MapLibre makes this box `position: relative`, so it takes its size from the full height. */}
      <div ref={box} className="absolute inset-0 h-full w-full" />

      {phase === "ready" && (
        <div className="absolute right-2 top-2 z-10 flex flex-col gap-0.5 rounded-lg border border-border bg-card p-0.5 shadow-sm">
          <Button variant="ghost" size="icon-sm" icon="Plus" aria-label={MAP_WORDS.zoomIn} onClick={() => mapRef.current?.zoomIn()} />
          <Button variant="ghost" size="icon-sm" icon="Minus" aria-label={MAP_WORDS.zoomOut} onClick={() => mapRef.current?.zoomOut()} />
        </div>
      )}

      {card && cardAt && (
        <div
          role="group"
          className="absolute z-20 w-72 max-w-[calc(100%-1rem)] rounded-xl border border-border bg-card p-3 text-sm text-foreground shadow-lg"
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
        <div role="alert" className="absolute inset-0 z-30 flex flex-col items-center justify-center gap-3 bg-muted p-4 text-center">
          <p className="max-w-sm text-sm text-foreground">{MAP_WORDS.failed}</p>
          <Button
            variant="secondary"
            size="sm"
            icon="RotateCw"
            onClick={() => {
              setPhase("loading");
              setAttempt((a) => a + 1);
            }}
          >
            {MAP_WORDS.retry}
          </Button>
        </div>
      )}

      <p
        className="pointer-events-none absolute bottom-1 right-1 z-10 rounded bg-card/85 px-1.5 py-0.5 text-[10px] text-muted-foreground"
      >
        <span className="sr-only">{MAP_WORDS.creditLabel}</span>
        <span aria-hidden="true">{MAP_WORDS.credit}</span>
      </p>
    </div>
  );
}
