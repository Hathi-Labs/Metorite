// ── The deal pipelines (WS-53 CRM-Q3) ─────────────────────────────────────
//
// A pipeline is a property of a Deal, not a third object beside Leads and
// Deals (spec crm_platform.md section 18.1). The Deals view holds the board
// and the list, and a picker chooses the pipeline when there are two or more.
//
// ⚠️ `GET /crm/pipelines` comes from CRM-Q2. Until a gateway serves it, the
// read answers 404 and the CRM has ONE implicit pipeline: no picker, and no
// `pipeline_id` on any request. `usePipelines` turns every failure into that
// state, because a board that fails to open over a picker is worse than a
// board with no picker.
//
// Pure, so the rules have tests without a browser.

import type { DealPipeline } from "./types";

/** Where the last chosen pipeline is kept, per browser profile. */
export const REMEMBER_KEY = "metorite:crm:pipeline";

/** The picker shows for two pipelines or more. One pipeline needs no choice. */
export function showPicker(pipelines: readonly DealPipeline[] | null | undefined): boolean {
  return !!pipelines && pipelines.length >= 2;
}

/** Pipelines in their stated order. The gateway sorts them, and so do we. */
export function orderedPipelines(pipelines: readonly DealPipeline[]): DealPipeline[] {
  return [...pipelines].sort((a, b) => a.position - b.position);
}

/**
 * The pipeline a request filters by, or null for "no filter".
 *
 * Null with fewer than two pipelines: the gateway then behaves as it did
 * before, and a stale remembered id cannot filter a board to nothing. With
 * two or more it is the URL's id, else the remembered id, else the default.
 * An id that names no pipeline falls through to the next source.
 */
export function resolvePipeline(
  pipelines: readonly DealPipeline[] | null | undefined,
  urlId: string | null,
  rememberedId: string | null,
): string | null {
  if (!showPicker(pipelines) || !pipelines) return null;
  const known = (id: string | null) => (id ? pipelines.find((p) => p.id === id) : undefined);
  const chosen = known(urlId) ?? known(rememberedId);
  if (chosen) return chosen.id;
  const fallback = pipelines.find((p) => p.is_default) ?? orderedPipelines(pipelines)[0];
  return fallback ? fallback.id : null;
}

/**
 * The places of a pipeline. `own` (CRM-M3c): a Native board shows the stages
 * in this order. Without it a Native board keeps the one order of the CRM.
 */
export type Places = Map<string, number> & { own?: boolean };

/**
 * CRM-M3c: does each Native pipeline have its own column order? Only with the
 * stage editor on (`stage_edit` of `GET /crm/mode`) and two or more pipelines.
 */
export function ownOrder(
  stageEdit: boolean,
  pipelines: readonly DealPipeline[] | null | undefined,
): boolean {
  return stageEdit && showPicker(pipelines);
}

/**
 * The place of each stage in the pipeline on screen (D137): status id to its
 * `position` in that pipeline. `orderLanes` reads it.
 *
 * The pipeline is the one `pipelineId` names, else the default, else the
 * first in order. With one pipeline the board sends no `pipeline_id`, so the
 * default pipeline gives the places. No pipeline list (null, or a 404 from an
 * older gateway) gives an empty map, and the board keeps its other keys.
 * `own` is `ownOrder`.
 */
export function placesOf(
  pipelines: readonly DealPipeline[] | null | undefined,
  pipelineId: string | null | undefined,
  own = false,
): Places {
  const places: Places = new Map<string, number>();
  if (own) places.own = true;
  if (!pipelines || pipelines.length === 0) return places;
  const chosen = pipelineId ? pipelines.find((p) => p.id === pipelineId) : undefined;
  const pipeline =
    chosen ?? pipelines.find((p) => p.is_default) ?? orderedPipelines(pipelines)[0];
  for (const stage of pipeline?.stages ?? []) places.set(stage.id, stage.position);
  return places;
}

/**
 * The stages a deal may move to: those of its own pipeline, plus its current
 * stage (CRM-M3). `places` is `placesOf` for the deal's pipeline, and the
 * default pipeline when the deal has none. No places (a pipeline that lists no
 * stage, or no pipeline list) offers every stage.
 */
export function stagesInPlaces<T extends { id: string }>(
  stages: readonly T[],
  places: ReadonlyMap<string, number> | null | undefined,
  currentId?: string | null,
): T[] {
  if (!places || places.size === 0) return [...stages];
  return stages.filter((s) => places.has(s.id) || s.id === currentId);
}

// ── The lead pipelines (CRM-M4b) ──────────────────────────────────────────

/** The leads with no lead pipeline, as `GET /crm/leads?pipeline_id=` names them. */
export const DEFAULT_LEAD_LIST = "none";

/** The words of that list, in the picker of the Leads board and of a new lead. */
export const DEFAULT_LEAD_LIST_LABEL = "Default list";

/**
 * The lead pipeline that the Leads board shows: an id, `none` for the default
 * list, or null for all leads. Null too for an id that names no lead pipeline,
 * so a stale link never empties the board.
 */
export function resolveLeadPipeline(
  leadPipelines: readonly DealPipeline[] | null | undefined,
  urlId: string | null,
): string | null {
  if (!leadPipelines?.length || !urlId) return null;
  if (urlId === DEFAULT_LEAD_LIST) return urlId;
  return leadPipelines.some((p) => p.id === urlId) ? urlId : null;
}

/** The choices of the Leads picker: all pipelines, the default list, each lead pipeline. */
export function leadPipelineOptions(
  leadPipelines: readonly DealPipeline[],
): { value: string; label: string }[] {
  return [
    { value: "", label: "All pipelines" },
    { value: DEFAULT_LEAD_LIST, label: DEFAULT_LEAD_LIST_LABEL },
    ...orderedPipelines(leadPipelines).map((p) => ({ value: p.id, label: p.name })),
  ];
}

/**
 * The name of the lead pipeline of one lead (task 6102). A lead with none is on
 * the default list. Null when the CRM has no lead pipeline, or while the list
 * does not name the lead's pipeline: a row then says nothing wrong.
 */
export function leadPipelineName(
  lead: { pipeline_id?: unknown },
  leadPipelines: readonly DealPipeline[] | null | undefined,
): string | null {
  if (!leadPipelines?.length) return null;
  if (!lead.pipeline_id) return DEFAULT_LEAD_LIST_LABEL;
  return leadPipelines.find((p) => p.id === lead.pipeline_id)?.name ?? null;
}

/** The default deal pipeline: the flagged one, else the first in order. */
export function defaultDeal(pipelines: readonly DealPipeline[]): DealPipeline | undefined {
  return pipelines.find((p) => p.is_default) ?? orderedPipelines(pipelines)[0];
}

/**
 * Where the deal of a converted lead opens (CRM-M4b). `send` is the pipeline
 * that the request names, and `name` is the one that the dialog shows.
 *
 * A lead in a lead pipeline sends none: the gateway opens the deal where that
 * pipeline feeds, else in the default. Each other lead goes to the pipeline on
 * screen, as before.
 */
export function convertTarget(
  lead: { pipeline_id?: string | null },
  leadPipelines: readonly DealPipeline[] | null | undefined,
  dealPipelines: readonly DealPipeline[] | null | undefined,
  onScreen: string | null,
): { send: string | null; name: string | null } {
  const deals = dealPipelines ?? [];
  const send = lead.pipeline_id ? null : onScreen;
  const from = lead.pipeline_id ? leadPipelines?.find((p) => p.id === lead.pipeline_id) : null;
  // The lead pipelines are not read yet: the dialog names no pipeline.
  if (lead.pipeline_id && !from) return { send, name: null };
  const wanted = from ? from.feeds_pipeline_id : onScreen;
  const target = deals.find((p) => p.id === wanted) ?? defaultDeal(deals);
  // One deal pipeline, and a lead with none: the name is no news to the member.
  if (!from && deals.length < 2) return { send, name: null };
  return { send, name: target?.name ?? null };
}

type Store = Pick<Storage, "getItem" | "setItem">;

/** The browser's local store, or null where reading it throws. */
export function localStore(): Store | null {
  try {
    return typeof window !== "undefined" ? window.localStorage : null;
  } catch {
    return null;
  }
}

/** The pipeline this browser chose last, or null. Never throws. */
export function readRemembered(store: Store | null = localStore()): string | null {
  try {
    return store?.getItem(REMEMBER_KEY) || null;
  } catch {
    return null;
  }
}

/** Keep the choice. A blocked store loses it and nothing else. */
export function remember(id: string, store: Store | null = localStore()): void {
  try {
    store?.setItem(REMEMBER_KEY, id);
  } catch {
    // Private window or blocked site data: the choice lasts until the next visit.
  }
}

/** The stages of one pipeline, in order. */
export function stagesOf(pipeline: DealPipeline) {
  return [...pipeline.stages].sort((a, b) => a.position - b.position);
}
