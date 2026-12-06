/**
 * The period of a dashboard and the link from a tile to its list (STU-LY-7b, `studio_layouts.md` L4).
 * Pure: no React, no I/O.
 *
 * **The period, by strict rules (owner, task 3353).** One control in the dashboard header cuts every stat, every
 * chart and the worklist to the last 7, 30 or 90 days, or to all time. The control shows only when ONE date
 * field fits every tile (`dashboardPeriod`): the same field key, of type `date` or `datetime`, hot, on the object
 * of each tile, with one label. A tile with no such field, a tile that reads nothing, a source with no room for
 * two more conditions (`MAX_FILTERS`), or a tile that groups by the field into buckets that the period cuts
 * takes the control away. Then a `period` key in the URL filters nothing.
 *
 * **The buckets.** The store groups a date or a datetime by the UTC day or month (`objects_store._BUCKET_KEY`).
 * The bounds of a datetime field are local midnights, so a UTC day bucket of that field holds a part of a local
 * day, or a day outside the period. So a group by the period field takes the control away when the field is a
 * datetime. A date field holds a calendar day with no zone, and its bounds are whole days, so its day buckets are
 * whole days inside the period. A month bucket is never whole under a period of days, so it takes the control away.
 *
 * **The range.** "Last N days" is the last N calendar days up to today, today included, in the time zone of the
 * member. It is a lower AND an upper bound (`periodRange`). The store reads a day value (`YYYY-MM-DD`) as the
 * whole UTC day, also on a datetime field (`acb_common/studio_query.py`, `_time`). So a date field takes two
 * day values (`gte` the first day, `lte` today), and a datetime field takes two instants: `gte` the local
 * midnight of the first day and `lt` the local midnight of tomorrow, both in UTC with a final `Z`.
 *
 * **The tile link.** A stat or a chart tile may open the page that draws a list of its object on arrival
 * (`drawnViews`). A list in a later tab or in a side panel does not count.
 *
 * **The tile filter on the list (STU-LY-7c).** The list keeps the filter of the tile and the period. The URL
 * holds only the tile, its dashboard page and the period id (`tile`, `tpage`, `tperiod` of `PageState`). The list
 * page builds the conditions again from the manifest (`tileListFilter`), so a URL never carries a raw condition.
 * The list view's own conditions come first in the read (`mapView`), and the read holds at most `MAX_FILTERS`.
 * So the link shows only when each own condition is already in the tile filter, and the join fits.
 */
import type { PageModel } from "./pageModel";
import type { PageState } from "./pageState";
import { MAX_FILTERS } from "./viewBlocks";

export const PERIODS = [
  { id: "all", label: "All time", days: 0 },
  { id: "7d", label: "Last 7 days", days: 7 },
  { id: "30d", label: "Last 30 days", days: 30 },
  { id: "90d", label: "Last 90 days", days: 90 },
] as const;
export type PeriodId = (typeof PERIODS)[number]["id"];
export const DEFAULT_PERIOD: PeriodId = "all";

export const isPeriod = (v: unknown): v is PeriodId => PERIODS.some((p) => p.id === v);

/** The days of a period. 0 for all time and for a value that is not a period. */
export const periodDays = (v: unknown): number => (isPeriod(v) ? PERIODS.find((p) => p.id === v)?.days ?? 0 : 0);

/** The words of a period in a sentence: "the last 7 days". `null` for all time. */
export function periodWords(v: unknown): string | null {
  const days = periodDays(v);
  return days > 0 ? `the last ${days} days` : null;
}

export interface PeriodField { key: string; type: string; label?: string | null; hot?: boolean; many?: boolean; lines?: unknown }

/** The fields of an object that a period can cut: hot `date` or `datetime` fields of one value, in order. */
export function periodFieldsOf(fields: readonly PeriodField[] | null | undefined): PeriodField[] {
  return (fields ?? []).filter((x) => (x.type === "date" || x.type === "datetime") && x.hot === true && x.many !== true && typeof x.lines !== "string");
}

/** The conditions that a period adds to one source. */
export const PERIOD_CONDITIONS = 2;

/** One tile of a dashboard, as the period sees it. */
export interface PeriodTile {
  /** `stat`, `chart`, or `table` for the worklist. */
  block: string;
  /** The fields of the object that the tile reads. `null` when the tile reads nothing (a problem or a wait). */
  fields: readonly PeriodField[] | null;
  /** The conditions that the source of the tile holds now. */
  filters: number;
  /** The `group_by` of an aggregate source, as the view declares it. */
  groupBy?: unknown;
}

/** Does `groupBy` cut the field `key` into buckets that the period cuts? The store takes `day` for no bucket. */
function splitsField(groupBy: unknown, key: string, type: string | undefined): boolean {
  if (!groupBy || typeof groupBy !== "object") return false;
  const g = groupBy as { field?: unknown; bucket?: unknown };
  const field = typeof g.field === "string" ? g.field : typeof (g.field as { key?: unknown } | null)?.key === "string" ? (g.field as { key: string }).key : null;
  if (field !== key) return false;
  return type === "datetime" || g.bucket === "month";
}

/**
 * The one date field of a dashboard, or `null` when the period control must not show. Each tile must read a
 * source with room for `PERIOD_CONDITIONS` more conditions, and each must have the field. The field is the
 * first one of the first tile that every other tile also has. A dashboard with no stat and no chart has none.
 */
export function dashboardPeriod(tiles: readonly PeriodTile[]): { key: string; label: string } | null {
  if (!tiles.some((t) => t.block === "stat" || t.block === "chart")) return null;
  if (tiles.some((t) => t.fields === null || t.filters + PERIOD_CONDITIONS > MAX_FILTERS)) return null;
  const sets = tiles.map((t) => periodFieldsOf(t.fields));
  const labelOf = (f: PeriodField) => f.label?.trim() || f.key;
  const first = sets[0].find((f) => sets.every((s, i) => {
    const x = s.find((y) => y.key === f.key);
    // The screen names one field, so each object must call it by the same label.
    return !!x && labelOf(x) === labelOf(f) && !splitsField(tiles[i].groupBy, f.key, x.type);
  }));
  return first ? { key: first.key, label: labelOf(first) } : null;
}

const READ_OP = /^object:([a-z][a-z0-9_]{0,47})\.(?:list|aggregate)$/;

/**
 * The object that a tile READS: the object of its source action (`object:<name>.list` or `.aggregate`). The
 * `object` and `source.object` that the view declares must name the same object, or the tile gets `null`, and
 * then no period and no link.
 */
export function readObject(declared: readonly (string | null | undefined)[], action: unknown): string | null {
  const m = typeof action === "string" ? READ_OP.exec(action) : null;
  if (!m) return null;
  return declared.every((d) => !d || d === m[1]) ? m[1] : null;
}

export interface PeriodFilter { field: string; op: "gte" | "lte" | "lt"; value: string }

/** The time zone of the member, from the browser. `UTC` when the browser says none. */
export function localTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

const PARTS = new Map<string, Intl.DateTimeFormat>();
function partsIn(at: number, timeZone: string): Record<string, number> {
  let f = PARTS.get(timeZone);
  if (!f) {
    f = new Intl.DateTimeFormat("en-US", {
      timeZone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit",
    });
    PARTS.set(timeZone, f);
  }
  const out: Record<string, number> = {};
  for (const p of f.formatToParts(new Date(at))) if (p.type !== "literal") out[p.type] = Number(p.value);
  return out;
}

/** The offset of `timeZone` from UTC at the instant `at`, in milliseconds. */
function offsetAt(at: number, timeZone: string): number {
  const p = partsIn(at, timeZone);
  const whole = at - (((at % 1000) + 1000) % 1000);
  return Date.UTC(p.year, p.month - 1, p.day, p.hour % 24, p.minute, p.second) - whole;
}

/**
 * The first instant of the calendar day `utcDay` (a UTC midnight that names the day) in `timeZone`. Where the clock
 * jumps over midnight (America/Havana, America/Santiago, Atlantic/Azores) the day starts at the jump. Where midnight
 * comes twice, the day starts at the first one. The jump happens at the midnight of one of the two offsets, so the
 * answer is the earliest of those candidates that is already on the day.
 */
function localMidnight(utcDay: number, timeZone: string): number {
  const offsets = new Set([-86_400_000, 0, 86_400_000].map((d) => offsetAt(utcDay + d, timeZone)));
  let best = Number.POSITIVE_INFINITY;
  for (const off of offsets) {
    const t = utcDay - off;
    const p = partsIn(t, timeZone);
    if (Date.UTC(p.year, p.month - 1, p.day) >= utcDay && t < best) best = t;
  }
  return Number.isFinite(best) ? best : utcDay;
}

const ymd = (utcDay: number): string => new Date(utcDay).toISOString().slice(0, 10);

/**
 * The two conditions of a period on one field: the last N calendar days in `timeZone`, today included.
 * `null` for all time, an unknown period, a type that is not a date or a bad `now`.
 */
export function periodRange(
  field: string, type: string, period: unknown, now: Date, timeZone: string = localTimeZone(),
): PeriodFilter[] | null {
  const days = periodDays(period);
  if (days <= 0 || Number.isNaN(now.getTime()) || (type !== "date" && type !== "datetime")) return null;
  let zone = timeZone;
  try {
    partsIn(now.getTime(), zone);
  } catch {
    zone = "UTC";
  }
  const p = partsIn(now.getTime(), zone);
  const today = Date.UTC(p.year, p.month - 1, p.day);
  const firstDay = Date.UTC(p.year, p.month - 1, p.day - (days - 1));
  if (type === "date") {
    return [{ field, op: "gte", value: ymd(firstDay) }, { field, op: "lte", value: ymd(today) }];
  }
  const tomorrow = Date.UTC(p.year, p.month - 1, p.day + 1);
  return [
    { field, op: "gte", value: new Date(localMidnight(firstDay, zone)).toISOString() },
    { field, op: "lt", value: new Date(localMidnight(tomorrow, zone)).toISOString() },
  ];
}

/** The state with a period set. `all` takes the key away, so the URL stays short. */
export function withPeriod(state: PageState, period: string): PageState {
  const next = { ...state };
  if (period === "7d" || period === "30d" || period === "90d") next.period = period;
  else delete next.period;
  return next;
}

type Source = { action: string; args?: Record<string, unknown> };
type NodeLike = { props?: { source?: Source; data?: unknown } & Record<string, unknown> } & Record<string, unknown>;

/**
 * The node with the conditions added to its source. A stat (`sparkTrend`) also gets `data.period`, so it draws
 * no trend and no target: the period before and the target are not of this period. The input is not changed.
 * A node with no source, or no conditions, comes back as it is.
 */
export function periodNode<T extends NodeLike>(node: T, filters: readonly PeriodFilter[] | null): T {
  const src = node?.props?.source;
  if (!filters || filters.length === 0 || !src || typeof src.action !== "string") return node;
  const had = Array.isArray(src.args?.filter) ? (src.args!.filter as unknown[]) : [];
  const props: Record<string, unknown> = { ...node.props, source: { ...src, args: { ...(src.args ?? {}), filter: [...had, ...filters] } } };
  if (node.props?.name === "sparkTrend") {
    const data = node.props.data && typeof node.props.data === "object" ? node.props.data : {};
    props.data = { ...data, period: true };
  }
  return { ...node, props } as T;
}

/**
 * The views that a page draws on arrival. A preset page draws the first view of its `main` region (a table
 * workspace and a board). The other presets draw no full list. A page of cells draws its cells, or the cells of
 * its first tab. The side view opens only on a pick, so it does not count.
 */
export function drawnViews(
  page: Pick<PageModel, "layout" | "regions" | "cells" | "tabs"> & { sections?: PageModel["sections"] },
): string[] {
  if (page.layout) {
    const main = page.regions.main?.[0];
    return (page.layout === "table_workspace" || page.layout === "board") && main ? [main] : [];
  }
  if (page.tabs.length > 0) return page.tabs[0].cells.map((c) => c.view);
  // A page of sections (STU-AF7) draws the cells of each section, folded or open.
  if (page.sections && page.sections.length > 0) return page.sections.flatMap((x) => x.cells.map((c) => c.view));
  return page.cells.map((c) => c.view);
}

export interface TilePage { id: string; viewIds: readonly string[] }
export interface TileView { id: string; block: string }

/**
 * The page that lists an object: the first page other than `from` whose `viewIds` hold a table or a board that
 * reads `object`. Give it the drawn views of each page (`drawnViews`). `objectOf` says which object a view reads.
 * `null` when no page lists it.
 */
export function tileTarget(
  pages: readonly TilePage[], views: readonly TileView[], objectOf: (viewId: string) => string | null,
  from: string, object: string | null,
): string | null {
  if (!object) return null;
  const lists = new Set(views.filter((v) => v.block === "table" || v.block === "board").map((v) => v.id));
  for (const p of pages) {
    if (p.id === from) continue;
    if (p.viewIds.some((id) => lists.has(id) && objectOf(id) === object)) return p.id;
  }
  return null;
}

/** One condition as a key: the field, the op and the value, in that order. Two equal conditions give one key. */
function conditionKey(c: unknown): string {
  if (!c || typeof c !== "object" || Array.isArray(c)) return JSON.stringify(c);
  const x = c as { field?: unknown; op?: unknown; value?: unknown };
  return JSON.stringify([x.field, x.op, x.value]);
}

/**
 * The conditions that a list opened from a tile adds to its read (STU-LY-7c), or `null` when the tile gets no link.
 * `tile` is the filter of the tile source, with the `me` token resolved: `null` when it cannot resolve. `period` is
 * the range of the dashboard period, or `null`. `own` is the filter of the list view (`ownListArgs`).
 *
 * The read is `own` and then these conditions, so it holds the tile filter, the period and nothing more:
 * - an own condition that is not in the tile filter would cut the list below the tile, so it gives `null`;
 * - a tile condition that is already in `own` is not sent twice;
 * - a join of more than `MAX_FILTERS` would be cut with no word (`mapView`), so it gives `null`.
 *
 * `bucket` holds the conditions of one group of a chart tile (STU-LY-7c-2, `bucketFilter.ts`). They come last.
 */
export function tileListFilter(
  tile: readonly unknown[] | null, period: readonly PeriodFilter[] | null, own: readonly unknown[],
  bucket: readonly unknown[] = [],
): unknown[] | null {
  if (tile === null) return null;
  const inTile = new Set(tile.map(conditionKey));
  if (own.some((c) => !inTile.has(conditionKey(c)))) return null;
  const seen = new Set(own.map(conditionKey));
  const add: unknown[] = [];
  for (const c of [...tile, ...(period ?? []), ...bucket]) {
    const k = conditionKey(c);
    if (seen.has(k)) continue;
    seen.add(k);
    add.push(c);
  }
  return own.length + add.length > MAX_FILTERS ? null : add;
}

/**
 * The state of a list that a tile opens: the tile, its dashboard page and the period, if one cuts the tile.
 * `bucket` is the group of a chart tile that the member chose (STU-LY-7c-2), or `null` for the whole tile.
 */
export function withTileLink(state: PageState, tile: string, from: string, period: string | null, bucket: string | null = null): PageState {
  const next: PageState = { ...state, tile, tpage: from };
  if (period === "7d" || period === "30d" || period === "90d") next.tperiod = period;
  else delete next.tperiod;
  if (bucket) next.bucket = bucket;
  else delete next.bucket;
  return next;
}

/** The state with no tile: the list shows every record that its own view and the bar let through. */
export function clearedTile(state: PageState): PageState {
  const { tile: _t, tpage: _p, tperiod: _r, bucket: _b, ...rest } = state; // eslint-disable-line @typescript-eslint/no-unused-vars
  return rest;
}
