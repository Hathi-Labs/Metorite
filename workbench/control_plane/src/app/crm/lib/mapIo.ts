// The reads of the Map layout (CRX rung 11d, task 6243). One function builds them, so the page and
// the test use the same code: the points are read with the filters of the list (`filters`), which
// is how the map holds the records of the list (`crm_complete.md` section 18.1 rule 4).
import type { AggregateBody } from "./explore";
import { mapPath, type MapAnswer, type MapAsk, type PlaceLookup } from "./map";
import { regionQuery, type RegionAnswer } from "./mapRegions";
import type { EntitySlug } from "./types";

/** What the reads need of the gateway client. `lib/api.ts` holds the real ones. */
export interface MapApi {
  getMapPoints: (path: string, signal?: AbortSignal) => Promise<MapAnswer>;
  getRecord: <T>(entity: EntitySlug, id: string) => Promise<T>;
  lookupPlace: (query: { pin?: string; q?: string }) => Promise<PlaceLookup>;
  states: () => Promise<string>;
  /** CRX 11f: one aggregate read. Absent, the map offers no "States and countries". */
  getAggregate?: (query: Record<string, string>, signal?: AbortSignal) => Promise<AggregateBody>;
}

export interface MapIo {
  points: (ask: MapAsk, signal: AbortSignal) => Promise<MapAnswer>;
  /** One record of any list, for a card. */
  record: (entity: EntitySlug, id: string) => Promise<Record<string, unknown>>;
  lookup: (query: { pin?: string; q?: string }) => Promise<PlaceLookup>;
  states: () => Promise<string>;
  /** CRX 11f: the counts by state and by country, with the filters of the list. */
  regions?: (signal: AbortSignal) => Promise<RegionAnswer>;
}

export function makeMapIo(entity: EntitySlug, filters: string, api: MapApi): MapIo {
  return {
    points: (ask, signal) => api.getMapPoints(mapPath(entity, filters, ask), signal),
    record: (kind, id) => api.getRecord<Record<string, unknown>>(kind, id),
    lookup: api.lookupPlace,
    states: api.states,
    regions: api.getAggregate
      ? async (signal) => {
          const read = api.getAggregate!;
          const [states, countries] = await Promise.all([
            read(regionQuery(entity, filters, "state"), signal),
            read(regionQuery(entity, filters, "country"), signal),
          ]);
          return { states, countries };
        }
      : undefined,
  };
}
