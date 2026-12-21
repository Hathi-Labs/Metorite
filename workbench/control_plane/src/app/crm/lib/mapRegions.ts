// ── States and countries on the Map layout (CRX rung 11f, task 6245) ───────
//
// `crm_complete.md` section 18, slice 11f. The member switches the map to "States and countries".
// Each region fills by the count of its records, from `GET /crm/aggregate?group_by=state` and
// `group_by=country`. The gateway groups a state by its name, as the list filter `place.state`
// matches it, so a region holds the records of its list (rule 4). This file maps each group to
// the key of its boundary (`IN-KA`, `FR`) for the fill only, and gives the list filter of a region.
// Fence: `components/crmMapRegions.test.ts` and `tests/unit/test_crm_aggregate_places_r8.py`.

import type { AggregateBody } from "./explore";
import { countryName } from "./places";

/** The list filter of a region: `place.state=<name>` or `place.country=<code>`. */
export type RegionFilter = { state?: string; country?: string };

/** One region with records. `key` is the boundary key, or `state:<name>` for a state with no outline. */
export type RegionRow = { key: string; name: string; count: number; kind: "state" | "country"; filter: RegionFilter; drawn: boolean };

/** The two reads of the regions, with the filters of the list. */
export type RegionAnswer = { states: AggregateBody; countries: AggregateBody };

export type RegionView = {
  /** The boundary key → the count, for `MapView` `regions.values`. */
  values: Record<string, number>;
  /** The states, then the countries, each by count. */
  rows: RegionRow[];
  /** The records of the regions past the groups of the answer (its `other`). The list names no such region. */
  unlisted: number;
};

export const REGION_WORDS = {
  toggle: "States and countries",
  heading: "Regions",
  states: "States",
  countries: "Countries",
  failed: "The regions did not load.",
  none: "No record has a state or a country.",
  open: (name: string, n: number) => `Open the ${n.toLocaleString("en-IN")} records of ${name}`,
  noOutline: "No outline on the map",
  unlisted: (n: number) =>
    n === 1
      ? "1 more record is in a region that this list does not show."
      : `${n.toLocaleString("en-IN")} more records are in regions that this list does not show.`,
} as const;

/** The query of one read of the regions: the filters of the list, with no page and no order. */
export function regionQuery(entity: string, filters: string, group: "state" | "country"): Record<string, string> {
  const params = new URLSearchParams(filters.startsWith("?") ? filters.slice(1) : filters);
  for (const key of ["page", "page_size", "sort", "dir"]) params.delete(key);
  return { ...Object.fromEntries(params), entity, group_by: group, measure: "count" };
}

type Feature = { properties?: { key?: string; name?: string } };

/** The name (lower case) → the key and the name of each state of the states boundary file. */
function statesByName(geojson: string): Map<string, { key: string; name: string }> {
  const out = new Map<string, { key: string; name: string }>();
  try {
    const body = JSON.parse(geojson) as { features?: Feature[] };
    for (const f of body.features ?? []) {
      const key = f.properties?.key;
      const name = f.properties?.name;
      if (key && name) out.set(name.toLowerCase(), { key, name });
    }
  } catch {
    // A states file that does not read fills no state. Each state is still in the list.
  }
  return out;
}

const counted = (n: number | null | undefined) => (typeof n === "number" && Number.isFinite(n) ? n : 0);

/**
 * The fills and the list of the regions. A state matches its outline by its name. A state with
 * no outline (one that is not of India) has no fill, and it stays in the list with its count.
 * The group with no state or no country is not a region. The records past the groups of the
 * answer are in `unlisted`, so the list can say that they exist.
 */
export function regionsOf(answer: RegionAnswer, statesGeojson: string): RegionView {
  const outlines = statesByName(statesGeojson);
  const values: Record<string, number> = {};
  const states: RegionRow[] = [];
  for (const g of answer.states.groups) {
    const count = counted(g.value);
    if (g.key === null || g.key === undefined || count <= 0) continue;
    const label = (g.label || g.key).trim();
    const outline = outlines.get(label.toLowerCase()) ?? outlines.get(String(g.key).toLowerCase());
    if (outline) values[outline.key] = (values[outline.key] ?? 0) + count;
    states.push({
      key: outline?.key ?? `state:${g.key}`,
      name: outline?.name ?? label,
      count,
      kind: "state",
      filter: { state: outline?.name ?? label },
      drawn: Boolean(outline),
    });
  }
  const countries: RegionRow[] = [];
  for (const g of answer.countries.groups) {
    const count = counted(g.value);
    if (!g.key || count <= 0) continue;
    const code = String(g.key).toUpperCase();
    values[code] = count;
    countries.push({ key: code, name: countryName(code), count, kind: "country", filter: { country: code }, drawn: true });
  }
  const byCount = (a: RegionRow, b: RegionRow) => b.count - a.count || a.name.localeCompare(b.name);
  // The gateway keeps the first groups only, and `other` counts the records of the rest.
  const unlisted = counted(answer.states.other) + counted(answer.countries.other);
  return { values, rows: [...states.sort(byCount), ...countries.sort(byCount)], unlisted };
}

/** The list filter of the region with this boundary key, or null for a region with no records. */
export function regionFilter(view: RegionView | null, key: string): RegionFilter | null {
  return view?.rows.find((r) => r.key === key)?.filter ?? null;
}
