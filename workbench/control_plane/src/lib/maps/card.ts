/**
 * The map card of the chat (STU-MAPS MAPS-1b-i, task 6256, D2).
 *
 * Mira's tool `show_map` (`acb_skills/map_tools.py`) puts ONE CUSTOM event `map_card` on the
 * run stream. `chat_fold.py` keeps the event on the message, so the card draws again after a
 * reload. `components/maps/MapToolCard.tsx` draws it with the one `MapView`. This file holds every
 * rule of the card, so the node-env vitest holds them:
 *
 * 1. **Which event draws a card.** A `map_card` event whose value has the shape below. A point out
 *    of range, a label past 80 characters and a region key outside the boundary files are dropped,
 *    so the card never draws a value that the tool did not check. Two events with one id draw one
 *    card.
 * 2. **The basemap.** `street` or `outline`, as the tool chose it. Any other value reads as
 *    `street`. In outline mode the part asks for no tile (`composeStyle`).
 * 3. **The CRM look.** A card of CRM records takes `colorOf` of its entity
 *    (`records.ts`), the rule of the CRM Map layout. A card of points from the member's words
 *    takes the one colour of the accent, as any map does with no `colorBy`.
 * 4. **The view.** Points fit the map. Regions with no point fit the regions that hold a value, from
 *    their boundary file (`fit="regions"` of MapView, fix round 1).
 * 5. **The stage of a pin** (fix round 1). A pin of a lead or a deal takes the hue of its stage,
 *    from the colour, the type and the name of the stage: `stageHue` of the CRM, the rule that the
 *    Map layout reads for the statuses of its page.
 * 6. **The values** (fix round 1). The card names each region with its value, in a list that a
 *    keyboard reaches, beside the legend and the tap of MapView.
 * 7. **The names left out** (fix round 2). The tool counts each region whose name it did not know,
 *    or whose value was not a number (`left_out`). The card says so in a plain note, so the member
 *    sees it too, not only the model.
 * 8. **The height** (fix round 2). The chat keeps the space of the card while its code loads
 *    (`MAP_CARD_SLOT_PX`), so the thread does not jump.
 *
 * 9. **The road route** (MAPS-2 slice B, task 6297, D9). The tool `map_route` puts the same event, with a `route`
 *    key. The card draws the line with the one `MapView` (`routes`), the road distance and the drive time, at most
 *    20 steps, and the words "Route by openrouteservice (HeiGIT), OpenStreetMap contributors". The words are a
 *    constant here, never text of the event. A step text and a road name come from OpenStreetMap, so the card cuts
 *    each one to 200 characters and draws it as text. A line past 16,000 characters, or a route with no whole
 *    distance, draws no route and only the points.
 *
 * 10. **The districts** (MAPS-1b-ii). A map of districts says that they are those of the Census of 2011,
 *    because India split or renamed many of them later.
 *
 * 11. **The credit of a place** (MAPS-3a, task 6251, D7). The tool marks a card that holds a point of the place
 *    table (`places: true`). The card then shows `PLACES_CREDIT`, the words of the CRM. They are a constant here,
 *    never text of the event. A point of a city centre is `approximate`, so it draws hollow (rule 1).
 *
 * Fence: `card.test.ts`.
 */
import { stageHue } from "@/app/crm/lib/board";
import { PLACES_CREDIT } from "@/app/crm/lib/places";

import { hasDistricts, validPoint } from "./geo";
import { ROUTE_LINE_MAX, SAMPLE_ATTRIBUTION } from "./route";
import { colorOf, isRecordEntity, type RecordEntity } from "./records";
import type { MapBasemap, MapColorBy, MapFit, MapMarker } from "./types";

/** The CUSTOM event of the card. It equals `EVENT` of `acb_skills/map_tools.py`. */
export const MAP_CARD_EVENT = "map_card";
/** The tool whose call draws the card, for the placement fence (`chatPlacement.test.ts`). */
export const MAP_CARD_TOOL = "show_map";
/** The tool whose call draws a road route on the same card (MAPS-2 slice B). */
export const MAP_ROUTE_TOOL = "map_route";
export const MAP_CARD_TOOLS: readonly string[] = [MAP_CARD_TOOL, MAP_ROUTE_TOOL];
/** The most steps of a card. It equals `ROUTE_STEPS_MODEL` of the tool. */
export const MAX_CARD_STEPS = 20;
/** The longest step text and road name. */
export const MAX_STEP_CHARS = 200;
/** The credit under a road route. The tool and the gateway send the same words (`ROUTE_CREDIT`). */
export const ROUTE_CREDIT = "Route by openrouteservice (HeiGIT), OpenStreetMap contributors";
/** The most points of one card. It equals `MAX_MARKERS` of the tool. */
export const MAX_CARD_MARKERS = 200;
/** The longest label and title, as the tool cuts them. */
export const MAX_LABEL = 80;
/** The height of the map of a card, in px (`MapToolCard`). */
export const MAP_CARD_HEIGHT = 320;
/**
 * The space that the chat keeps for a card while its code loads, in px (rule 8): the map, the
 * title row and the gaps of the card frame, as `e2e/chat-map-card.spec.ts` measures a card of points.
 */
export const MAP_CARD_SLOT_PX = MAP_CARD_HEIGHT + 36;

/** A state (`IN-KA`), a district (`IN-KL-595`, MAPS-1b-ii) or a country (`FR`). */
const REGION_KEY = /^(?:IN-[A-Z]{2}(?:-\d{3})?|[A-Z]{2})$/;

/** The words under a map of districts: which districts they are (rule 10). */
export const DISTRICT_NOTE = "The districts are those of the Census of 2011. A district that changed later shows its shape of 2011.";

/** One turn of a road route. `text` and `road` are outside text (OpenStreetMap). */
export interface CardStep {
  text: string;
  road: string;
  distanceM: number;
  durationS: number;
}

/** The road route of a card (rule 9). */
export interface CardRoute {
  line: string;
  distanceM: number;
  durationS: number;
  steps: CardStep[];
  /** More steps than the card shows. */
  moreSteps: boolean;
  /** The whole count of steps of the route, as the tool counted them. */
  stepCount: number;
  /** The words under the route: the credit, or the words of a sample line. */
  credit: string;
}

export interface MapCard {
  id: string;
  title: string;
  basemap: MapBasemap;
  markers: MapMarker[];
  regions: Record<string, number>;
  /** The CRM entity of the points, or null for points from the member's words. */
  entity: RecordEntity | null;
  /** The records of the call that have no point. */
  notOnMap: number;
  /** The name of each region with a value, from the tool (the names of the boundary files). */
  regionNames: Record<string, string>;
  /** The regions that the tool left out: an unknown name, or a value that is not a number (rule 7). */
  leftOut: number;
  /** The road route, or null for a map of points and regions. */
  route: CardRoute | null;
  /** The credit of GeoNames for a point of the place table, or null (rule 11). */
  placesCredit: string | null;
}

const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
/** A count of the event: a whole number above 0, else 0. */
const count = (v: unknown): number => (typeof v === "number" && Number.isInteger(v) && v > 0 ? v : 0);
const text = (v: unknown, most: number): string => (typeof v === "string" ? v.trim().slice(0, most) : "");

function markerOf(raw: unknown, entity: RecordEntity | null): MapMarker | null {
  if (!isObject(raw)) return null;
  const id = text(raw.id, 64);
  if (!id || !validPoint(raw.lat, raw.lng)) return null;
  const out: MapMarker = { id, lat: raw.lat as number, lng: raw.lng as number };
  const label = text(raw.label, MAX_LABEL);
  if (label) out.label = label;
  if (raw.approximate === true) out.approximate = true;
  if (isObject(raw.props)) {
    const props: Record<string, string> = {};
    for (const key of ["kind", "owner", "ownerRank"] as const) {
      const value = text(raw.props[key], 200);
      if (value) props[key] = value;
    }
    // Rule 5: the hue of the stage of a lead or a deal, as the Map layout gives it.
    if ((entity === "leads" || entity === "deals") && isObject(raw.stage)) {
      props.kind = stageHue(
        { color: text(raw.stage.color, 40) || "gray", type: (props.kind || "open") as never, name: text(raw.stage.name, MAX_LABEL) },
        "native",
      );
    }
    if (Object.keys(props).length) out.props = props;
  }
  return out;
}

const whole = (v: unknown): number | null => (typeof v === "number" && Number.isInteger(v) && v >= 0 ? v : null);

/** The route of one event value, or null when it has no line or no whole numbers (rule 9). */
function routeOf(raw: unknown): CardRoute | null {
  if (!isObject(raw)) return null;
  const distanceM = whole(raw.distance_m);
  const durationS = whole(raw.duration_s);
  if (distanceM === null || durationS === null) return null;
  if (typeof raw.line !== "string" || !raw.line || raw.line.length > ROUTE_LINE_MAX) return null;
  const given = Array.isArray(raw.steps) ? raw.steps : [];
  const steps: CardStep[] = [];
  for (const s of given) {
    if (!isObject(s) || steps.length >= MAX_CARD_STEPS) continue;
    steps.push({
      text: text(s.text, MAX_STEP_CHARS),
      road: text(s.road, MAX_STEP_CHARS),
      distanceM: whole(s.distance_m) ?? 0,
      durationS: whole(s.duration_s) ?? 0,
    });
  }
  return {
    line: raw.line,
    distanceM,
    durationS,
    steps,
    moreSteps: Math.max(whole(raw.step_count) ?? 0, given.length) > steps.length,
    stepCount: Math.max(whole(raw.step_count) ?? 0, given.length),
    credit: raw.provider === "sample" ? SAMPLE_ATTRIBUTION : ROUTE_CREDIT,
  };
}

/** The card of one event value, or null when the value does not have the shape (rule 1). */
export function mapCardOf(value: unknown): MapCard | null {
  if (!isObject(value)) return null;
  const id = text(value.id, 64);
  if (!id) return null;
  const seen = new Set<string>();
  const markers: MapMarker[] = [];
  const entity = isRecordEntity(value.entity) ? value.entity : null;
  for (const raw of Array.isArray(value.markers) ? value.markers : []) {
    const m = markerOf(raw, entity);
    if (!m || seen.has(m.id) || markers.length >= MAX_CARD_MARKERS) continue;
    seen.add(m.id);
    markers.push(m);
  }
  const regions: Record<string, number> = {};
  if (isObject(value.regions)) {
    for (const [key, v] of Object.entries(value.regions)) {
      if (REGION_KEY.test(key) && typeof v === "number" && Number.isFinite(v)) regions[key] = v;
    }
  }
  if (markers.length === 0 && Object.keys(regions).length === 0) return null;
  const regionNames: Record<string, string> = {};
  const names = isObject(value.region_names) ? value.region_names : {};
  for (const key of Object.keys(regions)) regionNames[key] = text(names[key], MAX_LABEL) || key;
  const notOnMap = typeof value.notOnMap === "number" ? value.notOnMap : value.not_on_map;
  const leftOut = typeof value.leftOut === "number" ? value.leftOut : value.left_out;
  return {
    id,
    title: text(value.title, MAX_LABEL),
    basemap: value.basemap === "outline" ? "outline" : "street",
    markers,
    regions,
    entity,
    notOnMap: count(notOnMap),
    regionNames,
    leftOut: count(leftOut),
    route: routeOf(value.route),
    placesCredit: value.places === true ? PLACES_CREDIT : null,
  };
}

/** True when a message holds a `map_card` event, so the chat loads the card's code only then. */
export function hasMapCard(events: readonly { name: string }[] | undefined): boolean {
  return (events ?? []).some((e) => e?.name === MAP_CARD_EVENT);
}

/** The cards of one message, each once, in order. */
export function mapCardsOf(events: readonly { name: string; value: unknown }[] | undefined): MapCard[] {
  const out: MapCard[] = [];
  const seen = new Set<string>();
  for (const e of events ?? []) {
    if (e?.name !== MAP_CARD_EVENT) continue;
    const card = mapCardOf(e.value);
    if (!card || seen.has(card.id)) continue;
    seen.add(card.id);
    out.push(card);
  }
  return out;
}

/** The colour rule of the card's points (rule 3): the CRM rule for CRM records, else none. */
export function cardColorBy(card: Pick<MapCard, "entity">): MapColorBy | undefined {
  return card.entity ? colorOf(card.entity) : undefined;
}

/** How the map fits its content (rule 4). */
export function cardFit(card: Pick<MapCard, "markers" | "regions">): MapFit {
  if (card.markers.length) return "markers";
  return "regions";
}

/** The regions with their names and values, the highest first (rule 6). */
export function cardValues(card: Pick<MapCard, "regions" | "regionNames">): { key: string; name: string; value: number }[] {
  return Object.entries(card.regions)
    .map(([key, value]) => ({ key, name: card.regionNames[key] ?? key, value }))
    .sort((a, b) => b.value - a.value || a.name.localeCompare(b.name));
}

/** The title of the card: the tool's title, or the plain words of what it shows. */
export function cardTitle(card: Pick<MapCard, "title" | "markers" | "regions">): string {
  if (card.title) return card.title;
  const n = card.markers.length;
  if (n) return n === 1 ? "1 place on the map" : `${n} places on the map`;
  const r = Object.keys(card.regions).length;
  return r === 1 ? "1 region on the map" : `${r} regions on the map`;
}

/**
 * The line under the map, or null: the records that have no point, then the regions that the tool
 * left out (rule 7), then the year of the districts (rule 10).
 */
export function cardNote(card: Pick<MapCard, "notOnMap"> & Partial<Pick<MapCard, "leftOut" | "regions">>): string | null {
  const parts: string[] = [];
  if (card.notOnMap) {
    parts.push(card.notOnMap === 1
      ? "1 record is not on the map. It has no place in the CRM yet, or the CRM did not find it."
      : `${card.notOnMap} records are not on the map. They have no place in the CRM yet, or the CRM did not find them.`);
  }
  if (card.leftOut) {
    parts.push(card.leftOut === 1
      ? "1 region is not on the map. Its name is not a state or a district of India or a country, or its value is not a number."
      : `${card.leftOut} regions are not on the map. Their names are not states or districts of India or countries, or their values are not numbers.`);
  }
  if (card.regions && hasDistricts(card.regions)) parts.push(DISTRICT_NOTE);
  return parts.length ? parts.join(" ") : null;
}

/** The accessible name of the map. */
export function cardLabel(card: Pick<MapCard, "title" | "markers" | "regions" | "basemap">): string {
  return `${cardTitle(card)}, ${card.basemap === "outline" ? "outline map" : "street map"}`;
}
