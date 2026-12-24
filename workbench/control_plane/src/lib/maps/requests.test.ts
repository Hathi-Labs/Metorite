/**
 * The closed set of map requests, and the pure geometry of the map part (STU-MAPS 11c, task 6242).
 * A URL outside the set parses to null, so MapView refuses it with no fetch. Each path that a
 * request names is on our own host.
 */
import { describe, expect, it } from "vitest";

import { boundsOf, clampHeight, clickPoint, decodeLine, encodeLine, MAX_CLUSTERED, MAX_POINTS, placeCard, sameSpot, sameView, splitMarkers, splitNote, ViewEchoes } from "./geo";
import { canvasResolver, parseColor, toHex } from "./paint";
import { parseMapUrl, requestPath, validTile } from "./requests";
import type { MapRequest } from "./types";

describe("the grammar of a map request", () => {
  it("parses each kind of the closed set to a path on our own host", () => {
    const cases: [string, string][] = [
      ["cc-map://tiles/4/11/6", "/api/maps/tiles/4/11/6"],
      ["cc-map://boundary/india-outline", "/api/maps/boundary/india-outline"],
      ["cc-map://boundary/india-districts", "/api/maps/boundary/india-districts"],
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
      "cc-map://boundary/india-cities",
      "cc-map://boundary/india-districts.geojson",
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

  // STU-MAPS MAPS-2 D8 (task 6250): the place of a click that `onMapClick` gives a screen.
  it("the place of a click has 6 decimals and a longitude in -180 to 180", () => {
    expect(clickPoint(77.60654321, 12.97560199)).toEqual({ lat: 12.975602, lng: 77.606543 });
    expect(clickPoint(437.5, 12.5)).toEqual({ lat: 12.5, lng: 77.5 });
    expect(clickPoint(-282.5, 12.5)).toEqual({ lat: 12.5, lng: 77.5 });
    expect(clickPoint(180, 0)).toEqual({ lat: 0, lng: 180 });
    expect(clickPoint(-180, 0)).toEqual({ lat: 0, lng: -180 });
    expect(clickPoint(10, 95)).toEqual({ lat: 90, lng: 10 });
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
    // The same view to a page that rounds it as an address: 4 decimals of a degree, 2 of a zoom.
    const v = { lat: 12.971234, lng: 77.594567, zoom: 15.004 };
    const r = (n: number, d: number) => Math.round(n * 10 ** d) / 10 ** d;
    expect(sameView(v, { lat: r(v.lat, 4), lng: r(v.lng, 4), zoom: r(v.zoom, 2) })).toBe(true);
    expect(sameView(v, { ...v, zoom: v.zoom + 0.02 })).toBe(false);
    // At a street zoom one step of the address is the limit. A move of 3 steps is a new view.
    expect(sameView(v, { ...v, lng: v.lng + 3e-4 })).toBe(false);
    // At a far zoom one px of the map is the limit, so a page that rounds by the zoom matches too.
    expect(sameView({ lat: 21.5, lng: 78.9, zoom: 3.7 }, { lat: 21.5, lng: 78.93, zoom: 3.7 })).toBe(true);
    expect(sameView({ lat: 21.5, lng: 78.9, zoom: 3.7 }, { lat: 21.5, lng: 79.2, zoom: 3.7 })).toBe(false);
  });

  it("a command is the same spot within 1 px only, and the rounding is for an echo", () => {
    // At zoom 18 one px is 2.7e-6 degrees. A move of 8e-5 (30 px) is a new spot, but the same echo.
    const a = { lat: 12.97, lng: 77.59, zoom: 18 };
    const b = { ...a, lng: a.lng + 8e-5 };
    expect(sameView(a, b)).toBe(true);
    expect(sameSpot(a, b)).toBe(false);
    expect(sameSpot(a, { ...a, lng: a.lng + 2e-6 })).toBe(true);
    expect(sameSpot(a, { ...a, zoom: a.zoom + 0.005 })).toBe(false);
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

  describe("the contract of a controlled view (ViewEchoes)", () => {
    const X = { lat: 19.4, lng: 75.7, zoom: 5.6 };
    const at = (lng: number, zoom = 5.6) => ({ lat: 19.4, lng, zoom });
    const r = (v: { lat: number; lng: number; zoom: number }) => ({
      lat: Math.round(v.lat * 1e4) / 1e4,
      lng: Math.round(v.lng * 1e4) / 1e4,
      zoom: Math.round(v.zoom * 100) / 100,
    });
    /** A first prop at the view where the map starts: no move. */
    const started = (start = X) => {
      const e = new ViewEchoes();
      expect(e.take(start, undefined, start)).toBe(false);
      return e;
    };

    it("an exact echo of each move moves nothing, and a later command does", () => {
      const e = started();
      let camera = X;
      for (const lng of [76, 76.5, 77]) {
        camera = at(lng);
        e.report(camera);
        expect(e.take(camera, undefined, camera)).toBe(false);
      }
      // Set X again after the drag: the map goes back.
      expect(e.take(X, undefined, camera)).toBe(true);
    });

    it("a rounded echo of each frame, one frame late, never stops an animation", () => {
      // Zoom in from 8 to 9 in 20 frames. The page writes each report to its address, rounded.
      const e = started({ lat: 12.97, lng: 77.59, zoom: 8 });
      const frames = Array.from({ length: 21 }, (_, i) => ({ lat: 12.97 + i * 1e-5, lng: 77.59, zoom: 8 + (1 - (1 - i / 20) ** 2) }));
      let echoOf: (typeof frames)[number] | null = null;
      for (const f of frames) {
        e.report(f);
        if (echoOf) expect(e.take(r(echoOf), undefined, f), JSON.stringify(echoOf)).toBe(false);
        echoOf = f;
      }
      expect(e.take(r(echoOf!), undefined, echoOf!)).toBe(false);
    });

    it("an echo on the end of a move only moves nothing, and Back is a command", () => {
      const e = started();
      for (const lng of [76, 76.5, 77]) e.report(at(lng));
      expect(e.take(at(77), undefined, at(77))).toBe(false);
      // Go to X again: a command, though the drag started at X.
      expect(e.take(X, undefined, at(77))).toBe(true);
      // Zoom in twice, an echo at the end of each, then Back to the middle view: a command.
      e.report(at(75.7, 6.6));
      expect(e.take(at(75.7, 6.6), undefined, at(75.7, 6.6))).toBe(false);
      e.report(at(75.7, 7.6));
      expect(e.take(at(75.7, 7.6), undefined, at(75.7, 7.6))).toBe(false);
      expect(e.take(at(75.7, 6.6), undefined, at(75.7, 7.6))).toBe(true);
    });

    it("a page that does not echo: a draw with the same view never pulls the map back", () => {
      const e = started();
      for (const lng of [76, 76.5, 77]) e.report(at(lng));
      // The page draws again for another reason, with the same view, as a new object.
      expect(e.take({ ...X }, undefined, at(77))).toBe(false);
      expect(e.take({ ...X }, 0, at(77))).toBe(true);
      // The same view and the same key again: no move, though the member dragged once more.
      for (const lng of [78, 79]) e.report(at(lng));
      expect(e.take({ ...X }, 0, at(79))).toBe(false);
      // "Go to a place" twice: a new key applies the same view again.
      expect(e.take({ ...X }, 1, at(79))).toBe(true);
      // Back to a view that the map showed since the last command: a new key is a command.
      e.report(at(76.2));
      e.report(at(76.8));
      expect(e.take(at(76.2), 2, at(76.8))).toBe(true);
    });

    it("a command to the view that the map shows needs no move", () => {
      const e = started();
      expect(e.take(at(76), undefined, at(76))).toBe(false);
      expect(e.take(X, 7, X)).toBe(false);
    });

    it("an echo of an older frame uses up each report before it, and a new map drops them all", () => {
      const e = started(at(75.7, 4));
      for (const z of [4.5, 5, 5.5, 6]) e.report(at(75.7, z));
      expect(e.take(at(75.7, 5), undefined, at(75.7, 6))).toBe(false);
      // 4.5 is used up, so it is a command now (Back), and 6 is still an echo.
      expect(e.take(at(75.7, 6), undefined, at(75.7, 6))).toBe(false);
      expect(e.take(at(75.7, 4.5), undefined, at(75.7, 6))).toBe(true);
      e.report(at(75.7, 5));
      e.reset();
      expect(e.take(at(75.7, 5), undefined, at(75.7, 4.5))).toBe(true);
    });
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
