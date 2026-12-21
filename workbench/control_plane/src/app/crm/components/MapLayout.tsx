"use client";

/**
 * The Map layout of the four CRM lists (CRX rung 11d, task 6243, `crm_complete.md` §18).
 *
 * **The read.** A member opens a list and wants to see where the records are. The map is a
 * LAYOUT beside List and Board (rule 1). It draws the records of the list with the same
 * filters (rule 2), on the one map part (`components/ui/MapView.tsx`, rule 5).
 *
 * **The interaction.** The member presses Map in the layout switch. The records with a place show
 * as pins and bubbles, and the records in view show in a list beside the map. A press on a pin
 * opens its card with the name, stage, owner, value, place and the acts Call and Email. The
 * member moves the map, and the list follows. "Select in view" ticks the records in view for the
 * bulk edit. The chip "N have no place" lists the records with no point.
 *
 * This file takes its reads as props (`MapIo`), so the browser test page (`e2e/maps/`) mounts it
 * with a stub, and `page.tsx` passes the gateway. It imports no engine and no router.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import MapView from "@/components/ui/MapView";
import { Skeleton } from "@/components/ui/Skeleton";
import { fetchTransport, shellTokens } from "@/lib/maps/host";
import { colorOf, isApproximate } from "@/lib/maps/records";
import type { MapBounds, MapBubble, MapTokens, MapTransport, MapViewState } from "@/lib/maps/types";

import { MAX_TICKED } from "../lib/bulkEdit";
import { ownerNameOf } from "../lib/fields";
import {
  MAP_WORDS,
  PLACE_ZOOM,
  approxWords,
  boundsOfView,
  cardActs,
  cardPlaceLine,
  colorByMode,
  colorModes,
  dotOf,
  fromWords,
  legendOf,
  mapMoney,
  placeAsk,
  pointsInView,
  stateBounds,
  toMarkers,
  totalsByCurrency,
  totalsLines,
  viewForBounds,
  type MapAnswer,
  type MapAsk,
  type MapColorMode,
  type MapPointWire,
} from "../lib/map";
import type { MapIo } from "../lib/mapIo";
import { REGION_WORDS, regionFilter, type RegionFilter } from "../lib/mapRegions";
import { placeOf, type Place } from "../lib/places";
import { popStep } from "../lib/recordMap";
import type { EntitySlug } from "../lib/types";
import { formatMapView, parseView, type MapViewValue } from "../lib/urlState";
import { RegionList, useRegions } from "./MapRegions";

export type { MapIo } from "../lib/mapIo";

/** How a stage draws: its name, the dot and the pill of `stageAccent`, and the hue of its pin. */
export interface StageLook {
  name: string;
  dot: string;
  chip: string;
  hue: string;
}

export interface MapLayoutProps {
  entity: EntitySlug;
  /** The filters of the list as a query string. A change reads the points again. */
  filters: string;
  /** True when a filter is set, so the empty state says so. */
  filtered?: boolean;
  /** The view in the address, or null. */
  view: MapViewValue | null;
  /** The map moved. The page writes the view to the address. */
  onView: (view: MapViewValue) => void;
  io: MapIo;
  /** The look of a stage by its id (the one of the list), or null for none. */
  stage: (statusId: string | null) => StageLook | null;
  /** Open the record page over the map. */
  onOpen: (id: string) => void;
  /** "Select in view" for the bulk edit. Absent when the member may not bulk edit. */
  onSelect?: (ids: string[]) => void;
  /** The records that the member ticked (the bulk edit). Their pins draw with a mark. */
  selectedIds?: readonly string[];
  /** Log a call on a record: the call-log job of the record page (its Timeline opens on Call). */
  onLogCall?: (id: string) => void;
  /** Clear the filters, for the empty state of a filter that matches no record. */
  onClearFilters?: () => void;
  /** A new value reads the points again (the Refresh button, a bulk edit, a write of the chat). */
  reload?: number;
  /** True on a phone (390 px): the list becomes a sheet under the map. */
  mobile?: boolean;
  /** CRX 11f: open the list of one region. Absent, the map offers no "States and countries". */
  onRegion?: (filter: RegionFilter) => void;
  /** Provided by a test page. A page uses the defaults. */
  transport?: MapTransport;
  tokens?: MapTokens;
  /** The height in px of the map. The default fills the canvas. */
  height?: number;
}

type Load = { state: "loading" } | { state: "failed" } | { state: "ready"; answer: MapAnswer };

/** The card of one pin. It reads the record, and shows the fields of the list (rule 3). */
function PinCard({
  point,
  entity,
  io,
  stage,
  onOpen,
  onLogCall,
}: {
  point: MapPointWire;
  entity: EntitySlug;
  io: MapIo;
  stage: (id: string | null) => StageLook | null;
  onOpen: (id: string) => void;
  onLogCall?: (id: string) => void;
}) {
  type Records = { record: Record<string, unknown> | null; contact: Record<string, unknown> | null; company: Record<string, unknown> | null };
  const [found, setFound] = useState<Records | null>(null);
  useEffect(() => {
    let alive = true;
    const read = (kind: EntitySlug, id: string | undefined) => (id ? io.record(kind, id).catch(() => null) : Promise.resolve(null));
    // A deal has no phone and no email: its contact and its company hold them.
    void Promise.all([
      read(entity, point.id),
      entity === "deals" ? read("contacts", point.contact_id) : Promise.resolve(null),
      read("organizations", point.company_id),
    ]).then(([record, contact, company]) => alive && setFound({ record, contact, company }));
    return () => {
      alive = false;
    };
  }, [io, entity, point.id, point.contact_id, point.company_id]);
  const acts = cardActs(entity, found?.record, found?.contact, found?.company);
  // The place of the record that gave the point.
  const source = point.from === "company" ? found?.company : point.from === "contact" ? found?.contact : found?.record;
  const place: Place | null = placeOf(source ?? null);
  const look = stage(point.status_id);
  const value = point.amount !== null && point.amount !== undefined ? mapMoney(point.amount, point.currency) : "";
  const approx = isApproximate(point.precision);
  const via = fromWords(point.from);
  return (
    <div className="w-72 space-y-1.5 pr-6" data-testid="map-card">
      <p className="text-sm font-semibold text-foreground">{point.name || "Untitled"}</p>
      {look ? <span className={`inline-flex items-center rounded-md px-1.5 py-0.5 text-xs ${look.chip}`}>{look.name}</span> : null}
      <dl className="space-y-0.5 text-xs">
        {point.owner ? <Row k="Owner" v={ownerNameOf(point.owner)} /> : null}
        {value ? <Row k="Value" v={value} /> : null}
        <Row k="Place" v={cardPlaceLine(place, point.precision) || (found ? "—" : "…")} />
      </dl>
      {via ? <p className="text-xs text-muted-foreground">{via}.</p> : null}
      {approx ? (
        <p className="text-xs text-muted-foreground" data-testid="map-approx">
          {approxWords(point.precision, place)}.
        </p>
      ) : null}
      <div className="flex flex-wrap items-center gap-1 pt-1">
        <Button size="sm" variant="primary" onClick={() => onOpen(point.id)}>
          {MAP_WORDS.open}
        </Button>
        {acts.call ? (
          <Button size="sm" variant="secondary" icon="Phone" href={acts.call} aria-label={`${MAP_WORDS.call} ${point.name}`}>
            {MAP_WORDS.call}
          </Button>
        ) : null}
        {acts.email ? (
          <Button size="sm" variant="secondary" icon="Mail" href={acts.email} aria-label={`${MAP_WORDS.email} ${point.name}`}>
            {MAP_WORDS.email}
          </Button>
        ) : null}
        {onLogCall ? (
          <Button size="sm" variant="secondary" icon="PhoneCall" onClick={() => onLogCall(point.id)} aria-label={`${MAP_WORDS.logCall}: ${point.name}`}>
            {MAP_WORDS.logCall}
          </Button>
        ) : null}
      </div>
    </div>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex gap-2">
      <dt className="w-12 shrink-0 text-muted-foreground">{k}</dt>
      <dd className="min-w-0 break-words text-foreground">{v}</dd>
    </div>
  );
}

export default function MapLayout({
  entity,
  filters,
  filtered = false,
  view,
  onView,
  io,
  stage,
  onOpen,
  onSelect,
  selectedIds,
  onLogCall,
  onClearFilters,
  reload = 0,
  mobile = false,
  onRegion,
  transport = fetchTransport,
  tokens = shellTokens,
  height,
}: MapLayoutProps) {
  const [load, setLoad] = useState<Load>({ state: "loading" });
  const [retry, setRetry] = useState(0);
  /** The box of the last move end. Before one, the box is worked out from the view. */
  const [bounds, setBounds] = useState<MapBounds | null>(null);
  const [zoom, setZoom] = useState<number>(view?.zoom ?? 3);
  /** The view the map shows. A command sets it with a new key (`MapView` `viewKey`). */
  const [live, setLive] = useState<{ view: MapViewState | undefined; key: number }>({ view: view ?? undefined, key: 0 });
  const [ringId, setRingId] = useState<string | null>(null);
  const [unplaced, setUnplaced] = useState<MapPointWire[] | null>(null);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [mode, setMode] = useState<MapColorMode>("stage");
  const [legendOpen, setLegendOpen] = useState(false);
  /** The records of the view while bubbles show: a page at a time, with the filters of the bubbles. */
  const [viewRows, setViewRows] = useState<MapPointWire[] | null>(null);
  /** A read of the list of the view failed: the list says so and offers Try again. */
  const [viewFailed, setViewFailed] = useState(false);
  const [viewRetry, setViewRetry] = useState(0);
  const [goText, setGoText] = useState("");
  const [goNote, setGoNote] = useState<string | null>(null);
  const [goBusy, setGoBusy] = useState(false);
  // CRX 11f: the regions take the place of the pins and of the list of the view.
  const [byRegion, setByRegion] = useState(false);
  const regionOn = byRegion && Boolean(onRegion && io.regions);
  const regions = useRegions(io, regionOn, filters, reload);
  const regionView = regions.load.state === "ready" ? regions.load.view : null;
  const box = useRef<HTMLDivElement>(null);
  const [boxSize, setBoxSize] = useState({ width: 0, height: height ?? 520 });
  const boundsRef = useRef<MapBounds | null>(null);
  const zoomRef = useRef(zoom);
  zoomRef.current = zoom;
  const liveRef = useRef(live);
  liveRef.current = live;
  /** What the map shows, as the address writes it. */
  const cameraRef = useRef(view ? formatMapView(view) : null);
  const sizeRef = useRef(boxSize);
  sizeRef.current = boxSize;

  // The map fills the canvas under the bar. The part takes a height in px (160 to 960).
  useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const measure = () =>
      setBoxSize({
        width: Math.round(el.clientWidth),
        height: height ?? Math.max(160, Math.min(960, Math.round(el.clientHeight))),
      });
    const obs = new ResizeObserver(measure);
    obs.observe(el);
    measure();
    return () => obs.disconnect();
  }, [height]);

  /**
   * The box in view. After a move it is the box of that move. Before one, the map sits at the view
   * of the address, and `MapView` reports no move (the view is the same one), so the box is worked
   * out from the view and the size of the map.
   */
  const currentBounds = useCallback((): MapBounds | null => {
    if (boundsRef.current) return boundsRef.current;
    const v = liveRef.current.view;
    const size = sizeRef.current;
    return v && size.width > 0 ? boundsOfView(v, size) : null;
  }, []);

  // ONE read at a time: a newer read stops an older one, and an older answer never lands.
  const seq = useRef(0);
  const inFlight = useRef<AbortController | null>(null);
  const readPoints = useCallback(
    (ask: MapAsk, onAnswer: (answer: MapAnswer) => void, onFail?: () => void) => {
      inFlight.current?.abort();
      const controller = new AbortController();
      inFlight.current = controller;
      const mine = ++seq.current;
      io.points(ask, controller.signal).then(
        (answer) => mine === seq.current && !controller.signal.aborted && onAnswer(answer),
        () => mine === seq.current && !controller.signal.aborted && onFail?.(),
      );
    },
    [io],
  );

  const fullRef = useRef(false);
  useEffect(() => {
    fullRef.current = load.state === "ready" ? load.answer.with_point > load.answer.limit : false;
  }, [load]);

  const sizeKnown = boxSize.width > 0;
  useEffect(() => {
    // The map waits for its size when the address holds a view, so the first read has its box.
    if (liveRef.current.view && !sizeKnown) return;
    setLoad((was) => (was.state === "ready" ? was : { state: "loading" }));
    setUnplaced(null);
    // A move that waits for its read belongs to the old filters: drop it.
    if (moveTimer.current) clearTimeout(moveTimer.current);
    // With no box yet, the first read asks at the zoom that fits the world, so past the limit it
    // gets a few bubbles and never one for each record at a street zoom.
    const worldZoom = Math.max(0, Math.log2(Math.max(sizeRef.current.width, 256) / 512));
    const first = fullRef.current ? { bbox: currentBounds(), zoom: zoomRef.current } : { zoom: worldZoom };
    readPoints(
      first,
      (answer) => {
        setLoad({ state: "ready", answer });
        // Past the limit the world answer counts the whole world. Read again with the box in view.
        const box = currentBounds();
        if (answer.mode === "bubbles" && box && !("bbox" in first && first.bbox)) {
          readPoints({ bbox: box, zoom: zoomRef.current }, (next) => setLoad({ state: "ready", answer: next }));
        }
      },
      () => setLoad({ state: "failed" }),
    );
  }, [io, filters, retry, reload, readPoints, currentBounds, sizeKnown]);
  useEffect(() => () => void inFlight.current?.abort(), []);

  // Past the limit the answer holds the view only, so a move reads again.
  const moveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const onMoveEnd = useCallback(
    ({ view: next, bounds: b }: { view: MapViewState; bounds: MapBounds }) => {
      boundsRef.current = b;
      cameraRef.current = formatMapView(next);
      setBounds(b);
      setZoom(next.zoom);
      onView({ lat: next.lat, lng: next.lng, zoom: next.zoom });
      if (!fullRef.current) return;
      if (moveTimer.current) clearTimeout(moveTimer.current);
      moveTimer.current = setTimeout(
        () => readPoints({ bbox: b, zoom: next.zoom }, (answer) => setLoad({ state: "ready", answer })),
        250,
      );
    },
    [onView, readPoints],
  );
  useEffect(() => () => void (moveTimer.current && clearTimeout(moveTimer.current)), []);

  const answer = load.state === "ready" ? load.answer : null;
  const points = useMemo(() => (answer?.mode === "points" ? answer.points : []), [answer]);
  const bubbleMode = answer?.mode === "bubbles";
  const hueOf = useCallback((id: string | null) => stage(id)?.hue ?? null, [stage]);
  const picked = useMemo(() => new Set(selectedIds ?? []), [selectedIds]);
  const modes = colorModes(entity);
  const shownMode: MapColorMode = modes.includes(mode) ? mode : modes[0];
  const markers = useMemo(() => toMarkers(points, hueOf, picked), [points, hueOf, picked]);
  const bubbles: MapBubble[] = useMemo(
    () => (answer?.mode === "bubbles" ? answer.bubbles.map((b) => ({ id: b.id, lat: b.lat, lng: b.lng, count: b.count })) : []),
    [answer],
  );
  // The box of the list: the last move, else the box of the view of the address.
  const shownBounds = bounds ?? (live.view && boxSize.width > 0 ? boundsOfView(live.view, boxSize) : null);
  const inView = useMemo(() => pointsInView(points, shownBounds), [points, shownBounds]);
  const totals = useMemo(() => (entity === "deals" ? totalsLines(totalsByCurrency(inView)) : []), [entity, inView]);
  const noPlace = answer?.no_place ?? 0;
  // The first mode is the one colour rule of a CRM pin (`colorOf`, shared with the chat card,
  // MAPS-1b-i). The other modes (owner, lead source) are the 11d-b picks of the legend.
  const color = shownMode === modes[0] ? colorOf(entity) : colorByMode(shownMode);
  const legend = useMemo(() => legendOf(shownMode, inView, stage), [shownMode, inView, stage]);
  const pickedInView = useMemo(() => inView.filter((p) => picked.has(p.id)).length, [inView, picked]);
  const byId = useMemo(() => new Map(points.map((p) => [p.id, p])), [points]);

  // While bubbles show, the list holds the records of the view from the server: the same filters
  // and the same box as the bubbles, a page at a time (CRX 11d-b, rule 4).
  const rowsSeq = useRef(0);
  const rowsBusy = useRef(false);
  useEffect(() => {
    if (!answer || answer.mode !== "bubbles") {
      rowsSeq.current += 1;
      setViewRows(null);
      setViewFailed(false);
      return;
    }
    const mine = ++rowsSeq.current;
    setViewRows(null);
    setViewFailed(false);
    io.points({ bbox: currentBounds(), zoom: zoomRef.current, inview: true }, new AbortController().signal).then(
      (res) => mine === rowsSeq.current && setViewRows(res.points),
      () => mine === rowsSeq.current && setViewFailed(true),
    );
  }, [answer, io, currentBounds, viewRetry]);
  const moreInView = async () => {
    if (rowsBusy.current || !viewRows) return;
    rowsBusy.current = true;
    const mine = rowsSeq.current;
    try {
      const res = await io.points({ bbox: currentBounds(), zoom: zoomRef.current, inview: true, offset: viewRows.length }, new AbortController().signal);
      if (mine !== rowsSeq.current) return;
      setViewRows((was) => {
        const seen = new Set((was ?? []).map((p) => p.id));
        return [...(was ?? []), ...res.points.filter((p) => !seen.has(p.id))];
      });
    } catch {
      if (mine === rowsSeq.current) setViewFailed(true);
    } finally {
      rowsBusy.current = false;
    }
  };

  const command = useCallback(
    (next: MapViewState) => {
      boundsRef.current = null;
      cameraRef.current = formatMapView(next);
      setBounds(null);
      setLive((was) => ({ view: next, key: was.key + 1 }));
      onView(next);
    },
    [onView],
  );

  // Back and Forward (CRX 11e-b): the map follows the view of the popped entry (`popStep`).
  const [popped, setPopped] = useState<string | null>(null);
  useEffect(() => {
    const onPop = () => {
      const next = parseView(window.location.search).mapView;
      setPopped(next ? formatMapView(next) : null);
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  useEffect(() => {
    if (popped === null) return;
    const step = popStep(popped, view, cameraRef.current);
    if (step === "wait") return;
    setPopped(null);
    if (step === "move" && view) command(view);
  }, [popped, view, command]);

  const onBubble = useCallback(
    (id: string) => {
      const b = answer?.bubbles.find((x) => x.id === id);
      if (b) command({ lat: b.lat, lng: b.lng, zoom: Math.min(18, zoomRef.current + 2.5) });
    },
    [answer, command],
  );

  const flyTo = (p: MapPointWire) => {
    if (p.lat === null || p.lng === null) return;
    setRingId(p.id);
    command({ lat: p.lat, lng: p.lng, zoom: Math.max(zoomRef.current, 13) });
  };

  const moreBusy = useRef(false);
  const showUnplaced = async (more = false) => {
    if (unplaced && !more) return setUnplaced(null);
    // One page at a time: a double press sends one read, and a page never lists a record twice.
    if (more && moreBusy.current) return;
    moreBusy.current = true;
    try {
      const res = await io.points({ unplaced: true, offset: more ? (unplaced?.length ?? 0) : 0 }, new AbortController().signal);
      setUnplaced((was) => {
        if (!(more && was)) return res.points;
        const seen = new Set(was.map((p) => p.id));
        return [...was, ...res.points.filter((p) => !seen.has(p.id))];
      });
      setSheetOpen(true);
    } catch {
      setLoad({ state: "failed" });
    } finally {
      moreBusy.current = false;
    }
  };

  const goTo = async () => {
    const wanted = placeAsk(goText);
    setGoNote(null);
    if (!wanted) return;
    setGoBusy(true);
    try {
      const size = { width: box.current?.clientWidth ?? 800, height: boxSize.height };
      if (wanted.kind === "pin") {
        const found = (await io.lookup({ pin: wanted.pin })).place;
        if (found) return command({ lat: found.lat, lng: found.lng, zoom: PLACE_ZOOM });
      } else if (wanted.kind === "state") {
        const b = stateBounds(await io.states(), wanted.name);
        if (b) return command(viewForBounds(b, size));
      } else {
        const city = (await io.lookup({ q: wanted.q })).cities?.[0];
        if (city) return command({ lat: city.lat, lng: city.lng, zoom: PLACE_ZOOM - 1 });
      }
      setGoNote(MAP_WORDS.goToNone(goText.trim()));
    } catch {
      setGoNote(MAP_WORDS.goToNone(goText.trim()));
    } finally {
      setGoBusy(false);
    }
  };

  const heading = regionOn
    ? REGION_WORDS.heading
    : unplaced
    ? unplaced.length < noPlace
      ? MAP_WORDS.showing(unplaced.length, noPlace)
      : MAP_WORDS.noPlace(noPlace)
    : bubbleMode && viewRows && viewRows.length < (answer?.in_view ?? 0)
      ? MAP_WORDS.showing(viewRows.length, answer?.in_view ?? 0)
      : MAP_WORDS.inView(bubbleMode ? (answer?.in_view ?? 0) : inView.length);
  const listPoints = unplaced ?? (bubbleMode ? (viewRows ?? []) : inView);
  const selectable = !unplaced && !bubbleMode && inView.length > 0;
  // Past 20,000 records a view is far past the limit of the bulk edit: zoom in to select.
  const tooMany = bubbleMode || inView.length > MAX_TICKED;
  const viewLoading = bubbleMode && !unplaced && viewRows === null && !viewFailed;
  const viewBroken = bubbleMode && !unplaced && viewFailed;

  const list = (
    <aside aria-label="Records in view" data-testid="map-list" className="flex min-h-0 flex-1 flex-col border-border bg-card">
      <div className={`flex items-center gap-2 border-b border-border px-3 py-2 ${mobile ? "justify-end" : ""}`}>
        <h2 className={`min-w-0 flex-1 truncate text-xs font-semibold text-foreground ${mobile ? "sr-only" : ""}`}>{heading}</h2>
        {unplaced ? (
          <Button size="sm" variant="ghost" onClick={() => setUnplaced(null)}>
            {MAP_WORDS.backToMap}
          </Button>
        ) : onSelect ? (
          <Button
            size="sm"
            variant="secondary"
            disabled={!selectable || tooMany}
            title={tooMany ? MAP_WORDS.tooMany(MAX_TICKED) : undefined}
            onClick={() => onSelect(inView.map((p) => p.id))}
          >
            {MAP_WORDS.selectInView}
          </Button>
        ) : null}
      </div>
      {totals.length > 0 && !unplaced ? (
        <p className="border-b border-border px-3 py-1.5 text-xs text-muted-foreground" data-testid="map-totals">
          {MAP_WORDS.valueInView}: {totals.join(" · ")}
        </p>
      ) : null}
      {tooMany && !unplaced && onSelect ? (
        <p className="border-b border-border px-3 py-1.5 text-xs text-muted-foreground">
          {bubbleMode ? MAP_WORDS.zoomToSelect : MAP_WORDS.tooMany(MAX_TICKED)}
        </p>
      ) : null}
      {pickedInView > 0 && !unplaced ? (
        <p className="border-b border-border px-3 py-1.5 text-xs text-muted-foreground" data-testid="map-picked">
          {MAP_WORDS.selectedInView(pickedInView)}
        </p>
      ) : null}
      <ul className="min-h-0 flex-1 divide-y divide-border overflow-y-auto">
        {listPoints.length === 0 ? (
          <li className="px-3 py-4 text-xs text-muted-foreground">
            {viewLoading ? (
              <Skeleton className="h-4 w-40" />
            ) : bubbleMode && !unplaced ? (
              `${MAP_WORDS.bubbleView(answer?.in_view ?? 0)} ${MAP_WORDS.tooManyNote}`
            ) : (
              MAP_WORDS.nothingInView
            )}
          </li>
        ) : (
          listPoints.map((p) => {
            const look = stage(p.status_id);
            // CRX 11d-d: the dot of the row has the colour of the pin, in each mode.
            const dot = dotOf(shownMode, p, stage);
            return (
              <li key={p.id} className="flex items-center gap-2 px-3 py-2" onPointerEnter={(e) => e.pointerType === "mouse" && !unplaced && setRingId(p.id)} onPointerLeave={() => setRingId(null)}>
                <button
                  type="button"
                  className="cc-control min-w-0 flex-1 rounded-md text-left"
                  onClick={() => (unplaced ? onOpen(p.id) : flyTo(p))}
                  aria-label={unplaced ? `${MAP_WORDS.open}: ${p.name}` : `Show ${p.name} on the map`}
                >
                  <span className="flex items-center gap-1.5">
                    {picked.has(p.id) && !unplaced ? (
                      <Icon name="Check" size={12} className="shrink-0 text-foreground" aria-label="Selected" role="img" />
                    ) : null}
                    {dot ? <span aria-hidden="true" data-testid="map-row-dot" className={`h-1.5 w-1.5 shrink-0 rounded-full ${dot}`} /> : null}
                    {p.precision && isApproximate(p.precision) && !unplaced ? (
                      <Icon name="CircleDashed" size={12} className="shrink-0 text-muted-foreground" aria-label="Approximate place" role="img" />
                    ) : null}
                    <span className="truncate text-xs font-medium text-foreground">{p.name || "Untitled"}</span>
                  </span>
                  <span className="block truncate text-xs text-muted-foreground">
                    {[look?.name, p.owner ? ownerNameOf(p.owner) : "", p.amount != null ? mapMoney(p.amount, p.currency) : ""].filter(Boolean).join(" · ")}
                  </span>
                </button>
                {!unplaced ? (
                  <Button size="icon-xs" variant="ghost" icon="ExternalLink" aria-label={`${MAP_WORDS.open}: ${p.name}`} onClick={() => onOpen(p.id)} />
                ) : null}
              </li>
            );
          })
        )}
        {viewBroken ? (
          <li className="space-y-2 px-3 py-3 text-xs" role="alert" data-testid="map-view-failed">
            <p className="text-foreground">{MAP_WORDS.listFailed}</p>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => {
                // A failed first page reads again. A failed later page reads that page again.
                if (viewRows && viewRows.length > 0) {
                  setViewFailed(false);
                  void moreInView();
                } else setViewRetry((n) => n + 1);
              }}
            >
              {MAP_WORDS.tryAgain}
            </Button>
          </li>
        ) : null}
        {bubbleMode && !unplaced && !viewBroken && viewRows && viewRows.length < (answer?.in_view ?? 0) ? (
          <li className="px-3 py-2">
            <Button size="sm" variant="secondary" onClick={() => void moreInView()} data-testid="map-view-more">
              {MAP_WORDS.showMore}
            </Button>
          </li>
        ) : null}
        {unplaced && unplaced.length < noPlace ? (
          <li className="px-3 py-2">
            <Button size="sm" variant="secondary" onClick={() => void showUnplaced(true)}>
              {MAP_WORDS.showMore}
            </Button>
          </li>
        ) : null}
      </ul>
    </aside>
  );

  const regionList = regionOn && onRegion ? <RegionList load={regions.load} onPick={onRegion} onRetry={regions.retry} mobile={mobile} /> : null;

  // The failed and the empty states draw INSIDE the box. The box stays mounted, so its size is
  // always measured, and the map reads again when the member clears a filter or presses Try again.
  const failed = load.state === "failed";
  const none = answer !== null && answer.total === 0;

  return (
    <div className="relative flex min-h-0 flex-1 flex-col md:flex-row" data-testid="map-layout">
      <div className="relative flex min-h-0 min-w-0 flex-1 flex-col" ref={box}>
        {/* CRX 11f: the legend of the regions sits top left, so the bar moves to the foot. */}
        <div className={`absolute left-2 right-14 z-10 flex-wrap items-center gap-2 ${regionOn ? "bottom-8" : "top-2"} ${failed || none ? "hidden" : "flex"}`}>
          <form
            className="flex items-center gap-1 rounded-lg border border-border bg-card p-1 shadow-sm"
            onSubmit={(e) => {
              e.preventDefault();
              void goTo();
            }}
          >
            <Input
              icon="Search"
              inputSize="sm"
              className={mobile ? "w-32" : "w-56"}
              value={goText}
              onChange={(e) => setGoText(e.target.value)}
              placeholder={MAP_WORDS.goToHint}
              aria-label={MAP_WORDS.goTo}
            />
            <Button type="submit" size="sm" variant="secondary" loading={goBusy} aria-label={MAP_WORDS.goTo}>
              {mobile ? "Go" : MAP_WORDS.goTo}
            </Button>
          </form>
          {onRegion && io.regions ? (
            <div className="rounded-lg border border-border bg-card p-1 shadow-sm">
              <Button size="sm" variant="secondary" icon="Map" selected={byRegion} onClick={() => setByRegion((on) => !on)} data-testid="map-regions-toggle">
                {REGION_WORDS.toggle}
              </Button>
            </div>
          ) : null}
          {noPlace > 0 && !regionOn ? (
            <div className="rounded-lg border border-border bg-card p-1 shadow-sm">
              <Button size="sm" variant="secondary" icon="MapPin" selected={unplaced !== null} onClick={() => void showUnplaced()} data-testid="map-noplace">
                {MAP_WORDS.noPlace(noPlace)}
              </Button>
            </div>
          ) : null}
          {goNote ? (
            <p className="rounded-md bg-card px-2 py-1 text-xs text-muted-foreground" role="status">
              {goNote}
            </p>
          ) : null}
        </div>
        {load.state === "ready" && !none && !bubbleMode && !regionOn && markers.length > 0 ? (
          <div className="absolute bottom-8 left-2 z-10 flex max-w-[14rem] flex-col-reverse gap-1" data-testid="map-legend">
            <div className="self-start rounded-lg border border-border bg-card p-1 shadow-sm">
              <Button size="sm" variant="secondary" aria-expanded={legendOpen} onClick={() => setLegendOpen((o) => !o)}>
                {MAP_WORDS.legend}
              </Button>
            </div>
            {legendOpen ? (
              <div className="space-y-2 rounded-lg border border-border bg-card p-2 shadow-sm">
                {modes.length > 1 ? (
                  <div className="flex flex-wrap items-center gap-1" role="group" aria-label={MAP_WORDS.colorBy}>
                    {modes.map((m) => (
                      <Button key={m} size="sm" variant="secondary" selected={shownMode === m} onClick={() => setMode(m)}>
                        {m === "stage" ? MAP_WORDS.modeStage : m === "owner" ? MAP_WORDS.modeOwner : MAP_WORDS.modeSource}
                      </Button>
                    ))}
                  </div>
                ) : null}
                <ul className="max-h-40 space-y-1 overflow-y-auto text-xs" aria-label={MAP_WORDS.legend}>
                  {legend.items.map((it) => (
                    <li key={it.key} className="flex items-center gap-1.5">
                      <span aria-hidden="true" className={`h-2 w-2 shrink-0 rounded-full ${it.dot}`} />
                      <span className="min-w-0 truncate text-foreground">{it.label}</span>
                    </li>
                  ))}
                  {legend.other > 0 ? <li className="text-muted-foreground">{MAP_WORDS.legendOther(legend.other)}</li> : null}
                </ul>
              </div>
            ) : null}
          </div>
        ) : null}
        {failed ? (
          <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center" role="alert">
            <Icon name="MapPin" size={20} className="text-muted-foreground" />
            <p className="text-sm text-foreground">{MAP_WORDS.failed}</p>
            <Button variant="secondary" size="sm" onClick={() => setRetry((n) => n + 1)}>
              {MAP_WORDS.tryAgain}
            </Button>
          </div>
        ) : none ? (
          <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center" data-testid="map-none">
            <Icon name="MapPin" size={20} className="text-muted-foreground" />
            <p className="text-sm text-foreground">{filtered ? MAP_WORDS.noMatch : MAP_WORDS.noRecords}</p>
            {filtered && onClearFilters ? (
              <Button variant="secondary" size="sm" onClick={onClearFilters}>
                {MAP_WORDS.clearFilters}
              </Button>
            ) : null}
          </div>
        ) : null}
        {load.state === "loading" && !failed ? <Skeleton className="absolute inset-0 z-0 rounded-none" /> : null}
        {load.state === "ready" && !none ? (
          <MapView
            transport={transport}
            tokens={tokens}
            markers={regionOn ? [] : markers}
            bubbles={regionOn ? [] : bubbles}
            regions={
              regionOn
                ? { values: regionView?.values ?? {}, onRegionClick: (key) => { const f = regionFilter(regionView, key); if (f && onRegion) onRegion(f); } }
                : undefined
            }
            onBubbleClick={onBubble}
            cluster={!bubbleMode}
            colorBy={color}
            selectedId={ringId}
            renderCard={(id) => {
              const p = byId.get(id);
              return p ? <PinCard point={p} entity={entity} io={io} stage={stage} onOpen={onOpen} onLogCall={onLogCall} /> : null;
            }}
            view={live.view}
            viewKey={live.key}
            onMoveEnd={onMoveEnd}
            fit={live.view ? "none" : "markers"}
            height={boxSize.height}
            emptyText={MAP_WORDS.empty}
            label={`${entity} map`}
          />
        ) : null}
      </div>
      {mobile && !failed && !none ? (
        // In the flow under the map, so the credit of the map stays in view above it (rule 7).
        <div className={`flex shrink-0 flex-col border-t border-border bg-card ${sheetOpen ? "h-80" : "h-12"}`} data-testid="map-sheet">
          <button
            type="button"
            className="cc-control flex h-12 shrink-0 items-center justify-between px-4 text-xs font-semibold text-foreground"
            aria-expanded={sheetOpen}
            onClick={() => {
              setRingId(null);
              setSheetOpen((o) => !o);
            }}
          >
            <span>{heading}</span>
            <Icon name={sheetOpen ? "ChevronDown" : "ChevronUp"} size={16} />
          </button>
          {sheetOpen ? <div className="flex min-h-0 flex-1 flex-col">{regionOn ? regionList : list}</div> : null}
        </div>
      ) : failed || none ? null : (
        <div className="hidden w-80 shrink-0 flex-col border-l border-border md:flex">{regionOn ? regionList : list}</div>
      )}
    </div>
  );
}
