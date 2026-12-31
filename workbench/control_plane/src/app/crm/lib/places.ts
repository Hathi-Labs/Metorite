// ── A place on each record (CRX rung 11a, task 6240) ───────────────────────
//
// `crm_complete.md` section 18. The gateway is the one writer of a place
// (`routes/crm/places.py`): a PIN of India fills the district, the state, the
// country and the point, and a typed value wins. This file holds the pure
// rules of the screen: the line that a record shows, the form of the Place
// group, the fill of a PIN, and the place filter of a list. Pure, so the
// vitest setup tests it. Fence: `components/crmPlaces.test.ts`.

/** The place of a read (`place` of a record), or null for none. */
export type Place = {
  country_code: string | null;
  state_code: string | null;
  state_name: string | null;
  district: string | null;
  city: string | null;
  pin: string | null;
  lat: number | null;
  lng: number | null;
  /** pin, district, city, state or country: the finest part known. */
  precision: string | null;
  /** typed, pin, gstin, form or import. */
  source: string | null;
};

/** The place of one PIN code, as `GET /crm/places/lookup?pin=` gives it. */
export type PinPlace = {
  pin: string;
  district: string;
  state_name: string;
  state_code: string;
  country_code: string;
  city: string | null;
  lat: number;
  lng: number;
};

/** The four inputs of the Place group. An empty input is "". */
export type PlaceForm = {
  country_code: string;
  state_name: string;
  city: string;
  pin: string;
};

export type PlaceKey = keyof PlaceForm;

export const PLACE_KEYS: readonly PlaceKey[] = ["country_code", "state_name", "city", "pin"];

export const INDIA = "IN";

/**
 * The 36 states and union territories of India, by the names of the DataMeet
 * state map. Twin of `places_data.INDIA_STATES`. Fence:
 * `tests/unit/test_crm_places_data.py`.
 */
export const INDIA_STATES: readonly string[] = [
  "Andaman & Nicobar",
  "Andhra Pradesh",
  "Arunachal Pradesh",
  "Assam",
  "Bihar",
  "Chandigarh",
  "Chhattisgarh",
  "Dadra and Nagar Haveli and Daman and Diu",
  "Delhi",
  "Goa",
  "Gujarat",
  "Haryana",
  "Himachal Pradesh",
  "Jammu & Kashmir",
  "Jharkhand",
  "Karnataka",
  "Kerala",
  "Ladakh",
  "Lakshadweep",
  "Madhya Pradesh",
  "Maharashtra",
  "Manipur",
  "Meghalaya",
  "Mizoram",
  "Nagaland",
  "Odisha",
  "Puducherry",
  "Punjab",
  "Rajasthan",
  "Sikkim",
  "Tamil Nadu",
  "Telangana",
  "Tripura",
  "Uttar Pradesh",
  "Uttarakhand",
  "West Bengal",
];

/**
 * The codes of `INDIA_STATES`, in the same order, as an address stores them (the invoice address of
 * a quote, CRX 10g-2). Twin of `places_data.STATE_NAME`. Fence: `tests/unit/test_crm_places_data.py`.
 */
export const INDIA_STATE_CODES: readonly string[] = (
  "AN AP AR AS BR CH CG DH DL GA GJ HR HP JK JH KA KL LA LD MP MH MN ML MZ NL OD PY PB RJ SK TN TS TR UP UK WB"
).split(" ");

/** The ISO 3166-1 alpha-2 codes. The names come from the browser (`countryName`). */
export const COUNTRY_CODES: readonly string[] = (
  "AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ " +
  "BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM " +
  "DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS " +
  "GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN " +
  "KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ " +
  "MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM " +
  "PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV " +
  "SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI " +
  "VN VU WF WS YE YT ZA ZM ZW"
).split(" ");

let regionNames: Intl.DisplayNames | null | undefined;

/** The English name of a country code, or the code when the browser has none. */
export function countryName(code: string): string {
  if (regionNames === undefined) {
    try {
      regionNames = new Intl.DisplayNames(["en"], { type: "region" });
    } catch {
      regionNames = null;
    }
  }
  try {
    return regionNames?.of(code) ?? code;
  } catch {
    return code;
  }
}

/** The countries of the Country picker: India first, then by name. */
export function countryOptions(): Array<{ value: string; label: string }> {
  const rest = COUNTRY_CODES.filter((c) => c !== INDIA)
    .map((c) => ({ value: c, label: countryName(c) }))
    .sort((a, b) => a.label.localeCompare(b.label));
  return [{ value: INDIA, label: countryName(INDIA) }, ...rest];
}

function text(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

function num(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/**
 * The place of a record, or null. A record of an org off the flag has no
 * `place` key, and a record with no place has `place: null`. A shape that is
 * not a place reads as none.
 */
export function placeOf(record: Record<string, unknown> | null | undefined): Place | null {
  const raw = record?.place;
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const p = raw as Record<string, unknown>;
  const place: Place = {
    country_code: text(p.country_code),
    state_code: text(p.state_code),
    state_name: text(p.state_name),
    district: text(p.district),
    city: text(p.city),
    pin: text(p.pin),
    lat: num(p.lat),
    lng: num(p.lng),
    precision: text(p.precision),
    source: text(p.source),
  };
  return place.country_code || place.state_name || place.city || place.pin ? place : null;
}

/** True when the read holds the key `place`: the org is on the flag. */
export function hasPlaceKey(record: Record<string, unknown> | null | undefined): boolean {
  return Boolean(record) && Object.prototype.hasOwnProperty.call(record, "place");
}

/**
 * The one line of a place: "Bengaluru, Karnataka 560066". A place outside
 * India names its country. An empty place is "".
 */
export function placeLine(place: Place | null): string {
  if (!place) return "";
  const parts = [place.city, place.state_name].filter((p): p is string => Boolean(p));
  if (place.country_code && place.country_code !== INDIA) parts.push(countryName(place.country_code));
  if (parts.length === 0 && place.country_code) parts.push(countryName(place.country_code));
  const line = parts.join(", ");
  return place.pin ? `${line}${line ? " " : ""}${place.pin}`.trim() : line;
}

/**
 * The short text of the Place column: the city and the state, and the country
 * outside India. "" for no place.
 */
export function placeCell(place: Place | null): string {
  if (!place) return "";
  const parts = [place.city, place.state_name].filter((p): p is string => Boolean(p));
  if (place.country_code && (place.country_code !== INDIA || parts.length === 0)) {
    parts.push(countryName(place.country_code));
  }
  return parts.length > 0 ? parts.join(", ") : (place.pin ?? "");
}

export const EMPTY_FORM: PlaceForm = { country_code: "", state_name: "", city: "", pin: "" };

/** The form of a stored place. */
export function formOf(place: Place | null): PlaceForm {
  return {
    country_code: place?.country_code ?? "",
    state_name: place?.state_name ?? "",
    city: place?.city ?? "",
    pin: place?.pin ?? "",
  };
}

/** The digits of a typed PIN: spaces go. */
export function pinDigits(value: string): string {
  return value.replace(/\s+/g, "");
}

/** A PIN of India: six digits that do not start with 0. */
export function isPin(value: string): boolean {
  return /^[1-9][0-9]{5}$/.test(pinDigits(value));
}

/** True when the PIN box asks for a lookup: India (or no country) and six digits. */
export function wantsLookup(form: PlaceForm): boolean {
  return (form.country_code === "" || form.country_code === INDIA) && isPin(form.pin);
}

/**
 * The form after one edit of the member. A state of India picked with no
 * country makes the country India on the screen, so the save sends what the
 * screen shows and the gateway stores the country (`places.plan_place`).
 */
export function editPlace(form: PlaceForm, key: PlaceKey, value: string): PlaceForm {
  const next = { ...form, [key]: value };
  if (key === "state_name" && form.country_code === "" && INDIA_STATES.includes(value)) {
    next.country_code = INDIA;
  }
  return next;
}

/**
 * The form after a PIN was found. Each input that the member typed keeps its
 * value, as the gateway keeps it (`places.plan_place`). Each other input takes
 * the value of the PIN.
 */
export function fillFromPin(form: PlaceForm, typed: ReadonlySet<PlaceKey>, found: PinPlace): PlaceForm {
  const keep = (key: PlaceKey) => typed.has(key) && form[key].trim() !== "";
  return {
    pin: pinDigits(form.pin),
    country_code: keep("country_code") ? form.country_code : found.country_code,
    state_name: keep("state_name") ? form.state_name : found.state_name,
    // A PIN with no city empties the city, unless the member typed one.
    city: keep("city") ? form.city : (found.city ?? ""),
  };
}

/**
 * The inputs of a stored place that a person typed: each one that holds a value
 * when the source of the place is `typed`. A PIN fill on the editor keeps them.
 */
export function typedKeys(place: Place | null): PlaceKey[] {
  if (!place || place.source !== "typed") return [];
  // Beside a PIN, the country and the state came from the PIN, unless a typed
  // value differs (task 6296): a new PIN fills them again, as on a PIN place.
  const filled = place.pin ? ["country_code", "state_name"] : [];
  return PLACE_KEYS.filter((key) => !filled.includes(key) && Boolean(formOf(place)[key].trim()));
}

/** The note under a filled group: "Filled from PIN 560066". */
export function pinNote(pin: string): string {
  return `Filled from PIN ${pinDigits(pin)}`;
}

/**
 * The `place` of an edit (the record page): each of the four inputs as the
 * screen shows it, with an empty one as null. Each key reads
 * as typed, and null is a typed clear, so the gateway stores what the screen
 * shows: a typed city beside a new PIN, and an input cleared beside a kept
 * PIN. The gateway fills only the district and the point. Fence:
 * `tests/fixtures/crm_places_screen_saves.json`.
 */
export function placeBodyAll(form: PlaceForm): Record<PlaceKey, string | null> {
  const out = {} as Record<PlaceKey, string | null>;
  for (const key of PLACE_KEYS) {
    const value = key === "pin" ? pinDigits(form[key]) : form[key].trim();
    out[key] = value || null;
  }
  return out;
}

/**
 * The `place` of a new record (the create form). A new record has nothing to
 * clear, so an empty input stays out, and a GSTIN may still fill the state. An
 * empty input beside a PIN of India goes as null: the lookup filled it, and the
 * member cleared it, so the PIN of the gateway must not fill it again.
 */
export function placeBodyNew(form: PlaceForm): Partial<Record<PlaceKey, string | null>> {
  const all = placeBodyAll(form);
  const beside = wantsLookup(form);
  const out: Partial<Record<PlaceKey, string | null>> = {};
  for (const key of PLACE_KEYS) if (all[key] !== null || beside) out[key] = all[key];
  return out;
}

/** True when the member changed an input of the group. */
export function formChanged(before: PlaceForm, after: PlaceForm): boolean {
  return PLACE_KEYS.some((key) => before[key].trim() !== after[key].trim());
}

/** True when nothing is typed in the group. A new record then sends no place. */
export function formEmpty(form: PlaceForm): boolean {
  return PLACE_KEYS.every((key) => form[key].trim() === "");
}

// ── The words of the lookup ─────────────────────────────────────────────────

export const LOOKING_UP = (pin: string) => `Looking up PIN ${pinDigits(pin)}…`;
export const LOOKUP_FAILED = "Could not look up the PIN.";

/**
 * The credit of the lookup files (GeoNames, CC BY 4.0). It shows where a filled
 * place shows. `THIRD_PARTY_NOTICES.md` holds the full notice.
 */
export const PLACES_CREDIT = "Places: GeoNames (CC BY 4.0)";

/**
 * The hint beside a place whose point is not the point of its PIN: "Near
 * Gurugram", "Approximate: Leh district". null for a PIN point, for a place
 * with no PIN (a typed city is the point of that city), and for a place with no
 * point. The precision is the one of `places.plan_place`.
 */
export function approxNote(place: Place | null): string | null {
  if (!place || !place.pin || place.lat === null || place.lng === null) return null;
  switch (place.precision) {
    case "pin":
      return null;
    case "city":
      // A typed city beside a PIN is not the city of the point: say so, and do
      // not name it ("Near Manesar" for the point of Gurugram would lie).
      if (place.source === "typed") return "Approximate";
      return place.city ? `Near ${place.city}` : "Approximate: city";
    case "district":
      return place.district ? `Approximate: ${place.district} district` : "Approximate: district";
    case "state":
      return place.state_name ? `Approximate: ${place.state_name}` : "Approximate: state";
    default:
      return "Approximate";
  }
}

/** True when `approxNote` already names the district of the place. */
export function approxNamesDistrict(place: Place | null): boolean {
  return Boolean(place?.district && approxNote(place)?.includes(`${place.district} district`));
}

/** The words of a refused lookup: the gateway's own, which name a next step. */
export function lookupRefusal(message: string | undefined, pin: string): string {
  return message?.trim() || `We do not know the PIN code ${pinDigits(pin)}. Check the six digits, or type the city.`;
}

// ── The place filter of a list (the ONE filter grammar) ─────────────────────

/** The place filter of a view. Each part is optional. `none` is "no place". */
export type PlaceFilter = {
  country?: string;
  state?: string;
  city?: string;
  none?: boolean;
};

/** The URL and query names of the filter. They are the gateway's own. */
export const PLACE_PARAMS = {
  country: "place.country",
  state: "place.state",
  city: "place.city",
  none: "place",
} as const;

export function hasPlaceFilter(filter: PlaceFilter | undefined | null): boolean {
  return Boolean(filter && (filter.none || filter.country || filter.state || filter.city));
}

/** The filter of a URL. `place=none` wins over the parts, as the gateway refuses both. */
export function parsePlaceFilter(params: URLSearchParams): PlaceFilter {
  if (params.get(PLACE_PARAMS.none) === "none") return { none: true };
  const out: PlaceFilter = {};
  const country = params.get(PLACE_PARAMS.country)?.trim().toUpperCase();
  if (country && /^[A-Z]{2}$/.test(country)) out.country = country;
  const state = params.get(PLACE_PARAMS.state)?.trim();
  if (state) out.state = state;
  const city = params.get(PLACE_PARAMS.city)?.trim();
  if (city) out.city = city;
  return out;
}

/** The query pairs of the filter, for the list, the board and the export. */
export function placeQuery(filter: PlaceFilter | undefined | null): Record<string, string> {
  if (!filter) return {};
  if (filter.none) return { [PLACE_PARAMS.none]: "none" };
  const out: Record<string, string> = {};
  if (filter.country) out[PLACE_PARAMS.country] = filter.country;
  if (filter.state?.trim()) out[PLACE_PARAMS.state] = filter.state.trim();
  if (filter.city?.trim()) out[PLACE_PARAMS.city] = filter.city.trim();
  return out;
}

/**
 * A stable key of the place filter of a view. The load effect of the list
 * (`page.tsx`) watches it, so a change of the place filter alone reads the
 * list again. Fence: `components/crmPlaces.test.ts`.
 */
export function placeKey(view: { place?: PlaceFilter }): string {
  return JSON.stringify(placeQuery(view.place));
}

/**
 * The view with its place filter only on the flag. Off it, a place key of the
 * address is no filter: the list, the count, the chips and Clear read the view
 * of before the slice.
 */
export function withPlaces<V extends { place?: PlaceFilter }>(view: V, on: boolean | null): V {
  // `null`: the flag is not known yet, so the filter of a link waits for it.
  if (on !== false || view.place === undefined) return view;
  const { place: _dropped, ...rest } = view;
  return rest as V;
}

/** The chip of the filter: "Place: Pune, Maharashtra" or "No place". */
export function placeChip(filter: PlaceFilter | undefined | null): string | null {
  if (!hasPlaceFilter(filter)) return null;
  if (filter!.none) return "No place";
  const parts = [filter!.city, filter!.state].filter((p): p is string => Boolean(p?.trim()));
  if (filter!.country && (filter!.country !== INDIA || parts.length === 0)) {
    parts.push(countryName(filter!.country));
  }
  return `Place: ${parts.join(", ")}`;
}

// ── The city lookup of the form (CRX 11a-c) ─────────────────────────────────

/** One city of `GET /crm/places/lookup?q=`. */
export type CityHit = { name: string; state_name: string | null; country_code: string };

/** Two letters is the least that the gateway answers (`Q_MIN`). */
export const CITY_QUERY_MIN = 2;

/** True when a typed city is long enough to ask the lookup. */
export function wantsCityLookup(text: string): boolean {
  return text.replace(/\s+/g, " ").trim().length >= CITY_QUERY_MIN;
}

/** The muted line under a city of the list: "Karnataka, India". */
export function cityHint(hit: CityHit): string {
  const parts = [hit.state_name, hit.country_code === INDIA ? "India" : countryName(hit.country_code)];
  return parts.filter((p): p is string => Boolean(p)).join(", ");
}

/**
 * The form after a city was picked from the list. The city, its state and its
 * country are the member's own choice now, so they count as typed. The PIN stays in the same country.
 */
export function pickCity(form: PlaceForm, hit: CityHit): PlaceForm {
  // The form reads an empty country as India (`PlaceGroup`), so the pick does too.
  const same = hit.country_code === (form.country_code || INDIA);
  return {
    ...form,
    city: hit.name,
    country_code: hit.country_code,
    // A city with no state (any outside India) keeps the state only in the same country.
    state_name: hit.state_name ?? (same ? form.state_name : ""),
    // A postal code of another country is not the code of the new city.
    pin: same ? form.pin : "",
  };
}
