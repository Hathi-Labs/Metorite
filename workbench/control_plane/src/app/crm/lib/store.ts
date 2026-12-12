"use client";

// ── The CRM's client store ────────────────────────────────────────────────
//
// zustand, like the tasks and email apps. Deliberately thin: the view state
// lives in the URL (urlState.ts) and the board's geometry is pure
// (board.ts) — what is left here is the server data, the in-flight flags, and
// the one refusal banner.
//
// Rule this store keeps: a refusal must SURFACE and the list must re-read
// (workbench/AGENTS.md — "a control that silently no-ops reads as broken, and
// a stale row after a 409 reads as success"). So every write path sets
// `error` on failure and re-fetches on every response, refusals included.

import type { ExportFormat } from "@/lib/export";
import { create } from "zustand";
import * as api from "./api";
import { CrmError, TRY_AGAIN } from "./api";
import {
  applyLeadMove,
  applyMove,
  toBoardLanes,
  toLeadLanes,
  type BoardLane,
  type DealMove,
  type LeadLane,
} from "./board";
import { recountAfterListRead } from "@/lib/savedViews/counts";
import { MIRROR_REFUSALS } from "./connect";
import { VIEW_COUNT_PREFIX } from "./viewCountPrefix";
import { NO_RELATED, RELATED_PAGE, type RelatedLists } from "./related";
import {
  LIST_PAGE_SIZE,
  MAX_PAGE_SIZE,
  appendLaneRows,
  appendPage,
  boardSearchQuery,
  exportQuery,
  extraQuery,
  listQuery,
  queryString,
} from "./filters";
import type { NewPipelineDraft, PipelineKind } from "./newPipeline";
import type { SettingsDraft, VocabularyState } from "./settings";

/** The New pipeline dialog of CRM settings (CRM-M3a), and its kind (CRM-M4a). */
export type NewPipelineState = {
  open: boolean;
  draft: NewPipelineDraft | null;
  /** `lead` for a lead pipeline. Absent or `deal`: a deal pipeline. */
  kind?: PipelineKind;
};
import { cardSortQuery, type CardSort } from "./nextActivity";
import {
  applyPatches,
  orderWithNewStage,
  reorderFailureMessage,
  type PositionPatch,
} from "./settings";
import { isBoardView, isEntity, type CrmView } from "./urlState";
import type {
  Contact,
  CrmReports,
  Deal,
  DealContact,
  DealPipeline,
  EntitySlug,
  Lead,
  LostReason,
  Organization,
  StageMetadataReport,
  Status,
  StatusKind,
  TimelineEntry,
} from "./types";
import { keepTouch } from "./touch";
import type { ConvertResult } from "./types";

type Rows = Record<string, unknown>[];

/** The record whose related lists were asked for last. */
let latestRelated = "";
// The record the card asked for last. With a docked card the member can click
// A and then B, and A's slow answer must not draw over B: an edit would then go
// to the record on screen, not the one in the URL (ORC-1).
let latestRecord = "";

/** How many saves of each record began. A re-read that began before the newest save is old. */
const saveCount = new Map<string, number>();
const savesOf = (key: string) => saveCount.get(key) ?? 0;

/** The name of a record, when the store holds it: the open one, or a row of the list. */
function recordName(state: { record: Record<string, unknown> | null; rows: Rows }, entity: string, id: string): string | null {
  const read = (row: Record<string, unknown> | null | undefined) => {
    if (!row) return null;
    for (const k of ["name", "lead_name", "full_name", "title"]) {
      if (typeof row[k] === "string" && row[k]) return row[k] as string;
    }
    return null;
  };
  if (state.record && sameId(state.record.id, id)) return read(state.record);
  return read(Array.isArray(state.rows) ? state.rows.find((r) => sameId(r.id, id)) : null);
}

/**
 * The one guard of a late answer (CRM record race, task 6070). A write or a
 * re-read that finishes after the member moved to another record must not
 * touch the record on screen. Each such step asks this first. Only
 * `loadRecord` changes `latestRecord`, and only a move of the member calls it.
 */
function isCurrentRecord(entity: string, id: string): boolean {
  return latestRecord === recordKey(entity, id);
}

/** One form of a record id: an address in capitals or with no dashes names the same record. */
export function sameId(a: unknown, b: unknown): boolean {
  const form = (v: unknown) => String(v ?? "").toLowerCase().replace(/-/g, "");
  return form(a) !== "" && form(a) === form(b);
}

export function recordKey(entity: string, id: string): string {
  return `${entity}:${String(id).toLowerCase().replace(/-/g, "")}`;
}

/**
 * The list read asked for last (CRM-X1). `loadList` counts up, and an answer
 * for an older count is dropped, so a slow page of an old view never lands
 * on the new one. The same latest-wins rule as `latestRelated`.
 */
let latestList = 0;
/** The newest read of the Reports tab. An older answer is dropped (CRM-M3f, M17). */
let latestReports = 0;

/** One list view as a key: the entity and its request, page included. */
function listKey(entity: EntitySlug, view: CrmView): string {
  return `${entity}${queryString(listQuery(entity, view))}`;
}

/** The number of the last board read. A slower, older read never wins. */
let latestBoard = 0;

/** The deals board's query: its filters, the search and the card sort. */
function boardQuery(view: CrmView & { cardSort?: CardSort }) {
  return {
    ...extraQuery("deals", view),
    ...boardSearchQuery(view),
    ...cardSortQuery(view.cardSort),
  };
}

/**
 * One page of one Leads lane. `listQuery` is the list's own builder, so the
 * board and the export send the same `q`, owner, filters and Converted flag.
 */
function leadLaneQuery(view: CrmView, statusId: string, page: number) {
  return { ...listQuery("leads", view, page, LEAD_LANE_PAGE), status_id: statusId };
}
const LEAD_LANE_PAGE = 50;

/**
 * What makes two Deals board reads the same view: the owner, the pipeline,
 * the filters, the search and the card sort. A re-read of the same view that
 * fails keeps the lanes on screen (CRM-U15).
 */
function boardKey(view: (CrmView & { cardSort?: CardSort }) | null): string | null {
  if (!view || view.tab !== "deals" || view.layout !== "board") return null;
  return JSON.stringify([view.owner ?? null, view.pipelineId ?? null, boardQuery(view)]);
}

type CrmState = {
  lanes: BoardLane[];
  /** The Leads board: one lane per Lead Status (CRM-Q3). */
  leadLanes: LeadLane[];
  related: RelatedLists;
  rows: Rows;
  total: number;
  /** CRX 10c: the cap of "Best first", when it bit. */
  rankedCap: number | null;
  /** The last page of the list on screen (CRM-X1). `loadList` sets it to 1. */
  page: number;
  /** True while "Load more" reads the next page. The rows stay on screen. */
  loadingMore: boolean;
  /**
   * The last read came back full, so another page can exist (CRM-X1 review).
   * A short or empty page ends the list, even when `rows.length < total`:
   * a sync can move a row between two reads, and `appendPage` drops it.
   */
  hasMore: boolean;
  dealStatuses: Status[];
  leadStatuses: Status[];
  lostReasons: LostReason[];
  /**
   * CRM-U17a: whether the vocabulary above has been read. The three lists
   * start empty, and an empty list before the first read is not an empty
   * answer. "failed" keeps the reason in `vocabularyError`.
   */
  vocabularyState: VocabularyState;
  vocabularyError: string | null;
  /** Loaded lazily for the convert modal's match resolution. */
  contacts: Contact[];
  organizations: Organization[];
  record: Record<string, unknown> | null;
  /** The read of the open record failed. The card says so, with a Retry. */
  recordFailed: boolean;
  timeline: TimelineEntry[];
  dealContacts: DealContact[];
  /** The four WS-26g report blocks, or null before the tab has been opened. */
  reports: CrmReports | null;
  /** The deal pipeline that `reports` reads, or null for every pipeline (CRM-M3f). A re-read after a write keeps it. */
  reportsPipeline: string | null;
  /** The last failed read of the Reports tab: its pipeline and its HTTP status. Null after a good read. */
  reportsFailure: { pipelineId: string | null; status: number | null } | null;
  loading: boolean;
  saving: boolean;
  error: string | null;
  /**
   * CRM-C4b: the last refusal of `createRecord` or `patchRecord`, with the
   * field that it names. A form stays open after a refusal, and it shows the
   * message beside that field. `null` at the start of each of the two writes.
   */
  refusal: CrmRefusal | null;
  /**
   * The words of the last refused `patchRecord`, kept WITH the key of its
   * record (`recordKey`). The card of that record draws them, and no other card
   * does. The page banner does not show them, so they are not said twice. The
   * next good save of that record clears them.
   */
  recordRefusal: { key: string; text: string } | null;
  /** Dismiss the words of `recordRefusal`. */
  dismissRecordRefusal: () => void;
  /**
   * CRM-C1: the unsaved edits of the settings rows, by row key. A section
   * change unmounts the rows, and this keeps the edits (`draftOf`).
   */
  settingsDrafts: Record<string, SettingsDraft>;
  /** Keep a draft, or drop it with `null`. */
  setSettingsDraft: (key: string, draft: SettingsDraft | null) => void;
  /**
   * WS-CRM CRM-M3a: the New pipeline dialog, open or shut, and its draft. In
   * the store, because the page mounts another tree at the phone width, and
   * the dialog must stay open with what the member typed. CRM-M4a: `kind`
   * says which pipeline the one dialog makes. Absent: a deal pipeline.
   */
  newPipeline: NewPipelineState;
  setNewPipeline: (next: Partial<NewPipelineState>) => void;
  /**
   * The view the visible collection was loaded for.
   *
   * Kept so a write can re-read WHAT IS ON SCREEN without every caller
   * threading the view back in. A created record that is invisible until
   * somebody hits refresh, or a renamed one whose row still shows the old
   * name, is the same lie as a stale row after a 409 — the store's rule at
   * the top of this file is one rule, and it applies to the successes too.
   */
  lastView: CrmView | null;

  setError: (message: string | null) => void;
  /** Re-read whichever collection is showing (board or list). */
  refreshCollection: () => Promise<void>;
  loadVocabulary: () => Promise<void>;
  /** `cardSort` orders the cards of each deal lane (CRM-X3). */
  loadBoard: (view: CrmView & { cardSort?: CardSort }) => Promise<void>;
  loadLeadBoard: (view: CrmView) => Promise<void>;
  /** The next page of one Leads lane (CRM-UX-1). */
  loadLeadLaneMore: (statusId: string) => Promise<void>;
  /**
   * A lead dropped on a Lead Status lane. `move.dealId` holds the lead id.
   * Null when the move saved, else the refusal (CRX 9d: the move dialog
   * stays open with it).
   */
  moveLead: (move: DealMove, extra?: Record<string, unknown>) => Promise<MoveRefusal | null>;
  /** WS-26g — the reports tab's read. All four blocks, in one pass. */
  /** `pipelineId` narrows the forecast, funnel and win/loss to one deal pipeline (CRM-M3f). */
  loadReports: (view: CrmView, pipelineId?: string | null, pick?: boolean) => Promise<void>;
  /**
   * Page 1 of a view. With `keepDepth`, and the same view as on screen, it
   * re-reads as many rows as the member loaded, up to `MAX_PAGE_SIZE`, so a
   * write does not take the member back to the top (CRM-X1 review).
   */
  loadList: (entity: EntitySlug, view: CrmView, keepDepth?: boolean) => Promise<void>;
  /** CRM-X1: the next page of the list on screen, added under its rows. */
  loadMore: () => Promise<void>;
  /**
   * The next page of ONE deal lane, added under its cards ("Show more"). The
   * board's filters, search and card sort ride along. The lane totals stay.
   */
  loadLaneMore: (statusId: string) => Promise<void>;
  /** The lane whose next page is being read, or null. */
  moreLane: string | null;
  /**
   * WS-26i-export — the visible list, as a CSV.
   *
   * A read, so it does not touch `saving`; but it DOES surface its refusal
   * through the same banner every write uses, because the useful answer here
   * is a refusal: the gateway answers 422 naming the matched count when the
   * filter is wider than the export cap, and a download button that silently
   * did nothing would read as broken.
   */
  exportList: (entity: EntitySlug, view: CrmView, format?: ExportFormat) => Promise<void>;
  loadRecord: (entity: EntitySlug, id: string) => Promise<void>;
  /**
   * Re-read the record on screen after a write, with no blank in between, so
   * the page stays mounted. It does nothing when the sheet names another
   * record by now (`isCurrentRecord`).
   */
  refreshRecord: (entity: EntitySlug, id: string) => Promise<void>;
  loadRelated: (entity: EntitySlug, id: string) => Promise<void>;
  loadDirectories: () => Promise<void>;
  /** Null when the move saved, else the refusal (CRX 9d, as `moveLead`). */
  moveDeal: (move: DealMove, extra?: Record<string, unknown>) => Promise<MoveRefusal | null>;
  patchRecord: (
    entity: EntitySlug,
    id: string,
    body: Record<string, unknown>
  ) => Promise<boolean>;
  createRecord: (
    entity: EntitySlug,
    body: Record<string, unknown>
  ) => Promise<string | null>;
  logActivity: (
    entity: EntitySlug,
    id: string,
    body: Parameters<typeof api.logActivity>[2]
  ) => Promise<void>;
  toggleTask: (
    activityId: string,
    completed: boolean,
    entity: EntitySlug,
    id: string
  ) => Promise<void>;
  /** The conversion, or null on a refusal. CRM-C6a reads its `skipped`. */
  convertLead: (
    leadId: string,
    body: Record<string, unknown>
  ) => Promise<ConvertResult | null>;
  setPrimaryContact: (dealId: string, contactId: string) => Promise<void>;
  /** CRM-U16: attach a contact to a deal (not primary unless it is the first). */
  attachContact: (dealId: string, contactId: string) => Promise<void>;
  detachContact: (dealId: string, contactId: string) => Promise<void>;

  // ── Pipeline settings (WS-26f f2) ───────────────────────────────────────
  //
  // The settings tab's collection IS the vocabulary, so `loadVocabulary()` is
  // its re-read — and the store's one rule applies here identically: every
  // write re-reads on EVERY response, refusals included. A lane that stays on
  // screen after a 409 ("this status still holds 4 deals") reads as deleted.
  saveStatus: (
    kind: StatusKind,
    statusId: string | null,
    body: Record<string, unknown>
  ) => Promise<boolean>;
  removeStatus: (kind: StatusKind, statusId: string) => Promise<boolean>;
  reorderStatuses: (
    kind: StatusKind,
    patches: PositionPatch[]
  ) => Promise<void>;
  /**
   * CRM-U17b-2b: one write of a settings control, then the re-read. It throws
   * on a failed write, and the SaveMark of the control shows the reason. A
   * failed write sets no page banner, even when the re-read fails too.
   */
  settingsWrite: (work: () => Promise<unknown>) => Promise<void>;
  /**
   * CRM-U11, Native mode: "Add stage". One create, then one order call that
   * puts the stage before the first won or lost stage (D137 rule 4). The id
   * of the new stage, or null when the create failed. When only the order
   * failed, the stage stays at the end and the error says so.
   */
  addStageBeforeClosed: (kind: StatusKind, body: Record<string, unknown>) => Promise<string | null>;
  /**
   * WS-CRM CRM-M3a: create a deal pipeline. Null when it is made, else the
   * words of the refusal. The dialog shows them, so the page banner does not.
   * The stages re-read, because a create can make new ones, and
   * `usePipelines` wakes through the api call.
   */
  createPipeline: (body: Record<string, unknown>) => Promise<string | null>;
  /** CRM-M4b: the deal pipeline that a lead pipeline feeds. Null: the default one. */
  setPipelineFeed: (id: string, feeds: string | null) => Promise<void>;
  saveLostReason: (
    reasonId: string | null,
    body: Record<string, unknown>
  ) => Promise<boolean>;
  removeLostReason: (reasonId: string) => Promise<boolean>;
  /** `apply` is the owner gate — see api.importZohoStages. */
  pullZohoStages: (apply: boolean) => Promise<StageMetadataReport | null>;
};

/**
 * Where a mirror-guard refusal goes (WS-53 CRM-Z7). The page registers a
 * toast here. With no sink the refusal reads in the banner, as every other
 * refusal does.
 */
let refusalSink: ((text: string) => void) | null = null;
export function setRefusalSink(sink: ((text: string) => void) | null): void {
  refusalSink = sink;
}

/**
 * The words for a failure, or `null` when the toast said them already.
 * A 409 `mirrored_record` is a rule of the mirror and not a fault, so it
 * leaves no red banner behind.
 */
function message(err: unknown): string | null {
  if (err instanceof CrmError) {
    if (refusalSink && err.code && MIRROR_REFUSALS.has(err.code)) {
      refusalSink(err.message);
      return null;
    }
    return err.message;
  }
  return err instanceof Error ? err.message : String(err);
}

/**
 * A refused move of a card (CRX 9d). `message` is the words of the gateway, or
 * null when the toast said them already. `detail` is the object `detail` of the
 * refusal: the move dialog reads `stage_needs_fields` from it.
 */
export type MoveRefusal = { message: string | null; detail?: Record<string, unknown> };

function moveRefusal(err: unknown): MoveRefusal {
  return { message: message(err), detail: err instanceof CrmError ? err.detail : undefined };
}

/**
 * A refused create or edit (CRM-C4b, the 422 rule). `field` is the key that
 * `detail.field` names, or null. A form shows the message beside that field,
 * or at its top when the field is null or not in the form.
 */
export type CrmRefusal = {
  message: string;
  field: string | null;
  /**
   * CRX 9d: the object `detail` of a move that a stage refused
   * (`stage_needs_fields`). The move dialog of the record page reads its
   * fields. Each other refusal has no `detail`, as before.
   */
  detail?: Record<string, unknown>;
};

/** The refusal of a create or an edit, or null when the toast said it already. */
function refusalOf(err: unknown, text: string | null): CrmRefusal | null {
  if (text === null) return null;
  if (!(err instanceof CrmError)) return { message: text, field: null };
  const needs = err.detail?.code === "stage_needs_fields" ? { detail: err.detail } : {};
  return { message: text, field: err.field ?? null, ...needs };
}

export const useCrmStore = create<CrmState>((set, get) => ({
  lanes: [],
  leadLanes: [],
  related: NO_RELATED,
  rows: [],
  total: 0,
  rankedCap: null,
  page: 1,
  loadingMore: false,
  moreLane: null,
  hasMore: false,
  dealStatuses: [],
  leadStatuses: [],
  lostReasons: [],
  vocabularyState: "loading",
  vocabularyError: null,
  contacts: [],
  organizations: [],
  record: null,
  recordFailed: false,
  timeline: [],
  dealContacts: [],
  reports: null,
  reportsPipeline: null,
  reportsFailure: null,
  loading: false,
  saving: false,
  error: null,
  refusal: null,
  recordRefusal: null,
  dismissRecordRefusal: () => set({ recordRefusal: null }),
  lastView: null,
  settingsDrafts: {},
  newPipeline: { open: false, draft: null },

  setError: (error) => set({ error }),
  setNewPipeline: (next) => set((state) => ({ newPipeline: { ...state.newPipeline, ...next } })),
  setSettingsDraft: (key, draft) =>
    set((state) => {
      const next = { ...state.settingsDrafts };
      if (draft) next[key] = draft;
      else delete next[key];
      return { settingsDrafts: next };
    }),

  async refreshCollection() {
    const view = get().lastView;
    if (!view) return;
    if (isBoardView(view)) {
      if (view.tab === "leads") await get().loadLeadBoard(view);
      else await get().loadBoard(view);
    }
    // The reports tab has no writes of its own, but the record sheet opens
    // OVER it (`?tab=reports&deal=<id>`) and moving a deal from there changes
    // every number behind the sheet. The store's one rule — a write re-reads
    // what is on screen — does not stop applying because the surface is a
    // chart.
    else if (view.tab === "reports") await get().loadReports(view, get().reportsPipeline);
    // `settings` is a tab with no collection behind it — its own writes
    // re-read the vocabulary directly. Falling through to `loadList` would
    // request `/crm/settings`.
    else if (isEntity(view.tab)) await get().loadList(view.tab, view, true);
  },

  async loadVocabulary() {
    // A re-read after a write keeps "loaded": the rows stay on screen.
    if (get().vocabularyState !== "loaded") set({ vocabularyState: "loading", vocabularyError: null });
    try {
      const [dealStatuses, leadStatuses, lostReasons] = await Promise.all([
        api.listStatuses("deal"),
        api.listStatuses("lead"),
        api.listLostReasons(),
      ]);
      set({ dealStatuses, leadStatuses, lostReasons, vocabularyState: "loaded", vocabularyError: null });
    } catch (err) {
      set({ error: message(err), vocabularyState: "failed", vocabularyError: message(err) });
    }
  },

  async loadBoard(view) {
    // `lastView` keeps `cardSort` too, so a re-read after a write keeps the
    // member's lane order (CRM-X3).
    const mine = ++latestBoard;
    const sameView = boardKey(get().lastView) === boardKey(view);
    set({ loading: true, lastView: view });
    try {
      const extra = boardQuery(view);
      const pipeline =
        Object.keys(extra).length > 0
          ? await api.getPipeline(view.owner, view.pipelineId, extra)
          : await api.getPipeline(view.owner, view.pipelineId);
      if (mine !== latestBoard) return;
      set({ lanes: toBoardLanes(pipeline), error: null });
    } catch (err) {
      if (mine !== latestBoard) return;
      // CRM-U15: a failed read of ANOTHER view clears the old lanes, because they
      // would be wrong under the banner. A failed re-read of the same view keeps them.
      set(sameView ? { error: message(err) } : { lanes: [], error: message(err) });
    } finally {
      if (mine === latestBoard) {
        set({ loading: false });
        // CRM-UI-3: the chips count again after each read of the board.
        recountAfterListRead(VIEW_COUNT_PREFIX);
      }
    }
  },

  async loadLaneMore(statusId) {
    const { lastView: view, lanes, moreLane } = get();
    if (view?.tab === "leads") return get().loadLeadLaneMore(statusId);
    const lane = lanes.find((l) => l.status.id === statusId);
    if (!view || !lane || moreLane || lane.rows.length >= lane.count) return;
    const asked = latestBoard;
    set({ moreLane: statusId });
    try {
      const page = await api.getPipeline(view.owner, view.pipelineId, {
        ...boardQuery(view),
        lane_status_id: statusId,
        lane_offset: lane.rows.length,
      });
      // A reload of the board, or a newer view, ended this read.
      if (asked !== latestBoard) return;
      const next = page.lanes.find((l) => l.status.id === statusId)?.rows ?? [];
      set({
        lanes: get().lanes.map((l) => (l.status.id === statusId ? appendLaneRows(l, next) : l)),
        error: null,
      });
    } catch (err) {
      if (asked === latestBoard) set({ error: message(err) });
    } finally {
      set({ moreLane: null });
    }
  },

  async loadLeadLaneMore(statusId) {
    const { lastView: view, leadLanes, moreLane } = get();
    const lane = leadLanes.find((l) => l.status.id === statusId);
    if (!view || !lane || moreLane || lane.rows.length >= lane.count) return;
    const asked = latestBoard;
    set({ moreLane: statusId });
    try {
      const page = Math.floor(lane.rows.length / LEAD_LANE_PAGE) + 1;
      const res = await api.listRecords<Lead>("leads", leadLaneQuery(view, statusId, page));
      if (asked !== latestBoard || get().lastView !== view) return;
      set({
        leadLanes: get().leadLanes.map((l) =>
          l.status.id === statusId ? appendLaneRows(l, res.rows) : l,
        ),
        error: null,
      });
    } catch (err) {
      if (asked === latestBoard) set({ error: message(err) });
    } finally {
      set({ moreLane: null });
    }
  },

  async loadLeadBoard(view) {
    // As `loadBoard`: an old answer never replaces a newer pick (CRM-M4b).
    const mine = ++latestBoard;
    set({ loading: true, lastView: view });
    try {
      // The statuses come from the vocabulary when it is loaded, and from the
      // gateway when it is not. One page of leads for each status: the lane
      // count is the status total, as on the deals board.
      const statuses =
        get().leadStatuses.length > 0 ? get().leadStatuses : await api.listStatuses("lead");
      const pages = await Promise.all(
        statuses.map((status) =>
          api.listRecords<Lead>("leads", leadLaneQuery(view, status.id, 1)),
        ),
      );
      const byStatus: Record<string, { rows: Lead[]; total: number }> = {};
      statuses.forEach((status, i) => {
        byStatus[status.id] = pages[i];
      });
      if (mine !== latestBoard) return;
      set({ leadLanes: toLeadLanes(statuses, byStatus), error: null });
    } catch (err) {
      if (mine !== latestBoard) return;
      set({ error: message(err), leadLanes: [] });
    } finally {
      if (mine === latestBoard) {
        set({ loading: false });
        // CRM-UI-3: one round for the board, after the read of each lane.
        recountAfterListRead(VIEW_COUNT_PREFIX);
      }
    }
  },

  async moveLead(move, extra = {}) {
    // Optimistic, like the deals board. A refusal puts the card back.
    const previous = get().leadLanes;
    set({ leadLanes: applyLeadMove(previous, move), saving: true, error: null });
    try {
      await api.patchRecord("leads", move.dealId, { status_id: move.toStatusId, ...extra });
      await get().refreshCollection();
      return null;
    } catch (err) {
      set({ leadLanes: previous, error: message(err) });
      return moveRefusal(err);
    } finally {
      set({ saving: false });
    }
  },

  async loadReports(view, pipelineId = null, pick = false) {
    // `lastView` like every other loader: `refreshCollection()` reads it to
    // decide what is on screen, and a tab that does not record itself there
    // is one a write silently fails to refresh.
    const asked = ++latestReports;
    // A new pipeline choice re-reads the three deal reports only. The owners
    // and the lead list read every pipeline, so the answer on screen stands.
    // Only a pick in the picker keeps the owners and the lead list on screen:
    // they read every pipeline, so the pick cannot change them. Any other read
    // (a return to the tab, a Refresh, a write elsewhere) reads all of them.
    const kept = pick && get().reports && get().reportsPipeline !== pipelineId ? get().reports : null;
    set({ loading: true, lastView: view, reportsPipeline: pipelineId, reportsFailure: null });
    try {
      // All four together: they are four independent GETs and the tab shows
      // them on one screen, so serialising them would make the page assemble
      // itself in front of the reader. `Promise.all` also means a single
      // refusal surfaces once, with its own status, rather than four times.
      const [pipeline, funnel, winLoss, owners, leadPipelines] = await Promise.all([
        api.getPipelineReport(pipelineId),
        api.getFunnelReport(pipelineId),
        api.getWinLossReport(pipelineId),
        kept ? Promise.resolve(kept.owners) : api.getOwnerLeaderboard(),
        // The small lead list is a bonus read: a failure leaves it out and
        // blanks nothing else (CRM-M3f).
        kept ? Promise.resolve(kept.leadPipelines ?? null) : api.getLeadPipelineReport().catch(() => null),
      ]);
      // A quick second choice in the picker wins: the older answer is dropped.
      if (asked !== latestReports) return;
      set({ reports: { pipeline, funnel, winLoss, owners, leadPipelines }, error: null });
    } catch (err) {
      if (asked !== latestReports) return;
      // The stale payload is dropped rather than left on screen: a report that
      // keeps rendering last week's numbers under a failed refresh is the same
      // lie as a stale row after a 409, and it is worse here because nothing
      // about a chart says how old it is.
      set({
        error: message(err),
        reports: null,
        reportsFailure: { pipelineId, status: err instanceof CrmError ? err.status : null },
      });
    } finally {
      if (asked === latestReports) set({ loading: false });
    }
  },

  async loadList(entity, view, keepDepth = false) {
    // A new view starts again at page 1 (CRM-X1). The same view after a
    // write keeps the rows the member loaded, up to the largest page.
    const asked = ++latestList;
    const shown = get();
    const same =
      keepDepth &&
      shown.lastView !== null &&
      isEntity(shown.lastView.tab) &&
      listKey(shown.lastView.tab, shown.lastView) === listKey(entity, view);
    const size = same
      ? Math.min(shown.page * LIST_PAGE_SIZE, MAX_PAGE_SIZE)
      : LIST_PAGE_SIZE;
    set({ loading: true, lastView: view, loadingMore: false });
    if (!same) set({ page: 1 });
    try {
      const page = await api.listRecords(entity, listQuery(entity, view, 1, size));
      if (asked !== latestList) return;
      set({
        rows: page.rows,
        total: page.total,
        rankedCap: page.ranked_cap ?? null,
        // The next "Load more" asks for the page after these rows.
        page: Math.max(1, Math.floor(size / LIST_PAGE_SIZE)),
        hasMore: page.rows.length >= size,
        error: null,
      });
    } catch (err) {
      if (asked !== latestList) return;
      set({ error: message(err), rows: [], total: 0, page: 1, hasMore: false });
    } finally {
      if (asked === latestList) {
        set({ loading: false });
        // CRM-UI-3: the chips count again after each read of the list.
        recountAfterListRead(VIEW_COUNT_PREFIX);
      }
    }
  },

  async loadMore() {
    const { lastView: view, page, loadingMore, hasMore } = get();
    if (!view || loadingMore || !hasMore || !isEntity(view.tab) || isBoardView(view)) return;
    const entity = view.tab;
    const asked = latestList;
    set({ loadingMore: true });
    try {
      // The same `listQuery` as page 1, so the next page is of the same view.
      const next = await api.listRecords(entity, listQuery(entity, view, page + 1));
      if (asked !== latestList) return;
      set({
        rows: appendPage(get().rows, next.rows),
        total: next.total,
        page: page + 1,
        // A short page, or an empty one, is the end of the list.
        hasMore: next.rows.length >= LIST_PAGE_SIZE,
      });
    } catch (err) {
      if (asked !== latestList) return;
      set({ error: message(err) });
    } finally {
      if (asked === latestList) {
        set({ loadingMore: false });
        // CRM-UI-3: Load more shows the total of its own read, so the chips follow it.
        recountAfterListRead(VIEW_COUNT_PREFIX);
      }
    }
  },

  async exportList(entity, view, format = "csv") {
    set({ error: null });
    try {
      await api.exportRecords(entity, exportQuery(entity, view), format);
    } catch (err) {
      set({ error: message(err) });
    }
  },

  async loadRecord(entity, id) {
    const asked = recordKey(entity, id);
    latestRecord = asked;
    set({ record: null, recordFailed: false, timeline: [], dealContacts: [], related: NO_RELATED });
    // The words of a refusal belong to their own record. Another record starts clean.
    if (get().recordRefusal?.key !== asked) set({ recordRefusal: null });
    try {
      const [record, timeline] = await Promise.all([
        api.getRecord<Record<string, unknown>>(entity, id),
        api.getTimeline(entity, id),
      ]);
      if (latestRecord !== asked) return;
      set({ record, timeline: timeline.entries, error: null });
      if (entity === "deals") {
        const people = await api.listDealContacts(id);
        if (latestRecord !== asked) return;
        set({ dealContacts: people.rows });
      }
    } catch (err) {
      if (latestRecord !== asked) return;
      // With no record on screen the card says so. At the full stop a banner
      // on the page behind it would stay out of sight, and the card would say
      // "Loading…" for ever. A later read that failed keeps the banner.
      if (get().record === null) set({ recordFailed: true });
      else set({ error: message(err) });
    }
    if (latestRecord === asked) await get().loadRelated(entity, id);
  },

  async refreshRecord(entity, id) {
    if (!isCurrentRecord(entity, id)) return;
    const began = savesOf(recordKey(entity, id));
    try {
      const [record, timeline] = await Promise.all([
        api.getRecord<Record<string, unknown>>(entity, id),
        api.getTimeline(entity, id),
      ]);
      // A save that began after this read began makes the answer old.
      if (!isCurrentRecord(entity, id) || savesOf(recordKey(entity, id)) !== began) return;
      set({ record, timeline: timeline.entries });
      if (entity === "deals") {
        const people = await api.listDealContacts(id);
        if (!isCurrentRecord(entity, id)) return;
        set({ dealContacts: people.rows });
      }
    } catch {
      // The write already landed, or its refusal is on screen. A failed re-read
      // keeps what the sheet shows, and the next open reads it again.
      return;
    }
    if (isCurrentRecord(entity, id)) await get().loadRelated(entity, id);
  },

  async loadRelated(entity, id) {
    // A company shows its contacts and deals. A contact shows its deals. Both
    // are the existing list routes with a filter, so a related row is the same
    // row the list shows.
    //
    // The latest request wins. Open company A and then B fast, and A's slow
    // answer must not overwrite B's lists.
    const asked = `${entity}:${id}`;
    latestRelated = asked;
    const page = (target: EntitySlug, query: Parameters<typeof api.listRecords>[1]) =>
      api.listRecords(target, { page_size: RELATED_PAGE, ...query });
    try {
      let next: RelatedLists | null = null;
      if (entity === "organizations") {
        const [contacts, deals] = await Promise.all([
          page("contacts", { company_id: id }),
          page("deals", { company_id: id }),
        ]);
        next = {
          ...NO_RELATED,
          contacts: contacts.rows,
          contactsTotal: contacts.total,
          deals: deals.rows,
          dealsTotal: deals.total,
        };
      } else if (entity === "contacts") {
        const deals = await page("deals", { contact_id: id });
        next = { ...NO_RELATED, deals: deals.rows, dealsTotal: deals.total };
      }
      if (next && latestRelated === asked) set({ related: next });
    } catch {
      // A failed read says so, with a Retry. An empty section would read as
      // "no contacts".
      if (latestRelated === asked) set({ related: { ...NO_RELATED, failed: true } });
    }
  },

  async loadDirectories() {
    // The convert modal needs enough of the directory to show the match the
    // server would make. Capped at a page: this is a picker, not a mirror.
    try {
      const [contacts, organizations] = await Promise.all([
        api.listRecords<Contact>("contacts", { page_size: 100 }),
        api.listRecords<Organization>("organizations", { page_size: 100 }),
      ]);
      set({ contacts: contacts.rows, organizations: organizations.rows });
    } catch (err) {
      set({ error: message(err) });
    }
  },

  async moveDeal(move, extra = {}) {
    // Optimistic: a card that snaps back for 300ms while a request flies
    // reads as a bug. The previous lanes are kept so a refusal can undo it.
    const previous = get().lanes;
    set({ lanes: applyMove(previous, move), saving: true, error: null });
    try {
      await api.moveDeal(move, extra);
      // Re-read through the SAME seam every other write uses, rather than a
      // hard-coded pipeline fetch.
      //
      // A moved deal changes whatever surface is showing, and only
      // `refreshCollection()` knows which that is. The hard-coded
      // `api.getPipeline` here re-read the board *whatever* the active tab
      // was, which meant: from `?tab=reports&deal=<id>` the status pill moved
      // the deal to Closed Won and all four report blocks kept their old
      // numbers indefinitely, while the fetched pipeline landed in `lanes` —
      // state that tab does not render. Board and reports then disagreed on
      // one screen. (A lead's status change went through `patchRecord` and
      // DID refresh, so the two entities behaved differently for no reason a
      // reader could see.)
      //
      // `loadBoard` issues exactly the request this used to — `getPipeline`
      // under `view.owner` — so the board keeps its owner scope and does not
      // silently widen to the whole pipeline. It also swallows its own error,
      // which is why a failed RE-READ no longer reverts a move that the
      // server accepted; only a failed PATCH reaches the catch below.
      await get().refreshCollection();
      return null;
    } catch (err) {
      // Put the card back where it was AND say why. Either alone is a lie.
      set({ lanes: previous, error: message(err) });
      return moveRefusal(err);
    } finally {
      set({ saving: false });
    }
  },

  async patchRecord(entity, id, body) {
    const key = recordKey(entity, id);
    saveCount.set(key, savesOf(key) + 1);
    set({ saving: true, error: null, refusal: null });
    try {
      const record = await api.patchRecord<Record<string, unknown>>(
        entity,
        id,
        body
      );
      // A late answer for another record never replaces the one on screen.
      // CRX 2a: a PATCH answer holds no touch, so the touch of the read stays.
      if (isCurrentRecord(entity, id)) set({ record: keepTouch(get().record, record) });
      // A good save clears the words of an earlier refusal of this record.
      if (get().recordRefusal?.key === key) set({ recordRefusal: null });
      // The sheet is open OVER a list, and the list is showing the row that
      // was just edited: renaming a deal and watching the card behind the
      // sheet keep the old name is the same class of lie as a stale row
      // after a 409. Re-read on success too, not only on refusal.
      await get().refreshCollection();
      return true;
    } catch (err) {
      const text = message(err);
      // Re-read on EVERY response, refusals included: a stale row after a 409
      // reads as success. It reads only while the sheet still names this record.
      await get().refreshRecord(entity, id);
      // The words come AFTER the re-read, so nothing clears them. They go with the
      // key of their record. The card of that record draws them. When the member
      // moved on, the page banner says them, with the name of the record.
      if (isCurrentRecord(entity, id)) {
        set({ recordRefusal: { key, text: text ?? "That did not work. Try again." }, refusal: refusalOf(err, text) });
      } else {
        const name = recordName(get(), entity, id);
        set({ error: name ? `${name}: ${text}` : text, refusal: refusalOf(err, text) });
      }
      return false;
    } finally {
      set({ saving: false });
    }
  },

  async createRecord(entity, body) {
    set({ saving: true, error: null, refusal: null });
    // CRM-U16: a new deal may name a contact. It is no column of the deal, so
    // it leaves the body and is attached as the primary contact afterwards.
    const { contact_id: pickedContact, ...rest } = body;
    const contactId =
      entity === "deals" && typeof pickedContact === "string" && pickedContact ? pickedContact : null;
    const sent = entity === "deals" ? rest : body;
    try {
      const created = await api.createRecord<{ id: string }>(entity, sent);
      if (contactId) {
        try {
          await api.addDealContact(created.id, { contact_id: contactId, is_primary: true });
        } catch (err) {
          // The deal exists, so the form still closes on it. The Related tab adds the contact.
          set({ error: `The deal was saved, but its contact was not added. ${message(err)}` });
        }
      }
      // Nothing else re-fetches the collection: opening the new record's
      // sheet changes `view.record`, and the load effect keys on the tab and
      // the filters. Without this the record exists on the server and is
      // absent from the list behind the sheet until somebody hits refresh.
      await get().refreshCollection();
      return created.id;
    } catch (err) {
      const text = message(err);
      set({ error: text, refusal: refusalOf(err, text) });
      return null;
    } finally {
      set({ saving: false });
    }
  },

  async logActivity(entity, id, body) {
    set({ saving: true, error: null });
    try {
      await api.logActivity(entity, id, body);
    } catch (err) {
      set({ error: message(err) });
    } finally {
      set({ saving: false });
      const timeline = await api.getTimeline(entity, id).catch(() => null);
      if (timeline && isCurrentRecord(entity, id)) set({ timeline: timeline.entries });
    }
  },

  async toggleTask(activityId, completed, entity, id) {
    try {
      await api.completeTask(activityId, completed);
    } catch (err) {
      set({ error: message(err) });
    }
    const timeline = await api.getTimeline(entity, id).catch(() => null);
    if (timeline && isCurrentRecord(entity, id)) set({ timeline: timeline.entries });
  },

  async convertLead(leadId, body) {
    set({ saving: true, error: null });
    try {
      return await api.convertLead(leadId, body);
    } catch (err) {
      set({ error: message(err) });
      return null;
    } finally {
      set({ saving: false });
    }
  },

  async setPrimaryContact(dealId, contactId) {
    set({ saving: true, error: null });
    try {
      await api.addDealContact(dealId, {
        contact_id: contactId,
        is_primary: true,
      });
    } catch (err) {
      set({ error: message(err) });
    } finally {
      set({ saving: false });
      const people = await api.listDealContacts(dealId).catch(() => null);
      if (people && isCurrentRecord("deals", dealId)) set({ dealContacts: people.rows });
    }
  },

  async attachContact(dealId, contactId) {
    set({ saving: true, error: null });
    try {
      // The first contact of a deal is its primary one. Later ones are not.
      const current = await api.listDealContacts(dealId).catch(() => null);
      const rows = current?.rows ?? [];
      // A contact that is on the deal already keeps its role and its star.
      if (!rows.some((row) => row.contact.id === contactId)) {
        await api.addDealContact(dealId, { contact_id: contactId, is_primary: rows.length === 0 });
      }
    } catch (err) {
      set({ error: message(err) });
    } finally {
      set({ saving: false });
      const people = await api.listDealContacts(dealId).catch(() => null);
      if (people && isCurrentRecord("deals", dealId)) set({ dealContacts: people.rows });
    }
  },

  async detachContact(dealId, contactId) {
    set({ saving: true, error: null });
    try {
      await api.removeDealContact(dealId, contactId);
    } catch (err) {
      set({ error: message(err) });
    } finally {
      set({ saving: false });
      const people = await api.listDealContacts(dealId).catch(() => null);
      if (people && isCurrentRecord("deals", dealId)) set({ dealContacts: people.rows });
    }
  },

  // ── Pipeline settings ───────────────────────────────────────────────────

  async saveStatus(kind, statusId, body) {
    set({ saving: true, error: null });
    try {
      if (statusId) await api.patchStatus(kind, statusId, body);
      else await api.createStatus(kind, body);
      return true;
    } catch (err) {
      set({ error: message(err) });
      return false;
    } finally {
      set({ saving: false });
      await get().loadVocabulary();
    }
  },

  async removeStatus(kind, statusId) {
    set({ saving: true, error: null });
    try {
      await api.deleteStatus(kind, statusId);
      return true;
    } catch (err) {
      // The 409 here is the useful one — "this status still holds 4 deals" —
      // and it is only useful if the lane is still on screen to read it next
      // to, which is what the re-read below guarantees.
      set({ error: message(err) });
      return false;
    } finally {
      set({ saving: false });
      await get().loadVocabulary();
    }
  },

  async reorderStatuses(kind, patches) {
    set({ saving: true, error: null });
    try {
      // Every patch is issued even after one fails (`applyPatches`): stopping
      // at the first refusal leaves the rows already written holding their new
      // numbers and the rest their old ones, i.e. duplicate positions.
      const failures = await applyPatches(patches, (patch) =>
        api.patchStatus(kind, patch.id, { position: patch.position })
      );
      if (failures.length) {
        set({ error: reorderFailureMessage(failures, patches.length) });
      }
    } finally {
      set({ saving: false });
      await get().loadVocabulary();
    }
  },

  async settingsWrite(work) {
    set({ saving: true });
    let failed = true;
    try {
      await work();
      failed = false;
    } finally {
      const banner = get().error;
      await get().loadVocabulary();
      if (failed) set({ error: banner });
      // After the re-read, so no second click reads the old rows.
      set({ saving: false });
    }
  },

  async addStageBeforeClosed(kind, body) {
    set({ saving: true, error: null });
    // The list before the create: every id of the kind but the new one.
    const before = kind === "deal" ? get().dealStatuses : get().leadStatuses;
    let created: Status;
    try {
      created = await api.createStatus(kind, body);
    } catch (err) {
      set({ saving: false, error: message(err) });
      await get().loadVocabulary();
      return null;
    }
    try {
      const ids = orderWithNewStage(before, created.id);
      if (ids) await api.orderStatuses(kind, ids);
    } catch (err) {
      const why = message(err);
      set({
        error:
          `"${created.name}" was added at the end, because its place before Won and Lost did not save.` +
          (why ? ` ${why}` : "") +
          " Move it with its arrows.",
      });
    } finally {
      set({ saving: false });
      await get().loadVocabulary();
    }
    return created.id;
  },

  async createPipeline(body) {
    set({ saving: true });
    try {
      await api.createPipeline(body);
      return null;
    } catch (err) {
      return message(err) || TRY_AGAIN;
    } finally {
      set({ saving: false });
      await get().loadVocabulary();
    }
  },

  async setPipelineFeed(id, feeds) {
    set({ saving: true, error: null });
    try {
      await api.setPipelineFeed(id, feeds);
    } catch (err) {
      set({ error: message(err) });
    } finally {
      set({ saving: false });
    }
  },

  async saveLostReason(reasonId, body) {
    set({ saving: true, error: null });
    try {
      if (reasonId) await api.patchLostReason(reasonId, body);
      else await api.createLostReason(body as { label: string });
      return true;
    } catch (err) {
      set({ error: message(err) });
      return false;
    } finally {
      set({ saving: false });
      await get().loadVocabulary();
    }
  },

  async removeLostReason(reasonId) {
    set({ saving: true, error: null });
    try {
      await api.deleteLostReason(reasonId);
      return true;
    } catch (err) {
      set({ error: message(err) });
      return false;
    } finally {
      set({ saving: false });
      await get().loadVocabulary();
    }
  },

  async pullZohoStages(apply) {
    set({ saving: true, error: null });
    try {
      const report = await api.importZohoStages(apply);
      return report;
    } catch (err) {
      set({ error: message(err) });
      return null;
    } finally {
      set({ saving: false });
      // An applied repair rewrites the lanes the rest of the app renders from;
      // a dry run changes nothing and re-reading it costs three GETs.
      if (apply) await get().loadVocabulary();
    }
  },
}));

export type { BoardLane, Deal, Lead };
