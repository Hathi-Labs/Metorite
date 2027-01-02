// ── The /crm client ───────────────────────────────────────────────────────
//
// Every request goes through the BFF at /api/crm/* — never at the gateway
// directly, which carries no session (workbench/AGENTS.md, "Identity").
//
// Errors keep their status. The CRM says a lot with its codes — 422 for a
// lost status with no reason or a status filter on an entity with no
// pipeline, 409 for a re-convert or a status still in use — and a client that
// flattened them all to "request failed" would leave the UI unable to explain
// a refusal, which is the difference between a rule and a bug.

import { invalidate } from "@/lib/dataCache";
import { dropCounts } from "@/lib/savedViews/counts";
import { VIEW_COUNT_PREFIX } from "./viewCountPrefix";
import { type ExportFormat, filenameFromDisposition, saveBlob, saveCsv } from "@/lib/export";
import { moveRequest, type DealMove, type MoveExtras } from "./board";
import { queryString, type ListQuery } from "./filters";
import type { MapAnswer, PlaceLookup } from "./map";
import type { PinPlace } from "./places";
import type { ConnectionInfo, CrmSettings, SyncStatus } from "./connect";
import type { FieldDef } from "./fields";
import { asFieldLayout, type FieldLayout } from "./fieldLayout";
import type {
  FieldMap,
  FieldRule,
  MappingPlan,
  PlanChange,
  PlanList,
} from "./fieldMap";
import type { CrmOwner } from "./filterBar";
import type { FunnelChoices, SavedFunnel } from "./savedFunnels";
import type { AggregateBody } from "./explore";
import type { SavedView, SavedViewBody, ViewEntity } from "./savedViews";
import type { SyncHealth, SyncHold } from "./syncHealth";
import type { SourceLabels } from "./views";
import type {
  OverlayPreview,
  SlotWord,
  SuggestionDone,
  SuggestionList,
} from "./suggestions";
import type {
  AcceptBestDone,
  AnswerDone,
  AnswerValue,
  CatalogueParts,
  QuestionsBody,
  SumCheck,
} from "./questions";
import type { BusinessRule, MyChoice, RuleScope, RulesBody } from "./rules";
import { CHANGE_PAGE_SIZE, type ChangeList, type ChangesOf } from "./changeHistory";
import type { PipelinePlan } from "./newPipeline";
import { funnelParams, type FunnelDropped, type FunnelQuery, type FunnelReportV2 } from "./funnel";
import type { CumulativeReport, FlowPick, FlowRecords, FlowReport } from "./flow";
import type { Journey, JourneyEntity } from "./journey";
import type { RecordTasksPage } from "./recordTasks";
import type { StageTimeBody, StageTimeQuery } from "./stageTime";
import {
  reportParams,
  type MonthsReport,
  type ReportDates,
  type ReportRecords,
  type SourcesReport,
  type Touch,
} from "./leadReports";
import type { RecordCounts, ResetThen } from "./setup";
import type { ResetResult } from "./startOver";
import type {
  Activity,
  Contact,
  ConvertResult,
  CrmDigest,
  Deal,
  DealContact,
  DealPipeline,
  EntitySlug,
  FunnelReport,
  Lead,
  ListResponse,
  LostReason,
  Organization,
  OwnerLeaderboard,
  Pipeline,
  LeadPipelineReport,
  PipelineReport,
  StageMetadataReport,
  Status,
  StatusKind,
  TimelineEntry,
  WinLossReport,
} from "./types";
import type { CrmModule, ModuleListResponse, ModuleRecordPage } from "./modules";

/**
 * What a refusal with no detail says (CRM-U17a). One sentence for every CRM
 * refusal that has nothing better, with no status code in it. Anything that
 * turns a failure into words reads it from here.
 */
export const TRY_AGAIN = "That did not work. Try again.";

export class CrmError extends Error {
  status: number;
  /**
   * The machine code of a refusal: a string `detail` (`sync_running`) or the
   * `code` of an object `detail` (`mirrored_record`, `mirror_mode_create`).
   */
  code?: string;
  /**
   * The custom field that a refusal names (CRM-C4p item 4): the `field` key
   * of an object `detail`. The C4a write path sends it with each refused
   * value, so a form can show the message beside that input.
   */
  field?: string;
  /**
   * The whole object `detail` of a refusal, or undefined (CRM-Z10b). The
   * switch reads the `modules` of a 409 `module_incomplete` from it. Each
   * other caller keeps reading `message`, `code` and `field`.
   */
  detail?: Record<string, unknown>;
  constructor(
    message: string,
    status: number,
    code?: string,
    field?: string,
    detail?: Record<string, unknown>
  ) {
    super(message);
    this.name = "CrmError";
    this.status = status;
    this.code = code;
    this.field = field;
    this.detail = detail;
  }
}

export { VIEW_COUNT_PREFIX } from "./viewCountPrefix";

/** The options of a list read. `signal` stops the fetch. */
export type ListReadOptions = { signal?: AbortSignal };

/**
 * The one way to call the gateway (CRM-C4p item 5). Each CRM route goes
 * through it, so a refusal keeps its status, its code and its field. A second
 * `fetch` path to `/api/crm` is a defect. The CSV and ZIP downloads below
 * are the exceptions, because their bodies are not JSON.
 */
export async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api/crm${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } finally {
    // Also on a refusal or a lost answer: the write can have landed.
    if ((init?.method ?? "GET") !== "GET" && !path.startsWith("/views")) {
      dropCounts(VIEW_COUNT_PREFIX);
    }
  }
  if (!res.ok) throw await refusalOf(res);
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

/** The one reading of a refused answer. `call` throws it. */
async function refusalOf(res: Response): Promise<CrmError> {
  const body = (await res.json().catch(() => ({}))) as {
    detail?: unknown;
    error?: string;
  };
  return new CrmError(
    detailOf(body) || TRY_AGAIN,
    res.status,
    codeOf(body),
    fieldOf(body),
    objectDetailOf(body)
  );
}

/**
 * FastAPI's `detail` is a string for our own HTTPExceptions and an array of
 * objects for a Pydantic validation failure. Rendering "[object Object]" at
 * the user is how a perfectly clear refusal becomes unreadable.
 */
function detailOf(body: { detail?: unknown; error?: string }): string {
  const { detail } = body;
  if (typeof detail === "string") return detail;
  // The write guard (CRM-Z6) answers `{code, source, message}`.
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const message = (detail as { message?: unknown }).message;
    if (typeof message === "string") return message;
  }
  if (Array.isArray(detail)) {
    return detail
      .map((item) =>
        typeof item === "object" && item && "msg" in item
          ? String((item as { msg: unknown }).msg)
          : String(item)
      )
      .join("; ");
  }
  return body.error ?? "";
}

function codeOf(body: { detail?: unknown }): string | undefined {
  const { detail } = body;
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const code = (detail as { code?: unknown }).code;
    if (typeof code === "string") return code;
  }
  return undefined;
}

/** An object `detail` as it came, or undefined (CRM-Z10b). */
function objectDetailOf(body: { detail?: unknown }): Record<string, unknown> | undefined {
  const { detail } = body;
  return detail && typeof detail === "object" && !Array.isArray(detail)
    ? (detail as Record<string, unknown>)
    : undefined;
}

/** The `field` of an object `detail`, or undefined (CRM-C4p item 4). */
function fieldOf(body: { detail?: unknown }): string | undefined {
  const { detail } = body;
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const field = (detail as { field?: unknown }).field;
    if (typeof field === "string" && field) return field;
  }
  return undefined;
}

// ── Records ───────────────────────────────────────────────────────────────

export function listRecords<T = Record<string, unknown>>(
  entity: EntitySlug,
  query: ListQuery = {},
  options: ListReadOptions = {},
): Promise<ListResponse<T>> {
  return call<ListResponse<T>>(`/${entity}${queryString(query)}`, { signal: options.signal });
}

export function getRecord<T>(entity: EntitySlug, id: string): Promise<T> {
  return call<T>(`/${entity}/${id}`);
}

export function createRecord<T>(
  entity: EntitySlug,
  body: Record<string, unknown>
): Promise<T> {
  return call<T>(`/${entity}`, { method: "POST", body: JSON.stringify(body) });
}

export function patchRecord<T>(
  entity: EntitySlug,
  id: string,
  body: Record<string, unknown>
): Promise<T> {
  return call<T>(`/${entity}/${id}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

/**
 * The place of one PIN code, for the autofill of the Place group (CRX 11a). A
 * PIN that the gateway does not know is a 422 `pin_unknown`, whose words name
 * the next step. `signal` stops a lookup that a newer PIN replaced (M17).
 */
export function lookupPin(pin: string, signal?: AbortSignal): Promise<{ place: PinPlace }> {
  return call<{ place: PinPlace }>(`/places/lookup?pin=${encodeURIComponent(pin)}`, { signal });
}

/**
 * The points of the Map layout (CRX 11d). `path` is `mapPath(...)`: the filters of the list and
 * the box of the view. `signal` stops a read that a move replaced.
 */
export function getMapPoints(path: string, signal?: AbortSignal): Promise<MapAnswer> {
  return call<MapAnswer>(path, { signal });
}

/** The cities that start with `q`, or the place of one PIN (`GET /crm/places/lookup`). */
export function lookupPlace(
  query: { pin?: string; q?: string; country?: string },
  signal?: AbortSignal,
): Promise<PlaceLookup> {
  const params = new URLSearchParams();
  if (query.pin) params.set("pin", query.pin);
  if (query.q) params.set("q", query.q);
  if (query.country) params.set("country", query.country);
  return call(`/places/lookup?${params.toString()}`, { signal });
}

export function deleteRecord(
  entity: EntitySlug,
  id: string
): Promise<{
  deleted: string;
  entity: string;
  cascaded: Record<string, number>;
  /** CRX 6d: the row of the Recycle bin, for the Undo. Absent when none was kept. */
  recycle_id?: string;
}> {
  return call(`/${entity}/${id}`, { method: "DELETE" });
}

// ── Explore (CRX 9a) ───────────────────────────────────────────────────────

/**
 * One aggregate read. `query` holds the parameters of `GET /crm/aggregate`, built
 * by `exploreQuery` (`lib/explore.ts`). `signal` stops a read that a newer choice
 * replaced.
 */
export function getAggregate(query: Record<string, string>, signal?: AbortSignal): Promise<AggregateBody> {
  return call<AggregateBody>(`/aggregate${reportParams(query)}`, { signal });
}

// ── Field definitions (CRM-Q4) ────────────────────────────────────────────

/** What each custom field of one entity means. Read only. */
export function listFields(entity: EntitySlug): Promise<FieldDef[]> {
  return call<FieldDef[]>(`/fields/${entity}`);
}

/**
 * The one layout of an entity (CRM-C4a item 12): the sections, the system
 * fields and the custom fields, in order, with `studio` and `studio_admin`.
 * A body that is not a layout throws, so the caller falls back.
 */
export async function getFieldLayout(entity: EntitySlug): Promise<FieldLayout> {
  return asFieldLayout(await call<unknown>(`/fields/${entity}?layout=1`));
}

// ── The owner filter (CRM-X1) ─────────────────────────────────────────────

/** Each active member, and each record owner who is not a member. */
export async function listOwners(): Promise<CrmOwner[]> {
  return (await call<{ owners: CrmOwner[] }>("/owners")).owners;
}

// ── The CSV export (WS-26i-export) ────────────────────────────────────────

/** What a download is called when the proxy dropped the server's header. */
export function exportFilename(entity: EntitySlug, format: ExportFormat = "csv"): string {
  return `crm-${entity}.${format}`;
}

/**
 * The current filter as a CSV, saved by the browser.
 *
 * ⚠️ Not `call()`: that parses every body as JSON, and this one is `text/csv`.
 * A refusal from the SAME endpoint is still JSON, though — the gateway answers
 * 422 naming the matched count when a filter is wider than the export cap
 * rather than handing back a partial file — so the error path reuses
 * `detailOf` and throws the same `CrmError` every other call does, and the
 * refusal lands in the store's one error banner.
 *
 * ⚠️ `blob()`, never `text()`: decoding to a string strips the UTF-8 BOM the
 * gateway emits so Excel reads non-ASCII names correctly, and the saved file
 * would then differ from the bytes the endpoint produced.
 */
export async function exportRecords(
  entity: EntitySlug,
  query: ListQuery,
  format: ExportFormat = "csv"
): Promise<void> {
  const res = await fetch(`/api/crm/export/${entity}.${format}${queryString(query)}`);
  if (!res.ok) {
    const body = (await res.json().catch(() => ({}))) as {
      detail?: unknown;
      error?: string;
    };
    throw new CrmError(detailOf(body) || `Export failed (${res.status})`, res.status);
  }
  saveCsv(
    await res.blob(),
    filenameFromDisposition(
      res.headers.get("content-disposition"),
      exportFilename(entity, format)
    )
  );
}

// ── The board ─────────────────────────────────────────────────────────────

export function getPipeline(
  owner?: string | null,
  pipelineId?: string | null,
  extra?: ListQuery,
): Promise<Pipeline> {
  const params = new URLSearchParams();
  if (owner) params.set("owner", owner);
  if (pipelineId) params.set("pipeline_id", pipelineId);
  // CRM-Q8: the board takes the same filters as the list.
  for (const [key, value] of Object.entries(extra ?? {})) {
    if (value !== undefined && value !== "") params.set(key, String(value));
  }
  const qs = params.toString();
  return call<Pipeline>(`/pipeline${qs ? `?${qs}` : ""}`);
}

/**
 * The deal pipelines (CRM-Q2). `null` when the gateway has no such route yet:
 * the CRM then has one implicit pipeline and shows no picker.
 */
export function listPipelines(): Promise<DealPipeline[] | null> {
  return orNullOn404(call<DealPipeline[]>("/pipelines"));
}

/**
 * The lead pipelines, each with its lead statuses in order (WS-CRM CRM-M4a).
 * Only a row that says `kind: "lead"` counts, so a gateway from before
 * CRM-M4a, which reads no `kind`, gives none and never its deal pipelines.
 */
export async function listLeadPipelines(): Promise<DealPipeline[] | null> {
  const rows = await orNullOn404(call<DealPipeline[]>("/pipelines?kind=lead"));
  return rows ? rows.filter((row) => row.kind === "lead") : null;
}

/**
 * What a new deal pipeline would hold, in order (WS-CRM CRM-M3a). It reads
 * only. The gateway answers each refusal of the create here too, so the
 * dialog shows it before the member presses Create. Admin only, and 404 for
 * an org off `CRM_PIPELINES_ORGS`.
 */
export function previewPipeline(body: Record<string, unknown>): Promise<PipelinePlan> {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(body)) {
    if (value === undefined || value === null) continue;
    // The stages go as one JSON value, the shape of the body of a create.
    query.set(key, typeof value === "string" ? value : JSON.stringify(value));
  }
  return call<PipelinePlan>(`/pipelines/preview?${query.toString()}`);
}

/**
 * Create a deal pipeline (WS-CRM CRM-M3a). Native mode only: Mirror mode is
 * 409. It wakes every CRM read, `usePipelines` too, so the Deals board shows
 * the pipeline switcher when the org has two pipelines.
 */
export function createPipeline(body: Record<string, unknown>): Promise<DealPipeline> {
  return writeAndWake(() =>
    call<DealPipeline>("/pipelines", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  );
}

/**
 * Set the deal pipeline that a lead pipeline feeds, or null for the default one
 * (WS-CRM CRM-M4b). Native mode and an admin only.
 */
export function setPipelineFeed(id: string, feeds: string | null): Promise<DealPipeline> {
  return writeAndWake(() =>
    call<DealPipeline>(`/pipelines/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify({ feeds_pipeline_id: feeds }),
    }),
  );
}

// The stages of one pipeline (CRM-M3c, task 2042). Native mode and an admin
// only. Each write wakes `usePipelines`, so the board and the card follow.

/** Put a stage in one pipeline: a `status_id`, or the `name` of a new stage. */
export function addPipelineStage(id: string, body: Record<string, unknown>): Promise<DealPipeline> {
  return writeAndWake(() =>
    call<DealPipeline>(`/pipelines/${encodeURIComponent(id)}/stages`, { method: "POST", body: JSON.stringify(body) }),
  );
}

/** Take a stage out of one pipeline. A stage that holds deals is a 409 with the count. */
export function removePipelineStage(id: string, statusId: string): Promise<DealPipeline> {
  return writeAndWake(() =>
    call<DealPipeline>(`/pipelines/${encodeURIComponent(id)}/stages/${encodeURIComponent(statusId)}`, {
      method: "DELETE",
    }),
  );
}

/** The win chance and the warning days of a stage in one pipeline. */
export function setPipelineStageValues(
  id: string,
  statusId: string,
  values: Record<string, number | null>,
): Promise<unknown> {
  return writeAndWake(() =>
    call(`/pipelines/${encodeURIComponent(id)}/stages/${encodeURIComponent(statusId)}`, {
      method: "PATCH",
      body: JSON.stringify(values),
    }),
  );
}

/** The column order of one pipeline. `seen` is the order the admin saw. */
export function orderPipelineStages(id: string, ids: string[], seen?: string[]): Promise<DealPipeline> {
  return writeAndWake(() =>
    call<DealPipeline>(`/pipelines/${encodeURIComponent(id)}/stages/order`, {
      method: "PUT",
      body: JSON.stringify({ ids, ...(seen ? { seen } : {}) }),
    }),
  );
}

/**
 * The one place a deal changes lane. `board.moveRequest` decides the shape and
 * this issues it — the drag and the status pill therefore send the same
 * request by construction rather than by two functions agreeing.
 */
export function moveDeal(
  move: DealMove,
  extras: MoveExtras = {}
): Promise<Deal> {
  const request = moveRequest(move, extras);
  return call<Deal>(request.path, {
    method: request.method,
    body: JSON.stringify(request.body),
  });
}

// ── Pipeline vocabulary ───────────────────────────────────────────────────

export function listStatuses(kind: "lead" | "deal"): Promise<Status[]> {
  return call<Status[]>(`/statuses/${kind}`);
}

export function listLostReasons(): Promise<LostReason[]> {
  return call<LostReason[]>("/lost-reasons");
}

// ── Pipeline settings (WS-26f f2) ─────────────────────────────────────────
//
// The settings grids drive the EXISTING admin API — `POST/PATCH/DELETE
// /crm/statuses/{kind}` and the lost-reason trio — with no addendum. A
// drag-reorder is N per-row PATCHes of `position` (lib/settings.ts::reorder
// decides which rows moved), because a bulk-reorder endpoint would be a
// second way to write the same column.

export function createStatus(
  kind: StatusKind,
  body: Record<string, unknown>
): Promise<Status> {
  return call<Status>(`/statuses/${kind}`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function patchStatus(
  kind: StatusKind,
  statusId: string,
  body: Record<string, unknown>
): Promise<Status> {
  return call<Status>(`/statuses/${kind}/${statusId}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export function deleteStatus(
  kind: StatusKind,
  statusId: string
): Promise<{ deleted: string; kind: string }> {
  return call(`/statuses/${kind}/${statusId}`, { method: "DELETE" });
}

/**
 * The lane order of one kind, in one transaction (WS-53 CRM-C3, §20.6 item 4).
 * `ids` is every id of the kind, in the new order. Mirror mode writes the
 * Metorite order (`ui_position`) and never Zoho. Native mode writes `position`.
 */
export function orderStatuses(kind: StatusKind, ids: string[]): Promise<Status[]> {
  return call<Status[]>(`/statuses/${kind}/order`, {
    method: "PUT",
    body: JSON.stringify({ ids }),
  });
}

/** "Reset order to Zoho" (CRM-C3, item 14): the Metorite order goes. Mirror only. */
export function resetStatusOrder(kind: StatusKind): Promise<Status[]> {
  return call<Status[]>(`/statuses/${kind}/order/reset`, { method: "POST" });
}

export function createLostReason(body: {
  label: string;
  position?: number;
}): Promise<LostReason> {
  return call<LostReason>("/lost-reasons", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function patchLostReason(
  reasonId: string,
  body: Record<string, unknown>
): Promise<LostReason> {
  return call<LostReason>(`/lost-reasons/${reasonId}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export function deleteLostReason(
  reasonId: string
): Promise<{ deleted: string }> {
  return call(`/lost-reasons/${reasonId}`, { method: "DELETE" });
}

/**
 * The WS-26f f1 pull — dry run unless `apply` is true.
 *
 * ⚠️ `?apply=true` is the registered owner gate (work_plan.md §6): it rewrites
 * the live pipeline. The button that reaches it therefore asks first, and the
 * dry-run report is what it asks WITH.
 */
export function importZohoStages(
  apply = false
): Promise<StageMetadataReport> {
  return call<StageMetadataReport>(
    `/import/zoho/stages${apply ? "?apply=true" : ""}`,
    { method: "POST" }
  );
}

// ── Reports (WS-26g) ──────────────────────────────────────────────────────
//
// Four reads, not one bundled payload. They answer four different questions
// off different tables, and bundling them would make the slowest one decide
// when any of them renders — plus a single failure would blank the whole tab
// instead of the block that could not be computed.
//
// All four are GET, take no parameters, and write nothing. The trailing window
// is the server's constant (`reports.WINDOW_DAYS`) and travels back on the
// payload so the surface can label the number it is showing rather than
// assuming one.

// The three deal reports take an optional deal pipeline (CRM-M3f). No id reads
// every pipeline, as before. Each one builds its query string as `getPipeline`
// does, so the chat-parity reader can follow the path.

export function getPipelineReport(pipelineId?: string | null): Promise<PipelineReport> {
  const params = new URLSearchParams();
  if (pipelineId) params.set("pipeline_id", pipelineId);
  const qs = params.toString();
  return call<PipelineReport>(`/reports/pipeline${qs ? `?${qs}` : ""}`);
}

export function getFunnelReport(pipelineId?: string | null): Promise<FunnelReport> {
  const params = new URLSearchParams();
  if (pipelineId) params.set("pipeline_id", pipelineId);
  const qs = params.toString();
  return call<FunnelReport>(`/reports/funnel${qs ? `?${qs}` : ""}`);
}

// ── The funnel of drop-offs (CRX 4d, task 6059) ───────────────────────────
// `GET /crm/reports/funnel/v2` and its `/dropped`. Behind `CRM_FUNNEL_ORGS`.

export function getFunnelV2(query: FunnelQuery, signal?: AbortSignal): Promise<FunnelReportV2> {
  return call<FunnelReportV2>(`/reports/funnel/v2?${funnelParams(query)}`, { signal });
}

export function getFunnelDropped(
  query: FunnelQuery,
  step: string,
  page = 1,
  signal?: AbortSignal,
): Promise<FunnelDropped> {
  return call<FunnelDropped>(
    `/reports/funnel/v2/dropped?${funnelParams(query, { step, page })}`,
    { signal },
  );
}

// ── The flow chart and the cumulative flow (CRX 5c, task 6113) ────────────
// `GET /crm/reports/flow`, `/crm/reports/cumulative` and their `/records`. Behind `CRM_FLOW_ORGS`.

export function getFlow(query: FunnelQuery, signal?: AbortSignal): Promise<FlowReport> {
  return call<FlowReport>(`/reports/flow?${funnelParams(query)}`, { signal });
}

export function getCumulative(query: FunnelQuery, signal?: AbortSignal): Promise<CumulativeReport> {
  return call<CumulativeReport>(`/reports/cumulative?${funnelParams(query)}`, { signal });
}

/** The records of one band (`start`, `end`), or of one cell (`stage`, and `on` with no "on" for "no date"). */
export function getFlowRecords(query: FunnelQuery, pick: FlowPick, page = 1, signal?: AbortSignal): Promise<FlowRecords> {
  const path = pick.chart === "flow" ? "flow" : "cumulative";
  return call<FlowRecords>(`/reports/${path}/records?${funnelParams(query, { ...pick.ask, page })}`, { signal });
}

// ── "Leads by month" and "Which source pays" (CRX 5d, task 6126) ──────────
// `GET /crm/reports/cohorts` and `/sources`, each with its `/records`. Behind
// `CRM_COHORTS_ORGS`.

export function getLeadsByMonth(dates: ReportDates): Promise<MonthsReport> {
  return call<MonthsReport>(`/reports/cohorts${reportParams(dates)}`);
}

export function getLeadsByMonthRecords(
  asked: ReportDates & { month: string; what: string; page: number },
): Promise<ReportRecords> {
  return call<ReportRecords>(`/reports/cohorts/records${reportParams(asked)}`);
}

export function getSources(asked: ReportDates & { touch: Touch }): Promise<SourcesReport> {
  return call<SourcesReport>(`/reports/sources${reportParams(asked)}`);
}

export function getSourceRecords(
  asked: ReportDates & { touch: Touch; source: string; what: string; page: number },
): Promise<ReportRecords> {
  return call<ReportRecords>(`/reports/sources/records${reportParams(asked)}`);
}

/** The journey of one lead or deal (CRX 5a, task 6105). Behind `CRM_JOURNEY_STRIP_ORGS`. */
export function getJourney(entity: JourneyEntity, id: string): Promise<Journey> {
  return call<Journey>(`/${entity}/${encodeURIComponent(id)}/journey`);
}

/** The tasks that name one record (CRX 8a, task 6141). Behind `CRM_TASK_LINKS_ORGS`. */
export function getRecordTasks(entity: EntitySlug, id: string): Promise<RecordTasksPage> {
  return call<RecordTasksPage>(`/${entity}/${encodeURIComponent(id)}/tasks`);
}

/** The time in each stage, from recorded stays (CRX 5b, task 6112). Behind `CRM_STAGE_TIME_ORGS`. */
export function getStageTime(query: StageTimeQuery): Promise<StageTimeBody> {
  const params = new URLSearchParams({ entity: query.entity });
  if (query.pipeline) params.set("pipeline_id", query.pipeline);
  return call<StageTimeBody>(`/aggregate/stage-dwell?${params.toString()}`);
}

export function getWinLossReport(pipelineId?: string | null): Promise<WinLossReport> {
  const params = new URLSearchParams();
  if (pipelineId) params.set("pipeline_id", pipelineId);
  const qs = params.toString();
  return call<WinLossReport>(`/reports/win-loss${qs ? `?${qs}` : ""}`);
}

/** The leads and conversions of each lead pipeline (CRM-M3f). */
export function getLeadPipelineReport(): Promise<LeadPipelineReport> {
  return call<LeadPipelineReport>("/reports/lead-pipelines");
}

export function getOwnerLeaderboard(): Promise<OwnerLeaderboard> {
  return call<OwnerLeaderboard>("/reports/owners");
}

/**
 * The newest weekly digests of the org (WS-53 CRM-Q28). Read only. An org
 * with no digest gets an empty list, which the Reports tab draws as nothing.
 */
export async function listDigests(limit = 4): Promise<CrmDigest[]> {
  const res = await call<{ digests: CrmDigest[] }>(`/digests?limit=${limit}`);
  return res?.digests ?? [];
}

/**
 * One page of the Change history of the CRM set-up, newest first (WS-CRM
 * CRM-M1). Read only. The chat reads the same route (`crm_change_history`).
 * `of` is one thing only, such as one web form (task 5671).
 */
export function listChanges(page = 1, of?: ChangesOf): Promise<ChangeList> {
  const one = of ? `&area=${encodeURIComponent(of.area)}&entity=${encodeURIComponent(of.entity)}` : "";
  return call<ChangeList>(`/change-history?page=${page}&page_size=${CHANGE_PAGE_SIZE}${one}`);
}

// ── The generic Zoho modules (WS-53 CRM-Q6b) ──────────────────────────────

/** The mirrored generic modules, in the profile order. Empty in Native mode. */
export function listModules(): Promise<CrmModule[]> {
  return call<CrmModule[]>("/modules");
}

/**
 * One page of a module's records. The module name goes into the path encoded,
 * and the gateway checks it against the profile before it reads a record.
 */
export function listModuleRecords(
  module: string,
  query: ListQuery = {},
  options: ListReadOptions = {},
): Promise<ModuleListResponse> {
  return call<ModuleListResponse>(
    `/modules/${encodeURIComponent(module)}/records${queryString(query)}`,
    { signal: options.signal },
  );
}

/** One generic record, with its field definitions and its lookup links. */
export function getModuleRecord(module: string, id: string): Promise<ModuleRecordPage> {
  return call<ModuleRecordPage>(
    `/modules/${encodeURIComponent(module)}/records/${encodeURIComponent(id)}`,
  );
}

/**
 * CRX-1b: make a module of the company (a CRM admin). The answer is the module,
 * with its stages. A refusal is a `CrmError` whose `field` is `name`, `stages`
 * or the label of a field. The write wakes the rail.
 */
export function createModule(body: {
  name: string;
  stages: string[];
  fields: { label: string; type: string }[];
}): Promise<CrmModule & { stages: string[]; field_defs: unknown[] }> {
  return writeAndWake(() =>
    call<CrmModule & { stages: string[]; field_defs: unknown[] }>("/modules", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  );
}

/**
 * CRX-1b: add one record to a module of the company. The body holds `name`,
 * `owner_email` and `fields` (the stage, the contact and the fields of your own).
 */
export function createModuleRecord(
  module: string,
  body: Record<string, unknown>,
): Promise<ModuleRecordPage> {
  return writeAndWake(() =>
    call<ModuleRecordPage>(`/modules/${encodeURIComponent(module)}/records`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  );
}

/**
 * Edit one generic record (CRM-Z10d). Native mode only: Mirror mode answers
 * 409 `mirrored_record`. The body holds `name`, `owner_email` and `fields`,
 * and names only the keys that change. A refusal is a `CrmError` with the
 * `code` and the `field` of the 422.
 */
export function patchModuleRecord(
  module: string,
  id: string,
  body: Record<string, unknown>,
): Promise<ModuleRecordPage> {
  return call<ModuleRecordPage>(
    `/modules/${encodeURIComponent(module)}/records/${encodeURIComponent(id)}`,
    { method: "PATCH", body: JSON.stringify(body) },
  );
}

/**
 * The activities of one module record, newest first (CRM-Q23a). Read only:
 * no route writes an activity on a module record. An unknown module or
 * record is a 404.
 */
export function getModuleTimeline(
  module: string,
  id: string,
  limit = 100,
): Promise<{ entries: TimelineEntry[] }> {
  return call<{ entries: TimelineEntry[] }>(
    `/modules/${encodeURIComponent(module)}/records/${encodeURIComponent(id)}/timeline?limit=${limit}`,
  );
}

// ── Mode, connection and sync (WS-53 CRM-U5, CRM-Z7) ───────────────────────
//
// A 404 from the three reads below means the Zoho mirror is dark for this
// deployment (`CRM_MIRROR` off). It is an answer, not a failure: each read
// then returns `null` and the mirror UI stays hidden.

async function orNullOn404<T>(work: Promise<T>): Promise<T | null> {
  try {
    return await work;
  } catch (err) {
    if (err instanceof CrmError && err.status === 404) return null;
    throw err;
  }
}

export function getConnection(): Promise<ConnectionInfo | null> {
  return orNullOn404(call<ConnectionInfo>("/connection"));
}

export function getSyncStatus(): Promise<SyncStatus | null> {
  return orNullOn404(call<SyncStatus>("/sync/status"));
}

/** Admin only (CRM-Q9). The sync health card reads it. A 404 means the mirror is off. */
export function getSyncHealth(): Promise<SyncHealth | null> {
  return orNullOn404(call<SyncHealth>("/sync/health"));
}

/** Admin only. A member gets 403, which the caller treats as "unknown". */
export function getCrmSettings(): Promise<CrmSettings> {
  return call<CrmSettings>("/settings");
}

/** The body of `GET /crm/mode`. */
export type CrmModeBody = {
  mode: string | null;
  labels?: SourceLabels | null;
  /** CRM-Q20-2: by core slot, the Zoho module that plays it. */
  overlays?: Partial<Record<SlotWord, string>> | null;
  /**
   * CRM-Q17b: by API slug, whether the org holds a record of each core
   * entity, and whether Zoho turned it off. Read it through `coreStatesOf`.
   */
  entities?: unknown;
  /**
   * CRM-Z10b: true when a Native CRM came from Zoho through the switch. Only
   * then does the cutover card read the status of the switch.
   */
  cutover_done?: boolean;
  /**
   * CRM-M3a: true when `CRM_PIPELINES_ORGS` lets an admin of this Native CRM
   * create a pipeline. Each other CRM leaves it out.
   */
  pipeline_create?: boolean;
  /** CRM-M3c: true when `CRM_STAGE_EDIT_ORGS` opens the stages of each pipeline. */
  stage_edit?: boolean;
  /**
   * CRM-FORMS-UI (task 4934): true when `CRM_FORMS_ORGS` lets this Native org
   * use the Forms section. Each other CRM leaves it out.
   */
  forms?: boolean;
  /** WF-4 (task 5900): true when `CRM_FORM_LANDING_ORGS` lets this org make a landing page of a form. */
  form_landing?: boolean;
  /** CRX 2b (task 6056): true when `CRM_VALUE_GROUPS_ORGS` lets this org group its lead sources. */
  value_groups?: boolean;
  /** WF-3a (task 6089): true when `CRM_FORM_STUDIO_ORGS` lets this org use the start box and the four steps. */
  form_studio?: boolean;
  /** UX-1b2 (task 5568): true when `CRM_FORM_RETRY_ORGS` holds this org. The form editor shows its banners. */
  form_retry?: boolean;
  /** WF-3c (task 6092): true when `CRM_FORM_DRAFT_ORGS` holds this org. A live form then keeps its changes until Update. */
  form_draft?: boolean;
  /** WF-3d (task 6093): true when `CRM_FORM_KIT_ORGS` holds this org. The editor then offers choose many, a rating and "show only if". */
  form_kit?: boolean;
  /**
   * CRX-1b (task 2734): true when `CRM_MODULES_ORGS` lets this Native org make
   * modules of its own. Each other CRM leaves it out.
   */
  modules?: boolean;
  /**
   * CRX 4c (task 6059): true when `CRM_FUNNEL_ORGS` lets this Native org use the
   * funnel of drop-offs. Each other CRM leaves it out.
   */
  funnel?: boolean;
  /** CRX 5e: true when `CRM_SAVED_FUNNELS_ORGS` lets this Native org save a funnel and pin it. */
  saved_funnels?: boolean;
  /** CRX 9a: true when `CRM_EXPLORE_ORGS` gives this Native org the Explore screen under Reports. */
  explore?: boolean;
  /**
   * CRX 6a (task 2735): true when `CRM_IMPORT_ORGS` lets an admin of this Native
   * CRM import a file. Each other CRM leaves it out.
   */
  imports?: boolean;
  /**
   * CRX 6c (task 6130): true when `CRM_BULK_EDIT_ORGS` lets an admin of this
   * Native CRM change many records at once. Each other CRM leaves it out.
   */
  bulk?: boolean;
  /**
   * CRX 6e (task 6132): true when `CRM_TAGS_ORGS` lets the members of this Native
   * CRM tag records. Each other CRM leaves it out.
   */
  tags?: boolean;
  /**
   * CRX 10c (task 6190): true when `CRM_LEAD_POINTS_ORGS` lets this Native CRM sort
   * leads by "Best first". Each other CRM leaves it out.
   */
  lead_points?: boolean;
  /**
   * CRX 10f-1 (task 6199): true when `CRM_PRICES_ORGS` and `CRM_PRODUCTS_ORGS` let
   * the members of this Native CRM read and change prices. Each other CRM leaves it out.
   */
  prices?: boolean;
  /** MAP-10 (task 7112): true when `COMPANY_MAP_ORGS` shows the "Sales map". A Mirror CRM leaves it out. */
  company_map?: boolean;
  /**
   * CRX 10g-2 (task 7295): true when `CRM_QUOTES_ORGS`, `CRM_PRICES_ORGS` and
   * `CRM_PRODUCTS_ORGS` let the members of this Native CRM make quotes on a deal.
   * Each other CRM leaves it out.
   */
  quotes?: boolean;
  /** CRX 10j-5 (task 7565): a Mirror CRM on the quotes flag. An admin can still delete the quote templates of before. */
  quotes_kept?: boolean;
  /**
   * CRX 6d (task 6114): true when `CRM_RECYCLE_BIN_ORGS` gives this Native CRM a
   * Recycle bin. Each other CRM leaves it out.
   */
  recycle?: boolean;
  /** CRX 6b (task 6131): true when `CRM_MERGE_ORGS` lets an admin merge two records. */
  merge?: boolean;
  /**
   * CRX 9c (task 6151): true when `CRM_TARGETS_ORGS` gives this Native CRM the
   * targets. Each other CRM leaves it out.
   */
  targets?: boolean;
  /**
   * CRX 10b (task 6195): true when `CRM_LEAD_ASSIGN_ORGS` lets an admin of this Native
   * CRM set the rules that give a new lead its owner. Each other CRM leaves it out.
   */
  lead_assign?: boolean;
  /**
   * CRX 8a (task 6141): true when `CRM_TASK_LINKS_ORGS` lets a task name a record of
   * this CRM. Each other CRM leaves it out.
   */
  task_links?: boolean;
  /**
   * CRX 5c (task 6113): true when `CRM_FLOW_ORGS` gives this Native org the flow
   * charts under the funnel. Each other CRM leaves it out.
   */
  flow?: boolean;
  /**
   * CRX 5d (task 6126): true when `CRM_COHORTS_ORGS` gives this Native org "Leads by
   * month" and "Which source pays". Each other CRM leaves it out.
   */
  cohorts?: boolean;
  /**
   * CRX 5a (task 6105): true when `CRM_JOURNEY_STRIP_ORGS` gives this Native org the
   * journey strip of a record. Each other CRM leaves it out.
   */
  journey?: boolean;
  /**
   * CRX 5b (task 6112): true when `CRM_STAGE_TIME_ORGS` gives this Native org the
   * time-in-stage card. Each other CRM leaves it out.
   */
  stage_time?: boolean;
  /**
   * CRX 9d (task 6150): true when `CRM_STAGE_RULES_ORGS` gives this Native org the
   * rules of a stage on the screen: the Needs picker of a deal stage and a lead
   * status, and the move dialog that asks for each missing value. Each other CRM
   * leaves it out.
   */
  stage_rules?: boolean;
  /**
   * CRX 11a (task 6240): `true` when `CRM_PLACES_ORGS` gives this Native CRM a
   * place on each lead, contact and company. Each other CRM leaves it out.
   */
  places?: boolean;
  /**
   * CRX 11d (task 6243): `true` when `CRM_MAP_ORGS` gives this Native CRM the Map layout of the
   * four lists. It needs `places` too. Each other CRM leaves it out.
   */
  map?: boolean;
  /**
   * CRM-SET SET-2 (task 6265): `true` when `CRM_SETUP_CHAT_ORGS` lets this Native
   * CRM be set up in a chat with Mira. Each other CRM leaves it out.
   */
  setup_chat?: boolean;
};

/**
 * `GET /crm/mode`, for each member the access rule admits. In Mirror mode,
 * for an org on `CRM_FILL_RANK_ORGS`, it also holds the source's names of the
 * core entities (CRM-Q17a-1 item 6). In Native mode it holds the names that
 * an admin stored (CRM-Z10g). Each other body has no `labels` key.
 * CRM-Q20-2: with an approved role, `overlays` names the module of each slot.
 */
export function getCrmMode(): Promise<CrmModeBody> {
  return call<CrmModeBody>("/mode");
}

/**
 * Admin only, Native mode only (CRM-Z10g). The map replaces the stored names,
 * and a type that is left out takes the default name again. Mirror mode is a
 * 409. The write wakes every CRM read, so the rail and the headings follow.
 */
export function saveRecordNames(labels: SourceLabels): Promise<{ labels: SourceLabels }> {
  return writeAndWake(() =>
    call<{ labels: SourceLabels }>("/settings/labels", {
      method: "PUT",
      body: JSON.stringify({ labels }),
    }),
  );
}

/** Admin only. Choose who may open the CRM (CRM-T5). Each group is `group:<slug>`. */
export function saveAccess(body: {
  access: "admins" | "everyone" | "groups";
  access_groups: string[];
}): Promise<CrmSettings> {
  return call<CrmSettings>("/settings", { method: "PATCH", body: JSON.stringify(body) });
}

/** The organization's groups, for the access control. An empty list when unreadable. */
export async function listGroups(): Promise<Array<{ slug: string; display_name?: string }>> {
  try {
    const res = await fetch("/api/admin/groups", { cache: "no-store" });
    if (!res.ok) return [];
    const rows: unknown = await res.json();
    return Array.isArray(rows) ? (rows as Array<{ slug: string; display_name?: string }>) : [];
  } catch {
    return [];
  }
}

export function chooseNativeMode(): Promise<CrmSettings> {
  return call<CrmSettings>("/settings", {
    method: "PATCH",
    body: JSON.stringify({ mode: "native" }),
  });
}

export function startZohoConnect(): Promise<{ url: string }> {
  return call<{ url: string }>("/connection/zoho/start", { method: "POST" });
}

export function disconnectCrm(): Promise<ConnectionInfo> {
  return call<ConnectionInfo>("/connection/disconnect", { method: "POST" });
}

/**
 * Start a sync. With `only` (CRM-Q16), the run reads that one count key on
 * its own, also when it is held. Without it, the call sends no body, as before.
 */
export function syncZohoNow(opts: { only?: string } = {}): Promise<{ started: boolean }> {
  const init: RequestInit = { method: "POST" };
  if (opts.only) init.body = JSON.stringify({ only: opts.only });
  return call<{ started: boolean }>("/sync/zoho", init);
}

/**
 * Admin only (CRM-Q16). `sync: false` holds a count key and `sync: true`
 * releases it. The key can be `module:<ApiName>`, so it is encoded.
 */
export function setModuleSync(
  key: string,
  sync: boolean
): Promise<{ holds: Record<string, SyncHold> }> {
  return call<{ holds: Record<string, SyncHold> }>(
    `/sync/modules/${encodeURIComponent(key)}`,
    { method: "PUT", body: JSON.stringify({ sync }) }
  );
}

// ── Timeline ──────────────────────────────────────────────────────────────

export function getTimeline(
  entity: EntitySlug,
  id: string,
  limit = 100
): Promise<{ entries: TimelineEntry[] }> {
  return call(`/${entity}/${id}/timeline?limit=${limit}`);
}

export function logActivity(
  entity: EntitySlug,
  id: string,
  body: {
    type: "note" | "call" | "meeting" | "task";
    subject?: string;
    body?: string;
    due_at?: string;
  }
): Promise<Activity> {
  return call<Activity>(`/${entity}/${id}/activities`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function completeTask(
  activityId: string,
  completed: boolean
): Promise<Activity> {
  return call<Activity>(`/activities/${activityId}`, {
    method: "PATCH",
    body: JSON.stringify({
      completed_at: completed ? new Date().toISOString() : null,
    }),
  });
}

// ── Deal contacts (WS-26c's API addendum) ─────────────────────────────────

export function listDealContacts(
  dealId: string
): Promise<{ rows: DealContact[] }> {
  return call(`/deals/${dealId}/contacts`);
}

export function addDealContact(
  dealId: string,
  body: { contact_id: string; role?: string; is_primary?: boolean }
): Promise<DealContact> {
  return call<DealContact>(`/deals/${dealId}/contacts`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function removeDealContact(
  dealId: string,
  contactId: string
): Promise<{ deleted: string; was_primary: boolean }> {
  return call(`/deals/${dealId}/contacts/${contactId}`, { method: "DELETE" });
}

// ── Conversion ────────────────────────────────────────────────────────────

export function convertLead(
  leadId: string,
  body: Record<string, unknown>
): Promise<ConvertResult> {
  return call<ConvertResult>(`/leads/${leadId}/convert`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export type { Contact, Deal, Lead, Organization };

// ── The Field map (WS-53 CRM-Q7a) ─────────────────────────────────────────

/** Admin only, Mirror mode only. The fields that go to custom, the rules and the targets. */
export function getFieldMap(entity: EntitySlug): Promise<FieldMap> {
  return call<FieldMap>(`/field-rules?entity=${encodeURIComponent(entity)}`);
}

/**
 * Admin only. Pick a target by hand: the rule is approved at once. A rule the
 * server refuses is a 422 with a sentence, and a column that another approved
 * rule fills is a 409 (`rule_taken`).
 */
export function createFieldRule(body: {
  entity: EntitySlug;
  field_api_name: string;
  target_column: string;
}): Promise<FieldRule> {
  return call<FieldRule>("/field-rules", { method: "POST", body: JSON.stringify(body) });
}

/** Admin only. Approve or reject one rule. The next sync applies it. */
export function decideFieldRule(
  id: string,
  status: "approved" | "rejected",
): Promise<FieldRule> {
  return call<FieldRule>(`/field-rules/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify({ status }),
  });
}

// ── The plan of the Field map (WS-53 CRM-Q18-2) ───────────────────────────
//
// Admin only, Mirror mode only. The routes are CRM-Q18-1's. A 409 keeps its
// code: `plan_moved` (the map changed after the draft) and `plan_busy` (a
// clash with the sync, and a retry is safe). `lib/fieldMap.ts` holds the types
// and `runPlanWrite`, which acts on both codes.

/** The versions, newest first, with the count of their rules and no rules. */
export function listMappingPlans(): Promise<PlanList> {
  return call<PlanList>("/mapping/plans");
}

/** One version with its rules. It reads only. */
export function getMappingPlan(version: number): Promise<MappingPlan> {
  return call<MappingPlan>(`/mapping/plans/${encodeURIComponent(String(version))}`);
}

/** A draft: the version in use with the changes. It changes no live rule. */
export function draftMappingPlan(changes: PlanChange[]): Promise<MappingPlan> {
  return call<MappingPlan>("/mapping/plans", {
    method: "POST",
    body: JSON.stringify({ changes }),
  });
}

/** Approve a draft. The next sync applies it. */
export function approveMappingPlan(version: number): Promise<MappingPlan> {
  return call<MappingPlan>(`/mapping/plans/${encodeURIComponent(String(version))}/approve`, {
    method: "POST",
  });
}

/** Approve a new version with the content of an earlier one ("Go back"). */
export function restoreMappingPlan(version: number): Promise<MappingPlan> {
  return call<MappingPlan>(`/mapping/plans/${encodeURIComponent(String(version))}/restore`, {
    method: "POST",
  });
}

// ── The suggestions of the mapping (WS-53 CRM-Q20-2) ──────────────────────
//
// Admin only, Mirror mode only. `lib/suggestions.ts` holds the types and the
// words. Each write is for one slot, and a 409 keeps its code.

/** The open suggestions, and the slots that a module plays now. It reads only. */
export function listSuggestions(): Promise<SuggestionList> {
  return call<SuggestionList>("/mapping/suggestions");
}

/** The records of the module of one suggestion, as the slot reads them. It writes nothing. */
export async function previewSuggestion(version: number, slot: SlotWord): Promise<OverlayPreview> {
  const body = await call<{ overlay: OverlayPreview }>("/mapping/preview", {
    method: "POST",
    body: JSON.stringify({ version, slot }),
  });
  return body.overlay;
}

/** The module of the suggestion plays the slot. */
export function approveSuggestion(slot: SlotWord, version: number): Promise<SuggestionDone> {
  return call<SuggestionDone>(`/mapping/suggestions/${slot}/approve`, {
    method: "POST",
    body: JSON.stringify({ version }),
  });
}

/** The slot shows its own list again. */
export function undoSuggestion(slot: SlotWord): Promise<SuggestionDone> {
  return call<SuggestionDone>(`/mapping/suggestions/${slot}/undo`, { method: "POST" });
}

/** Do not offer the module for the slot again, until Zoho changes. */
export function dismissSuggestion(slot: SlotWord, version: number): Promise<SuggestionDone> {
  return call<SuggestionDone>(`/mapping/suggestions/${slot}/dismiss`, {
    method: "POST",
    body: JSON.stringify({ version }),
  });
}

// ── The open questions (WS-53 CRM-Q32-3) ──────────────────────────────────
//
// Admin only, Mirror mode only, and dark behind `CRM_QUESTIONS_ORGS`: an org
// outside it gets 404 `questions_off`. `lib/questions.ts` holds the types and
// the words. Each write calls `invalidate("crm:")` on each answer, also a
// refusal, so every CRM read wakes: the questions, the rail count, the
// catalogue and Sync health (rule 2 of `workbench/AGENTS.md`, the CRM row).

/** Each write wakes every CRM read, whatever the answer was. */
async function writeAndWake<T>(run: () => Promise<T>): Promise<T> {
  try {
    return await run();
  } finally {
    invalidate("crm:");
  }
}

/** The open questions, by impact. `all` adds each part in use, for "Your answers". */
export function listQuestions(opts: { all?: boolean; limit?: number } = {}): Promise<QuestionsBody> {
  const query = new URLSearchParams();
  if (opts.all) query.set("all", "1");
  if (opts.limit !== undefined) query.set("limit", String(opts.limit));
  const qs = query.toString();
  return call<QuestionsBody>(`/questions${qs ? `?${qs}` : ""}`);
}

/**
 * Answer one question. `null` is "None of these", and `"@auto"` on a
 * `stage_value` is its Undo. The `amount` of a module also takes a list of
 * 2 to 5 field keys, a sum (CRM-Q32-9). `version` is the plan that the card
 * read, so a plan that moved gives 409 `plan_moved`.
 */
export function answerQuestion(
  id: string,
  value: AnswerValue,
  version?: number | null,
): Promise<AnswerDone> {
  const body: { value: AnswerValue; version?: number } = { value };
  if (typeof version === "number") body.version = version;
  return writeAndWake(() =>
    call<AnswerDone>(`/questions/${encodeURIComponent(id)}/answer`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  );
}

/** "Not relevant": the question does not come back until the Zoho schema changes. */
export function dismissQuestion(id: string): Promise<{ id: string; dismissed: boolean }> {
  return writeAndWake(() =>
    call<{ id: string; dismissed: boolean }>(`/questions/${encodeURIComponent(id)}/dismiss`, {
      method: "POST",
    }),
  );
}

/**
 * The Undo of "Not relevant" and of "None of these" on a slot: the question
 * opens again. A 404 `not_dismissed` says that no dismissal exists.
 */
export function undismissQuestion(id: string): Promise<{ id: string; dismissed: boolean }> {
  return writeAndWake(() =>
    call<{ id: string; dismissed: boolean }>(`/questions/${encodeURIComponent(id)}/dismiss`, {
      method: "DELETE",
    }),
  );
}

/**
 * Accept Jev's best guesses. A dry run writes nothing and wakes nothing. A
 * real run writes ONE plan version, and its Undo puts back each part.
 */
export function acceptBest(
  ids: readonly string[],
  dryRun: boolean,
  version?: number | null,
): Promise<AcceptBestDone> {
  const body: { ids: string[]; dry_run: boolean; version?: number } = { ids: [...ids], dry_run: dryRun };
  if (typeof version === "number") body.version = version;
  const run = () =>
    call<AcceptBestDone>("/questions/accept-best", { method: "POST", body: JSON.stringify(body) });
  return dryRun ? run() : writeAndWake(run);
}

/**
 * A correction of the catalogue (CRM-Q31-4). Each part takes a field, a
 * purpose word, `null` ("None"), or `"@auto"` (the choice of Metorite).
 * `amount` also takes a list of 2 to 5 field keys, a sum (CRM-Q32-9).
 */
export function putCatalogue(
  module: string,
  parts: CatalogueParts,
): Promise<{ module: string; version: number | null }> {
  return writeAndWake(() =>
    call<{ module: string; version: number | null }>(`/catalogue/${encodeURIComponent(module)}`, {
      method: "PUT",
      body: JSON.stringify(parts),
    }),
  );
}

/**
 * The check of a ticked set of fields for a sum (CRM-Q32-9): the coverage
 * line, and a warning for a pair that holds the same value. A read, so it
 * writes nothing and wakes nothing. 422 `bad_answer` for a set that is not
 * 2 to 5 currency fields of the module.
 */
export function sumCheck(id: string, keys: readonly string[]): Promise<SumCheck> {
  const query = new URLSearchParams({ fields: keys.join(",") });
  return call<SumCheck>(`/questions/${encodeURIComponent(id)}/sum-check?${query.toString()}`);
}

// ── The business rules, and a member's own choices (WS-53 CRM-Q33) ────────
//
// Each member with CRM access in Mirror mode, and dark behind
// `CRM_ANSWER_FIRST_ORGS`: an org outside it gets 404 `rules_off`. Each
// write wakes every CRM read.

/** The org's rules and the caller's own. */
export function listRules(): Promise<RulesBody> {
  return call<RulesBody>("/rules");
}

/** Add a rule. `org` needs a CRM admin, else 403 `rule_admin_only`. */
export function addRule(body: string, scope: RuleScope): Promise<BusinessRule> {
  return writeAndWake(() =>
    call<BusinessRule>("/rules", { method: "POST", body: JSON.stringify({ body, scope }) }),
  );
}

/** Change the words of a rule. Its slug stays. */
export function changeRule(id: string, body: string): Promise<BusinessRule> {
  return writeAndWake(() =>
    call<BusinessRule>(`/rules/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify({ body }),
    }),
  );
}

export function removeRule(id: string): Promise<{ id: string; removed: boolean }> {
  return writeAndWake(() =>
    call<{ id: string; removed: boolean }>(`/rules/${encodeURIComponent(id)}`, { method: "DELETE" }),
  );
}

/** The caller's own choices in the chat that wait for a CRM admin. */
export function listMyChoices(): Promise<{ choices: MyChoice[] }> {
  return call<{ choices: MyChoice[] }>("/questions/mine");
}

/** Clear the caller's own choice of one question. The org's answer does not change. */
export function clearMyChoice(id: string): Promise<{ id: string; cleared: boolean }> {
  return writeAndWake(() =>
    call<{ id: string; cleared: boolean }>(`/questions/${encodeURIComponent(id)}/mine`, {
      method: "DELETE",
    }),
  );
}

// ── The setup hub and the start over (WS-53 CRM-X0) ───────────────────────

/** Admin only. The records of the org, by entity. */
export function getRecordCounts(): Promise<RecordCounts> {
  return call<RecordCounts>("/settings/counts");
}

/**
 * Admin only. Remove every record and set the mode from `then`. A wrong
 * `confirm` is a 422 with a sentence. `then = "mirror"` gives the consent URL.
 */
export function resetCrm(body: { confirm: string; then: ResetThen }): Promise<ResetResult> {
  return call<ResetResult>("/reset", { method: "POST", body: JSON.stringify(body) });
}

/** The ZIP of every record, through the proxy. The server names the file. */
export const ALL_RECORDS_ZIP = "/api/crm/export/all.zip";

/**
 * Get the whole ZIP, then save it (review P2). A refusal or a proxy error is
 * a `CrmError` with the server's words, and nothing is saved, so a JSON body
 * never lands on disk as `crm-export.zip`. It resolves only after the save.
 */
export async function downloadAllRecords(
  deps: { fetch: typeof fetch; save: (body: Blob, filename: string) => void } = {
    fetch: (input, init) => fetch(input, init),
    save: saveBlob,
  },
): Promise<void> {
  const res = await deps.fetch(ALL_RECORDS_ZIP, { cache: "no-store" });
  const type = res.headers.get("content-type") ?? "";
  if (!res.ok || !type.includes("application/zip")) {
    const body = (await res.json().catch(() => ({}))) as { detail?: unknown; error?: string };
    throw new CrmError(detailOf(body) || `The copy did not download (${res.status}).`, res.status);
  }
  const blob = await res.blob();
  deps.save(blob, filenameFromDisposition(res.headers.get("content-disposition"), "crm-export.zip"));
}

/**
 * Make a file with a POST, and save it (CRX 10g-3). A refusal keeps its status and its code, as in
 * `call`. *may* says at the answer if the file still belongs to this page.
 */
export async function downloadFile(path: string, body: string, type: string, fallback: string, may: () => boolean): Promise<void> {
  const res = await fetch(`/api/crm${path}`, { method: "POST", cache: "no-store", headers: { "Content-Type": "application/json" }, body });
  if (!res.ok) throw await refusalOf(res);
  if (!(res.headers.get("content-type") ?? "").includes(type)) throw new TypeError(`the answer is not ${type}`);
  const file = await res.blob();
  if (may()) saveBlob(file, filenameFromDisposition(res.headers.get("content-disposition"), fallback));
}

// ── Saved views (CRM-Q8) ──────────────────────────────────────────────────

export function listViews(entity: ViewEntity): Promise<SavedView[]> {
  return call<SavedView[]>(`/views?entity=${encodeURIComponent(entity)}`);
}

export function createView(body: SavedViewBody): Promise<SavedView> {
  return call<SavedView>("/views", { method: "POST", body: JSON.stringify(body) });
}

export function patchView(id: string, body: Partial<SavedViewBody>): Promise<SavedView> {
  return call<SavedView>(`/views/${id}`, { method: "PATCH", body: JSON.stringify(body) });
}

// The saved funnels (CRX 5e): a view of the entity `funnel`. Behind `CRM_SAVED_FUNNELS_ORGS`.

/** With `pinned`, the ones on this member's CRM Home only. */
export function listFunnels(pinned = false): Promise<SavedFunnel[]> {
  return call<SavedFunnel[]>(`/views?entity=funnel${pinned ? "&pinned=true" : ""}`);
}

export function createFunnel(name: string, shared: boolean, filters: FunnelChoices): Promise<SavedFunnel> {
  return call<SavedFunnel>("/views", {
    method: "POST",
    body: JSON.stringify({ entity: "funnel", name, shared, filters }),
  });
}

export function patchFunnel(
  id: string,
  body: { name?: string; shared?: boolean; filters?: FunnelChoices },
): Promise<SavedFunnel> {
  return call<SavedFunnel>(`/views/${id}`, { method: "PATCH", body: JSON.stringify(body) });
}

/** Put a saved funnel on this member's CRM Home. */
export function pinFunnel(id: string): Promise<SavedFunnel> {
  return call<SavedFunnel>(`/views/${id}/pin`, { method: "PUT" });
}

export function unpinFunnel(id: string): Promise<SavedFunnel> {
  return call<SavedFunnel>(`/views/${id}/pin`, { method: "DELETE" });
}

export function deleteView(id: string): Promise<{ deleted: string }> {
  return call<{ deleted: string }>(`/views/${id}`, { method: "DELETE" });
}
