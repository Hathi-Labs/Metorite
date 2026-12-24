/**
 * The page of the map part in the browser tests (STU-MAPS 11c, task 6242).
 *
 * `e2e/maps/mapHarness.ts` bundles this file with esbuild and serves it at `http://maps.test/`,
 * with the tiles of the fixture street map file and the boundary files of the gateway. The page
 * reads its case from the address (`?case=points&mode=light`). It is a test page, not a screen of
 * the app: 11c ships the part, and CRX 11d builds the first screen with it.
 *
 * `echo` picks how the page keeps the view, so a test can hold each form of the contract of `view`:
 * `each` (the default) echoes each report as it is, `rounded` echoes each report rounded as an
 * address rounds it, `moveend` echoes the end of each move only, and `none` echoes nothing.
 * `window.__setView` sets the view. `window.__goTo` sets it with a new `viewKey`.
 *
 * Every company, person and number here is made up.
 */
import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";

import MapLayout, { type MapIo, type StageLook } from "@/app/crm/components/MapLayout";
import { cellDegreesFor } from "@/app/crm/lib/map";
import { resolveHue, statusAccent } from "@/lib/statusAccent";
import type { MapAnswer, MapAsk, MapBubbleWire, MapPointWire } from "@/app/crm/lib/map";
import { inBounds } from "@/app/crm/lib/map";
import { MapToolCard } from "@/components/maps/MapToolCard";
import MapView from "@/components/ui/MapView";
import { MAP_CARD_SLOT_PX, mapCardOf } from "@/lib/maps/card";
import Button from "@/components/ui/Button";
import { encodeLine } from "@/lib/maps/geo";
import { fetchTransport, shellTokens } from "@/lib/maps/host";
import type { MapMarker, MapViewState } from "@/lib/maps/types";

type LogEntry = { kind: string; data: unknown };
declare global {
  interface Window {
    __maps: unknown[];
    __log: LogEntry[];
    __setView: (v: MapViewState) => void;
    __goTo: (v: MapViewState) => void;
  }
}
window.__maps = [];
window.__log = [];
const log = (kind: string, data: unknown) => window.__log.push({ kind, data });

const params = new URLSearchParams(window.location.search);
const CASE = params.get("case") ?? "points";
if (params.get("mode") === "light") document.documentElement.classList.add("light");
/** The card of the prototype: name, place, stage, owner, value, phone, email and an act. */
const TALL_CARD = params.get("card") === "tall";
const ECHO = params.get("echo") ?? "each";
/** A view as an address holds it: 4 decimals of a degree, 2 of a zoom. */
const rounded = (v: MapViewState): MapViewState => ({
  lat: Math.round(v.lat * 1e4) / 1e4,
  lng: Math.round(v.lng * 1e4) / 1e4,
  zoom: Math.round(v.zoom * 100) / 100,
});

/** Keep each map that MapLibre makes, so a test can read its features. Test code only. */
async function watchMaps(): Promise<void> {
  const ml = await import("maplibre-gl");
  const proto = ml.Map.prototype as unknown as { on: (...a: unknown[]) => unknown };
  const on = proto.on;
  proto.on = function (this: unknown, ...args: unknown[]) {
    if (!window.__maps.includes(this)) window.__maps.push(this);
    return on.apply(this, args);
  };
}

// The cities of the approved look, with a made-up number of deals in each.
const CITIES: [string, number, number, string, number][] = [
  ["Mumbai", 19.08, 72.88, "MH", 70], ["Pune", 18.52, 73.86, "MH", 80], ["Nagpur", 21.15, 79.09, "MH", 12],
  ["Bengaluru", 12.97, 77.59, "KA", 95], ["Mysuru", 12.3, 76.64, "KA", 12], ["Chennai", 13.08, 80.27, "TN", 55],
  ["Coimbatore", 11.02, 76.96, "TN", 24], ["Hyderabad", 17.39, 78.49, "TS", 50], ["Delhi", 28.61, 77.21, "DL", 48],
  ["Gurugram", 28.46, 77.03, "HR", 30], ["Lucknow", 26.85, 80.95, "UP", 10], ["Ahmedabad", 23.02, 72.57, "GJ", 40],
  ["Surat", 21.17, 72.83, "GJ", 18], ["Kolkata", 22.57, 88.36, "WB", 26], ["Kochi", 9.93, 76.27, "KL", 18],
  ["Jaipur", 26.91, 75.79, "RJ", 16], ["Indore", 22.72, 75.86, "MP", 14], ["Guwahati", 26.14, 91.74, "AS", 6],
  ["Bhubaneswar", 20.3, 85.82, "OD", 7], ["Dubai", 25.2, 55.27, "", 22], ["Singapore", 1.35, 103.82, "", 12],
];
const NAMES_A = ["Kite", "Banyan", "Saffron", "Indigo", "Monsoon", "Peacock", "Lotus", "Teak", "Coral", "Jade"];
const NAMES_B = ["Interiors", "Labs", "Foods", "Textiles", "Motors", "Clinics", "Studios", "Robotics"];
const OWNERS = ["Asha", "Ravi", "Meera", "Dev"];

let seed = 7;
const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const pick = <T,>(a: T[]) => a[Math.floor(rnd() * a.length)];

const RECORDS: (MapMarker & { city: string; state: string })[] = [];
for (const [city, lat, lng, state, n] of CITIES) {
  for (let i = 0; i < n; i++) {
    const r = rnd();
    RECORDS.push({
      id: `d${RECORDS.length + 1}`,
      lat: lat + (rnd() - 0.5) * 0.18,
      lng: lng + (rnd() - 0.5) * 0.18,
      label: `${pick(NAMES_A)} ${pick(NAMES_B)}`,
      props: { stage: r < 0.55 ? "open" : r < 0.78 ? "won" : "lost", owner: pick(OWNERS), value: Math.round(1 + rnd() * 25) },
      city,
      state,
    });
  }
}

const byState: Record<string, number> = {};
for (const r of RECORDS) if (r.state) byState[`IN-${r.state}`] = (byState[`IN-${r.state}`] ?? 0) + 1;
byState.AE = 22;
byState.SG = 12;

function Card({ id }: { id: string }) {
  const r = RECORDS.find((x) => x.id === id);
  if (!r) return null;
  return (
    <div className="space-y-1 pr-6">
      <p className="text-sm font-semibold text-foreground">{r.label}</p>
      <p className="text-xs text-muted-foreground">{r.city}</p>
      <p className="text-xs text-foreground">Stage: {String(r.props?.stage)}</p>
      {TALL_CARD && (
        <>
          <p className="text-xs text-foreground">Owner: {String(r.props?.owner)}</p>
          <p className="text-xs text-foreground">Value: {String(r.props?.value)} L</p>
          <p className="text-xs text-foreground">Phone: +91 98000 10151</p>
          <p className="text-xs text-foreground">Email: sales@example.com</p>
        </>
      )}
      <div className="pt-1">
        <Button size="sm" variant="primary">
          Open the deal
        </Button>
      </div>
    </div>
  );
}

const ROUTE: [number, number][] = [[77.59, 12.97], [77.2, 12.8], [76.95, 12.55], [76.64, 12.3]];

function Harness() {
  const [view, setView] = useState<MapViewState>(
    CASE === "single"
      ? { lat: 12.97, lng: 77.59, zoom: 11 }
      : CASE === "kashmir"
        ? { lat: 34.5, lng: 75.0, zoom: 4.6 }
        : CASE === "route"
          ? { lat: 12.65, lng: 77.1, zoom: 8 }
          : CASE === "dubai"
            ? { lat: 25.2, lng: 55.27, zoom: 11 }
            : CASE === "mumbai"
              ? { lat: 19.07, lng: 72.87, zoom: Number(params.get("zoom") ?? 11) }
              : { lat: 21.5, lng: 78.9, zoom: 3.7 },
  );
  const [viewKey, setViewKey] = useState(0);
  const [withRegions, setWithRegions] = useState(false);
  useEffect(() => {
    window.__setView = setView;
    window.__goTo = (v) => {
      setView(v);
      setViewKey((k) => k + 1);
    };
  }, []);
  const [shown, setShown] = useState(CASE !== "lazy");
  const city = (name: string, n: number) => RECORDS.filter((r) => r.city === name).slice(0, n);
  const markers =
    CASE === "empty" || CASE === "regions" || CASE === "kashmir" || CASE === "route"
      ? []
      : CASE === "single" || CASE === "fit"
        ? city("Bengaluru", 15)
        : CASE === "dubai"
          ? city("Dubai", 22)
          : CASE === "mumbai"
            ? city("Mumbai", 70)
            : RECORDS;
  if (!shown) {
    return (
      <Button onClick={() => void watchMaps().then(() => setShown(true))}>Show the map</Button>
    );
  }
  if (CASE === "fit") {
    // A failure past ready: the regions load the countries file after the map is ready.
    return (
      <div className="space-y-2">
        <Button onClick={() => setWithRegions(true)}>Add regions</Button>
        <MapView
          transport={fetchTransport}
          tokens={shellTokens}
          markers={markers}
          cluster={false}
          regions={withRegions ? { values: byState } : undefined}
          onMoveEnd={(e) => log("moveend", e)}
          height={480}
          label="Deals on the map"
        />
      </div>
    );
  }
  return (
    <MapView
      transport={fetchTransport}
      tokens={shellTokens}
      markers={markers}
      cluster={CASE !== "single" && CASE !== "dubai"}
      colorBy={{ key: "stage", scale: "status" }}
      renderCard={(id) => <Card id={id} />}
      onMarkerClick={(id) => log("marker", id)}
      onMapClick={(p) => log("mapclick", p)}
      routes={CASE === "route" ? [{ id: "r1", line: encodeLine(ROUTE) }] : undefined}
      regions={CASE === "regions" ? { values: byState, onRegionClick: (k) => log("region", k) } : undefined}
      view={view}
      viewKey={viewKey}
      onViewChange={(v) => {
        log("view", v);
        if (ECHO === "each") setView(v);
        if (ECHO === "rounded") setView(rounded(v));
      }}
      onMoveEnd={(e) => {
        log("moveend", e);
        if (ECHO === "moveend") setView(e.view);
      }}
      fit="none"
      still={params.get("still") === "1"}
      height={Number(params.get("height") ?? 560)}
      emptyText="No record has a place yet."
      label="Deals on the map"
    />
  );
}

/**
 * The Map layout of CRX 11d (`?case=layout`), with the made-up deals above and a stub of the reads
 * of the gateway. `bubbles=1` lowers the limit to 100 so the stub answers bubbles, as the gateway
 * does past 20,000 points. `mobile=1` draws the sheet of a phone.
 */
const WIRE: MapPointWire[] = RECORDS.map((r, i) => ({
  id: r.id,
  name: r.label ?? r.id,
  lat: r.lat,
  lng: r.lng,
  precision: i % 7 === 3 ? "city" : "pin",
  kind: String(r.props?.stage),
  status_id: String(r.props?.stage),
  owner: `${r.props?.owner}@example.test`,
  // CRX 11d-d: the fixed place of the owner in the member order, as the gateway gives it.
  owner_rank: OWNERS.indexOf(String(r.props?.owner)),
  amount: Number(r.props?.value) * 100000,
  currency: i % 9 === 4 ? "USD" : "INR",
  from: "company",
  company_id: `co${i}`,
  contact_id: `ct${i}`,
}));
/** A deal has no phone and no email, as `DealModel` has none. Its contact has them, and a third of the contacts have none, so the company phone answers. */
const hasContactPhone = (id: string) => Number(id.replace(/\D/g, "")) % 3 !== 0;
const look = (stageType: string): StageLook => {
  const a = statusAccent({ stageType, name: stageType });
  return { name: stageType.replace(/^./, (c) => c.toUpperCase()), dot: a.dot, chip: a.chip, hue: resolveHue({ stageType, name: stageType }) };
};
const LIMIT = params.get("bubbles") ? 100 : 20000;
const NO_PAGES = params.get("nopage") === "1";
const NO_PLACE = NO_PAGES ? 30 : 14;
const NO_PAGE = NO_PAGES ? 10 : 14;
const countAnswer = (inView: number): Omit<MapAnswer, "mode" | "points" | "bubbles"> => ({
  entity: "deals",
  limit: LIMIT,
  total: WIRE.length + NO_PLACE,
  with_point: WIRE.length,
  no_place: NO_PLACE,
  in_view: inView,
});
const EMPTY = params.get("empty") === "1";
/** `fail=1`: the first read fails (then Try again works). `slow=1`: the first read answers late, with one record named STALE. */
const FAIL_FIRST = params.get("fail") === "1";
const SLOW_FIRST = params.get("slow") === "1";
/** `emptyFirst=1`: the first read finds no record (a filter that matches none), then the next ones find them. */
const EMPTY_FIRST = params.get("emptyFirst") === "1";
const asks: MapAsk[] = [];
(window as unknown as { __asks: MapAsk[] }).__asks = asks;
let pointReads = 0;
(window as unknown as { __reads: () => number }).__reads = () => pointReads;
const stubIo: MapIo = {
  points: async (ask: MapAsk) => {
    pointReads++;
    asks.push(ask);
    if (FAIL_FIRST && pointReads === 1) throw new Error("the first read fails");
    if (EMPTY_FIRST && pointReads === 1) return { ...countAnswer(0), total: 0, with_point: 0, no_place: 0, mode: "points", points: [], bubbles: [] };
    if (SLOW_FIRST && pointReads === 1) {
      await new Promise((r) => setTimeout(r, 1800));
      return { ...countAnswer(1), mode: "points", points: [{ ...WIRE[0], id: "stale", name: "STALE" }], bubbles: [] };
    }
    if (EMPTY) return { ...countAnswer(0), total: 0, with_point: 0, no_place: 0, mode: "points", points: [], bubbles: [] };
    if (ask.unplaced) {
      if (NO_PAGES) await new Promise((r) => setTimeout(r, 400));
      const all = Array.from({ length: NO_PLACE }, (_, i) => ({ ...WIRE[i], id: `n${i}`, lat: null, lng: null, precision: null }));
      const rows = all.slice(ask.offset ?? 0, (ask.offset ?? 0) + NO_PAGE);
      return { ...countAnswer(0), mode: "unplaced", points: rows, bubbles: [] };
    }
    const seen = ask.bbox ? WIRE.filter((p) => inBounds(p.lat!, p.lng!, ask.bbox!)) : WIRE;
    if (ask.inview) {
      // `failview=1`: each list read fails until the page sets `__viewOk` (the answer is read again on each move).
      if (params.get("failview") === "1" && !(window as unknown as { __viewOk?: boolean }).__viewOk) throw new Error("the list read fails");
      // The records of the box, a page of 40 at a time, in the order of the gateway (name, id).
      const ordered = [...seen].sort((x, y) => x.name.localeCompare(y.name) || x.id.localeCompare(y.id));
      const at = ask.offset ?? 0;
      return { ...countAnswer(seen.length), mode: "inview", points: ordered.slice(at, at + 40), bubbles: [] };
    }
    if (seen.length <= LIMIT) return { ...countAnswer(seen.length), mode: "points", points: seen, bubbles: [] };
    const cell = cellDegreesFor(ask.zoom ?? 3);
    const cells = new Map<string, MapBubbleWire & { sl: number; sg: number }>();
    for (const p of seen) {
      const key = `${Math.floor(p.lng! / cell)}:${Math.floor(p.lat! / cell)}`;
      const c = cells.get(key) ?? { id: `b${key}`, lat: 0, lng: 0, count: 0, totals: {}, sl: 0, sg: 0 };
      c.count++;
      c.sl += p.lat!;
      c.sg += p.lng!;
      cells.set(key, c);
    }
    const bubbles = [...cells.values()].map(({ sl, sg, ...b }) => ({ ...b, lat: sl / b.count, lng: sg / b.count }));
    return { ...countAnswer(seen.length), mode: "bubbles", points: [], bubbles };
  },
  record: async (entity, id) => {
    if (entity === "contacts") {
      return hasContactPhone(id) ? { id, phone: "+91 98000 10151", email: "contact@example.test" } : { id };
    }
    if (entity === "organizations") {
      const approx = Number(id.replace(/\D/g, "")) % 7 === 3;
      return {
        id,
        phone: "+91 20 5550 0100",
        place: { city: "Pune", state_name: "Maharashtra", country_code: "IN", pin: approx ? null : "411001" },
      };
    }
    // The real shape of a deal: no phone, no email, and the place of its company.
    const approx = Number(id.replace(/\D/g, "")) % 7 === 3;
    return {
      id,
      name: WIRE.find((p) => p.id === id)?.name,
      place: { city: "Pune", state_name: "Maharashtra", country_code: "IN", pin: approx ? null : "411001" },
    };
  },
  lookup: async (q) =>
    q.pin
      ? { place: { lat: 18.52, lng: 73.86 } }
      : { cities: CITIES.filter((c) => c[0].toLowerCase().startsWith((q.q ?? "").toLowerCase())).map((c) => ({ name: c[0], state_name: c[3], country_code: "IN", lat: c[1], lng: c[2] })) },
  states: async () => new TextDecoder().decode((await fetchTransport({ kind: "boundary", name: "india-states" }, new AbortController().signal)) ?? new ArrayBuffer(0)),
};

function LayoutHarness() {
  const [view, setView] = useState<MapViewState | null>(
    params.get("mv")?.includes(",")
      ? (() => {
          const [lat, lng, zoom] = params.get("mv")!.split(",").map(Number);
          return { lat, lng, zoom };
        })()
      : params.get("mv")
        ? { lat: 19.07, lng: 72.87, zoom: 9 }
        : null,
  );
  const [picked, setPicked] = useState<string[]>([]);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    (window as unknown as { __reload: () => void }).__reload = () => setReload((n) => n + 1);
  }, []);
  useEffect(() => {
    (window as unknown as { __picked: string[] }).__picked = picked;
  }, [picked]);
  return (
    <div style={{ height: Number(params.get("height") ?? 640), display: "flex", flexDirection: "column", position: "relative" }}>
      <MapLayout
        entity="deals"
        filters=""
        view={view}
        onView={(v) => {
          log("view", v);
          setView(v);
        }}
        io={stubIo}
        stage={(id) => (id ? look(id) : null)}
        reload={reload}
        filtered={params.get("filtered") === "1"}
        onClearFilters={() => {
          log("clear", 1);
          setReload((n) => n + 1);
        }}
        onOpen={(id) => log("open", id)}
        onSelect={(ids) => {
          log("select", ids.length);
          setPicked(ids);
        }}
        selectedIds={picked}
        onLogCall={(id) => log("logcall", id)}
        mobile={params.get("mobile") === "1"}
      />
    </div>
  );
}

/**
 * The map card of the chat (STU-MAPS MAPS-1b-i): the value of a stubbed `map_card` event, as the
 * tool `show_map` puts it on the stream. `kind=points` draws three pins of the member's words on
 * the street map. `kind=crm` draws three CRM companies, one of them approximate. `kind=states`
 * draws sales by state on the outline map. Fix round 2: `kind=delhi` fills one small state,
 * `kind=europe` fills France and Germany, `kind=rates` fills values under 1, and `kind=leftout`
 * carries two names that the tool left out. MAPS-1b-ii: `kind=kerala` fills the 14 districts of Kerala,
 * and `kind=goa` the two of Goa.
 */
const CARD_KIND = params.get("kind") ?? "points";
const CARD_VALUES: Record<string, unknown> = {
  points: {
    id: "card-points", title: "Our depots", basemap: "street", entity: "", not_on_map: 0, regions: {},
    markers: [
      { id: "m1", lat: 12.97, lng: 77.59, label: "Bengaluru depot" },
      { id: "m2", lat: 13.08, lng: 80.27, label: "Chennai depot" },
      { id: "m3", lat: 17.39, lng: 78.49, label: "Hyderabad depot" },
    ],
  },
  crm: {
    id: "card-crm", title: "Customers", basemap: "street", entity: "organizations", not_on_map: 2, regions: {},
    markers: [
      { id: "a", lat: 12.97, lng: 77.59, label: "Kaveri Foods", approximate: false, props: { kind: "", owner: "asha@example.test" } },
      { id: "b", lat: 18.52, lng: 73.86, label: "Shree Mills", approximate: true, props: { kind: "", owner: "ravi@example.test" } },
      { id: "c", lat: 19.08, lng: 72.88, label: "Lotus Textiles", approximate: false, props: { kind: "", owner: "meera@example.test" } },
    ],
  },
  // Depots from the west to the east: the fit is as wide as the card, so a narrower card must fit
  // again (fix round 2, P2-5).
  wide: {
    id: "card-wide", title: "Our depots", basemap: "street", entity: "", not_on_map: 0, regions: {},
    markers: [
      { id: "w1", lat: 19.08, lng: 72.88, label: "Mumbai depot" },
      { id: "w2", lat: 21.15, lng: 79.09, label: "Nagpur depot" },
      { id: "w3", lat: 22.57, lng: 88.36, label: "Kolkata depot" },
    ],
  },
  // Six states of the south and the west (fix round 1): the card fits them, not all of India.
  states: {
    id: "card-states", title: "Sales by state", basemap: "outline", entity: "", not_on_map: 0, markers: [],
    regions: { "IN-KA": 120, "IN-MH": 80, "IN-TN": 55, "IN-TS": 40, "IN-GA": 30, "IN-KL": 12 },
    region_names: { "IN-KA": "Karnataka", "IN-MH": "Maharashtra", "IN-TN": "Tamil Nadu", "IN-TS": "Telangana", "IN-GA": "Goa", "IN-KL": "Kerala" },
  },
  // States from the north to the south: India does not fit a card at the zoom of the states.
  india: {
    id: "card-india", title: "Sales by state", basemap: "outline", entity: "", not_on_map: 0, markers: [],
    regions: { "IN-JK": 20, "IN-DL": 30, "IN-TN": 55, "IN-KL": 12 },
  },
  // One small state: the fit stops under the zoom where each fill stops (P1-2).
  delhi: {
    id: "card-delhi", title: "Sales in Delhi", basemap: "outline", entity: "", not_on_map: 0, markers: [],
    regions: { "IN-DL": 120 }, region_names: { "IN-DL": "Delhi" },
  },
  // Two countries with land past their main land: French Guiana, the islands of Germany (P2-2).
  europe: {
    id: "card-europe", title: "Sales by country", basemap: "outline", entity: "", not_on_map: 0, markers: [],
    regions: { FR: 90, DE: 140 }, region_names: { FR: "France", DE: "Germany" },
  },
  // The 14 districts of Kerala (MAPS-1b-ii).
  kerala: {
    id: "card-kerala", title: "Sales by district in Kerala", basemap: "outline", entity: "", not_on_map: 0, markers: [],
    regions: {
      "IN-KL-595": 120, "IN-KL-601": 96, "IN-KL-591": 74, "IN-KL-594": 62, "IN-KL-592": 55, "IN-KL-600": 41, "IN-KL-593": 33,
      "IN-KL-598": 28, "IN-KL-597": 24, "IN-KL-589": 19, "IN-KL-599": 12, "IN-KL-588": 8, "IN-KL-590": 5, "IN-KL-596": 3,
    },
    region_names: {
      "IN-KL-595": "Ernakulam", "IN-KL-601": "Thiruvananthapuram", "IN-KL-591": "Kozhikode", "IN-KL-594": "Thrissur",
      "IN-KL-592": "Malappuram", "IN-KL-600": "Kollam", "IN-KL-593": "Palakkad", "IN-KL-598": "Alappuzha", "IN-KL-597": "Kottayam",
      "IN-KL-589": "Kannur", "IN-KL-599": "Pathanamthitta", "IN-KL-588": "Kasaragod", "IN-KL-590": "Wayanad", "IN-KL-596": "Idukki",
    },
  },
  // The two districts of a small state (MAPS-1b-ii).
  goa: {
    id: "card-goa", title: "Sales by district in Goa", basemap: "outline", entity: "", not_on_map: 0, markers: [],
    regions: { "IN-GA-585": 42, "IN-GA-586": 17 }, region_names: { "IN-GA-585": "North Goa", "IN-GA-586": "South Goa" },
  },
  // Districts of islands (task 6494): tiny land, and neighbours that share no border.
  lakshadweep: {
    id: "card-lakshadweep", title: "Sales by district in Lakshadweep", basemap: "outline", entity: "", not_on_map: 0, markers: [],
    regions: { "IN-LD-587": 40 }, region_names: { "IN-LD-587": "Lakshadweep" },
  },
  andaman: {
    id: "card-andaman", title: "Sales by district in the Andaman and Nicobar Islands", basemap: "outline", entity: "", not_on_map: 0, markers: [],
    regions: { "IN-AN-640": 90, "IN-AN-639": 30, "IN-AN-638": 5 },
    region_names: { "IN-AN-640": "South Andaman", "IN-AN-639": "North & Middle Andaman", "IN-AN-638": "Nicobar" },
  },
  // An atoll country (task 6310): the card shows all of its atolls, not one.
  atolls: {
    id: "card-atolls", title: "Sales in the Maldives", basemap: "outline", entity: "", not_on_map: 0, markers: [],
    regions: { MV: 40 }, region_names: { MV: "Maldives" },
  },
  // One value of 1 (task 6310): one legend step that reads 1.
  one: {
    id: "card-one", title: "Sales in Kerala", basemap: "outline", entity: "", not_on_map: 0, markers: [],
    regions: { "IN-KL": 1 }, region_names: { "IN-KL": "Kerala" },
  },
  // Four towns of Corsica (task 6310): the pins and their names stay clear of the credit strip at 390 px.
  corsica: {
    id: "card-corsica", title: "Our depots in Corsica", basemap: "street", entity: "", not_on_map: 0, regions: {},
    markers: [
      { id: "c1", lat: 41.92, lng: 8.74, label: "Ajaccio depot" },
      { id: "c2", lat: 42.7, lng: 9.45, label: "Bastia depot" },
      { id: "c3", lat: 41.39, lng: 9.16, label: "Bonifacio depot" },
      { id: "c4", lat: 42.57, lng: 8.76, label: "Calvi depot" },
    ],
  },
  // A win rate: each value is under 1 (P2-3).
  rates: {
    id: "card-rates", title: "Win rate by state", basemap: "outline", entity: "", not_on_map: 0, markers: [],
    regions: { "IN-KA": 0.42, "IN-MH": 0.31, "IN-TN": 0.18, "IN-KL": 0.05 },
    region_names: { "IN-KA": "Karnataka", "IN-MH": "Maharashtra", "IN-TN": "Tamil Nadu", "IN-KL": "Kerala" },
  },
  // Two places by name (MAPS-3a): a city centre is approximate, and a PIN code is not.
  places: {
    id: "card-places", title: "Our cities", basemap: "street", entity: "", not_on_map: 0, regions: {}, places: true,
    markers: [
      { id: "m1", lat: 18.5195, lng: 73.8553, label: "Pune, Maharashtra", approximate: true },
      { id: "m2", lat: 12.9716, lng: 77.7473, label: "560066, Bengaluru, Karnataka", approximate: false },
    ],
  },
  // Two names that the tool left out: "Orrisa", and a value that is not a number (P2-4).
  leftout: {
    id: "card-leftout", title: "Sales by state", basemap: "outline", entity: "", not_on_map: 0, left_out: 2, markers: [],
    regions: { "IN-KA": 120, "IN-KL": 12 }, region_names: { "IN-KA": "Karnataka", "IN-KL": "Kerala" },
  },
};

/** A winding road from Bengaluru to Chennai with 3,000 points, for the route card (MAPS-2 slice B). */
const ROUTE_POINTS: [number, number][] = Array.from({ length: 3000 }, (_, i) => {
  const t = i / 2999;
  return [77.59 + t * 2.68 + Math.sin(t * 40) * 0.02, 12.97 + t * 0.11 + Math.sin(t * 25) * 0.05] as [number, number];
});
/** The route card: the value of a `map_card` event of `map_route`, with 30 steps cut to 20. */
CARD_VALUES.route = {
  id: "card-route", title: "Road route", basemap: "street", entity: "", not_on_map: 0, regions: {},
  markers: [
    { id: "from", lat: 12.97, lng: 77.59, label: "Bengaluru depot" },
    { id: "to", lat: 13.08, lng: 80.27, label: "Chennai plant" },
  ],
  route: {
    line: encodeLine(ROUTE_POINTS), distance_m: 346_000, duration_s: 22_320, provider: "openrouteservice", step_count: 30,
    steps: Array.from({ length: 20 }, (_, n) => ({
      text: n % 5 === 0 ? "Turn left onto a road with a very long name that goes on and on past the end of the card width" : `Keep right at the fork ${n + 1}`,
      road: n % 2 ? `NH ${44 + n}` : "", distance_m: 400 + n * 37, duration_s: 30,
    })),
  },
};

/** The regions of the card of the page, for the fit check of the spec. */
(window as unknown as { __filled: Record<string, number> }).__filled = mapCardOf(CARD_VALUES[CARD_KIND])?.regions ?? {};
/** The space that the chat keeps for a card while its code loads, for the height check of the spec. */
(window as unknown as { __slotPx: number }).__slotPx = MAP_CARD_SLOT_PX;

function CardHarness() {
  const card = mapCardOf(CARD_VALUES[CARD_KIND]);
  // `scroll=1`: the card sits in a box that scrolls, as a card sits in the chat thread.
  if (params.get("scroll") === "1") {
    return (
      <div style={{ maxWidth: 720, height: 640, overflowY: "auto" }} data-scroller="">
        <div style={{ height: 120 }} />
        {card ? <MapToolCard card={card} /> : null}
        <div style={{ height: 1600 }} />
      </div>
    );
  }
  return <div style={{ maxWidth: 720 }}>{card ? <MapToolCard card={card} /> : null}</div>;
}

if (CASE === "card") void watchMaps().then(() => createRoot(document.getElementById("root")!).render(<CardHarness />));
else if (CASE === "layout") void watchMaps().then(() => createRoot(document.getElementById("root")!).render(<LayoutHarness />));
else if (CASE === "lazy") createRoot(document.getElementById("root")!).render(<Harness />);
else void watchMaps().then(() => createRoot(document.getElementById("root")!).render(<Harness />));
