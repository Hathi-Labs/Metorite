"use client";

// ── The React face of the CRM's mode, connection and sync (CRM-U5/Z7) ──────
//
// Every read goes through `useCachedResource`, so a revisit paints at once
// and `invalidate("crm:")` after a write wakes each watcher. The decisions
// live in `connect.ts`, where they have tests.

import { useEffect, useRef } from "react";

import { invalidate } from "@/lib/dataCache";
import { useCachedResource } from "@/lib/useCachedResource";
import * as api from "./api";
import { setPointsSort } from "./filters";
import { denialOf, isNotFound, type Denial } from "./access";
import { startPoller } from "./poller";
import { isRunning, type SyncHealth } from "./syncHealth";
import { OWNERS_KEY, type FieldDef } from "./fields";
import type { FieldLayout } from "./fieldLayout";
import type { CrmOwner } from "./filterBar";
import type { RecordCounts } from "./setup";
import type { DealPipeline, EntitySlug } from "./types";
import {
  POLL_MS,
  WATCH_LIMIT_POLLS,
  effectiveMode,
  firstOpen,
  shouldPoll,
  type ConnectionInfo,
  type CrmMode,
  type CrmSettings,
  type FirstOpen,
  type SyncStatus,
} from "./connect";
import type { CrmModule } from "./modules";
import { coreStatesOf, type CoreStates, type SourceLabels } from "./views";
import { overlaysBySlug } from "./suggestions";
import type { CrmModeBody } from "./api";
import { listBin, type BinPage } from "./recycle";
import { readTargets, targetsKey, type MonthTargets, type TargetsBody } from "./targets";

const KEY_CONNECTION = "crm:connection";
const KEY_SETTINGS = "crm:settings";
const KEY_SYNC = "crm:sync-status";

/** Re-read the mode, the connection and the sync after a write. */
export function invalidateCrmMode(): void {
  invalidate("crm:");
}

export type CrmModeState = {
  phase: FirstOpen;
  mode: CrmMode;
  /** `null` when the mirror is off. */
  connection: ConnectionInfo | null;
  /**
   * The connection read failed, so the page opened on a guess and `mode` may
   * be wrong (CRM-C1 review). A rewrite of the URL waits for a real answer.
   */
  readFailed: boolean;
  refresh: () => void;
};

/** What the settings read holds when every CRM route answers 404. */
export const CRM_OFF = "off" as const;

/** The settings read. A 404 means the CRM is off. Any other refusal reads as unknown. */
export function readSettings(): Promise<CrmSettings | null | typeof CRM_OFF> {
  return api.getCrmSettings().catch((err: unknown) => (isNotFound(err) ? CRM_OFF : null));
}

const DENIED_ACCESS = "denied-access" as const;
const DENIED_FEATURE = "denied-feature" as const;

export function useCrmMode(isAdmin: boolean, accessLoading: boolean): CrmModeState {
  // The first read of the page. A 403 here is the access rule (CRM-T5): the
  // member is not admitted yet, so it is a state to draw, not an error.
  const conn = useCachedResource<
    ConnectionInfo | null | typeof DENIED_ACCESS | typeof DENIED_FEATURE
  >(KEY_CONNECTION, () =>
    api.getConnection().catch((err: unknown) => {
      const why = denialOf(err);
      if (why === "access") return DENIED_ACCESS;
      if (why === "feature") return DENIED_FEATURE;
      throw err;
    }),
  );
  const denied: Denial | null =
    conn.data === DENIED_ACCESS ? "access" : conn.data === DENIED_FEATURE ? "feature" : null;
  // With the mirror off the connection read is a 404 and holds no mode. An
  // admin can still read the mode from the settings.
  // The 404 of the connection is ambiguous: the mirror is off, or the whole
  // CRM is. The settings read tells them apart, for a member too: a member
  // gets 403 there when the CRM is on (the admin floor), and 404 when it is off.
  const wantsSettings = !conn.loading && conn.data === null && !accessLoading;
  const settings = useCachedResource<CrmSettings | null | typeof CRM_OFF>(
    wantsSettings ? KEY_SETTINGS : null,
    readSettings,
  );
  const off = settings.data === CRM_OFF;

  const connection =
    conn.data === DENIED_ACCESS || conn.data === DENIED_FEATURE ? null : (conn.data ?? null);
  const readFailed = conn.data === undefined && conn.error !== null;
  const settingsMode: CrmMode | undefined =
    settings.data === undefined || settings.data === null || settings.data === CRM_OFF
      ? undefined
      : settings.data.mode;

  const loading =
    accessLoading || (conn.loading && !readFailed) || (wantsSettings && settings.loading);
  // A failed read must not lock the CRM. Show the pipeline, as before.
  const phase: FirstOpen = readFailed
    ? "ready"
    : firstOpen({ loading, connection, settingsMode, isAdmin, denied, off });

  return {
    phase,
    mode: effectiveMode(connection, settingsMode),
    connection,
    readFailed,
    refresh: conn.refresh,
  };
}

/**
 * The sync status, polled every 3 s while a sync runs. `watchToken` counts
 * the starts of a watch (the return from Zoho, "Sync now"). Each new value
 * re-arms the poll, also after an earlier watch ended. A hidden tab is not
 * polled. `enabled` is false when the mirror is off.
 */
export function useSyncStatus(enabled: boolean, watchToken: number): SyncStatus | null {
  const res = useCachedResource<SyncStatus | null>(enabled ? KEY_SYNC : null, api.getSyncStatus);
  const status = res.data ?? null;
  const refresh = res.refresh;
  const running = status?.state === "running";
  const live = enabled && shouldPoll(status, watchToken > 0);

  // The tick reads the latest state through a ref, set in an effect.
  const runningRef = useRef(false);
  useEffect(() => {
    runningRef.current = running;
  });

  useEffect(() => {
    if (!live) return;
    const poller = startPoller({
      refresh,
      isRunning: () => runningRef.current,
      isHidden: () => document.hidden,
      ms: POLL_MS,
      limit: WATCH_LIMIT_POLLS,
    });
    document.addEventListener("visibilitychange", poller.onVisible);
    return () => {
      poller.stop();
      document.removeEventListener("visibilitychange", poller.onVisible);
    };
  }, [live, watchToken, refresh]);

  return status;
}

const KEY_SYNC_HEALTH = "crm:sync-health";

export type SyncHealthState = {
  health: SyncHealth | null;
  loading: boolean;
  error: string | null;
  refresh: () => void;
};

/**
 * The sync health (CRM-Q9). It polls every 3 s while the last run is
 * `running`, with the poller of the status banner. A hidden tab is not polled.
 */
export function useSyncHealth(enabled: boolean): SyncHealthState {
  const res = useCachedResource<SyncHealth | null>(
    enabled ? KEY_SYNC_HEALTH : null,
    api.getSyncHealth,
  );
  const health = res.data ?? null;
  const refresh = res.refresh;
  const running = isRunning(health);

  const runningRef = useRef(false);
  useEffect(() => {
    runningRef.current = running;
  });

  useEffect(() => {
    if (!enabled || !running) return;
    const poller = startPoller({
      refresh,
      isRunning: () => runningRef.current,
      isHidden: () => document.hidden,
      ms: POLL_MS,
      limit: WATCH_LIMIT_POLLS,
    });
    document.addEventListener("visibilitychange", poller.onVisible);
    return () => {
      poller.stop();
      document.removeEventListener("visibilitychange", poller.onVisible);
    };
  }, [enabled, running, refresh]);

  return { health, loading: enabled && res.loading, error: res.error, refresh };
}

/**
 * The body of `GET /crm/mode`. One read and one cache key serve the labels,
 * the overlays and the entity states, so they never disagree about the shape
 * under the key. A failure, such as the 403 or 404 of a member, gives `null`,
 * and the CRM draws as before.
 */
export function useModeRead(enabled: boolean): { body: CrmModeBody | null; loading: boolean } {
  const res = useCachedResource<CrmModeBody | null>(
    enabled ? "crm:mode" : null,
    () =>
      api
        .getCrmMode()
        .catch(() => null)
        .then((body) => {
          setPointsSort(body?.lead_points === true);
          return body;
        }),
  );
  return { body: enabled ? (res.data ?? null) : null, loading: enabled && res.loading };
}

function useModeBody(enabled: boolean): CrmModeBody | null {
  return useModeRead(enabled).body;
}

/**
 * CRM-Z10b: true when a Native CRM came from Zoho through the switch
 * (`cutover_done` of `GET /crm/mode`). The cutover card reads the status of
 * the switch only then. A Native CRM that never switched sends no status
 * read, so it gets no 404 on each focus (verifier finding F3). It is the
 * same one read as the labels, so it costs no request.
 */
export function useCutoverDone(enabled: boolean): boolean {
  return useModeBody(enabled)?.cutover_done === true;
}

/**
 * CRM-M3a: true when an admin of this Native CRM may create a pipeline
 * (`pipeline_create` of `GET /crm/mode`, behind `CRM_PIPELINES_ORGS`). It is
 * the same one read as the labels, so it costs no request. The route checks
 * the flag again, so a stale true gets a 404 and never a pipeline.
 */
export function usePipelineCreate(enabled: boolean): boolean {
  return useModeBody(enabled)?.pipeline_create === true;
}

/**
 * CRM-M3c (task 2042): true when this Native org may edit the stages of each
 * pipeline (`stage_edit` of `GET /crm/mode`, behind `CRM_STAGE_EDIT_ORGS`).
 * Each member reads it, because each pipeline then has its own column order.
 */
export function useStageEdit(enabled: boolean): boolean {
  return useModeBody(enabled)?.stage_edit === true;
}

/**
 * CRX-1b (task 2734): true when this Native CRM may make modules of its own
 * (`modules` of `GET /crm/mode`, behind `CRM_MODULES_ORGS`). It is the same one
 * read as the labels. The route checks the flag again, so a stale true gets a
 * 404 and never a module.
 */
export function useModulesFlag(enabled: boolean): boolean {
  return useModeBody(enabled)?.modules === true;
}

/**
 * CRX 4c (task 6059): true when this Native CRM gets the funnel of drop-offs
 * (`funnel` of `GET /crm/mode`, behind `CRM_FUNNEL_ORGS`). The same one read as
 * the labels. The route checks the flag again, so a stale true gets a 404.
 */
export function useFunnelFlag(enabled: boolean): boolean {
  return useModeBody(enabled)?.funnel === true;
}

/**
 * CRX 6a (task 2735): true when an admin of this Native CRM may import a file
 * (`imports` of `GET /crm/mode`, behind `CRM_IMPORT_ORGS`). The same one read as
 * the labels. Each route checks the flag and the admin again.
 */
export function useImportFlag(enabled: boolean): boolean {
  return useModeBody(enabled)?.imports === true;
}

/**
 * CRX 6c (task 6130): true when an admin of this Native CRM may change many
 * records at once (`bulk` of `GET /crm/mode`, behind `CRM_BULK_EDIT_ORGS`). Each
 * route checks the flag and the admin again.
 */
export function useBulkFlag(enabled: boolean): boolean {
  return useModeBody(enabled)?.bulk === true;
}

/**
 * CRX 10f-1 (task 6199): true when the Products tab shows (`prices` of
 * `GET /crm/mode`, behind `CRM_PRICES_ORGS` and `CRM_PRODUCTS_ORGS`).
 */
export function usePricesFlag(enabled: boolean): boolean {
  return usePricesRead(enabled).on;
}

/**
 * CRX 10f-1: the Products flag, and whether its read is still open. The page reads
 * `settled` to send `?tab=products` back to the default tab when the flag is off.
 */
export function usePricesRead(enabled: boolean): { on: boolean; settled: boolean } {
  const { body, loading } = useModeRead(enabled);
  return { on: body?.prices === true, settled: !enabled || !loading };
}

/**
 * MAP-10 (task 7112): the flag of the "Sales map" (`company_map` of `GET /crm/mode`,
 * behind `COMPANY_MAP_ORGS`), and whether its read is still open. The route
 * checks the flag again, so a stale true gets a 404.
 */
export function useSalesMapRead(enabled: boolean): { on: boolean; settled: boolean } {
  const { body, loading } = useModeRead(enabled);
  return { on: body?.company_map === true, settled: !enabled || !loading };
}

/**
 * CRX 10c (task 6190): true when the Leads list may sort by "Best first"
 * (`lead_points` of `GET /crm/mode`, behind `CRM_LEAD_POINTS_ORGS`).
 */
export function useLeadPointsFlag(): boolean {
  return useModeBody(true)?.lead_points === true;
}

/**
 * CRX 6d (task 6114): true when a delete of this Native CRM goes to the Recycle bin
 * (`recycle` of `GET /crm/mode`, behind `CRM_RECYCLE_BIN_ORGS`). Each route checks it.
 */
export function useRecycleFlag(): boolean {
  return useModeBody(true)?.recycle === true;
}

/**
 * CRX 9c (task 6151): true when this Native CRM has the targets (`targets` of
 * `GET /crm/mode`, behind `CRM_TARGETS_ORGS`). The same one read as the labels.
 * Each route checks the flag again, so a stale true gets a 404.
 */
export function useTargetsFlag(enabled: boolean): boolean {
  return useModeBody(enabled)?.targets === true;
}

/**
 * CRX 9c: the target lines of this month that the caller reads, for the column
 * of "By owner". The column shows while it loads, and a failed read keeps its
 * words in `error`, with `retry`. The page passes it only with the flag on, so
 * the four columns of before stay while the flag is off.
 */
export function useMonthTargets(enabled: boolean): MonthTargets {
  const res = useCachedResource<TargetsBody>(
    enabled ? targetsKey("month", null) : null,
    () => readTargets("month", null),
  );
  return {
    body: res.data ?? null,
    loading: enabled && res.loading,
    error: res.error,
    retry: res.refresh,
  };
}

/**
 * CRX 6b (task 6131): true when an admin of this Native CRM may merge two records
 * (`merge` of `GET /crm/mode`, behind `CRM_MERGE_ORGS`). Each route checks it again.
 */
export function useMergeFlag(enabled: boolean): boolean {
  return useModeBody(enabled)?.merge === true;
}

/**
 * CRX 10b (task 6195): true when an admin of this Native CRM may set the rules of a
 * new lead's owner (`lead_assign` of `GET /crm/mode`, behind `CRM_LEAD_ASSIGN_ORGS`).
 * Each route checks the flag and the admin again.
 */
export function useLeadAssignFlag(enabled: boolean): boolean {
  return useModeBody(enabled)?.lead_assign === true;
}

/**
 * CRX 6d: true while the bin of this CRM is off and it still holds records. An admin
 * can then delete one for good. The list says 404 when it holds none.
 */
export function useBinLeft(enabled: boolean): boolean {
  const left = useCachedResource<BinPage>(enabled ? "crm:recycle-left" : null, () => listBin(""));
  return (left.data?.total ?? 0) > 0;
}

/**
 * CRX 5c (task 6113): true when this Native CRM gets the flow charts (`flow` of
 * `GET /crm/mode`, behind `CRM_FLOW_ORGS`). Each route checks the flag again.
 */
export function useFlowFlag(enabled: boolean): boolean {
  return useModeBody(enabled)?.flow === true;
}

/**
 * CRX 5d (task 6126): true when this Native CRM shows "Leads by month" and "Which
 * source pays" (`cohorts` of `GET /crm/mode`, behind `CRM_COHORTS_ORGS`). The same
 * one read as the labels. The routes check the flag again.
 */
export function useLeadReportsFlag(enabled: boolean): boolean {
  return useModeBody(enabled)?.cohorts === true;
}

/**
 * CRX 9a (task 6149): true when this Native CRM gets the Explore screen under Reports
 * (`explore` of `GET /crm/mode`, behind `CRM_EXPLORE_ORGS`). The same one read as the
 * labels. The screen reads `GET /crm/aggregate`, which each member reads.
 */
export function useExploreFlag(enabled: boolean): boolean {
  return useModeBody(enabled)?.explore === true;
}

/**
 * CRX 5e: true when this Native CRM saves a funnel and pins it to the CRM Home
 * (`saved_funnels` of `GET /crm/mode`, behind `CRM_SAVED_FUNNELS_ORGS`). The same
 * one read as the labels. Each route checks the flag again.
 */
export function useSavedFunnelsFlag(enabled: boolean): boolean {
  return useModeBody(enabled)?.saved_funnels === true;
}

/**
 * CRX 5a (task 6105): true when this Native CRM shows the journey strip of a
 * record (`journey` of `GET /crm/mode`, behind `CRM_JOURNEY_STRIP_ORGS`). The same
 * one read as the labels. The route checks the flag again.
 */
export function useJourneyFlag(enabled: boolean): boolean {
  return useModeBody(enabled)?.journey === true;
}

/** CRX 8a (task 6141): true when a task may name a record of this CRM. Each route checks the flag again. */
export function useTaskLinksFlag(): boolean {
  return useModeBody(true)?.task_links === true;
}

/**
 * CRX 10g-2 (task 7295): true when the members of this Native CRM make quotes on a deal
 * (`quotes` of `GET /crm/mode`, behind `CRM_QUOTES_ORGS`, `CRM_PRICES_ORGS` and
 * `CRM_PRODUCTS_ORGS`). A Mirror CRM never says it. Each route checks the flags again.
 */
export function useQuotesFlag(): boolean {
  return useModeBody(true)?.quotes === true;
}

/** CRX 10j-5 (task 7565): true in a Mirror CRM that can still have quote templates of before. */
export function useQuotesKept(enabled: boolean): boolean {
  return useModeBody(enabled)?.quotes_kept === true;
}

/** CRX 5b (task 6112): true when this Native CRM shows the time-in-stage card. */
export function useStageTimeFlag(enabled: boolean): boolean {
  return useModeBody(enabled)?.stage_time === true;
}

/**
 * CRX 9d (task 6150): true when this Native CRM shows the rules of a stage on the
 * screen (`stage_rules` of `GET /crm/mode`, behind `CRM_STAGE_RULES_ORGS`). The
 * same one read as the labels. The admin write and the move check read the flag
 * again, so the gateway stays the boundary.
 */
export function useStageRulesFlag(enabled: boolean): boolean {
  return useModeBody(enabled)?.stage_rules === true;
}

/**
 * CRX 11a (task 6240): true when this Native CRM gives each lead, contact and
 * company a place (`places` of `GET /crm/mode`, behind `CRM_PLACES_ORGS`). The
 * same one read as the labels. Each write, read and filter of the gateway reads
 * the flag again.
 */
export function usePlacesFlag(enabled: boolean): boolean {
  return useModeBody(enabled)?.places === true;
}

/**
 * The same flag for the address of the page: `null` while the mode read runs,
 * so a place filter of a link waits for the answer and is not dropped first.
 */
export function usePlacesFlagKnown(enabled: boolean): boolean | null {
  const { body, loading } = useModeRead(enabled);
  if (enabled && loading && body === null) return null;
  return body?.places === true;
}

/**
 * CRX 11d (task 6243): `null` while the mode read runs, then true when this Native CRM has the
 * Map layout (`map` of `GET /crm/mode`, behind `CRM_MAP_ORGS` and `CRM_PLACES_ORGS`). The address
 * waits for the answer, so a `?layout=map` link is not dropped first. The points read checks the
 * flag again, so the gateway stays the boundary.
 */
export function useMapFlagKnown(enabled: boolean): boolean | null {
  const { body, loading } = useModeRead(enabled);
  if (enabled && loading && body === null) return null;
  return body?.map === true;
}

/**
 * CRM-SET SET-2 (task 6265): true when this Native CRM may be set up in a chat
 * with Mira (`setup_chat` of `GET /crm/mode`, behind `CRM_SETUP_CHAT_ORGS`). The
 * same one read as the labels. The apply route checks the flag again.
 */
export function useSetupChatFlag(enabled: boolean): boolean {
  return useModeBody(enabled)?.setup_chat === true;
}

export type CoreStatesState = {
  /** `null` with no `entities` block: the rail and `/crm` draw as before. */
  states: CoreStates | null;
  /** True until the first answer of the mode read. */
  loading: boolean;
};

/**
 * The state of each core entity (CRM-Q17b), from the `entities` of
 * `GET /crm/mode`, through the same one read as the labels and the overlays.
 * A failure, a Native CRM and an org off `CRM_FILL_RANK_ORGS` give `null`.
 */
export function useCoreStates(enabled: boolean): CoreStatesState {
  const { body, loading } = useModeRead(enabled);
  return { states: coreStatesOf(body?.entities), loading };
}

/**
 * The names of the core entities, from `GET /crm/mode`. In Mirror mode they
 * are the source's names (CRM-Q17a-2 item 7). In Native mode they are the
 * names that an admin stored (CRM-Z10g). A failure, a CRM with no stored
 * name and a Mirror org off `CRM_FILL_RANK_ORGS` each give `null`, and the
 * CRM keeps its own names. A label that fails to load must not stop the CRM.
 */
export function useSourceLabels(enabled: boolean): SourceLabels | null {
  const body = useModeBody(enabled);
  return labelsOfBody(body);
}

function labelsOfBody(body: CrmModeBody | null | undefined): SourceLabels | null {
  return body?.labels && typeof body.labels === "object" ? body.labels : null;
}

export type RecordNamesState = {
  /** The stored names, or `null` when the CRM stores none. */
  labels: SourceLabels | null;
  /** True until the first answer. */
  loading: boolean;
  /** The message of the last failed read, or null. */
  error: string | null;
  /** True once a read has answered, so `labels` is the stored value. */
  known: boolean;
  refresh: () => void;
};

/**
 * The stored names, for the "Record names" card of an admin (CRM-Z10g).
 *
 * ⚠️ Its own cache key, and a read that THROWS on a failure. The page's read
 * turns a failure into "no names", which is right for a heading and wrong
 * here: the card would show empty boxes, and a Save would then clear the
 * names that an admin stored. `invalidate("crm:")` wakes both reads.
 */
export function useRecordNames(enabled: boolean): RecordNamesState {
  const res = useCachedResource<SourceLabels | null>(
    enabled ? "crm:record-names" : null,
    () => api.getCrmMode().then(labelsOfBody),
  );
  return {
    labels: res.data ?? null,
    loading: enabled && res.loading,
    error: res.error,
    known: res.data !== undefined,
    refresh: res.refresh,
  };
}

/**
 * The Zoho module that each core list opens (CRM-Q20-2, option A), from the
 * `overlays` of `GET /crm/mode`. Each member reads it. A Native CRM, a
 * failure and a CRM with no approved suggestion give `{}`, and each list
 * opens its own records.
 */
export function useOverlays(enabled: boolean): Partial<Record<EntitySlug, string>> {
  return overlaysBySlug(useModeBody(enabled)?.overlays);
}

export type ModulesState = { modules: CrmModule[] | null; loading: boolean };

/**
 * The mirrored generic modules (WS-53 CRM-Q6b), for the rail. Every failure
 * reads as "no modules": the rail then shows the known views only. A rail
 * that fails to draw because one read failed is worse.
 */
export function useModules(enabled: boolean): ModulesState {
  const res = useCachedResource<CrmModule[] | null>(
    enabled ? "crm:modules" : null,
    () => api.listModules().catch(() => null),
  );
  return { modules: res.data ?? null, loading: enabled && res.loading };
}

const KEY_PIPELINES = "crm:pipelines";

export type PipelinesState = {
  /** `null` while unread, and when the gateway has no pipelines route (404). */
  pipelines: DealPipeline[] | null;
  /** True until the first answer. A board waits for it, so it loads once. */
  loading: boolean;
};

/**
 * The deal pipelines (CRM-Q3). Every failure reads as "no pipelines": the CRM
 * then has one implicit pipeline, no picker, and no `pipeline_id` on a request.
 * A board that fails to open because the picker's list failed is worse.
 *
 * A create (`api.createPipeline`, CRM-M3a) wakes this read through
 * `invalidate("crm:")`, so the board shows the switcher with no reload.
 */
export function usePipelines(enabled: boolean): PipelinesState {
  const res = useCachedResource<DealPipeline[] | null>(
    enabled ? KEY_PIPELINES : null,
    () => api.listPipelines().catch(() => null),
  );
  return { pipelines: res.data ?? null, loading: enabled && res.loading };
}

/**
 * The lead pipelines (WS-CRM CRM-M4a). Every failure reads as "no lead
 * pipelines": the Lead statuses card then shows the one default list, as
 * before. A create (`api.createPipeline`) wakes this read through
 * `invalidate("crm:")`.
 */
export function useLeadPipelines(enabled: boolean): PipelinesState {
  const res = useCachedResource<DealPipeline[] | null>(
    enabled ? `${KEY_PIPELINES}:lead` : null,
    () => api.listLeadPipelines().catch(() => null),
  );
  return { pipelines: res.data ?? null, loading: enabled && res.loading };
}

/**
 * The owners the owner filter offers (CRM-X1). A failure reads as "no list":
 * the filter then offers Anyone and Me, and the list still loads.
 */
export function useOwners(enabled: boolean): CrmOwner[] | null {
  const res = useCachedResource<CrmOwner[] | null>(
    enabled ? OWNERS_KEY : null,
    () => api.listOwners().catch(() => null),
  );
  return res.data ?? null;
}

export type FieldDefsState = {
  defs: FieldDef[] | null;
  loading: boolean;
  /** Read the definitions again (CRX 9d: "Try again" of the Needs picker). */
  refresh: () => void;
  /** A read again runs over the answer on screen (a `null` after a failure too). */
  refreshing: boolean;
};

/**
 * The field definitions of one entity (CRM-Q4). Every failure reads as "no
 * definitions", and the record then shows the humanised keys, as before. A
 * record that fails to open because its labels failed is worse.
 */
export function useFieldDefs(entity: EntitySlug | null): FieldDefsState {
  const res = useCachedResource<FieldDef[] | null>(
    entity ? `crm:fields:${entity}` : null,
    () => api.listFields(entity!).catch(() => null),
  );
  return {
    defs: res.data ?? null,
    loading: entity !== null && res.loading,
    refresh: res.refresh,
    refreshing: entity !== null && res.refreshing,
  };
}

export type FieldLayoutState = {
  /**
   * `null` while unread, and when no read has given a layout. The caller then
   * draws the view of today. A failed re-read keeps the last good layout.
   */
  layout: FieldLayout | null;
  /** The message of the last failed read, or null. */
  error: string | null;
  loading: boolean;
  refresh: () => void;
};

/** The cache key of the layout of one entity. */
export function fieldLayoutKey(entity: EntitySlug): string {
  return `crm:field-layout:${entity}`;
}

/**
 * The layout read of one entity (CRM-C4p item 3).
 *
 * ⚠️ It THROWS on a failure, and it must not turn one into `null` (review
 * P2). `useCachedResource` keeps `prev.data` over a failed read, so a re-read
 * that fails in the middle of an edit keeps the good layout. A `null` from
 * here would be a good answer, and it would replace the layout.
 */
export function readFieldLayout(entity: EntitySlug): Promise<FieldLayout> {
  return api.getFieldLayout(entity);
}

/**
 * The one layout of an entity (CRM-C4a item 12), with `studio` and
 * `studio_admin`. C4b and C4c read it. `invalidateCrmMode` wakes it, as it
 * wakes every other CRM read.
 */
export function useFieldLayout(entity: EntitySlug | null): FieldLayoutState {
  const res = useCachedResource<FieldLayout>(
    entity ? fieldLayoutKey(entity) : null,
    () => readFieldLayout(entity!),
  );
  return {
    layout: res.data ?? null,
    error: res.error,
    loading: entity !== null && res.loading,
    refresh: res.refresh,
  };
}

const KEY_RECORD_COUNTS = "crm:record-counts";

export type RecordCountsState = {
  counts: RecordCounts | null;
  loading: boolean;
  refresh: () => void;
};

/**
 * The record counts of the setup hub (CRM-X0). Admin only. `invalidateCrmMode`
 * wakes it with every other CRM read, so a start over shows 0 at once.
 */
export function useRecordCounts(enabled: boolean): RecordCountsState {
  const res = useCachedResource<RecordCounts>(
    enabled ? KEY_RECORD_COUNTS : null,
    api.getRecordCounts,
  );
  return { counts: res.data ?? null, loading: enabled && res.loading, refresh: res.refresh };
}
