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

import MapView from "@/components/ui/MapView";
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
      height={Number(params.get("height") ?? 560)}
      emptyText="No record has a place yet."
      label="Deals on the map"
    />
  );
}

if (CASE === "lazy") createRoot(document.getElementById("root")!).render(<Harness />);
else void watchMaps().then(() => createRoot(document.getElementById("root")!).render(<Harness />));
