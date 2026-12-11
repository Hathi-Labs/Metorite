/**
 * The one client of the Company map (MAP-2, task 5811).
 *
 * The map reads the CRM through the CRM proxy, `/api/crm/[...path]`. Each path
 * is a literal, so `tests/unit/test_chat_parity.py` can read each request of
 * this page. A refusal of the route comes back as a state, never as the words
 * of the server: the page says it with `mapError`.
 */

import type { CompanyMapReport, MapRecords, Split } from "./companyMap";

/** The map, or the reason that it shows nothing. */
export type MapRead = { on: true; report: CompanyMapReport } | { on: false; status: number };

export class MapReadError extends Error {
  constructor(readonly status: number) {
    super(`The map did not load (${status}).`);
    this.name = "MapReadError";
  }
}

/** The key of one map in the read cache: its split and its scope. */
export function mapKey(split: Split, mine: boolean): string {
  return `/api/crm/reports/company-map?split=${split}${mine ? "&owner=me" : ""}`;
}

/** A refusal that the page explains: the flag, the access rule, a Mirror CRM. */
const SAID = new Set([403, 404, 409]);

export async function getCompanyMap(split: Split, mine: boolean, signal?: AbortSignal): Promise<MapRead> {
  const query = new URLSearchParams({ stretch: "sales", period: "12m", split });
  if (mine) query.set("owner", "me");
  const res = await fetch(`/api/crm/reports/company-map?${query.toString()}`, { signal, cache: "no-store" });
  if (SAID.has(res.status)) return { on: false, status: res.status };
  if (!res.ok) throw new MapReadError(res.status);
  return { on: true, report: (await res.json()) as CompanyMapReport };
}

export async function getLeakRecords(
  leak: string, split: Split, mine: boolean, page = 1, part?: string, signal?: AbortSignal,
): Promise<MapRecords> {
  const query = new URLSearchParams({ stretch: "sales", period: "12m", split, leak, page: String(page) });
  if (mine) query.set("owner", "me");
  if (part) query.set("part", part);
  const res = await fetch(`/api/crm/reports/company-map/records?${query.toString()}`, { signal, cache: "no-store" });
  if (!res.ok) throw new MapReadError(res.status);
  return (await res.json()) as MapRecords;
}
