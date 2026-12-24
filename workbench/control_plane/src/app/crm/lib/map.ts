// ── The Map layout (CRX rung 11d, task 6243) ───────────────────────────────
//
// `crm_complete.md` section 18. The map is a LAYOUT of the four lists, not an app
// (rule 1). It takes the filters of the list (rule 2), so its points are the
// records of the list (rule 4). The gateway gives the points (`GET /crm/map/<entity>`,
// `routes/crm/map_points.py`), or bubbles past 20,000 points. This file holds the
// pure rules of the screen, so the vitest setup tests them without a DOM.
// Fence: `components/crmMap.test.ts`, and `tests/unit/test_crm_map_points_r8.py`.
// The colour rule of a pin (`colorOf`) and the rule of an exact point (`isApproximate`) live in
// `@/lib/maps/records.ts`, because the map card of the chat draws CRM records too (MAPS-1b-i).

import { boundsOfGeometry } from "@/lib/maps/geo";
import { isApproximate } from "@/lib/maps/records";
import type { MapBounds, MapMarker, MapViewState } from "@/lib/maps/types";

import { accentForSlot, rankSlot } from "@/lib/categorical";
import { compactNumber } from "@/lib/numberFormat.mjs";

import { contactValue, ownerNameOf } from "./fields";
import { INDIA_STATES, countryName, isPin, pinDigits, placeLine, type Place } from "./places";
import type { EntitySlug } from "./types";

/** One record with a point, as the gateway gives it. */
export type MapPointWire = {
  id: string;
  name: string;
  lat: number | null;
  lng: number | null;
  /** pin, city, state or country: the finest part of the place known. */
  precision: string | null;
  /** The type of the stage: open, won or lost. Contacts and companies have none. */
  kind: string | null;
  status_id: string | null;
  owner: string | null;
  /** The fixed place of the owner in the member order, from 0 (CRX 11d-d). */
  owner_rank?: number;
  /** The fixed place of the lead source in the source order, from 0. */
  source_rank?: number;
  /** Leads and deals: where the record came from (`lead_source`). Absent when blank. */
  lead_source?: string;
  /** Deals only. */
  amount?: number | null;
  currency?: string | null;
  /** Which record gave the point: a deal its company or its contact, a contact itself or its company. */
  from?: "company" | "contact" | "own";
  /** The records that the card reads the phone and the email of (a deal has neither). */
  company_id?: string;
  contact_id?: string;
};

/** One bubble that the server counted. `totals` is a money total for each currency. */
export type MapBubbleWire = {
  id: string;
  lat: number;
  lng: number;
  count: number;
  totals: Record<string, number>;
};

export type MapAnswer = {
  entity: string;
  mode: "points" | "bubbles" | "unplaced" | "inview";
  /** The most points one answer holds. Past it the answer holds bubbles. */
  limit: number;
  /** Each record of the filtered list. */
  total: number;
  with_point: number;
  no_place: number;
  /** The records with a point inside the box of the request. */
  in_view: number;
  /** The first record of a "no place" page. */
  offset?: number;
  points: MapPointWire[];
  bubbles: MapBubbleWire[];
};

/** The answer of `GET /crm/places/lookup`: one place for a PIN, or the cities of a text. */
export type PlaceLookup = {
  place?: { lat: number; lng: number };
  cities?: { name: string; state_name: string | null; country_code: string; lat: number; lng: number }[];
};

/** What the browser asks of the gateway besides the filters of the list. */
export type MapAsk = { bbox?: MapBounds | null; zoom?: number; unplaced?: boolean; inview?: boolean; offset?: number };

/**
 * The path of one points read. `filters` is the query string of the list, with a leading `?` or
 * empty (`queryString(exportQuery(...))`), so the map and the list send the same filters.
 */
export function mapPath(entity: EntitySlug, filters: string, ask: MapAsk = {}): string {
  const params = new URLSearchParams(filters.startsWith("?") ? filters.slice(1) : filters);
  // The map has no page and no order. The gateway reads none of them.
  for (const key of ["page", "page_size", "sort", "dir"]) params.delete(key);
  if (ask.bbox) params.set("bbox", ask.bbox.map((n) => String(Math.round(n * 1e4) / 1e4)).join(","));
  if (ask.zoom !== undefined) params.set("zoom", String(Math.round(ask.zoom * 100) / 100));
  if (ask.unplaced) params.set("unplaced", "true");
  if (ask.inview) params.set("inview", "true");
  if (ask.offset) params.set("offset", String(ask.offset));
  const qs = params.toString();
  return `/map/${entity}${qs ? `?${qs}` : ""}`;
}

/**
 * The words of an approximate point: what it is the middle of. "the centre of Pune" names the
 * place, so a card never shows a PIN code beside a point that is not the PIN.
 */
export function approxWords(precision: string | null | undefined, place: Place | null): string {
  const named = (text: string | null | undefined, fallback: string) => (text && text.trim() ? text.trim() : fallback);
  switch (precision) {
    case "pin":
      return "Exact to the PIN code";
    case "city":
      return `Approximate: the centre of ${named(place?.city, "the city")}`;
    case "district":
      return `Approximate: the centre of ${named(place?.district, "the district")}`;
    case "state":
      return `Approximate: the centre of ${named(place?.state_name, "the state")}`;
    case "country":
      return `Approximate: the centre of ${place?.country_code ? countryName(place.country_code) : "the country"}`;
    default:
      return "Approximate";
  }
}

/** Which record gave the point, in words, when it is not the record itself. */
export function fromWords(from: MapPointWire["from"]): string | null {
  if (from === "company") return "The place of its company";
  if (from === "contact") return "The place of its contact";
  return null;
}

/** The line of a place for a card: with no PIN beside a point that is not the PIN. */
export function cardPlaceLine(place: Place | null, precision: string | null | undefined): string {
  if (!place) return "";
  return placeLine(precision === "pin" ? place : { ...place, pin: null });
}

/** What colours a pin: its stage, its owner, or (Leads and Deals) where the record came from. */
export type MapColorMode = "stage" | "owner" | "source";

/** The modes a list offers. Leads and deals have all three, contacts and companies colour by owner. */
export function colorModes(entity: EntitySlug): MapColorMode[] {
  return entity === "leads" || entity === "deals" ? ["stage", "owner", "source"] : ["owner"];
}

/** The `colorBy` of the map part for a mode. The map part reads the key of `props` of each marker. */
export function colorByMode(mode: MapColorMode): { key: "kind" | "ownerRank" | "sourceRank"; scale: "status" | "rank" } {
  if (mode === "stage") return { key: "kind", scale: "status" };
  return { key: mode === "owner" ? "ownerRank" : "sourceRank", scale: "rank" };
}

/** One line of the legend: the dot class comes from `statusAccent` (stage) or `categorical` (owner, source). */
export type LegendItem = { key: string; label: string; dot: string };

/** The most lines a legend shows. The rest are "Other". */
export const LEGEND_MAX = 8;

/** The dot of a point with no value, and of a value past the last slot. */
const PLAIN_DOT = "bg-muted-foreground";

/** The value of a point in the mode Owner or Source, trimmed, or "" for none. */
function valueOf(mode: "owner" | "source", p: MapPointWire): string {
  return ((mode === "owner" ? p.owner : p.lead_source) ?? "").trim();
}

/**
 * The dot of one point in the chosen mode: the colour of its pin. `stage` gives the dot of the
 * stage, or null for none. Owner and Source use the fixed slot of the rank (`rankSlot`), and the
 * plain dot for no value and for "Other". The row of the list and the legend both use this.
 */
export function dotOf(
  mode: MapColorMode,
  p: MapPointWire,
  stage: (statusId: string | null) => { dot: string } | null,
): string | null {
  if (mode === "stage") return stage(p.status_id)?.dot ?? null;
  const slot = valueOf(mode, p) ? rankSlot(mode === "owner" ? p.owner_rank : p.source_rank) : null;
  return slot === null ? PLAIN_DOT : accentForSlot(slot).dot;
}

/**
 * The legend of the pins in view: one line for each stage, owner or source that a pin shows, the
 * most common first. In Owner and Source mode, each value past the six slots joins one "Other"
 * line. "Other" and "None" have the plain point colour, so they are ONE line, and it comes last.
 */
export function legendOf(
  mode: MapColorMode,
  points: readonly MapPointWire[],
  stage: (statusId: string | null) => { name: string; dot: string } | null,
): { items: LegendItem[]; other: number } {
  const count = new Map<string, { n: number; label: string; dot: string }>();
  let past = 0;
  let none = 0;
  for (const p of points) {
    let key: string;
    let label: string;
    let dot: string;
    if (mode === "stage") {
      const look = stage(p.status_id);
      key = p.status_id ?? "";
      label = look?.name ?? MAP_WORDS.legendNone;
      dot = look?.dot ?? PLAIN_DOT;
    } else {
      const value = valueOf(mode, p);
      if (!value) {
        none += 1;
        continue;
      }
      if (rankSlot(mode === "owner" ? p.owner_rank : p.source_rank) === null) {
        past += 1;
        continue;
      }
      key = value.toLowerCase();
      label = mode === "owner" ? ownerNameOf(value) : value;
      dot = dotOf(mode, p, stage) ?? PLAIN_DOT;
    }
    const seen = count.get(key);
    if (seen) seen.n += 1;
    else count.set(key, { n: 1, label, dot });
  }
  const all = [...count.entries()].sort((a, b) => b[1].n - a[1].n || a[1].label.localeCompare(b[1].label));
  const items = all.slice(0, LEGEND_MAX).map(([key, v]) => ({ key, label: v.label, dot: v.dot }));
  if (past || none) {
    const label = past && none ? MAP_WORDS.legendOtherOrNone : past ? MAP_WORDS.legendRest : MAP_WORDS.legendNone;
    items.push({ key: "\u0000rest", label, dot: PLAIN_DOT });
  }
  return { items, other: Math.max(0, all.length - LEGEND_MAX) };
}

const rankText = (rank: number | undefined) => (rank === undefined ? "" : String(rank));

/**
 * A point as a marker of the map part. The name labels the pin. `hueOf` gives the hue of its stage
 * (`stageHue`), so the pin has the colour of the dot of its row. With none, the pin takes its
 * stage type.
 */
export function toMarker(
  point: MapPointWire,
  hueOf?: (statusId: string | null) => string | null,
  selected?: ReadonlySet<string>,
): MapMarker | null {
  if (point.lat === null || point.lng === null) return null;
  return {
    id: point.id,
    lat: point.lat,
    lng: point.lng,
    label: point.name,
    props: { kind: hueOf?.(point.status_id) ?? point.kind ?? "", ownerRank: rankText(point.owner_rank), sourceRank: rankText(point.source_rank) },
    approximate: isApproximate(point.precision),
    ...(selected?.has(point.id) ? { selected: true } : {}),
  };
}

export function toMarkers(
  points: readonly MapPointWire[],
  hueOf?: (statusId: string | null) => string | null,
  selected?: ReadonlySet<string>,
): MapMarker[] {
  return points.map((p) => toMarker(p, hueOf, selected)).filter((m): m is MapMarker => m !== null);
}

/** Is the point inside the box? West past east is a box across the antimeridian. */
export function inBounds(lat: number, lng: number, bounds: MapBounds): boolean {
  const [west, south, east, north] = bounds;
  if (lat < south || lat > north) return false;
  return west <= east ? lng >= west && lng <= east : lng >= west || lng <= east;
}

/** The points in the box. The list beside the map is this list. */
export function pointsInView(points: readonly MapPointWire[], bounds: MapBounds | null): MapPointWire[] {
  if (!bounds) return [...points];
  return points.filter((p) => p.lat !== null && p.lng !== null && inBounds(p.lat, p.lng, bounds));
}

/**
 * The money of a list of deals, one total for each currency. Two currencies are never added
 * (`crm_complete.md` §18, 11d): the key is the currency code, and a deal with no amount adds none.
 */
export function totalsByCurrency(points: readonly Pick<MapPointWire, "amount" | "currency">[]): Record<string, number> {
  const out: Record<string, number> = {};
  for (const p of points) {
    if (p.amount === null || p.amount === undefined || !Number.isFinite(p.amount)) continue;
    const code = (p.currency || "INR").trim().toUpperCase() || "INR";
    out[code] = (out[code] ?? 0) + p.amount;
  }
  return out;
}

/** "₹1.4 Cr" and "$7", one text for each currency, the largest first. */
export function totalsLines(totals: Record<string, number>): string[] {
  return Object.entries(totals)
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .map(([code, amount]) => mapMoney(amount, code, true));
}

/** "No record has a place yet" and the other words of the screen, in one place. */
export const MAP_WORDS = {
  layout: "Map",
  empty: "No record has a place yet.",
  failed: "The map did not load the records.",
  tryAgain: "Try again",
  showing: (shown: number, of: number) => `Showing ${shown.toLocaleString("en-IN")} of ${of.toLocaleString("en-IN")}`,
  showMore: "Show more",
  valueInView: "Value in view",
  noMatch: "No record matches the filters.",
  noRecords: "No records yet.",
  clearFilters: "Clear filters",
  noPlace: (n: number) => `${n.toLocaleString("en-IN")} ${n === 1 ? "has" : "have"} no place`,
  inView: (n: number) => `${n.toLocaleString("en-IN")} in view`,
  bubbleView: (n: number) => `${n.toLocaleString("en-IN")} records in view.`,
  selectInView: "Select in view",
  tooMany: (max: number) => `Zoom in: you can select ${max.toLocaleString("en-IN")} records at a time.`,
  nothingInView: "No record in this view.",
  backToMap: "Back to the map",
  goTo: "Go to a place",
  goToHint: "Place or PIN",
  goToNone: (text: string) => `We found no place for "${text}". Try a city, a state or a PIN code.`,
  approximate: "Approximate",
  open: "Open record",
  call: "Call",
  email: "Email",
  logCall: "Log call",
  colorBy: "Colour by",
  legend: "Pin colours",
  legendNone: "None",
  legendRest: "Other",
  legendOtherOrNone: "Other or none",
  listFailed: "The list of this view did not load.",
  zoomToSelect: "Zoom in until you see pins, then select records.",
  legendOther: (n: number) => `${n.toLocaleString("en-IN")} more`,
  modeStage: "Stage",
  modeOwner: "Owner",
  modeSource: "Source",
  selectedInView: (n: number) => `${n.toLocaleString("en-IN")} selected`,
  tooManyNote: "Past 20,000 records the map shows bubbles. The list below holds the records of this view.",
} as const;

// ── Go to a place ──────────────────────────────────────────────────────────

export type PlaceAsk =
  | { kind: "pin"; pin: string }
  | { kind: "state"; name: string }
  | { kind: "city"; q: string }
  | null;

const squash = (text: string) => text.toLowerCase().replace(/&/g, " and ").replace(/[^a-z0-9]+/g, " ").trim();

/** What a member typed: a PIN code, a state of India, or else a city. */
export function placeAsk(text: string): PlaceAsk {
  const typed = text.trim();
  if (!typed) return null;
  if (isPin(pinDigits(typed))) return { kind: "pin", pin: pinDigits(typed) };
  const key = squash(typed);
  const state = INDIA_STATES.find((s) => squash(s) === key);
  if (state) return { kind: "state", name: state };
  return typed.length >= 2 ? { kind: "city", q: typed } : null;
}

/** The width of one bubble cell in degrees at a zoom: the grid of the gateway (`map_points.cell_degrees`). */
export function cellDegreesFor(zoom: number): number {
  return (360 * 60) / (512 * 2 ** zoom);
}

/** The zoom at which a PIN code or a city fills the map. */
export const PLACE_ZOOM = 12;

const MAX_LAT = 85.0511;
const mercatorY = (lat: number) => Math.log(Math.tan(Math.PI / 4 + (Math.max(-MAX_LAT, Math.min(MAX_LAT, lat)) * Math.PI) / 360));

/** The view that fits a box in a map of `size` px, with a margin of 12 percent. */
export function viewForBounds(bounds: MapBounds, size: { width: number; height: number }): MapViewState {
  const [west, south, east, north] = bounds;
  const lngSpan = (east >= west ? east - west : east + 360 - west) || 1e-6;
  const ySpan = Math.abs(mercatorY(north) - mercatorY(south)) || 1e-6;
  const zoomLng = Math.log2((size.width * 360) / (512 * lngSpan * 1.12));
  const zoomLat = Math.log2((size.height * 2 * Math.PI) / (512 * ySpan * 1.12));
  const zoom = Math.max(1, Math.min(14, Math.min(zoomLng, zoomLat)));
  const lng = east >= west ? (west + east) / 2 : (((west + east + 360) / 2 + 540) % 360) - 180;
  return { lat: (south + north) / 2, lng, zoom: Math.round(zoom * 100) / 100 };
}

/** The box that a view shows in a map of `size` px (a world is 512 px wide at zoom 0). */
export function boundsOfView(view: MapViewState, size: { width: number; height: number }): MapBounds {
  const world = 512 * 2 ** view.zoom;
  const west = view.lng - (size.width / 2 / world) * 360;
  const east = view.lng + (size.width / 2 / world) * 360;
  const y = mercatorY(view.lat);
  const lat = (yy: number) => (Math.atan(Math.sinh(yy)) * 180) / Math.PI;
  const half = (size.height / 2 / world) * 2 * Math.PI;
  const wrap = (lng: number) => (lng > 180 ? lng - 360 : lng < -180 ? lng + 360 : lng);
  // A box that is wider than the world holds the whole of it.
  if (east - west >= 360) return [-180, lat(y - half), 180, lat(y + half)];
  return [wrap(west), lat(y - half), wrap(east), lat(y + half)];
}

/** The box of the state with this name in the text of the states boundary file, or null. */
export function stateBounds(geojson: string, name: string): MapBounds | null {
  try {
    const body = JSON.parse(geojson) as { features?: { properties?: { name?: string }; geometry?: { type: string; coordinates: unknown } }[] };
    const found = body.features?.find((f) => f.properties?.name === name);
    return boundsOfGeometry(found?.geometry);
  } catch {
    return null;
  }
}

/** The links of a card: a `tel:` and a `mailto:` by the guards of the list (`contactValue`), or null. */
export type Acts = { call: string | null; email: string | null };

const NO_ACTS: Acts = { call: null, email: null };

const text = (v: unknown) => (typeof v === "string" && v.trim() ? v.trim() : null);

/** The phone and the email of ONE record, as links, with the guards of the list. */
export function actsOf(record: Record<string, unknown> | null | undefined): Acts {
  if (!record) return NO_ACTS;
  const phone = contactValue("phone", text(record.phone) ?? text(record.mobile));
  const email = contactValue("email", text(record.email));
  return { call: phone.kind === "tel" ? phone.href : null, email: email.kind === "mailto" ? email.href : null };
}

/**
 * The acts of a card. A lead, a contact and a company use their own phone and email. A deal has
 * neither, so it uses its contact (the primary one), and else the phone and the email of its
 * company.
 */
export function cardActs(
  entity: EntitySlug,
  record: Record<string, unknown> | null | undefined,
  contact: Record<string, unknown> | null | undefined,
  company: Record<string, unknown> | null | undefined,
): Acts {
  const own = actsOf(record);
  if (entity !== "deals") return own;
  const viaContact = actsOf(contact);
  const viaCompany = actsOf(company);
  return { call: viaContact.call ?? viaCompany.call, email: viaContact.email ?? viaCompany.email };
}

/**
 * One money formatter for the map (`numberFormat.mjs`). Each currency has its own system: rupees
 * group as lakhs and crores, and any other currency as thousands and millions. The code is the
 * symbol, but for the rupee. `compact` gives the short form of a total.
 */
export function mapMoney(amount: number | null | undefined, currency: string | null | undefined, compact = false): string {
  if (amount === null || amount === undefined || Number.isNaN(amount)) return "—";
  const code = (currency || "INR").trim().toUpperCase() || "INR";
  const system = code === "INR" ? "indian" : "international";
  const symbol = code === "INR" ? "₹" : `${code} `;
  const sign = amount < 0 ? "-" : "";
  const abs = Math.abs(amount);
  const body = compact
    ? compactNumber(abs < 1e3 ? Math.round(abs) : abs, system)
    : new Intl.NumberFormat(system === "indian" ? "en-IN" : "en-US", { maximumFractionDigits: 0 }).format(abs);
  return `${sign}${symbol}${body}`;
}
