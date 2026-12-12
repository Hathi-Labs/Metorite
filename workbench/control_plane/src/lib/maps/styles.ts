/**
 * The two styles of the street map (STU-MAPS 11c). `scripts/maps-styles.mjs` writes the JSON from
 * `@protomaps/basemaps`, and `styles.test.ts` and `--check` hold it to a fresh build.
 */
import dark from "./styles/dark.json";
import light from "./styles/light.json";
import type { MapMode, StyleSpec } from "./types";

/** The style of the part for one mode, as a new object each time (MapLibre may keep a reference). */
export function mapStyle(mode: MapMode): StyleSpec {
  return structuredClone((mode === "dark" ? dark : light) as unknown as StyleSpec);
}
