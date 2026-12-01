// ── The count of each CRM saved view (WS-53 CRM-UI-3) ──────────────────────
//
// A chip shows how many records opening its view lists. The count is the
// `total` of the list route with `page_size=1`. No gateway route changed.
//
// ⚠️ A count that ignores a part of a view is a wrong number. So a view gets a
// number only when the request sends every filter that it stores:
//
// 1. The gateway left no filter out of the read (`skipped_filters`).
// 2. Opening the view keeps each stored filter. The check goes through the
//    same URL round trip as the screen (`applyView`, then `parseView`).
// 3. The list of the entity applies each filter (a stage, Converted, Closing).
// 4. The screen would drop none (`pruneFilters`), and the pipeline exists.
//
// A view that fails a check shows no number. Fence: `crmUI3.test.ts`.
//
// The list on screen feeds the chips too (`feedListTotals`). When its read
// sent the request of a count, with only the page, the page size and the
// order changed, the chip takes the total of that read. So the chip and the
// list cannot disagree. A search being typed, a board lane or a near-spelling
// answer sends another request, so it feeds no chip.
//
// Pure but for `readCount` and `feedListTotals`. The hook is
// `useCrmViewCounts.ts`.

import { cacheKey } from "@/lib/dataCache";
import { orderViews, stableJson } from "@/lib/savedViews";
import { withinCap, type CountTarget } from "@/lib/savedViews/counts";

import * as api from "./api";
import type { FieldDef } from "./fields";
import { pruneFilters } from "./filterBar";
import { hasPipeline, listQuery, type ListQuery } from "./filters";
import { moduleListQuery } from "./modules";
import { resolvePipeline } from "./pipelines";
import {
  applyView,
  captureFilters,
  moduleOfScope,
  type SavedFilters,
  type SavedView,
  type ViewEntity,
} from "./savedViews";
import type { DealPipeline } from "./types";
import { isBoardView, isEntity, parseView, serializeView, type CrmView } from "./urlState";
import { defaultViewOf } from "./useViewActions";

/**
 * The most saved views that one list counts. With the default chip, a list
 * sends at most 13 count requests. A view past the cap shows no number.
 */
export const VIEW_COUNT_CAP = 12;

/** What the page knows that decides the request of a view. */
export type CountContext = {
  mirror: boolean;
  /** The field definitions of the core list on screen. Null: unread or failed. */
  defs: FieldDef[] | null;
  defsLoading: boolean;
  /** The deal pipelines, or null when the gateway served none. */
  pipelines: readonly DealPipeline[] | null;
  pipelinesLoading: boolean;
  /** The pipeline this browser chose last. */
  remembered: string | null;
};

export type CountRequest = api.ListRead;

/** One row, and no order: a count needs neither more rows nor a sort. */
function countOnly(query: ListQuery): ListQuery {
  const out: ListQuery = { ...query, page: 1, page_size: 1 };
  delete out.sort;
  delete out.dir;
  delete out.card_sort;
  return out;
}

/** The stored filters that say something. An empty one filters nothing. */
function storedFilters(filters: SavedFilters | null | undefined): Record<string, unknown> {
  return Object.fromEntries(
    Object.entries(filters ?? {}).flatMap(([key, value]): Array<[string, unknown]> => {
      if (value === undefined || value === null || value === false || value === "") return [];
      if (key === "q") {
        const q = String(value).trim();
        return q ? [[key, q]] : [];
      }
      if (typeof value === "object") {
        const items = Object.entries(value).filter(([, v]) => !(Array.isArray(v) && v.length === 0));
        return items.length > 0 ? [[key, Object.fromEntries(items)]] : [];
      }
      return [[key, value]];
    }),
  );
}

/** The request of one screen, or null when a filter of it would not apply. */
function requestOf(
  screen: CrmView,
  storedPipeline: string | null,
  ctx: CountContext,
): CountRequest | null {
  if (screen.tab === "module") {
    if (!screen.module) return null;
    return { kind: "module", module: screen.module, query: countOnly(moduleListQuery(screen)) };
  }
  if (!isEntity(screen.tab)) return null;
  const entity = screen.tab;
  // A board draws one column for each stage, and it applies no stage filter.
  if (screen.statusId && (!hasPipeline(entity) || isBoardView(screen))) return null;
  if (screen.includeConverted && entity !== "leads") return null;
  if (entity !== "deals" && (screen.ranges.close_from || screen.ranges.close_to)) return null;
  if (ctx.defsLoading && Object.keys(screen.custom).length > 0) return null;
  const pruned = pruneFilters(screen, ctx.defs, ctx.mirror);
  if (pruned.removed.length > 0 || pruned.unchecked) return null;
  let pipelineId: string | null = null;
  if (entity === "deals") {
    if (ctx.pipelinesLoading) return null;
    if (storedPipeline && !ctx.pipelines?.some((p) => p.id === storedPipeline)) return null;
    pipelineId = resolvePipeline(ctx.pipelines, screen.pipelineId, ctx.remembered);
  }
  return {
    kind: "list",
    entity,
    query: countOnly(listQuery(entity, { ...screen, pipelineId })),
  };
}

/** The request that counts one saved view, or null for "show no number". */
export function savedCountRequest(saved: SavedView, ctx: CountContext): CountRequest | null {
  if ((saved.skipped_filters?.length ?? 0) > 0) return null;
  // The screen that a click on the chip draws: the view, through the URL.
  const screen = parseView(serializeView(applyView(saved)));
  if (stableJson(captureFilters(screen)) !== stableJson(storedFilters(saved.filters))) return null;
  return requestOf(screen, saved.pipeline_id, ctx);
}

/** The request that counts the default chip: the list with no filter. */
export function defaultCountRequest(view: CrmView, ctx: CountContext): CountRequest | null {
  return requestOf(defaultViewOf(view), null, ctx);
}

export type CountTargetsInput = {
  /** The list on screen, or null for a screen with no chips. */
  scope: ViewEntity | null;
  /** The member and the organization (`chatScope`). Null while unknown. */
  memberScope: string | null;
  views: readonly SavedView[];
  activeId: string | null;
  /** The view on screen, for the default chip. */
  view: CrmView;
  me: string | null;
  ctx: CountContext;
};

/** One count, as `GET` of the list with one row. `signal` stops it. */
export async function readCount(request: CountRequest, signal?: AbortSignal): Promise<number | null> {
  // `offer: false`: the count stores its own total.
  const options = { signal, offer: false };
  if (request.kind === "list") {
    return (await api.listRecords(request.entity, request.query, options)).total;
  }
  const page = await api.listModuleRecords(request.module, request.query, options);
  // A module search with no match answers near spellings. They are no count.
  return page.near && page.near.length > 0 ? null : page.total;
}

/** The cache key of a count: the member, the organization, the route and the query. */
export function countKey(memberScope: string, request: CountRequest): string {
  const path =
    request.kind === "list" ? request.entity : `modules/${encodeURIComponent(request.module)}`;
  return cacheKey(`${api.VIEW_COUNT_PREFIX}${memberScope}:${path}`, {
    query: stableJson(request.query),
  });
}

/** Whether a list read is of the list that `scope` names. */
function readOfScope(read: api.ListRead, scope: ViewEntity): boolean {
  const named = moduleOfScope(scope);
  if (named) return read.kind === "module" && read.module === named;
  return read.kind === "list" && read.entity === scope;
}

/**
 * Hear the list reads of `scope`. `onTotal` gets the count key of each read,
 * as if it were a count. A key that no chip holds changes no number. Returns
 * the unsubscribe.
 */
export function feedListTotals(
  memberScope: string,
  scope: ViewEntity,
  onTotal: (key: string | null, total: unknown, mark: api.ListTotal["mark"]) => void,
): () => void {
  return api.onListTotal((read) => {
    if (!readOfScope(read, scope)) return;
    const request: CountRequest =
      read.kind === "list"
        ? { kind: "list", entity: read.entity, query: countOnly(read.query) }
        : { kind: "module", module: read.module, query: countOnly(read.query) };
    onTotal(countKey(memberScope, request), read.total, read.mark);
  });
}

/** The chips of the list on screen that get a count, with their keys. */
export function countTargets(input: CountTargetsInput): CountTarget[] {
  const { scope, memberScope, views, activeId, view, me, ctx } = input;
  if (!scope || !memberScope) return [];
  // The screen and the scope agree, or nothing is counted.
  const onScreen = moduleOfScope(scope)
    ? view.tab === "module" && view.module === moduleOfScope(scope)
    : view.tab === scope;
  if (!onScreen) return [];
  const target = (id: string | null, request: CountRequest): CountTarget => ({
    id,
    key: countKey(memberScope, request),
    read: (signal) => readCount(request, signal),
  });
  const countable = orderViews(views.filter((v) => v.entity === scope), me).flatMap((saved) => {
    const request = savedCountRequest(saved, ctx);
    return request ? [{ id: saved.id, request }] : [];
  });
  const all = defaultCountRequest(view, ctx);
  return [
    ...(all ? [target(null, all)] : []),
    ...withinCap(countable, (item) => item.id === activeId, VIEW_COUNT_CAP).map((item) =>
      target(item.id, item.request),
    ),
  ];
}
