// A place on each record (CRX rung 11a, task 6240, `crm_complete.md` section 18).
// The runner has no DOM, so the Place group and the record page are rendered to
// a string, and the rules are pure functions.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { cityHint, pickCity, wantsCityLookup } from "../lib/places";
import { extraQuery, exportQuery, listQuery } from "../lib/filters";
import { activeFilterChips, filterFields, removeFilter } from "../lib/filterFields";
import {
  EMPTY_FORM,
  fillFromPin,
  formChanged,
  formEmpty,
  hasPlaceKey,
  isPin,
  parsePlaceFilter,
  pinNote,
  placeCell,
  placeChip,
  placeLine,
  placeOf,
  placeQuery,
  wantsLookup,
  type PinPlace,
} from "../lib/places";
import type { EntitySlug } from "../lib/types";
import { DEFAULT_VIEW, parseView, selectTab, serializeView } from "../lib/urlState";
import { applyView, captureFilters, isFiltered, type SavedView } from "../lib/savedViews";
import { activeCount } from "../lib/filterBar";
import { PLACES_CREDIT, editPlace, formOf, placeBodyAll, placeBodyNew, placeKey, typedKeys, withPlaces, type PlaceKey } from "../lib/places";
import PlaceGroup, { PlaceNote } from "./PlaceGroup";
import { withPlaceColumn } from "./RecordList";
import RecordPlace from "./RecordPlace";
import { RecordPage } from "./RecordSheet";

const noop = () => undefined;

const BENGALURU = {
  country_code: "IN",
  state_code: "KA",
  state_name: "Karnataka",
  district: "Bengaluru Urban",
  city: "Bengaluru",
  pin: "560066",
  lat: 13.2257,
  lng: 77.575,
  precision: "pin",
  source: "pin",
};

const FOUND: PinPlace = {
  pin: "560066",
  district: "Bengaluru Urban",
  state_name: "Karnataka",
  state_code: "KA",
  country_code: "IN",
  city: "Bengaluru",
  lat: 13.2257,
  lng: 77.575,
};

const page = (entity: EntitySlug, record: Record<string, unknown>) =>
  renderToStaticMarkup(
    createElement(RecordPage, {
      entity,
      record: { id: "1", name: "Pump", lead_name: "Asha", owner_email: "a@b.test", ...record },
      statuses: [],
      timeline: [],
      dealContacts: [],
      saving: false,
      fieldDefs: null,
      tab: "overview",
      onTab: noop,
      companyName: null,
      onPatch: noop,
      onMoveStatus: noop,
      onLog: noop,
      onToggleTask: noop,
      onConvert: noop,
      onSetPrimary: noop,
      onDetach: noop,
      onOpenContact: noop,
      now: new Date("2026-12-12T10:00:00Z"),
    }),
  );

const group = (value = EMPTY_FORM) =>
  renderToStaticMarkup(createElement(PlaceGroup, { value, onChange: noop }));

describe("the place of a read (CRX 11a)", () => {
  it("reads a place, and reads none for each other shape", () => {
    expect(placeOf({ place: BENGALURU })?.state_name).toBe("Karnataka");
    for (const place of [undefined, null, {}, [], "x", { city: "  " }, { lat: 1 }]) {
      expect(placeOf({ place })).toBeNull();
    }
  });

  it("says the place in one line, and the city and state in the column", () => {
    expect(placeLine(placeOf({ place: BENGALURU }))).toBe("Bengaluru, Karnataka 560066");
    expect(placeCell(placeOf({ place: BENGALURU }))).toBe("Bengaluru, Karnataka");
    expect(placeCell(placeOf({ place: { city: "Austin", state_name: "Texas", country_code: "US" } }))).toBe(
      "Austin, Texas, United States",
    );
    expect(placeLine(placeOf({ place: { country_code: "DE", city: "Berlin" } }))).toBe("Berlin, Germany");
    expect(placeLine(placeOf({ place: { state_name: "Goa", country_code: "IN" } }))).toBe("Goa");
    expect(placeLine(null)).toBe("");
  });

  it("knows the key of the flag from the read", () => {
    expect(hasPlaceKey({ place: null })).toBe(true);
    expect(hasPlaceKey({ id: "1" })).toBe(false);
  });
});

describe("the form of the Place group", () => {
  it("asks for a lookup with six digits in India or no country", () => {
    expect(isPin("560 066")).toBe(true);
    expect(isPin("060066")).toBe(false);
    expect(wantsLookup({ ...EMPTY_FORM, pin: "560066" })).toBe(true);
    expect(wantsLookup({ ...EMPTY_FORM, pin: "560066", country_code: "US" })).toBe(false);
    expect(wantsLookup({ ...EMPTY_FORM, pin: "5600" })).toBe(false);
  });

  it("fills the rest from a PIN, and keeps what the member typed", () => {
    const filled = fillFromPin({ ...EMPTY_FORM, pin: "560 066" }, new Set(["pin"]), FOUND);
    expect(filled).toEqual({ pin: "560066", country_code: "IN", state_name: "Karnataka", city: "Bengaluru" });
    const kept = fillFromPin(
      { ...EMPTY_FORM, pin: "560066", city: "Whitefield" },
      new Set(["pin", "city"]),
      FOUND,
    );
    expect(kept.city).toBe("Whitefield");
    expect(kept.state_name).toBe("Karnataka");
    // An input that the member typed and then emptied takes the PIN's value.
    const emptied = fillFromPin({ ...EMPTY_FORM, pin: "560066" }, new Set(["pin", "city"]), FOUND);
    expect(emptied.city).toBe("Bengaluru");
    // A PIN with no city empties a city that the member did not type.
    const leh = fillFromPin({ ...EMPTY_FORM, pin: "194101", city: "Bengaluru" }, new Set(["pin"]), {
      ...FOUND, pin: "194101", state_name: "Ladakh", city: null,
    });
    expect(leh.city).toBe("");
  });

  it("sends each input, with an empty one as null", () => {
    // Each key reads as typed, and null is a typed clear (`places.plan_place`).
    expect(placeBodyAll({ ...EMPTY_FORM, pin: "560 066", city: " Pune " })).toEqual({
      country_code: null,
      state_name: null,
      city: "Pune",
      pin: "560066",
    });
    expect(formEmpty(EMPTY_FORM)).toBe(true);
    expect(formChanged(EMPTY_FORM, { ...EMPTY_FORM, city: "Pune" })).toBe(true);
    expect(pinNote("560 066")).toBe("Filled from PIN 560066");
  });

  it("credits GeoNames under the group (CC BY 4.0)", () => {
    expect(group()).toContain(PLACES_CREDIT);
    expect(PLACES_CREDIT).toBe("Places: GeoNames (CC BY 4.0)");
  });

  it("seeds the typed inputs of a typed place only", () => {
    const typed = placeOf({ place: { ...BENGALURU, source: "typed", city: "Leh", pin: "194101" } });
    // Beside a PIN, the country and the state came from the PIN (task 6296).
    expect(typedKeys(typed)).toEqual(["city", "pin"]);
    expect(typedKeys(placeOf({ place: { ...typed, pin: null } }))).toEqual(["country_code", "state_name", "city"]);
    expect(typedKeys(placeOf({ place: BENGALURU }))).toEqual([]);
  });

  it("draws Country, State, City and PIN in one group, one column on a phone", () => {
    const html = group();
    expect(html).toContain("data-place-group");
    expect(html).toContain("<legend");
    for (const label of ["Country", "State", "City", "PIN code"]) expect(html).toContain(label);
    // One column at 390 px, two from `sm`.
    expect(html).toContain("grid-cols-1");
    expect(html).toContain("sm:grid-cols-2");
    expect(html).toContain('inputMode="numeric"');
    expect(html).not.toMatch(/#[0-9a-f]{3,6}\b|rgb\(/i);
  });

  it("asks for a postal code with a text box for a state outside India", () => {
    const html = group({ country_code: "DE", state_name: "Bavaria", city: "", pin: "" });
    expect(html).toContain("Postal code");
    expect(html).toContain('value="Bavaria"');
  });

  it("draws each state of the lookup in one note line", () => {
    const note = (state: Parameters<typeof PlaceNote>[0]["state"]) =>
      renderToStaticMarkup(createElement(PlaceNote, { state, onRetry: noop }));
    expect(note({ kind: "idle" })).toContain('role="status"');
    expect(note({ kind: "loading", pin: "560066" })).toContain("Looking up PIN 560066…");
    expect(note({ kind: "filled", pin: "560066" })).toContain("Filled from PIN 560066");
    const refused = note({ kind: "refused", text: "We do not know the PIN code 999999. Check the six digits, or type the city." });
    expect(refused).toContain("text-destructive");
    expect(refused).toContain("type the city");
    const failed = note({ kind: "failed", pin: "560066" });
    expect(failed).toContain("Could not look up the PIN.");
    expect(failed).toContain("Try again");
  });
});

describe("the Place group of the record page", () => {
  it("draws the place of a lead, with Edit place", () => {
    const html = page("leads", { place: BENGALURU });
    expect(html).toContain("data-record-place");
    expect(html).toContain("Bengaluru, Karnataka 560066");
    expect(html).toContain("District: Bengaluru Urban");
    expect(html).toContain("Edit place");
  });

  it("says no place yet, with Add a place", () => {
    const html = page("contacts", { place: null });
    expect(html).toContain("No place yet.");
    expect(html).toContain("Add a place");
  });

  it("draws the place of a deal's company, with no editor", () => {
    const html = page("deals", { place: BENGALURU, company_id: "c1" });
    expect(html).toContain("Place of the company");
    expect(html).not.toContain("Edit place");
    expect(page("deals", { place: null })).toContain("The deal names no company");
  });

  it("draws nothing off the flag: the read has no place key", () => {
    expect(page("leads", {})).not.toContain("data-record-place");
    expect(page("deals", {})).not.toContain("Place of the company");
  });

  it("opens the editor with the stored place, and a mirrored record reads only", () => {
    const html = renderToStaticMarkup(
      createElement(RecordPlace, {
        entity: "organizations",
        record: { id: "1", place: BENGALURU },
        saving: false,
        startEditing: true,
        onPatch: noop,
      }),
    );
    expect(html).toContain("data-place-group");
    expect(html).toContain('value="Bengaluru"');
    // The page has its own heading, so the legend is for a screen reader only.
    expect(html).toContain('<legend class="sr-only">Place</legend>');
    expect(html).toContain("Save place");
    const locked = renderToStaticMarkup(
      createElement(RecordPlace, { entity: "leads", record: { id: "1", place: BENGALURU }, saving: false, locked: true, onPatch: noop }),
    );
    expect(locked).not.toContain("Edit place");
  });
});

describe("the place filter of a list (the one filter grammar)", () => {
  it("reads and writes the gateway's own names in the URL", () => {
    const view = parseView("tab=leads&place.state=Karnataka&place.city=Pune&place.country=in");
    expect(view.place).toEqual({ country: "IN", state: "Karnataka", city: "Pune" });
    expect(serializeView(view)).toContain("place.state=Karnataka");
    expect(parseView("tab=leads&place=none").place).toEqual({ none: true });
    // A view with no place has no key, as before the slice.
    expect("place" in parseView("tab=leads")).toBe(false);
    expect(selectTab(view, "contacts").place).toBeUndefined();
  });

  it("sends the filter to the list, the board and the export alike", () => {
    const view = { ...DEFAULT_VIEW, tab: "leads" as const, place: { state: "Karnataka" } };
    expect(extraQuery("leads", view)["place.state"]).toBe("Karnataka");
    expect(listQuery("leads", view)["place.state"]).toBe("Karnataka");
    expect(exportQuery("leads", view)["place.state"]).toBe("Karnataka");
    expect(placeQuery({ none: true })).toEqual({ place: "none" });
    const plain = listQuery("leads", { ...DEFAULT_VIEW, tab: "leads" });
    expect(Object.keys(plain).some((k) => k.startsWith("place"))).toBe(false);
  });

  it("offers the field and its chip on the flag only", () => {
    const view = { ...DEFAULT_VIEW, tab: "leads" as const, place: { city: "Pune", state: "Maharashtra" } };
    const on = filterFields("leads", [], false, true);
    expect(on.some((f) => f.kind === "place")).toBe(true);
    expect(activeFilterChips(view, on).map((c) => c.label)).toContain("Place: Pune, Maharashtra");
    expect(removeFilter(view, "place").place).toBeUndefined();
    const off = filterFields("leads", [], false, false);
    expect(off.some((f) => f.kind === "place")).toBe(false);
    expect(activeFilterChips(view, off).some((c) => c.id === "place")).toBe(false);
    expect(placeChip({ none: true })).toBe("No place");
    expect(parsePlaceFilter(new URLSearchParams("place.country=India")).country).toBeUndefined();
  });

  it("keeps a place filter in a saved view, and counts it as a filter (fix round B3)", () => {
    const view = { ...DEFAULT_VIEW, tab: "leads" as const, place: { state: "Karnataka" } };
    expect(captureFilters(view).place).toEqual({ state: "Karnataka" });
    expect(isFiltered(view)).toBe(true);
    expect(isFiltered({ ...DEFAULT_VIEW, tab: "leads" })).toBe(false);
    const saved = {
      id: "v1", entity: "leads", name: "Karnataka", owner_email: "a@b.test", shared: false,
      layout: "list", filters: { place: { state: "Karnataka" } }, sort: null, columns: null,
      pipeline_id: null,
    } as unknown as SavedView;
    expect(applyView(saved).place).toEqual({ state: "Karnataka" });
    expect("place" in applyView({ ...saved, filters: {} } as SavedView)).toBe(false);
  });

  it("drops the place keys of the address off the flag (fix round N2)", () => {
    const view = parseView("tab=leads&place.state=Karnataka");
    expect(withPlaces(view, false).place).toBeUndefined();
    expect(activeCount(withPlaces(view, false))).toBe(0);
    expect(activeCount(withPlaces(view, true))).toBe(1);
    // While the flag is unknown, the filter of a link waits.
    expect(withPlaces(view, null).place).toEqual({ state: "Karnataka" });
  });

  it("puts the Place column before the owner", () => {
    const columns = [{ key: "name", label: "Deal" }, { key: "owner_email", label: "Owner" }];
    expect(withPlaceColumn(columns).map((c) => c.key)).toEqual(["name", "place", "owner_email"]);
    expect(withPlaceColumn([{ key: "name", label: "Deal" }]).map((c) => c.key)).toEqual(["name", "place"]);
  });
});


type ScreenCase = {
  name: string;
  stored: Record<string, string | number | null>;
  edits: Partial<Record<PlaceKey, string>>;
  lookup: PinPlace | null;
  shown: Record<PlaceKey, string>;
  body: Record<PlaceKey, string | null>;
};

const SCREEN: ScreenCase[] = JSON.parse(
  readFileSync(new URL("../../../../../../tests/fixtures/crm_places_screen_saves.json", import.meta.url), "utf-8"),
).cases;

describe("the record page sends what it shows (fix round 3, B2 gap)", () => {
  it.each(SCREEN.map((c) => [c.name, c] as const))("%s", (_name, c) => {
    const stored = placeOf({
      place: { ...c.stored, precision: c.stored.place_precision, source: c.stored.place_source },
    });
    // The editor: the stored form, the typed inputs of a typed place, the edits.
    const typed = new Set<PlaceKey>([...typedKeys(stored), ...(Object.keys(c.edits) as PlaceKey[])]);
    let edited = formOf(stored);
    for (const [key, value] of Object.entries(c.edits)) edited = editPlace(edited, key as PlaceKey, value);
    const shown = c.lookup ? fillFromPin(edited, typed, c.lookup) : edited;
    expect(shown).toEqual(c.shown);
    // tests/unit/test_crm_places_data.py stores this body, and finds `shown`.
    expect(placeBodyAll(shown)).toEqual(c.body);
  });
});

describe("an approximate point and the credit (fix round 4)", () => {
  const show = (place: Record<string, unknown>) =>
    renderToStaticMarkup(
      createElement(RecordPlace, { entity: "leads", record: { id: "1", place }, saving: false, onPatch: noop }),
    );

  it("marks a point that is not the point of its PIN, beside the place", () => {
    const district = show({ ...BENGALURU, state_name: "Ladakh", district: "Leh", city: null, pin: "194999",
                            precision: "district" });
    expect(district).toMatch(/<span data-place-approx="" class="text-muted-foreground"> · Approximate: Leh district<\/span>/);
    const city = show({ ...BENGALURU, district: "Gurgaon", city: "Gurugram", pin: "122001", precision: "city" });
    expect(city).toContain("Near Gurugram");
    // Task 6296: a typed city beside the PIN is not the city of the point.
    const typedCity = show({ ...BENGALURU, district: "Gurgaon", city: "Manesar", pin: "122001",
                             precision: "city", source: "typed" });
    expect(typedCity).not.toContain("Near Manesar");
    expect(typedCity).toMatch(/<span data-place-approx="" class="text-muted-foreground"> · Approximate<\/span>/);
    // Beside a PIN, the state came from the PIN: a new PIN fills it again.
    expect(typedKeys(placeOf({ place: { ...BENGALURU, city: "Manesar", source: "typed" } }))).toEqual(["city", "pin"]);
    // The district shows once: in the hint, or in the detail line, never in both.
    expect(district.match(/Leh/g)?.length).toBe(1);
    expect(district).not.toContain("District: Leh");
    expect(city).toContain("District: Gurgaon");
    // A PIN point, a typed city with no PIN, and a place with no point, show no hint.
    expect(show({ ...BENGALURU, precision: "pin" })).not.toContain("data-place-approx");
    expect(show({ ...BENGALURU, pin: null, precision: "city" })).not.toContain("data-place-approx");
    expect(show({ ...BENGALURU, lat: null, lng: null, precision: "state" })).not.toContain("data-place-approx");
  });

  it("credits GeoNames in the footer of a list with the Place column", () => {
    // The list needs the flag of its org, which a string render does not read,
    // so this reads the footer of its source.
    const source = readFileSync(new URL("./RecordList.tsx", import.meta.url), "utf-8").replace(/\r\n/g, "\n");
    const footer = source.slice(source.indexOf("<footer"), source.indexOf("</footer>"));
    expect(footer).toContain("{placesOn ? ` · ${PLACES_CREDIT}` : \"\"}");
    expect(PLACES_CREDIT).toBe("Places: GeoNames (CC BY 4.0)");
  });
});

describe("the body of a new record (fix round 4)", () => {
  it("leaves an empty input out, unless a PIN of India would fill it", () => {
    expect(placeBodyNew({ ...EMPTY_FORM, country_code: "IN", state_name: "Karnataka", city: "Mysuru" })).toEqual({
      country_code: "IN", state_name: "Karnataka", city: "Mysuru",
    });
    expect(placeBodyNew({ country_code: "IN", state_name: "Karnataka", city: "", pin: "560066" })).toEqual({
      country_code: "IN", state_name: "Karnataka", city: null, pin: "560066",
    });
    expect(editPlace(EMPTY_FORM, "state_name", "Kerala").country_code).toBe("IN");
    expect(editPlace({ ...EMPTY_FORM, country_code: "NP" }, "state_name", "Bagmati").country_code).toBe("NP");
  });
});

describe("a change of the place filter alone reads the list again (fix round 4)", () => {
  it("gives a new key for a new place filter, and the load effect watches it", () => {
    const none = parseView("tab=leads&q=bosch");
    const state = parseView("tab=leads&q=bosch&place.state=Karnataka");
    expect(placeKey(none)).not.toBe(placeKey(state));
    expect(placeKey(state)).not.toBe(placeKey(parseView("tab=leads&q=bosch&place.city=Pune")));
    expect(placeKey(state)).toBe(placeKey(parseView("tab=leads&q=bosch&place.state=Karnataka")));
    // The page builds the key from the view it loads, and the effect that
    // calls `loadList` and `loadBoard` lists it among its dependencies.
    const source = readFileSync(new URL("../page.tsx", import.meta.url), "utf-8").replace(/\r\n/g, "\n");
    expect(source).toContain("const placeFilterKey = placeKey(loadView);");
    const effect = source.slice(source.indexOf("else if (isEntity(view.tab)) store.loadList(view.tab, loadView);"));
    const deps = effect.slice(effect.indexOf("}, ["), effect.indexOf("]);"));
    expect(deps).toContain("customKey,");
    expect(deps).toContain("placeFilterKey,");
  });
});

describe("the city lookup of the form (CRX 11a-c)", () => {
  it("asks from two letters, spaces not counted", () => {
    expect(wantsCityLookup("p")).toBe(false);
    expect(wantsCityLookup("  p ")).toBe(false);
    expect(wantsCityLookup("pu")).toBe(true);
  });

  it("a pick fills the city, the state and the country, and keeps the PIN", () => {
    const form = { ...EMPTY_FORM, pin: "411001" };
    const next = pickCity(form, { name: "Pune", state_name: "Maharashtra", country_code: "IN" });
    expect(next).toEqual({ country_code: "IN", state_name: "Maharashtra", city: "Pune", pin: "411001" });
  });

  it("a city with no state keeps the state only in the same country", () => {
    const form = { ...EMPTY_FORM, country_code: "DE", state_name: "Bavaria" };
    expect(pickCity(form, { name: "Munich", state_name: null, country_code: "DE" }).state_name).toBe("Bavaria");
    const india = { ...EMPTY_FORM, country_code: "IN", state_name: "Karnataka" };
    const dubai = pickCity(india, { name: "Dubai", state_name: null, country_code: "AE" });
    expect(dubai.state_name).toBe("");
    expect(dubai.country_code).toBe("AE");
    // The PIN of India does not stay beside a city of another country.
    expect(pickCity({ ...india, pin: "560066" }, { name: "Dubai", state_name: null, country_code: "AE" }).pin).toBe("");
  });

  it("an empty country reads as India, so a state and a PIN do not follow a city abroad", () => {
    const form = { ...EMPTY_FORM, state_name: "Karnataka", pin: "560066" };
    const dubai = pickCity(form, { name: "Dubai", state_name: null, country_code: "AE" });
    expect(dubai.state_name).toBe("");
    expect(dubai.pin).toBe("");
    const pune = pickCity(form, { name: "Pune", state_name: null, country_code: "IN" });
    expect(pune.state_name).toBe("Karnataka");
    expect(pune.pin).toBe("560066");
  });

  it("the hint names the state and the country", () => {
    expect(cityHint({ name: "Pune", state_name: "Maharashtra", country_code: "IN" })).toBe("Maharashtra, India");
    expect(cityHint({ name: "X", state_name: null, country_code: "IN" })).toBe("India");
  });
});
