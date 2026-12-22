/**
 * The pure rules of a place lookup (STU-MAPS MAPS-3b, task 6452). The answer is the one of `POST /maps/place`
 * (MAPS-3a D2 and D3): the PIN codes of India and the cities of the world, from the table of the gateway.
 *
 * - `placeRequestOf` checks a request and keeps only the text `q`. The parent of a screen frame and the BFF run it
 *   before any call. It is the twin of `clean_query` of `gateway/maps/places.py`.
 * - `placeAnswerOf` checks the answer of the BFF, so a screen gets the shape of D3 or an error.
 * - `surePlace` says when an answer names one place with no doubt. Each other match is a choice of the member.
 * - `samplePlaces` is the answer of each preview door: one marked place, with `provider: "sample"`.
 *
 * ⚠️ No error of this file holds the text of the query. It imports no engine, and it sends no call.
 */
import { PLACE_KINDS, type MapMarker, type PlaceAnswer, type PlaceKind, type MapViewState, type PlaceMatch, type PlaceRequest } from "./types";

/** The longest query, in characters. The twin of `MAX_QUERY` of `gateway/maps/places.py`. */
export const PLACE_QUERY_MAX = 200;
/** The most matches of one answer. The twin of `MAX_MATCHES` of `gateway/maps/places.py`. */
export const PLACE_MATCHES_MAX = 5;
/** The words of a sample place. A preview asks no table. */
export const SAMPLE_PLACE_ATTRIBUTION = "Sample place. The preview does not look up a real place.";

/** The plain words of a place lookup, in the words of DESIGN_SYSTEM §10. */
export const PLACE_WORDS = {
  off: "Place search is not turned on for this company. An admin can turn it on.",
  failed: "The place search did not answer. Try again in a minute.",
  bad: "Type a city or a PIN code, in one line of 1 to 200 characters.",
  noPlace: "This page gets no place search.",
  busy: "Place search is busy. Wait a moment, then try again.",
  none: "No city or PIN code matches this text. Check the spelling, or type a 6-digit PIN code.",
  several: "More than one place has this name. Pick the right one.",
  offer: "No place has exactly this name. Pick one of these if it is the right one.",
  abroad: "No place in India has this name. Pick one of these if it is the right one.",
  city: "The point is the centre of the city.",
  district: "The point is the centre of the district.",
} as const;

/**
 * The place lookup of a door of the PARENT page (D5). Only the parent calls it, from `maps.place` of a screen frame,
 * with a request that `placeRequestOf` checked. The real door of a live app posts to `/api/maps/place`
 * (`fetchPlace`). Each preview door answers one sample place (`samplePlaces`).
 *
 * It is a part of its own, and not a member of `StudioDataDoor`, as `RouteDoor` is.
 */
export interface PlaceDoor {
  place?(request: PlaceRequest): Promise<PlaceAnswer>;
}

/** A refusal of a place lookup, with its HTTP status, its code and a plain sentence. */
export class MapPlaceError extends Error {
  readonly status: number;
  readonly code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "MapPlaceError";
    this.status = status;
    this.code = code;
  }
}

/**
 * A place request with only the text `q`, as one trimmed line, or `null` for a text outside the grammar of MAPS-3a D2:
 * empty, past 200 characters, or with a control character or half of a surrogate pair.
 */
export function placeRequestOf(raw: unknown): PlaceRequest | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const q = (raw as { q?: unknown }).q;
  // The gateway counts code points. A text of 200 code points has at most 400 UTF-16 units.
  if (typeof q !== "string" || q.length > PLACE_QUERY_MAX * 2 || [...q].length > PLACE_QUERY_MAX) return null;
  if (/[\p{Cc}\p{Cs}]/u.test(q)) return null;
  const line = q.split(/\s+/).filter(Boolean).join(" ");
  return line ? { q: line } : null;
}

function degrees(v: unknown, limit: number): v is number {
  return typeof v === "number" && Number.isFinite(v) && Math.abs(v) <= limit;
}

const shortText = (v: unknown): v is string => typeof v === "string" && v.length <= 300;
const textOrNull = (v: unknown): string | null => (shortText(v) && v ? v : null);
/** A list of names, with no cap on the count: "San" alone has 276 longer names in the table. */
const names = (v: unknown): string[] | null => (Array.isArray(v) && v.every(shortText) ? [...(v as string[])] : null);

function matchOf(raw: unknown): PlaceMatch | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const m = raw as Record<string, unknown>;
  if (!degrees(m.lat, 90) || !degrees(m.lng, 180) || !shortText(m.label) || !m.label) return null;
  if (!(PLACE_KINDS as readonly unknown[]).includes(m.kind)) return null;
  if (m.provider !== "table" && m.provider !== "sample") return null;
  if (typeof m.at !== "string" || !shortText(m.attribution) || typeof m.approximate !== "boolean") return null;
  return {
    lat: m.lat,
    lng: m.lng,
    label: m.label,
    road: textOrNull(m.road),
    area: textOrNull(m.area),
    city: textOrNull(m.city),
    state: textOrNull(m.state),
    postcode: textOrNull(m.postcode),
    country: textOrNull(m.country),
    kind: m.kind as PlaceKind,
    provider: m.provider,
    at: m.at,
    approximate: m.approximate,
    attribution: m.attribution,
  };
}

/** The answer of MAPS-3a D3 from an answer of the BFF, or `null` for an answer of another shape. */
export function placeAnswerOf(raw: unknown): PlaceAnswer | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const r = raw as Record<string, unknown>;
  if (!Array.isArray(r.matches) || r.matches.length > PLACE_MATCHES_MAX) return null;
  if (typeof r.exact !== "boolean" || typeof r.country_named !== "boolean") return null;
  const matches = r.matches.map(matchOf);
  const known = names(r.names);
  const longer = names(r.longer);
  if (!known || !longer || matches.some((m) => m === null)) return null;
  return { matches: matches as PlaceMatch[], exact: r.exact, country_named: r.country_named, names: known, longer };
}

/**
 * The one place that an answer names with no doubt, or `null` when the member must pick (D6). An offer
 * (`exact: false`) is never sure. A place outside India is sure only when the text names a state or a country, as in
 * the chat (MAPS-3a D6): "Whitefield" alone is a town of Great Britain in the table.
 */
export function surePlace(answer: PlaceAnswer): PlaceMatch | null {
  if (!answer.exact || answer.matches.length !== 1) return null;
  const [only] = answer.matches;
  return only.country === "IN" || answer.country_named ? only : null;
}

/** The words over the choices of an answer with no sure place, or the words of an answer with no match. */
export function choiceWords(answer: PlaceAnswer): string {
  if (answer.matches.length === 0) return PLACE_WORDS.none;
  if (!answer.exact) return PLACE_WORDS.offer;
  if (!answer.country_named && answer.matches.every((m) => m.country !== "IN")) return PLACE_WORDS.abroad;
  return PLACE_WORDS.several;
}

/** The label of each choice. Two towns of one state share a name, so equal labels also show their numbers. */
export function choiceLabels(matches: readonly PlaceMatch[]): string[] {
  return matches.map((m) =>
    matches.filter((o) => o.label === m.label).length > 1 ? `${m.label} (${m.lat.toFixed(2)}, ${m.lng.toFixed(2)})` : m.label);
}

/** What the point of a place is, in plain words, or `null` for a PIN code with a point of its own. */
export function placeNote(place: Pick<PlaceMatch, "kind">): string | null {
  return place.kind === "pin" ? null : PLACE_WORDS[place.kind];
}

/** The three values of a place that a record keeps (D8), beside the point. */
export interface PlacePoint {
  lat: number;
  lng: number;
  label?: string | null;
  kind?: string | null;
}

/**
 * The marker of a place, for `MapView`. It takes a match, and it takes a saved record too: `{...row.point, label, kind}`.
 * A kind other than `pin` is a centre and not the place itself, so it draws hollow. A record with no kind draws hollow
 * too, because nothing says that its point is exact.
 */
export function placeMarker(place: PlacePoint, id = "place"): MapMarker {
  return { id, lat: place.lat, lng: place.lng, ...(place.label ? { label: place.label } : {}), approximate: place.kind !== "pin" };
}

/** The zoom of a found place: the zoom that a fit of one point takes. */
export const PLACE_ZOOM = 11;

/**
 * The view that takes the map to a place, for `<MapView {...placeView(place)} />`. The fit of `MapView` runs once for each
 * map, so a second place would stay out of view without it. The key is the point and the time of the lookup, so a new
 * lookup moves the map, also to the same point. The member can still move the map after it. With no place it gives nothing, and the map stays where it is.
 */
export function placeView(place: { lat: number; lng: number; at?: string } | null | undefined): { view?: MapViewState; viewKey?: string } {
  if (!place) return {};
  return { view: { lat: place.lat, lng: place.lng, zoom: PLACE_ZOOM }, viewKey: `${place.lat},${place.lng},${place.at ?? ""}` };
}

/** The answer of a preview door (D5): one marked place in Bengaluru, whatever the text says. It asks no table. */
export async function samplePlaces(request: PlaceRequest, now: Date = new Date()): Promise<PlaceAnswer> {
  if (!placeRequestOf(request)) throw new MapPlaceError(400, "bad_map_request", PLACE_WORDS.bad);
  const match: PlaceMatch = {
    lat: 12.97194,
    lng: 77.59369,
    label: "Sample place",
    road: null,
    area: null,
    city: "Sample city",
    state: null,
    postcode: null,
    country: "IN",
    kind: "city",
    provider: "sample",
    at: now.toISOString().replace(/\.\d{3}Z$/, "Z"),
    approximate: true,
    attribution: SAMPLE_PLACE_ATTRIBUTION,
  };
  return { matches: [match], exact: true, country_named: false, names: ["sample place"], longer: [] };
}
