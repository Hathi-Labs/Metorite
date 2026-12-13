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
import Badge, { type BadgeTone } from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import MapView from "@/components/ui/MapView";
import { Skeleton } from "@/components/ui/Skeleton";
import { fetchTransport, shellTokens } from "@/lib/maps/host";
import type { MapBounds, MapBubble, MapTokens, MapTransport, MapViewState } from "@/lib/maps/types";

import { money } from "../lib/format";
import {
  MAP_WORDS,
  PLACE_ZOOM,
  SELECT_MAX,
  actsOf,
  colorOf,
  isApproximate,
  placeAsk,
  pointsInView,
  precisionWords,
  stateBounds,
  toMarkers,
  totalsByCurrency,
  totalsLines,
  viewForBounds,
  type MapAnswer,
  type MapAsk,
  type PlaceLookup,
  type MapPointWire,
} from "../lib/map";
import { placeLine, placeOf } from "../lib/places";
import type { EntitySlug } from "../lib/types";
import type { MapViewValue } from "../lib/urlState";

/** The reads of the layout. A page passes the gateway, and the test page passes a stub. */
export interface MapIo {
  /** One points read: the filters of the list and the box. */
  points: (ask: MapAsk, signal: AbortSignal) => Promise<MapAnswer>;
  /** The record of a card. */
  record: (id: string) => Promise<Record<string, unknown>>;
  /** `GET /crm/places/lookup`: a PIN gives one `place`, a city text gives `cities`. */
  lookup: (query: { pin?: string; q?: string }) => Promise<PlaceLookup>;
  /** The text of the states boundary file, for "Go to" a state. */
  states: () => Promise<string>;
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
  /** The name of a stage by its id, for the list of the records in view. */
  stageName: (statusId: string | null) => string;
  /** Open the record page over the map. */
  onOpen: (id: string) => void;
  /** "Select in view" for the bulk edit. Absent when the member may not bulk edit. */
  onSelect?: (ids: string[]) => void;
  /** True on a phone (390 px): the list becomes a sheet over the map. */
  mobile?: boolean;
  /** Provided by a test page. A page uses the defaults. */
  transport?: MapTransport;
  tokens?: MapTokens;
  /** The height in px of the map. The default fills the canvas. */
  height?: number;
}

type Load = { state: "loading" } | { state: "failed" } | { state: "ready"; answer: MapAnswer };

const KIND_TONE: Record<string, BadgeTone> = { won: "success", lost: "destructive", open: "info" };

/** The card of one pin. It reads the record, and shows the fields of the list (rule 3). */
function PinCard({
  point,
  entity,
  io,
  stageName,
  onOpen,
}: {
  point: MapPointWire;
  entity: EntitySlug;
  io: MapIo;
  stageName: (id: string | null) => string;
  onOpen: (id: string) => void;
}) {
  const [record, setRecord] = useState<Record<string, unknown> | null>(null);
  useEffect(() => {
    let alive = true;
    io.record(point.id).then((r) => alive && setRecord(r), () => alive && setRecord({}));
    return () => {
      alive = false;
    };
  }, [io, point.id]);
  const place = placeOf(record);
  const acts = actsOf(record);
  const stage = (record?.status_name as string | undefined) || stageName(point.status_id);
  const value = point.amount !== null && point.amount !== undefined ? money(point.amount, point.currency || "INR") : "";
  const approx = isApproximate(point.precision);
  return (
    <div className="w-72 space-y-1.5 pr-6" data-testid="map-card">
      <p className="text-sm font-semibold text-foreground">{point.name || "Untitled"}</p>
      {stage && point.kind ? (
        <Badge tone={KIND_TONE[point.kind] ?? "neutral"} size="xs">
          {stage}
        </Badge>
      ) : null}
      <dl className="space-y-0.5 text-xs">
        {point.owner ? <Row k="Owner" v={point.owner} /> : null}
        {value ? <Row k="Value" v={value} /> : null}
        <Row k="Place" v={placeLine(place) || (record ? "—" : "…")} />
      </dl>
      {approx ? (
        <p className="text-xs text-muted-foreground" data-testid="map-approx">
          {precisionWords(point.precision)}.
        </p>
      ) : null}
      <div className="flex flex-wrap items-center gap-1 pt-1">
        <Button size="sm" variant="primary" onClick={() => onOpen(point.id)}>
          {MAP_WORDS.open}
        </Button>
        {acts.call ? (
          <a className="cc-control inline-flex" href={`tel:${acts.call}`} aria-label={`${MAP_WORDS.call} ${point.name}`}>
            <Button size="sm" variant="secondary" icon="Phone" tabIndex={-1}>
              {MAP_WORDS.call}
            </Button>
          </a>
        ) : null}
        {acts.email ? (
          <a className="cc-control inline-flex" href={`mailto:${acts.email}`} aria-label={`${MAP_WORDS.email} ${point.name}`}>
            <Button size="sm" variant="secondary" icon="Mail" tabIndex={-1}>
              {MAP_WORDS.email}
            </Button>
          </a>
        ) : null}
      </div>
      <span className="sr-only">{entity}</span>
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
  stageName,
  onOpen,
  onSelect,
  mobile = false,
  transport = fetchTransport,
  tokens = shellTokens,
  height,
}: MapLayoutProps) {
  const [load, setLoad] = useState<Load>({ state: "loading" });
  const [retry, setRetry] = useState(0);
  const [bounds, setBounds] = useState<MapBounds | null>(null);
  const [zoom, setZoom] = useState<number>(view?.zoom ?? 3);
  /** The view the map shows. A command sets it with a new key (`MapView` `viewKey`). */
  const [live, setLive] = useState<{ view: MapViewState | undefined; key: number }>({ view: view ?? undefined, key: 0 });
  const [ringId, setRingId] = useState<string | null>(null);
  const [unplaced, setUnplaced] = useState<MapPointWire[] | null>(null);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [goText, setGoText] = useState("");
  const [goNote, setGoNote] = useState<string | null>(null);
  const [goBusy, setGoBusy] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const [boxHeight, setBoxHeight] = useState(height ?? 520);
  const boundsRef = useRef<MapBounds | null>(null);
  const zoomRef = useRef(zoom);
  zoomRef.current = zoom;

  // The map fills the canvas under the bar. The part takes a height in px (160 to 960).
  useEffect(() => {
    if (height !== undefined) return setBoxHeight(height);
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const measure = () => setBoxHeight(Math.max(160, Math.min(960, Math.round(el.clientHeight))));
    const obs = new ResizeObserver(measure);
    obs.observe(el);
    measure();
    return () => obs.disconnect();
  }, [height]);

  // The points read. A new filter reads again. In bubble mode the box and the zoom go with it.
  const ask = useCallback(
    (scoped: boolean): MapAsk => (scoped ? { bbox: boundsRef.current, zoom: zoomRef.current } : { zoom: zoomRef.current }),
    [],
  );
  const full = load.state === "ready" ? load.answer.with_point > load.answer.limit : false;
  const fullRef = useRef(full);
  fullRef.current = full;

  useEffect(() => {
    const controller = new AbortController();
    setLoad((was) => (was.state === "ready" ? was : { state: "loading" }));
    setUnplaced(null);
    io.points(ask(fullRef.current), controller.signal).then(
      (answer) => !controller.signal.aborted && setLoad({ state: "ready", answer }),
      () => !controller.signal.aborted && setLoad({ state: "failed" }),
    );
    return () => controller.abort();
  }, [io, filters, retry, ask]);

  // Past the limit the answer holds the view only, so a move reads again.
  const moveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const onMoveEnd = useCallback(
    ({ view: next, bounds: b }: { view: MapViewState; bounds: MapBounds }) => {
      boundsRef.current = b;
      setBounds(b);
      setZoom(next.zoom);
      onView({ lat: next.lat, lng: next.lng, zoom: next.zoom });
      if (!fullRef.current) return;
      if (moveTimer.current) clearTimeout(moveTimer.current);
      moveTimer.current = setTimeout(() => {
        const controller = new AbortController();
        io.points({ bbox: b, zoom: next.zoom }, controller.signal).then(
          (answer) => setLoad({ state: "ready", answer }),
          () => undefined,
        );
      }, 250);
    },
    [io, onView],
  );
  useEffect(() => () => void (moveTimer.current && clearTimeout(moveTimer.current)), []);

  const answer = load.state === "ready" ? load.answer : null;
  const points = useMemo(() => (answer?.mode === "points" ? answer.points : []), [answer]);
  const bubbleMode = answer?.mode === "bubbles";
  const markers = useMemo(() => toMarkers(points), [points]);
  const bubbles: MapBubble[] = useMemo(
    () => (answer?.mode === "bubbles" ? answer.bubbles.map((b) => ({ id: b.id, lat: b.lat, lng: b.lng, count: b.count })) : []),
    [answer],
  );
  const inView = useMemo(() => pointsInView(points, bounds), [points, bounds]);
  const totals = useMemo(() => (entity === "deals" ? totalsLines(totalsByCurrency(inView)) : []), [entity, inView]);
  const noPlace = answer?.no_place ?? 0;
  const color = colorOf(entity);
  const byId = useMemo(() => new Map(points.map((p) => [p.id, p])), [points]);

  const command = useCallback(
    (next: MapViewState) => {
      setLive((was) => ({ view: next, key: was.key + 1 }));
      onView(next);
    },
    [onView],
  );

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

  const showUnplaced = async () => {
    if (unplaced) return setUnplaced(null);
    try {
      const res = await io.points({ unplaced: true }, new AbortController().signal);
      setUnplaced(res.points);
      setSheetOpen(true);
    } catch {
      setLoad({ state: "failed" });
    }
  };

  const goTo = async () => {
    const wanted = placeAsk(goText);
    setGoNote(null);
    if (!wanted) return;
    setGoBusy(true);
    try {
      const size = { width: box.current?.clientWidth ?? 800, height: boxHeight };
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

  const heading = unplaced
    ? MAP_WORDS.noPlace(noPlace)
    : MAP_WORDS.inView(bubbleMode ? (answer?.in_view ?? 0) : inView.length);
  const listPoints = unplaced ?? inView;
  const selectable = !unplaced && !bubbleMode && inView.length > 0;
  const tooMany = inView.length > SELECT_MAX;

  const list = (
    <aside
      aria-label="Records in view"
      data-testid="map-list"
      className="flex min-h-0 flex-col border-border bg-card"
    >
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
            title={tooMany ? MAP_WORDS.tooMany(SELECT_MAX) : undefined}
            onClick={() => onSelect(inView.map((p) => p.id))}
          >
            {MAP_WORDS.selectInView}
          </Button>
        ) : null}
      </div>
      {totals.length > 0 && !unplaced ? (
        <p className="border-b border-border px-3 py-1.5 text-xs text-muted-foreground" data-testid="map-totals">
          {totals.join(" · ")}
        </p>
      ) : null}
      {tooMany && !unplaced && onSelect ? <p className="px-3 py-1.5 text-xs text-muted-foreground">{MAP_WORDS.tooMany(SELECT_MAX)}</p> : null}
      <ul className="min-h-0 flex-1 divide-y divide-border overflow-y-auto">
        {listPoints.length === 0 ? (
          <li className="px-3 py-4 text-xs text-muted-foreground">
            {bubbleMode && !unplaced ? `${MAP_WORDS.bubbleView(answer?.in_view ?? 0)} ${MAP_WORDS.tooManyNote}` : MAP_WORDS.nothingInView}
          </li>
        ) : (
          listPoints.map((p) => (
            <li key={p.id} className="flex items-center gap-2 px-3 py-2" onMouseEnter={() => !unplaced && setRingId(p.id)} onMouseLeave={() => setRingId(null)}>
              <button
                type="button"
                className="cc-control min-w-0 flex-1 rounded-md text-left"
                onClick={() => (unplaced ? onOpen(p.id) : flyTo(p))}
                aria-label={unplaced ? `${MAP_WORDS.open}: ${p.name}` : `Show ${p.name} on the map`}
              >
                <span className="flex items-center gap-1.5">
                  {p.precision && isApproximate(p.precision) && !unplaced ? (
                    <Icon name="CircleDashed" size={12} className="shrink-0 text-muted-foreground" aria-label="Approximate place" role="img" />
                  ) : null}
                  <span className="truncate text-xs font-medium text-foreground">{p.name || "Untitled"}</span>
                </span>
                <span className="block truncate text-[11px] text-muted-foreground">
                  {[stageName(p.status_id), p.owner, p.amount != null ? money(p.amount, p.currency || "INR") : ""].filter(Boolean).join(" · ")}
                </span>
              </button>
              {!unplaced ? (
                <Button size="icon-xs" variant="ghost" icon="ExternalLink" aria-label={`${MAP_WORDS.open}: ${p.name}`} onClick={() => onOpen(p.id)} />
              ) : null}
            </li>
          ))
        )}
      </ul>
    </aside>
  );

  if (load.state === "failed") {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center" role="alert">
        <Icon name="MapPin" size={20} className="text-muted-foreground" />
        <p className="text-sm text-foreground">{MAP_WORDS.failed}</p>
        <Button variant="secondary" size="sm" onClick={() => setRetry((n) => n + 1)}>
          {MAP_WORDS.tryAgain}
        </Button>
      </div>
    );
  }

  return (
    <div className="relative flex min-h-0 flex-1 flex-col md:flex-row" data-testid="map-layout">
      <div className="relative flex min-h-0 min-w-0 flex-1 flex-col" ref={box}>
        <div className="absolute left-2 right-14 top-2 z-10 flex flex-wrap items-center gap-2">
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
              className={mobile ? "w-36" : "w-56"}
              value={goText}
              onChange={(e) => setGoText(e.target.value)}
              placeholder={MAP_WORDS.goToHint}
              aria-label={MAP_WORDS.goTo}
            />
            <Button type="submit" size="sm" variant="secondary" loading={goBusy} aria-label={MAP_WORDS.goTo}>
              {mobile ? "Go" : MAP_WORDS.goTo}
            </Button>
          </form>
          {noPlace > 0 ? (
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
        {load.state === "loading" ? <Skeleton className="absolute inset-0 z-0 rounded-none" /> : null}
        {load.state === "ready" ? (
          <MapView
            transport={transport}
            tokens={tokens}
            markers={markers}
            bubbles={bubbles}
            onBubbleClick={onBubble}
            cluster={!bubbleMode}
            colorBy={color}
            selectedId={ringId}
            renderCard={(id) => {
              const p = byId.get(id);
              return p ? <PinCard point={p} entity={entity} io={io} stageName={stageName} onOpen={onOpen} /> : null;
            }}
            view={live.view}
            viewKey={live.key}
            onMoveEnd={onMoveEnd}
            fit={live.view ? "none" : "markers"}
            height={boxHeight}
            emptyText={MAP_WORDS.empty}
            label={`${entity} map`}
          />
        ) : null}
      </div>
      {mobile ? (
        <div
          className={`absolute inset-x-0 bottom-0 z-20 flex flex-col rounded-t-xl border-t border-border bg-card shadow-lg ${sheetOpen ? "h-[60%]" : "h-12"}`}
          data-testid="map-sheet"
        >
          <button
            type="button"
            className="cc-control flex h-12 shrink-0 items-center justify-between px-4 text-xs font-semibold text-foreground"
            aria-expanded={sheetOpen}
            onClick={() => setSheetOpen((o) => !o)}
          >
            <span>{heading}</span>
            <Icon name={sheetOpen ? "ChevronDown" : "ChevronUp"} size={16} />
          </button>
          {sheetOpen ? <div className="flex min-h-0 flex-1 flex-col">{list}</div> : null}
        </div>
      ) : (
        <div className="hidden w-80 shrink-0 flex-col border-l border-border md:flex">{list}</div>
      )}
    </div>
  );
}
