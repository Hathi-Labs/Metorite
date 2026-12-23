/**
 * The layer builders of the map part (STU-MAPS 11c done-when 2, task 6242).
 *
 * They hold API items 1, 2, 3 and 5: the cluster and its expansion zoom, the count, and a ramp of
 * ONE colour family with no status colour (CRX rule 3); `colorBy`; the ring; and the region fill by
 * feature state. The React part draws in a real browser (`e2e/map-view.spec.ts`), because vitest
 * runs in node with no DOM and no WebGL.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { compactNumber } from "@/lib/numberFormat.mjs";

import { hashSlot } from "@/lib/categorical";
import { resolveHue } from "@/lib/statusAccent";
import { THEME } from "@/lib/theme/themes";

import { hasDistricts } from "./geo";
import {
  BORDER_MAX_ZOOM,
  DISTRICT_LINES_MIN_ZOOM,
  CLUSTER_STEPS,
  bubbleCountLayer,
  bubbleLayer,
  CLUSTER_RADII,
  clusterCountLayer,
  LABEL_FONT,
  LABEL_OFFSET_EM,
  POINT_BOX_SIZE,
  pointBoxLayer,
  pointLabelLayer,
  clusterLayer,
  composeStyle,
  COUNT_FONT,
  COUNT_PADDING,
  LAYERS,
  markerData,
  markerSource,
  regionFill,
  regionLayers,
  TINY_LAND_HALO,
  ISLAND_DISTRICTS,
  districtLayers,
  regionLegend,
  regionStops,
  ringData,
  SOURCES,
  STATES_MIN_ZOOM,
  STREET_SOURCE,
} from "./layers";
import { HUE_TOKENS, hueOf, isStatusHue, mapPalette, parseColor, toHex, type MapPalette } from "./paint";
import { FONT_STACKS } from "./requests";
import { mapStyle } from "./styles";
import type { MapMarker, MapToken } from "./types";

type Mode = "dark" | "light";

/** A token reader over the theme manifest (the mirror of globals.css), with an accent override. */
function reader(mode: Mode, primary?: string) {
  const c = THEME.colors[mode] as unknown as Record<string, string>;
  const camel = (name: string) => name.replace(/-([a-z])/g, (_, x: string) => x.toUpperCase());
  return (name: MapToken) => (name === "primary" && primary ? primary : (c[name] ?? c[camel(name)]));
}

const palette = (mode: Mode = "light", primary?: string): MapPalette => mapPalette(reader(mode, primary));

const MARKERS: MapMarker[] = [
  { id: "a", lat: 12.97, lng: 77.59, props: { stage: "won", owner: "Asha" } },
  { id: "b", lat: 18.52, lng: 73.86, props: { stage: "lost", owner: "Ravi" } },
  { id: "c", lat: 28.61, lng: 77.21, props: { stage: "open", owner: "Asha" } },
  { id: "d", lat: 19.08, lng: 72.88 },
];

const hex = (name: MapToken, mode: Mode = "light") => toHex(parseColor(reader(mode)(name))!);

describe("item 1: points and clusters", () => {
  it("one GeoJSON source with clusters, so a click can ask for the expansion zoom", () => {
    const src = markerSource(markerData(MARKERS, undefined, palette()), true);
    expect(src).toMatchObject({ type: "geojson", cluster: true });
    expect(markerSource(markerData(MARKERS, undefined, palette()), false)).not.toHaveProperty("cluster");
  });

  it("a cluster shows its count in a local font", () => {
    const layer = clusterCountLayer(palette());
    expect(layer.filter).toEqual(["has", "point_count"]);
    expect(layer.layout?.["text-field"]).toEqual(["get", "point_count_abbreviated"]);
    expect(COUNT_FONT).toHaveLength(1);
    expect(FONT_STACKS).toContain(COUNT_FONT[0]);
    // A count keeps its box, so the name of a point never goes under it.
    expect(layer.layout?.["text-ignore-placement"]).toBe(false);
    expect(layer.layout?.["text-padding"]).toBe(COUNT_PADDING);
  });

  it("a larger cluster draws and places last and first, so a smaller count never sits in its circle (CRX 11d)", () => {
    const circles = clusterLayer(palette());
    const counts = clusterCountLayer(palette());
    // The circle of the larger cluster draws on top of a smaller one.
    expect(circles.layout?.["circle-sort-key"]).toEqual(["get", "point_count"]);
    // The count of the larger cluster places first, and a count that meets a placed box is dropped.
    expect(counts.layout?.["symbol-sort-key"]).toEqual(["-", 0, ["get", "point_count"]]);
    expect(counts.layout?.["text-allow-overlap"]).toBe(false);
    // The box of a count stays inside the smallest circle plus a hair, so it hides no free count.
    expect(12 + 2 * COUNT_PADDING).toBeLessThanOrEqual(CLUSTER_RADII[0] * 2 + 4);
    // The same rule for the bubbles of the server.
    expect(bubbleLayer(palette()).layout?.["circle-sort-key"]).toEqual(["get", "n"]);
    expect(bubbleCountLayer(palette()).layout?.["text-allow-overlap"]).toBe(false);
  });

  it("the cluster colour is a step ramp on the count", () => {
    const paint = clusterLayer(palette()).paint!;
    const step = paint["circle-color"] as unknown[];
    expect(step.slice(0, 2)).toEqual(["step", ["get", "point_count"]]);
    expect(step.filter((x) => typeof x === "number")).toEqual([...CLUSTER_STEPS]);
  });

  for (const mode of ["light", "dark"] as const) {
    it(`the ramp is one family from the accent, and gets darker as it grows (${mode})`, () => {
      const p = palette(mode);
      const accent = hueOf(parseColor(reader(mode)("primary"))!)!;
      const rgb = p.ramp.map((c) => parseColor(c)!);
      for (const c of rgb) {
        expect(isStatusHue(c), `${toHex(c)} is a status hue`).toBe(false);
        expect(Math.abs(hueOf(c)! - accent)).toBeLessThan(12);
      }
      const light = (c: { r: number; g: number; b: number }) => c.r + c.g + c.b;
      for (let i = 1; i < rgb.length; i++) expect(light(rgb[i])).toBeLessThan(light(rgb[i - 1]));
      for (const status of ["success", "warning", "destructive"] as const) expect(p.ramp).not.toContain(hex(status, mode));
    });
  }

  it("an accent in a status hue falls back to the info family, never green, amber or red", () => {
    for (const accent of ["#22c55e", "#f59e0b", "#ef4444"]) {
      const p = palette("light", accent);
      for (const c of [...p.ramp, ...p.regionRamp]) expect(isStatusHue(parseColor(c)!), `${accent} → ${c}`).toBe(false);
      expect(p.family).toBe(hex("info"));
    }
    expect(palette("light", "#7c3aed").family).toBe("#7c3aed");
  });

  it("a count stays readable on each step", () => {
    const p = palette("light");
    expect(p.rampInk).toHaveLength(p.ramp.length);
    expect(new Set(p.rampInk).size).toBe(2);
  });
});

describe("item 2: the colour of a point", () => {
  it("status reads statusAccent, and category reads the hashSlot of categorical.ts", () => {
    const p = palette();
    const byStatus = markerData(MARKERS, { key: "stage", scale: "status" }, p).features.map((f) => f.properties.c);
    const want = ["won", "lost", "open"].map((v) => hex(HUE_TOKENS[resolveHue({ stageType: v, name: v })]));
    expect(byStatus.slice(0, 3)).toEqual(want);
    expect(want.slice(0, 2)).toEqual([hex("success"), hex("destructive")]);
    const byOwner = markerData(MARKERS, { key: "owner", scale: "category" }, p).features.map((f) => f.properties.c);
    expect(byOwner[0]).toBe(hex(`cat-${hashSlot("Asha") + 1}` as MapToken));
    expect(byOwner[1]).toBe(hex(`cat-${hashSlot("Ravi") + 1}` as MapToken));
    expect(byOwner[2]).toBe(byOwner[0]);
  });

  it("a point with no value is muted, and no colorBy takes the family", () => {
    const p = palette();
    expect(markerData(MARKERS, { key: "stage", scale: "status" }, p).features[3].properties.c).toBe(hex("muted-foreground"));
    expect(markerData(MARKERS, undefined, p).features[0].properties.c).toBe(p.family);
  });

  it("the id of the caller rides on each feature, for the click", () => {
    expect(markerData(MARKERS, undefined, palette()).features.map((f) => f.properties.id)).toEqual(["a", "b", "c", "d"]);
  });
});

describe("the name of a point", () => {
  it("draws `label` under the point and above it in the stack, with a halo, in a local font, and may hide on a collision", () => {
    const layer = pointLabelLayer(palette());
    expect(layer.layout?.["text-field"]).toEqual(["get", "label"]);
    expect(layer.layout?.["text-anchor"]).toBe("top");
    expect(layer.layout?.["text-allow-overlap"]).toBe(false);
    expect(FONT_STACKS).toContain(LABEL_FONT[0]);
    expect(layer.paint?.["text-halo-width"]).toBeGreaterThan(0);
    expect(layer.filter).toEqual(["all", ["!", ["has", "point_count"]], ["has", "label"]]);
    const style = composeStyle(mapStyle("light"), { palette: palette(), markers: MARKERS, cluster: true, ring: null, routes: [], regionMax: null });
    const ids = style.layers.map((l) => l.id);
    expect(ids.indexOf(LAYERS.pointLabels)).toBeGreaterThan(-1);
    // Above the points, so the circle of a near point never covers a letter of a name.
    expect(ids.indexOf(LAYERS.pointLabels)).toBeGreaterThan(ids.indexOf(LAYERS.points));
    // Below the clusters, so a name never covers a count.
    expect(ids.indexOf(LAYERS.pointLabels)).toBeLessThan(ids.indexOf(LAYERS.clusters));
    // The name clears the ring of its point: the ring reaches 11 px plus half its stroke.
    expect((layer.layout?.["text-offset"] as number[])[1] * 11).toBeGreaterThan(11 + 2.2 / 2);
  });

  it("a hidden box at each point, above the names, so no name covers another point", () => {
    const box = pointBoxLayer();
    expect(box.type).toBe("symbol");
    expect(box.filter).toEqual(["!", ["has", "point_count"]]);
    expect(box.paint?.["text-opacity"]).toBe(0);
    // The box always holds its place, and it blocks each name that MapLibre places after it.
    expect(box.layout?.["text-allow-overlap"]).toBe(true);
    expect(box.layout?.["text-ignore-placement"]).toBe(false);
    expect(FONT_STACKS).toContain((box.layout?.["text-font"] as string[])[0]);
    // MapLibre places the higher layer first, so the box goes above the names.
    const ids = composeStyle(mapStyle("dark"), { palette: palette("dark"), markers: MARKERS, cluster: false, ring: null, routes: [], regionMax: null }).layers.map((l) => l.id);
    expect(ids.indexOf(LAYERS.pointBoxes)).toBeGreaterThan(ids.indexOf(LAYERS.pointLabels));
    // The box of a point clears its own name: half a line of the glyph, and the padding.
    expect((POINT_BOX_SIZE * 1.2) / 2 + 1).toBeLessThan(LABEL_OFFSET_EM * 11);
  });

  it("a marker with no label carries no label, so it draws no empty name", () => {
    const data = markerData([{ id: "a", lat: 1, lng: 2, label: "Kite Labs" }, { id: "b", lat: 1, lng: 2 }], undefined, palette());
    expect(data.features[0].properties.label).toBe("Kite Labs");
    expect("label" in data.features[1].properties).toBe(false);
  });
});

describe("item 3: the ring", () => {
  it("is its own source, so it shows when its point is in a cluster", () => {
    expect(ringData(MARKERS[1]).features[0].geometry.coordinates).toEqual([73.86, 18.52]);
    expect(ringData(null).features).toEqual([]);
    const style = composeStyle(mapStyle("light"), { palette: palette(), markers: MARKERS, cluster: true, ring: MARKERS[1], routes: [], regionMax: null });
    const ring = style.layers.find((l) => l.id === LAYERS.ring)!;
    expect(ring.source).toBe(SOURCES.ring);
    expect(ring.paint?.["circle-opacity"]).toBe(0);
    expect(style.layers[style.layers.length - 1].id).toBe(LAYERS.ring);
  });
});

describe("item 5: regions by feature state", () => {
  it("the fill reads the feature state v, keyed by the property key", () => {
    const layers = regionLayers(palette(), 50);
    for (const l of layers.filter((x) => x.type === "fill")) {
      expect(JSON.stringify(l.paint?.["fill-color"])).toContain('["feature-state","v"]');
      expect(JSON.stringify(l.paint?.["fill-opacity"])).toContain('["feature-state","v"]');
    }
    const style = composeStyle(mapStyle("light"), { palette: palette(), markers: [], cluster: true, ring: null, routes: [], regionMax: 50 });
    expect(style.sources[SOURCES.states]).toMatchObject({ type: "geojson", data: "cc-map://boundary/india-states", promoteId: "key" });
    expect(style.sources[SOURCES.countries]).toMatchObject({ data: "cc-map://boundary/countries", promoteId: "key" });
  });

  it("states at India zoom, countries at world zoom, and India once", () => {
    const [world, far, states] = regionLayers(palette(), 10);
    expect(world.maxzoom).toBe(STATES_MIN_ZOOM);
    expect(far.minzoom).toBe(STATES_MIN_ZOOM);
    expect(far.filter).toEqual(["!=", ["get", "key"], "IN"]);
    expect(states.minzoom).toBe(STATES_MIN_ZOOM);
  });

  it("the stops rise strictly from 1, and a region of 0 draws no fill", () => {
    for (const max of [1, 2, 3, 7, 50, 1000]) {
      const s = regionStops(max);
      expect(s[0]).toBe(1);
      for (let i = 1; i < s.length; i++) expect(s[i]).toBeGreaterThan(s[i - 1]);
      expect(s.length).toBeLessThanOrEqual(5);
    }
    expect(regionStops(0)).toEqual([1]);
    expect(regionStops(-4)).toEqual([1]);
    const fill = regionFill(palette(), 50);
    expect(fill[0]).toBe("step");
    for (const c of palette().regionRamp) expect(isStatusHue(parseColor(c)!)).toBe(false);
  });

  it("tiny land gets a halo in its own fill colour, and light mode gets a 1 px edge (task 6429)", () => {
    const layers = regionLayers(palette(), 50);
    const fills = layers.filter((l) => l.type === "fill");
    const halos = layers.filter((l) => l.type === "line" && String(l.id).endsWith("-halo"));
    expect(halos).toHaveLength(fills.length);
    for (const [i, h] of halos.entries()) {
      expect(h.source).toBe(fills[i].source);
      expect(h.minzoom).toBe(fills[i].minzoom);
      expect(h.maxzoom).toBe(fills[i].maxzoom);
      expect(h.filter).toEqual(fills[i].filter);
      expect(h.paint?.["line-color"]).toEqual(fills[i].paint?.["fill-color"]);
      expect(JSON.stringify(h.paint?.["line-opacity"])).toContain('["feature-state","v"]');
      // A speck of 1 to 3 px reaches at least 4 px at a world zoom, and the halo is gone at zoom 7.
      const w = h.paint?.["line-width"] as unknown[];
      expect(w.slice(0, 4)).toEqual(["interpolate", ["linear"], ["zoom"], 0]);
      expect(w[4] as number).toBeGreaterThanOrEqual(3); // 4 today
      expect(1 + (w[4] as number)).toBeGreaterThanOrEqual(4);
      expect(w[w.length - 1]).toBe(0);
    }
    // MapLibre rejects a layer with a key set to undefined, so no layer carries one.
    for (const l of layers) for (const [k, v] of Object.entries(l)) expect(v, `${l.id}.${k}`).not.toBeUndefined();
    const edges = layers.filter((l) => String(l.id).endsWith("-edge"));
    expect(edges).toHaveLength(fills.length);
    for (const e of edges) expect(e.paint?.["line-width"]).toBe(1);
  });

  it("dark mode draws the halo and no edge", () => {
    const dark = palette("dark");
    const layers = regionLayers(dark, 50);
    expect(layers.some((l) => String(l.id).endsWith("-halo"))).toBe(true);
    expect(layers.some((l) => String(l.id).endsWith("-edge"))).toBe(false);
  });

  it("no regions, no countries file", () => {
    const style = composeStyle(mapStyle("light"), { palette: palette(), markers: [], cluster: true, ring: null, routes: [], regionMax: null });
    expect(style.sources[SOURCES.countries]).toBeUndefined();
    expect(style.layers.some((l) => l.id === LAYERS.statesFill)).toBe(false);
  });
});

describe("the districts of India (MAPS-1b-ii)", () => {
  const compose = (over: Record<string, unknown> = {}) =>
    composeStyle(mapStyle("light"), { palette: palette(), markers: [], cluster: true, ring: null, routes: [], regionMax: 9, ...over });

  it("each district gets the light edge, and only an island district gets the halo (task 6494)", () => {
    const layers = districtLayers(palette(), 50);
    const halo = layers.find((l) => l.id === LAYERS.districtsHalo)!;
    expect(halo.paint).toMatchObject({ "line-width": TINY_LAND_HALO });
    expect("filter" in halo && halo.filter).toEqual(ISLAND_DISTRICTS);
    expect(JSON.stringify(ISLAND_DISTRICTS)).toContain('["IN-LD","IN-AN"]');
    const edge = layers.find((l) => l.id === LAYERS.districtsEdge)!;
    expect("filter" in edge).toBe(false);
    const dark = districtLayers({ ...palette(), regionEdge: null }, 50).map((l) => l.id);
    expect(dark).toContain(LAYERS.districtsHalo);
    expect(dark).not.toContain(LAYERS.districtsEdge);
  });

  it("the file and its layers are in the style only when a value is of a district", () => {
    expect(hasDistricts({ "IN-KL-595": 1 })).toBe(true);
    expect(hasDistricts({ "IN-KL": 1, FR: 2, "IN-KL-59": 1 })).toBe(false);
    for (const style of [compose(), compose({ districts: true, regionMax: null })]) {
      expect(style.sources[SOURCES.districts]).toBeUndefined();
      expect(style.layers.some((l) => l.source === SOURCES.districts)).toBe(false);
    }
    expect(compose({ districts: true }).sources[SOURCES.districts]).toMatchObject({ data: "cc-map://boundary/india-districts", promoteId: "key" });
  });

  it("each layer stops at BORDER_MAX_ZOOM, under the state line and the official outline", () => {
    const { layers } = compose({ districts: true });
    const ids = layers.map((l) => l.id);
    for (const id of [LAYERS.districtsFill, LAYERS.districtsLine]) {
      expect(layers.find((l) => l.id === id)!.maxzoom, id).toBe(BORDER_MAX_ZOOM);
      expect(ids.indexOf(id)).toBeLessThan(ids.indexOf(LAYERS.statesLine));
      expect(ids.indexOf(id)).toBeLessThan(ids.indexOf(LAYERS.outline));
    }
    const line = layers.find((l) => l.id === LAYERS.districtsLine)!;
    expect(line.minzoom).toBe(DISTRICT_LINES_MIN_ZOOM);
    expect(line.paint?.["line-opacity"]).toBeLessThan(layers.find((l) => l.id === LAYERS.statesLine)!.paint?.["line-opacity"] as number);
    expect(JSON.stringify(layers.find((l) => l.id === LAYERS.districtsFill)!.paint)).toContain('["feature-state","v"]');
  });
});

describe("borders draw only to a regional zoom (CRX rule 7)", () => {
  it("the outline, the state lines and the region fills stop at BORDER_MAX_ZOOM", () => {
    const style = composeStyle(mapStyle("light"), { palette: palette(), markers: [], cluster: true, ring: null, routes: [], regionMax: 9 });
    const borders = [LAYERS.outline, LAYERS.statesLine, LAYERS.statesFill, LAYERS.countriesFarFill];
    for (const id of borders) {
      const layer = style.layers.find((l) => l.id === id)!;
      expect(layer.maxzoom, id).toBe(BORDER_MAX_ZOOM);
    }
    expect(style.layers.find((l) => l.id === LAYERS.countriesFill)!.maxzoom).toBeLessThanOrEqual(BORDER_MAX_ZOOM);
  });

  it("the limit keeps the simplified line within a few pixels of the true border", () => {
    // 0.03 degrees of tolerance is about 3,340 m. At 20 degrees north, a pixel just below zoom N is
    // about 156,543 * cos(20) / 2^N m wide, the smallest pixel at which a border still draws.
    const worstPx = 3340 / ((156543 * Math.cos((20 * Math.PI) / 180)) / 2 ** BORDER_MAX_ZOOM);
    expect(BORDER_MAX_ZOOM).toBeLessThanOrEqual(8);
    expect(worstPx).toBeLessThan(6);
  });

  it("no layer of the street map draws a border at any zoom", () => {
    for (const mode of ["light", "dark"] as const) {
      expect(mapStyle(mode).layers.filter((l) => l["source-layer"] === "boundaries")).toEqual([]);
    }
  });
});

describe("one style", () => {
  it("the outline sits under the first label, and the points on top", () => {
    const base = mapStyle("dark");
    const style = composeStyle(base, { palette: palette("dark"), markers: MARKERS, cluster: true, ring: null, routes: [], regionMax: 5 });
    const ids = style.layers.map((l) => l.id);
    const firstLabel = ids.indexOf(base.layers.find((l) => l.type === "symbol")!.id);
    expect(ids.indexOf(LAYERS.outline)).toBeLessThan(firstLabel);
    expect(ids.indexOf(LAYERS.statesFill)).toBeLessThan(ids.indexOf(LAYERS.outline));
    expect(ids.indexOf(LAYERS.clusters)).toBeGreaterThan(firstLabel);
    expect(ids.slice(-7)).toEqual([LAYERS.route, LAYERS.points, LAYERS.pointLabels, LAYERS.pointBoxes, LAYERS.clusters, LAYERS.clusterCount, LAYERS.ring]);
    expect(style.sources[SOURCES.outline]).toMatchObject({ data: "cc-map://boundary/india-outline" });
  });

  it("with no clusters, the cluster layers are gone", () => {
    const style = composeStyle(mapStyle("light"), { palette: palette(), markers: MARKERS, cluster: false, ring: null, routes: [], regionMax: null });
    expect(style.layers.some((l) => l.id === LAYERS.clusters)).toBe(false);
    expect(style.sources[SOURCES.markers]).not.toHaveProperty("cluster");
  });

  it("the mode follows the background token", () => {
    expect(palette("dark").mode).toBe("dark");
    expect(palette("light").mode).toBe("light");
  });
});

describe("the outline basemap asks for no tile (STU-MAPS MAPS-1b-i done-when 11)", () => {
  const input = (basemap?: "street" | "outline", regionMax: number | null = 7) => ({
    palette: palette(), markers: MARKERS, cluster: true, ring: null, routes: [], regionMax, basemap,
  });

  it("drops the street source and each of its layers, and names no tile URL", () => {
    for (const mode of ["light", "dark"] as const) {
      const style = composeStyle(mapStyle(mode), input("outline"));
      expect(style.sources[STREET_SOURCE], mode).toBeUndefined();
      expect(style.layers.filter((l) => l.source === STREET_SOURCE), mode).toEqual([]);
      expect(Object.values(style.sources).some((s) => s.type === "vector"), mode).toBe(false);
      expect(JSON.stringify(style), mode).not.toContain("cc-map://tiles");
    }
  });

  it("keeps the water, and draws the land, the countries, the states and the official outline", () => {
    const base = mapStyle("light");
    const style = composeStyle(base, input("outline", null));
    const ids = style.layers.map((l) => l.id);
    expect(ids[0]).toBe("background");
    for (const id of [LAYERS.land, LAYERS.countriesLine, LAYERS.statesLine, LAYERS.outline]) expect(ids, id).toContain(id);
    expect(style.sources[SOURCES.countries]).toMatchObject({ data: "cc-map://boundary/countries" });
    expect(style.sources[SOURCES.outline]).toMatchObject({ data: "cc-map://boundary/india-outline" });
    const land = style.layers.find((l) => l.id === LAYERS.land)!;
    expect(land.paint?.["fill-color"]).toBe(base.layers.find((l) => l.id === "earth")!.paint!["fill-color"]);
    // India takes its line from the official outline, and each line stops at a regional zoom.
    const lines = style.layers.find((l) => l.id === LAYERS.countriesLine)!;
    expect(lines.filter).toEqual(["!=", ["get", "key"], "IN"]);
    expect(lines.maxzoom).toBe(BORDER_MAX_ZOOM);
  });

  it("puts the region fills over the land, and the lines over the fills", () => {
    const ids = composeStyle(mapStyle("light"), input("outline")).layers.map((l) => l.id);
    expect(ids.indexOf(LAYERS.land)).toBeLessThan(ids.indexOf(LAYERS.countriesFill));
    expect(ids.indexOf(LAYERS.statesFill)).toBeLessThan(ids.indexOf(LAYERS.countriesLine));
    expect(ids.indexOf(LAYERS.countriesLine)).toBeLessThan(ids.indexOf(LAYERS.outline));
    expect(ids.slice(-1)).toEqual([LAYERS.ring]);
  });

  it("the street basemap is the style of before, byte for byte", () => {
    const base = mapStyle("dark");
    expect(composeStyle(base, input("street"))).toEqual(composeStyle(base, input(undefined)));
    expect(composeStyle(base, input("street")).sources[STREET_SOURCE]).toBeDefined();
    expect(composeStyle(base, input("street")).layers.some((l) => l.id === LAYERS.land)).toBe(false);
  });
});

describe("states of India fill at each zoom when they are the only regions (MAPS-1b-i)", () => {
  it("a chat card of figures by state shows its fills at the zoom that fits India", () => {
    const fill = (statesOnly: boolean) =>
      regionLayers(palette(), 9, statesOnly).find((l) => l.id === LAYERS.statesFill)!;
    expect(fill(true).minzoom).toBe(0);
    expect(fill(true).maxzoom).toBe(BORDER_MAX_ZOOM);
    expect(fill(false).minzoom).toBe(STATES_MIN_ZOOM);
    const style = composeStyle(mapStyle("light"), {
      palette: palette(), markers: [], cluster: true, ring: null, routes: [], regionMax: 9, basemap: "outline", statesOnly: true,
    });
    expect(style.layers.find((l) => l.id === LAYERS.statesFill)!.minzoom).toBe(0);
  });
});

describe("the legend of the regions reads the ramp of the fill (MAPS-1b-i fix round 1)", () => {
  it("each step of the legend is a step of regionFill, with its colour and its lowest value", () => {
    for (const max of [1, 9, 120, 5000]) {
      const p = palette();
      const legend = regionLegend(p, max);
      const fill = regionFill(p, max);
      expect(legend.map((s) => s.from)).toEqual(regionStops(max));
      // regionFill is ["step", value, ramp[0], stop0, ramp[0], stop1, ramp[1], ...].
      const pairs = fill.slice(3);
      expect(legend.map((s) => [s.from, s.color])).toEqual(
        Array.from({ length: pairs.length / 2 }, (_, i) => [pairs[2 * i], pairs[2 * i + 1]]));
    }
  });
});

describe("one value draws one clear step (MAPS-1b-polish, task 6310)", () => {
  it("a largest value of 1 gives one step that reads 1 and keeps the strongest colour", () => {
    const p = palette();
    expect(regionStops(1)).toEqual([1]);
    const legend = regionLegend(p, 1);
    expect(legend).toEqual([{ color: p.regionRamp[p.regionRamp.length - 1], from: 1, exact: true }]);
    expect(regionFill(p, 1)).toEqual(["step", ["coalesce", ["feature-state", "v"], 0], legend[0].color, 1, legend[0].color]);
  });
  it("a ramp of many steps keeps the plus sign", () => {
    expect(regionLegend(palette(), 120).every((s) => !s.exact)).toBe(true);
  });
});

describe("values under 1 have a ramp and a legend (MAPS-1b-i fix round 2, P2-3)", () => {
  it("the stops scale to the largest value, rise strictly, and stay above 0", () => {
    expect(regionStops(0.42)).toEqual([0.01, 0.07, 0.15, 0.26, 0.36]);
    for (const max of [0.9, 0.42, 0.05, 0.004]) {
      const s = regionStops(max);
      expect(s.length, String(max)).toBeGreaterThan(2);
      expect(s[0]).toBeGreaterThan(0);
      expect(s[s.length - 1]).toBeLessThanOrEqual(max);
      for (let i = 1; i < s.length; i++) expect(s[i]).toBeGreaterThan(s[i - 1]);
    }
  });

  it("each step of the legend reads as its own number", () => {
    for (const max of [0.42, 0.05]) {
      const labels = regionLegend(palette(), max).map((step) => compactNumber(step.from));
      expect(new Set(labels).size, labels.join(" ")).toBe(labels.length);
    }
  });

  it("MapView shows the legend for any value above 0", () => {
    const view = readFileSync(fileURLToPath(new URL("../../components/ui/MapView.tsx", import.meta.url)), "utf8");
    expect(view).toContain("regionMax !== null && regionMax > 0 ? regionLegend(palette, regionMax) : null");
  });
});
