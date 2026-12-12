/**
 * The closed set of map requests, and the pure geometry of the map part (STU-MAPS 11c, task 6242).
 * A URL outside the set parses to null, so MapView refuses it with no fetch. Each path that a
 * request names is on our own host.
 */
import { describe, expect, it } from "vitest";

import { boundsOf, clampHeight, decodeLine, encodeLine, MAX_CLUSTERED, MAX_POINTS, placeCard, splitMarkers, splitNote, viewMoved, ViewEchoes } from "./geo";
import { canvasResolver, parseColor, toHex } from "./paint";
import { parseMapUrl, requestPath, validTile } from "./requests";
import type { MapRequest } from "./types";

describe("the grammar of a map request", () => {
  it("parses each kind of the closed set to a path on our own host", () => {
    const cases: [string, string][] = [
      ["cc-map://tiles/4/11/6", "/api/maps/tiles/4/11/6"],
      ["cc-map://boundary/india-outline", "/api/maps/boundary/india-outline"],
      ["cc-map://boundary/countries", "/api/maps/boundary/countries"],
      ["cc-map://glyphs/Noto%20Sans%20Regular/0-255.pbf", "/maps/glyphs/Noto%20Sans%20Regular/0-255.pbf"],
      ["cc-map://glyphs/Noto%20Sans%20Medium/65280-65535.pbf", "/maps/glyphs/Noto%20Sans%20Medium/65280-65535.pbf"],
      ["cc-map://sprites/light.json", "/maps/sprites/light.json"],
      ["cc-map://sprites/dark@2x.png", "/maps/sprites/dark@2x.png"],
    ];
    for (const [url, want] of cases) {
      const r = parseMapUrl(url);
      expect(r, url).not.toBeNull();
      expect(requestPath(r!)).toBe(want);
      expect(want.startsWith("/")).toBe(true);
    }
  });

  it("refuses each URL outside the set", () => {
    for (const url of [
      "https://tile.openstreetmap.org/4/11/6.png",
      "cc-map://tiles/16/0/0",
      "cc-map://tiles/4/16/0",
      "cc-map://tiles/-1/0/0",
      "cc-map://tiles/4/1/1/extra",
      "cc-map://boundary/../../etc/passwd",
      "cc-map://boundary/pakistan",
      "cc-map://glyphs/Comic%20Sans/0-255.pbf",
      "cc-map://glyphs/Noto%20Sans%20Regular/1-256.pbf",
      "cc-map://glyphs/Noto%20Sans%20Regular/0-511.pbf",
      "cc-map://glyphs/Noto%20Sans%20Regular/65536-65791.pbf",
      "cc-map://glyphs/%E0%A4/0-255.pbf",
      "cc-map://sprites/black.json",
      "cc-map://sprites/light@3x.png",
      "cc-map://other/1",
    ]) {
      expect(parseMapUrl(url), url).toBeNull();
    }
  });

  it("holds a tile to the range of the street map file", () => {
    expect(validTile(0, 0, 0)).toBe(true);
    expect(validTile(15, 32767, 32767)).toBe(true);
    expect(validTile(15, 32768, 0)).toBe(false);
    expect(validTile(16, 0, 0)).toBe(false);
    expect(validTile(2, 1.5, 0)).toBe(false);
  });
});

describe("the geometry of the part", () => {
  it("decodes an encoded polyline of precision 5, and encodes it back", () => {
    // The example of the format: (38.5, -120.2), (40.7, -120.95), (43.252, -126.453).
    expect(decodeLine("_p~iF~ps|U_ulLnnqC_mqNvxq`@")).toEqual([
      [-120.2, 38.5],
      [-120.95, 40.7],
      [-126.453, 43.252],
    ]);
    const pts: [number, number][] = [[77.5946, 12.9716], [77.6408, 12.9784], [73.8567, 18.5204]];
    expect(decodeLine(encodeLine(pts))).toEqual(pts);
    expect(decodeLine("")).toEqual([]);
    expect(decodeLine("~~~")).toEqual([]);
  });

  it("a marker out of range draws no point, and the caps hold", () => {
    const split = splitMarkers(
      [
        { id: "ok", lat: 12, lng: 77 },
        { id: "lat", lat: 91, lng: 77 },
        { id: "nan", lat: Number.NaN, lng: 77 },
        { id: "lng", lat: 0, lng: -181 },
      ],
      true,
    );
    expect(split.drawn.map((m) => m.id)).toEqual(["ok"]);
    expect(split.invalid).toEqual(["lat", "nan", "lng"]);
    expect(splitNote(split)).toBe("MapView: 3 with no valid point (lat, nan, lng) did not draw");
    const many = Array.from({ length: MAX_POINTS + 5 }, (_, i) => ({ id: String(i), lat: 10, lng: 70 }));
    expect(splitMarkers(many, false)).toMatchObject({ over: 5 });
    expect(splitMarkers(many, true).drawn).toHaveLength(MAX_POINTS + 5);
    expect(MAX_CLUSTERED).toBe(20000);
    expect(splitNote(splitMarkers([], true))).toBeNull();
  });

  it("bounds, height and view", () => {
    expect(boundsOf([[77, 12], [73, 18], [88, 22]])).toEqual([73, 12, 88, 22]);
    expect(boundsOf([])).toBeNull();
    expect(clampHeight(undefined)).toBe(360);
    expect(clampHeight(50)).toBe(160);
    expect(clampHeight(5000)).toBe(960);
    expect(viewMoved({ lat: 1, lng: 2, zoom: 3 }, { lat: 1, lng: 2, zoom: 3 })).toBe(false);
    expect(viewMoved({ lat: 1, lng: 2, zoom: 3 }, { lat: 1, lng: 2.001, zoom: 3 })).toBe(true);
  });

  it("the card stays inside the map box: above, below near the top, and never past a side", () => {
    const box = { width: 800, height: 400 };
    const card = { width: 288, height: 120 };
    const inside = (p: { left: number; top: number }) =>
      p.left >= 8 && p.top >= 8 && p.left + card.width <= box.width - 8 && p.top + card.height <= box.height - 8;
    // The middle: above the point, centred on it.
    expect(placeCard({ x: 400, y: 300 }, card, box)).toEqual({ left: 256, top: 164, below: false, maxHeight: 384 });
    // Near the top edge: below the point.
    const top = placeCard({ x: 400, y: 30 }, card, box);
    expect(top.below).toBe(true);
    expect(top.top).toBe(46);
    // Near each side edge: the card stays in, and still covers no part outside.
    for (const x of [5, 40, 760, 795]) {
      for (const y of [12, 200, 390]) {
        const p = placeCard({ x, y }, card, box);
        expect(inside(p), `${x},${y} -> ${JSON.stringify(p)}`).toBe(true);
      }
    }
    // A card taller than the box takes the height of the box less the margins, and scrolls inside
    // it: no part of it is past an edge, so its title, its close button and its acts stay in reach.
    for (const [cardH, boxH] of [[500, 400], [300, 160], [120, 160]]) {
      const p = placeCard({ x: 400, y: 80 }, { width: 288, height: cardH }, { width: 800, height: boxH });
      expect(p.maxHeight).toBe(boxH - 16);
      expect(p.top).toBeGreaterThanOrEqual(8);
      expect(p.top + Math.min(cardH, p.maxHeight)).toBeLessThanOrEqual(boxH - 8);
    }
  });

  it("a view that the page sets is a command, and only an unechoed report is an echo", () => {
    const X = { lat: 19.4, lng: 75.7, zoom: 5.6 };
    const at = (lng: number, zoom = 5.6) => ({ lat: 19.4, lng, zoom });
    // Set X, drag (the page echoes each report), set X again: the map must go back to X.
    const a = new ViewEchoes();
    expect(a.isCommand(X)).toBe(true);
    for (const lng of [76, 76.5, 77]) a.report(at(lng));
    for (const lng of [76, 76.5, 77]) expect(a.isCommand(at(lng))).toBe(false);
    expect(a.isCommand(X)).toBe(true);
    // Zoom in twice (the page echoes the end of each), then set the middle view: a command.
    const b = new ViewEchoes();
    b.report(at(75.7, 6.6));
    expect(b.isCommand(at(75.7, 6.6))).toBe(false);
    b.report(at(75.7, 7.6));
    expect(b.isCommand(at(75.7, 7.6))).toBe(false);
    expect(b.isCommand(at(75.7, 6.6))).toBe(true);
    // During an animation the echo of an older frame moves nothing, and uses up the older reports.
    const c = new ViewEchoes();
    for (const z of [4, 4.5, 5, 5.5, 6]) c.report(at(75.7, z));
    expect(c.isCommand(at(75.7, 4.5))).toBe(false);
    expect(c.isCommand(at(75.7, 6))).toBe(false);
    expect(c.isCommand(at(75.7, 4.5))).toBe(true);
    // The same prop again is no change.
    expect(c.isCommand(at(75.7, 4.5))).toBe(false);
  });

  it("requestPath checks the request itself: no traversal, no zoom past the file", () => {
    const bad: MapRequest[] = [
      { kind: "boundary", name: "../../etc/passwd" as never },
      { kind: "tile", z: 16, x: 0, y: 0 },
      { kind: "tile", z: 2, x: 4, y: 0 },
      { kind: "tile", z: 2, x: -1, y: 0 },
      { kind: "glyph", stack: "../Noto Sans Regular", start: 0 },
      { kind: "glyph", stack: "Noto Sans Regular", start: 1 },
      { kind: "sprite", name: "../light" as never, ratio: 1, ext: "json" },
    ];
    for (const r of bad) expect(() => requestPath(r), JSON.stringify(r)).toThrow(/outside the closed set/);
    expect(requestPath({ kind: "tile", z: 2, x: 3, y: 3 })).toBe("/api/maps/tiles/2/3/3");
  });

  it("parses the token syntax of globals.css", () => {
    expect(toHex(parseColor("hsl(198 89% 50%)")!)).toBe("#0eadf1");
    expect(toHex(parseColor("hsl(0, 0%, 100%)")!)).toBe("#ffffff");
    expect(toHex(parseColor("#0a84ff")!)).toBe("#0a84ff");
    expect(parseColor("rgb(84 84 88 / 0.5)")).toMatchObject({ r: 84, g: 84, b: 88, a: 0.5 });
    expect(parseColor("oklch(0.7 0.1 200)")).toBeNull();
    expect(canvasResolver()).toBeUndefined();
  });
});
