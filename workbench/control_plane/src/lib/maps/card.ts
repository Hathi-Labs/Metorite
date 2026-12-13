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
 * 4. **The view.** Points fit the map. Regions with no point fit India when each key is India or a
 *    state of India, and else the world.
 *
 * Fence: `card.test.ts`.
 */
import { validPoint } from "./geo";
import { colorOf, isRecordEntity, type RecordEntity } from "./records";
import type { MapBasemap, MapBounds, MapColorBy, MapFit, MapMarker } from "./types";

/** The CUSTOM event of the card. It equals `EVENT` of `acb_skills/map_tools.py`. */
export const MAP_CARD_EVENT = "map_card";
/** The tool whose call draws the card, for the placement fence (`chatPlacement.test.ts`). */
export const MAP_CARD_TOOL = "show_map";
export const MAP_CARD_TOOLS: readonly string[] = [MAP_CARD_TOOL];
/** The most points of one card. It equals `MAX_MARKERS` of the tool. */
export const MAX_CARD_MARKERS = 200;
/** The longest label and title, as the tool cuts them. */
export const MAX_LABEL = 80;

/** India, and the inhabited world, as `[west, south, east, north]`. */
export const INDIA_BOUNDS: MapBounds = [68, 6.5, 97.5, 37.1];
export const WORLD_BOUNDS: MapBounds = [-170, -56, 180, 75];

const REGION_KEY = /^(?:IN-[A-Z]{2}|[A-Z]{2})$/;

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
}

const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const text = (v: unknown, most: number): string => (typeof v === "string" ? v.trim().slice(0, most) : "");

function markerOf(raw: unknown): MapMarker | null {
  if (!isObject(raw)) return null;
  const id = text(raw.id, 64);
  if (!id || !validPoint(raw.lat, raw.lng)) return null;
  const out: MapMarker = { id, lat: raw.lat as number, lng: raw.lng as number };
  const label = text(raw.label, MAX_LABEL);
  if (label) out.label = label;
  if (raw.approximate === true) out.approximate = true;
  if (isObject(raw.props)) {
    const props: Record<string, string> = {};
    for (const key of ["kind", "owner"] as const) {
      const value = text(raw.props[key], 200);
      if (value) props[key] = value;
    }
    if (Object.keys(props).length) out.props = props;
  }
  return out;
}

/** The card of one event value, or null when the value does not have the shape (rule 1). */
export function mapCardOf(value: unknown): MapCard | null {
  if (!isObject(value)) return null;
  const id = text(value.id, 64);
  if (!id) return null;
  const seen = new Set<string>();
  const markers: MapMarker[] = [];
  for (const raw of Array.isArray(value.markers) ? value.markers : []) {
    const m = markerOf(raw);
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
  const notOnMap = typeof value.notOnMap === "number" ? value.notOnMap : value.not_on_map;
  return {
    id,
    title: text(value.title, MAX_LABEL),
    basemap: value.basemap === "outline" ? "outline" : "street",
    markers,
    regions,
    entity: isRecordEntity(value.entity) ? value.entity : null,
    notOnMap: typeof notOnMap === "number" && Number.isInteger(notOnMap) && notOnMap > 0 ? notOnMap : 0,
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
  const keys = Object.keys(card.regions);
  return keys.length && keys.every((k) => k === "IN" || k.startsWith("IN-")) ? INDIA_BOUNDS : WORLD_BOUNDS;
}

/** The title of the card: the tool's title, or the plain words of what it shows. */
export function cardTitle(card: Pick<MapCard, "title" | "markers" | "regions">): string {
  if (card.title) return card.title;
  const n = card.markers.length;
  if (n) return n === 1 ? "1 place on the map" : `${n} places on the map`;
  const r = Object.keys(card.regions).length;
  return r === 1 ? "1 region on the map" : `${r} regions on the map`;
}

/** The line under the map: the records that have no point, or null. */
export function cardNote(card: Pick<MapCard, "notOnMap">): string | null {
  if (!card.notOnMap) return null;
  return card.notOnMap === 1
    ? "1 record is not on the map. It has no place in the CRM yet, or the CRM did not find it."
    : `${card.notOnMap} records are not on the map. They have no place in the CRM yet, or the CRM did not find them.`;
}

/** The accessible name of the map. */
export function cardLabel(card: Pick<MapCard, "title" | "markers" | "regions" | "basemap">): string {
  return `${cardTitle(card)}, ${card.basemap === "outline" ? "outline map" : "street map"}`;
}
