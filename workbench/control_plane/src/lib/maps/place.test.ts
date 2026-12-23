// STU-MAPS MAPS-3b (task 6452): the pure rules of a place lookup, and the page fetch.
//
// Mutations run on 2026-12-22, each one turned a named case red:
//  - `surePlace` drops the `exact` check -> "an offer is never sure".
//  - `surePlace` drops the country check -> "one place outside India".
//  - `placeMarker` reads `approximate` only for a district -> "a centre draws hollow".
//  - `fetchPlace` puts `q` in the URL -> "the text goes in the body only".
//  - `names` caps its list at 200 -> "takes a long list of longer names".
import { readFileSync } from "node:fs";
import path from "node:path";

import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchPlace } from "./host";
import {
  PLACE_MATCHES_MAX, PLACE_QUERY_MAX, PLACE_WORDS, SAMPLE_PLACE_ATTRIBUTION, choiceLabels, choiceWords, placeAnswerOf, placeMarker, placeNote,
  placeRequestOf, placeView, samplePlaces, surePlace,
} from "./place";
import type { PlaceAnswer, PlaceMatch } from "./types";

const PUNE: PlaceMatch = {
  lat: 18.51957, lng: 73.85535, label: "Pune, Maharashtra", road: null, area: null, city: "Pune", state: "Maharashtra",
  postcode: null, country: "IN", kind: "city", provider: "table", at: "2026-12-22T10:00:00Z", approximate: true,
  attribution: "Places: GeoNames (CC BY 4.0)",
};
const PIN: PlaceMatch = { ...PUNE, label: "560066, Bengaluru, Karnataka", postcode: "560066", kind: "pin", approximate: false };
const ABROAD: PlaceMatch = { ...PUNE, label: "Whitefield, GB", country: "GB", state: null };
const answer = (over: Partial<PlaceAnswer> = {}): PlaceAnswer =>
  ({ matches: [PUNE], exact: true, country_named: false, names: ["pune"], longer: [], ...over });
/** No word of the author's reasons, or the SDK hides the sentence from the member (`DEV_REASON_SOURCE`). */
const DEV = /\b(actions?|args?|sources?|calls?|door|bridge|method|manifest|schema|sdk|handler|nonce)\b/i;

afterEach(() => {
  vi.restoreAllMocks();
});

describe("a place request (MAPS-3a D2)", () => {
  it("keeps only the text, as one trimmed line", () => {
    expect(placeRequestOf({ q: "  Pune ,  Maharashtra ", url: "https://evil.example", org: "x" })).toEqual({ q: "Pune , Maharashtra" });
    expect(placeRequestOf({ q: "पुणे" })).toEqual({ q: "पुणे" });
  });

  it("refuses each text outside the grammar", () => {
    const bad: unknown[] = [null, "Pune", [], {}, { q: 1 }, { q: "" }, { q: "   " }, { q: "a\nb" }, { q: "a\u0007" }, { q: "\ud800x" }, { q: "x".repeat(201) }];
    for (const raw of bad) expect(placeRequestOf(raw), JSON.stringify(raw)).toBeNull();
    // The count is in characters, as in the gateway, not in UTF-16 units.
    expect(placeRequestOf({ q: "😀".repeat(200) })).toEqual({ q: "😀".repeat(200) });
    expect(placeRequestOf({ q: "😀".repeat(201) })).toBeNull();
  });

  it("holds the limits of the gateway", () => {
    const py = readFileSync(path.resolve(__dirname, "../../../../../apps/services/gateway/gateway/maps/places.py"), "utf8");
    expect(py).toContain(`MAX_QUERY = ${PLACE_QUERY_MAX}\n`);
    expect(py).toContain(`MAX_MATCHES = ${PLACE_MATCHES_MAX}\n`);
  });
});

describe("a place answer (MAPS-3a D3)", () => {
  it("keeps the shape, and drops each other key", () => {
    const raw = { ...answer(), secret: 1, matches: [{ ...PUNE, extra: "x" }] };
    expect(placeAnswerOf(raw)).toEqual(answer());
    expect(placeAnswerOf(answer({ matches: [] }))).toEqual(answer({ matches: [] }));
  });

  it("refuses another shape", () => {
    const bad: unknown[] = [
      null, [], {}, { ...answer(), exact: "yes" }, { ...answer(), matches: Array(6).fill(PUNE) }, { ...answer(), longer: null },
      ...[{ lat: 91 }, { lng: "77" }, { label: "" }, { kind: "road" }, { provider: "google" }, { approximate: null }, { attribution: 1 }]
        .map((over) => ({ ...answer(), matches: [{ ...PUNE, ...over }] })),
    ];
    for (const raw of bad) expect(placeAnswerOf(raw), JSON.stringify(raw)?.slice(0, 80)).toBeNull();
  });

  it("takes a long list of longer names: San alone has 276", () => {
    const longer = Array.from({ length: 276 }, (_, i) => `san ${i}`);
    expect(placeAnswerOf(answer({ longer }))?.longer).toHaveLength(276);
  });
});

describe("a sure place and a choice (D6)", () => {
  it("one exact place of India is sure, and so is one outside India with its country in the text", () => {
    expect(surePlace(answer())).toBe(PUNE);
    expect(surePlace(answer({ matches: [ABROAD], country_named: true }))).toBe(ABROAD);
  });

  it("an offer is never sure, and neither are several places or none", () => {
    expect(surePlace(answer({ exact: false }))).toBeNull();
    expect(surePlace(answer({ matches: [PUNE, PIN] }))).toBeNull();
    expect(surePlace(answer({ matches: [] }))).toBeNull();
  });

  it("one place outside India with no country in the text is an offer", () => {
    expect(surePlace(answer({ matches: [ABROAD] }))).toBeNull();
  });

  it("has plain words for each case", () => {
    expect(choiceWords(answer({ matches: [] }))).toBe(PLACE_WORDS.none);
    expect(choiceWords(answer({ exact: false }))).toBe(PLACE_WORDS.offer);
    expect(choiceWords(answer({ matches: [ABROAD] }))).toBe(PLACE_WORDS.abroad);
    expect(choiceWords(answer({ matches: [PUNE, ABROAD] }))).toBe(PLACE_WORDS.several);
    for (const words of Object.values(PLACE_WORDS)) expect(words).not.toMatch(DEV);
  });

  it("two towns with one label show their numbers", () => {
    const twin = { ...PUNE, lat: 27.1, lng: 75.2 };
    expect(choiceLabels([PUNE, twin, PIN])).toEqual(["Pune, Maharashtra (18.52, 73.86)", "Pune, Maharashtra (27.10, 75.20)", PIN.label]);
  });
});

describe("the marker of a place (D8)", () => {
  it("a centre draws hollow, a PIN code does not, and a saved record draws as its match did", () => {
    expect(placeMarker(PUNE)).toEqual({ id: "place", lat: PUNE.lat, lng: PUNE.lng, label: PUNE.label, approximate: true });
    expect(placeMarker(PIN).approximate).toBe(false);
    expect(placeMarker({ lat: 1, lng: 2, label: "x", kind: "district" }, "r1")).toEqual({ id: "r1", lat: 1, lng: 2, label: "x", approximate: true });
    expect(placeMarker({ lat: 1, lng: 2 }).approximate).toBe(true);
    expect([placeNote(PIN), placeNote(PUNE), placeNote({ kind: "district" })]).toEqual([null, PLACE_WORDS.city, PLACE_WORDS.district]);
  });
});

describe("the view of a place (D8)", () => {
  it("each place has its own key, so a second place moves the map, and no place gives no view", () => {
    expect(placeView(PUNE)).toEqual({ view: { lat: PUNE.lat, lng: PUNE.lng, zoom: 11 }, viewKey: `18.51957,73.85535,${PUNE.at}` });
    // A second lookup of the same point gets its own key, so the map goes back to it.
    expect(placeView({ ...PUNE, at: "2030-01-01T00:00:00Z" }).viewKey).not.toBe(placeView(PUNE).viewKey);
    expect(placeView(ABROAD).viewKey).toBe(placeView(PUNE).viewKey);
    expect(placeView({ lat: 1, lng: 2 }).viewKey).not.toBe(placeView(PUNE).viewKey);
    expect(placeView(null)).toEqual({});
  });
});

describe("the sample place (D5)", () => {
  it("is marked, passes the check of an answer, and refuses a bad text", async () => {
    const got = await samplePlaces({ q: "Pune" }, new Date("2026-12-22T10:00:00.123Z"));
    expect(got.matches).toHaveLength(1);
    expect(got.matches[0]).toMatchObject({ provider: "sample", attribution: SAMPLE_PLACE_ATTRIBUTION, at: "2026-12-22T10:00:00Z" });
    expect(placeAnswerOf(got)).toEqual(got);
    await expect(samplePlaces({ q: "" })).rejects.toMatchObject({ code: "bad_map_request", message: PLACE_WORDS.bad });
  });
});

describe("fetchPlace, the page fetch of a place (D4)", () => {
  const server = (status: number, body: unknown) => {
    const seen: { url: string; init: RequestInit }[] = [];
    const impl = (async (url: string, init: RequestInit) => {
      seen.push({ url: String(url), init });
      return new Response(typeof body === "string" ? body : JSON.stringify(body), { status });
    }) as unknown as typeof fetch;
    return { impl, seen };
  };
  const QUERY = "Zanzibar Lane 77";

  it("the text goes in the body only", async () => {
    const { impl, seen } = server(200, answer());
    await expect(fetchPlace({ q: QUERY, extra: 1 } as never, impl)).resolves.toEqual(answer());
    expect(seen.map((s) => s.url)).toEqual(["/api/maps/place"]);
    expect(JSON.parse(String(seen[0].init.body))).toEqual({ q: QUERY });
    expect(JSON.stringify({ ...seen[0].init, body: "" })).not.toContain("Zanzibar");
  });

  it("each refusal has plain words with no text of the query, and nothing goes to the console", async () => {
    const logs = (["log", "warn", "error", "info", "debug"] as const).map((k) => vi.spyOn(console, k).mockImplementation(() => undefined));
    const busy = { detail: { code: "maps_busy", message: "You asked for many places in a short time. Wait a minute, then try again." } };
    const store = { detail: { code: "store_busy", message: "The place lookup cannot count its calls now. Try again in a moment." } };
    const cases: [number, unknown, string][] = [
      [404, { detail: "Not Found" }, PLACE_WORDS.off],
      [429, busy, busy.detail.message],
      [429, {}, PLACE_WORDS.busy],
      [503, store, PLACE_WORDS.busy],
      [500, `Internal Server Error at ${QUERY}`, PLACE_WORDS.failed],
      [200, { matches: [{}] }, PLACE_WORDS.failed],
    ];
    for (const [status, body, message] of cases) {
      const err = await fetchPlace({ q: QUERY }, server(status, body).impl).catch((e: unknown) => e as Error);
      expect((err as Error).message, String(status)).toBe(message);
      expect((err as Error).message).not.toMatch(DEV);
      expect(`${(err as Error).message} ${(err as Error).stack}`).not.toContain("Zanzibar");
    }
    const down = (async () => { throw new Error(`could not reach ${QUERY}`); }) as unknown as typeof fetch;
    await expect(fetchPlace({ q: QUERY }, down)).rejects.toMatchObject({ status: 0, message: PLACE_WORDS.failed });
    for (const log of logs) expect(log).not.toHaveBeenCalled();
  });
});
