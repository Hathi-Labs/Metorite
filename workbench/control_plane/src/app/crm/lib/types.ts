// ── The /crm wire vocabulary ──────────────────────────────────────────────
//
// These mirror the gateway's Pydantic models (routes/crm/core.py) 1:1,
// snake_case included. The tasks app maps snake→camel at the client boundary;
// this one deliberately does not: the CRM's field names ARE its column names
// (row_to_model maps generically by field name), so a rename layer here would
// be a second vocabulary to keep in step with migration 144 for no gain, and
// the one that drifts is the copy.
//
// Spec: project-docs/specs/crm_app.md §3, §4, §5.

import type { SkippedValue } from "./convertMapping";

/** The four record types, and the URL segment each one lives at. */
export const ENTITIES = ["deals", "leads", "contacts", "organizations"] as const;
export type EntitySlug = (typeof ENTITIES)[number];

/** `crm_*_statuses.type` — the machine-readable class the pipeline keys off. */
export type StatusType = "open" | "ongoing" | "on_hold" | "won" | "lost";

export type Status = {
  id: string;
  name: string;
  color: string;
  position: number;
  type: StatusType;
  is_default: boolean;
  /** The win chance in percent. Both kinds carry it since migration 288. */
  probability?: number | null;
  /**
   * WS-26h — the fields a record must carry before it may ENTER this stage.
   * CRX 9d (migration 733): a lead status has them too, and a name may be
   * `custom.<key>`, for an org on `CRM_STAGE_RULES_ORGS` only. The gateway
   * always sends it, and it is optional here only for the R6 window in which a
   * newer browser bundle meets an older gateway.
   */
  required_fields?: string[];
  /** Deal statuses only (WS-26h) — days before a card rots. Null = never. */
  max_dwell_days?: number | null;
  // ── WS-53 CRM-C3, crm_platform.md §20.6 ──
  // `position`, `probability` and `color` above carry the EFFECTIVE value: the
  // Metorite overlay when an admin set one, else the source value. The source
  // is Zoho in Mirror mode and the admin in Native mode. Optional for the R6
  // window in which a newer bundle meets an older gateway.
  /** The values the source gave. */
  source_position?: number;
  source_probability?: number | null;
  source_color?: string;
  /** The overlay as stored. Null means "not set", so the source value applies. */
  ui_position?: number | null;
  ui_probability?: number | null;
  ui_color?: string | null;
  /** No picker offers a hidden row, except as the current value of a record. */
  hidden?: boolean;
  /** When the Zoho picklist stopped listing the value. Settings: "Removed in Zoho". */
  source_gone_at?: string | null;
  /** The id of the Zoho picklist value, or null. */
  ext_id?: string | null;
  /** True when an admin ordered this kind, so the admin order applies. */
  admin_order?: boolean;
};

/** The two status vocabularies, and the URL segment each lives at. */
export type StatusKind = "deal" | "lead";

export type LostReason = {
  id: string;
  label: string;
  position: number;
  /** CRM-C3: no picker offers a hidden reason. */
  hidden?: boolean;
};

// ── The WS-26f f1 stage-metadata report ───────────────────────────────────
//
// Mirrors routes/crm/stage_metadata.py's Pydantic models. It is a REPORT, not
// a resource: the settings tab renders it verbatim so an owner can read what
// the apply would do (or did) before approving `?apply=true`, which is an
// owner gate.

export type StageChange = {
  name: string;
  action: "matched" | "created";
  changed: boolean;
  position_before?: number | null;
  position_after: number;
  type_before?: string | null;
  type_after: string;
  probability_before?: number | null;
  probability_after?: number | null;
};

export type OrphanLane = { name: string; position: number; deals: number };

export type ProbabilityProbe = {
  /**
   * "read" · "no_scope" (re-mint the token) · "no_data" (the layout WAS read
   * and carries none — set them by hand) · "unavailable" (we never got far
   * enough to look; points at the API version, not at the settings grid).
   */
  outcome: "read" | "no_scope" | "no_data" | "unavailable";
  scope?: string | null;
  detail?: string | null;
  values: number;
};

export type ClosedAtBackfill = {
  eligible: number;
  stamped: number;
  missing_close_date: number;
};

export type StageMetadataReport = {
  outcome: "dry_run" | "applied" | "stopped" | "unavailable";
  applied: boolean;
  layout_id?: string | null;
  layout_name?: string | null;
  pipelines: string[];
  stop_reason?: string | null;
  /** The exact OAuth scope an owner would have to add. */
  missing_scope?: string | null;
  probability: ProbabilityProbe;
  stages: StageChange[];
  orphans: OrphanLane[];
  /**
   * ⚠️ **null means the backfill never ran**, not "it ran and found nothing" —
   * the stop and the unavailable outcomes return before the database is
   * opened. Read it through `settings.ts::backfillRan`, never directly.
   */
  closed_at: ClosedAtBackfill | null;
  changed: number;
  notes: string[];
  errors: string[];
};

// ── The WS-26g reports (§5.1 system 2) ────────────────────────────────────
//
// Mirrors routes/crm/reports.py's Pydantic models. Four independent reads
// rather than one bundled payload: they answer four different questions, and a
// single endpoint would make the slowest one decide when any of them renders.

/**
 * The figures of ONE currency. The report routes never add two currencies
 * (HANDOFF H-333): a scalar is in the `currency` beside it, and the rest sit
 * in `others`, each with its own code. `others` is empty for one currency.
 */
export type MoneyTotals = {
  currency: string;
  amount: number;
  weighted: number;
};

export type StageTotals = {
  status: Status;
  /** Deals of every currency. */
  count: number;
  currency: string;
  amount: number;
  weighted: number;
  others: MoneyTotals[];
};

/** Only open/ongoing stages appear — won is booked, lost is nothing. */
export type PipelineReport = {
  stages: StageTotals[];
  count: number;
  currency: string;
  amount: number;
  weighted: number;
  others: MoneyTotals[];
};

export type FunnelStage = {
  status: Status;
  /** Deals whose VISITED SET includes this stage (from ∪ to ∪ current). */
  entered: number;
  advanced: number;
  /** `advanced / entered` as a percentage; 0 when nothing entered. */
  conversion_forward: number;
  /**
   * Median time spent in this stage by the deals that LEFT it, in days.
   * `null` means no departure has ever been measured — which is not zero, and
   * is why the surface labels it median-over-departures.
   */
  median_dwell_days: number | null;
  dwell_samples: number;
};

/**
 * A status name in the funnel log matching no current lane.
 *
 * The settings tab can rename a lane and the log keeps the old name forever
 * (it stores names, not ids, deliberately). Rendered rather than hidden: a
 * funnel whose totals silently shrank the day somebody fixed a typo is a
 * funnel nobody can trust again.
 */
export type UnmatchedStage = { name: string; deals: number; mentions: number };

export type FunnelReport = {
  stages: FunnelStage[];
  deals: number;
  transitions: number;
  unmatched: UnmatchedStage[];
};

export type LostReasonShare = {
  label: string;
  deals: number;
  currency: string;
  amount: number;
  others: { currency: string; amount: number }[];
  /** False for the unattributed bucket — missing data, not a chosen reason. */
  attributed: boolean;
};

export type WinLossReport = {
  window_days: number;
  since: string;
  won: number;
  lost: number;
  win_rate: number;
  currency: string;
  won_amount: number;
  lost_amount: number;
  others: { currency: string; won_amount: number; lost_amount: number }[];
  average_cycle_days: number | null;
  /**
   * Deals in a won/lost lane with NO `closed_at` — every imported closed deal,
   * until the owner runs the f4 backfill. They are outside every window by
   * construction, and the count is what makes a 0% win rate explicable.
   */
  closed_without_date: number;
  lost_reasons: LostReasonShare[];
};

export type OwnerRow = {
  /** `null` (or blank) is the unassigned bucket — see `ownerLabel`. */
  owner_email: string | null;
  open_deals: number;
  currency: string;
  weighted: number;
  won_amount: number;
  others: { currency: string; weighted: number; won_amount: number }[];
};

export type OwnerLeaderboard = {
  owners: OwnerRow[];
  window_days: number;
  /** Owners past the server's cap, reported rather than silently cut. */
  omitted: number;
};

/**
 * One row of a digest part (WS-53 CRM-Q28). `value` is the server's one
 * text of the number, or "no values recorded" for an empty field.
 */
export type DigestRow = { label: string; value: string };

/** One part of a weekly digest: the answer of one CRM-Q25 aggregate. */
export type DigestPart = {
  key: string;
  title: string;
  unit: string;
  rows: DigestRow[];
  total?: string;
  other_groups?: string;
  cut?: boolean;
};

/** The numbers of one digest, exactly as the prompt held them. */
export type DigestNumbers = {
  week_start?: string;
  week_end?: string;
  zone?: string;
  parts: DigestPart[];
  missing: string[];
};

/** One weekly digest (`GET /crm/digests`). */
export type CrmDigest = {
  week_start: string;
  week_end: string;
  numbers: DigestNumbers;
  text: string;
  created_at: string;
  stored_at: string | null;
};

/** The four blocks the reports tab loads together. */
export type CrmReports = {
  pipeline: PipelineReport;
  funnel: FunnelReport;
  winLoss: WinLossReport;
  owners: OwnerLeaderboard;
  /** The leads and conversions of each lead pipeline (CRM-M3f). Null when the read failed. */
  leadPipelines?: LeadPipelineReport | null;
};

/** One row of `GET /crm/reports/lead-pipelines`. `id` is null for the default list. */
export type LeadPipelineRow = {
  id: string | null;
  name: string;
  leads: number;
  converted: number;
  percent: number;
};

export type LeadPipelineReport = { pipelines: LeadPipelineRow[] };

type Provenance = {
  source?: string;
  zoho_id?: string | null;
  last_activity_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  owner_email?: string | null;
  /**
   * Mirror fields (WS-53 CRM-Z6). `ext_source` names the system that owns the
   * record (`zoho`). Null or absent means a record made in Metorite.
   */
  ext_source?: string | null;
  ext_id?: string | null;
  ext_modified_at?: string | null;
  /** The "Open in Zoho" link of a mirrored record (CRM-Q1). Null or absent: none. */
  ext_url?: string | null;
  custom?: Record<string, unknown> | null;
};

export type Organization = Provenance & {
  id: string;
  name: string;
  website?: string | null;
  industry?: string | null;
  no_of_employees?: number | null;
  annual_revenue?: number | null;
  phone?: string | null;
  email?: string | null;
  description?: string | null;
  linkedin_url?: string | null;
};

export type Contact = Provenance & {
  id: string;
  first_name: string;
  last_name?: string | null;
  email?: string | null;
  phone?: string | null;
  mobile?: string | null;
  title?: string | null;
  company_id?: string | null;
  description?: string | null;
  linkedin_url?: string | null;
};

export type Lead = Provenance & {
  id: string;
  lead_name: string;
  first_name?: string | null;
  last_name?: string | null;
  email?: string | null;
  phone?: string | null;
  mobile?: string | null;
  organization_name?: string | null;
  website?: string | null;
  industry?: string | null;
  annual_revenue?: number | null;
  status_id?: string | null;
  /** The status by name, projected by the gateway (CRM-X1). */
  status_name?: string | null;
  lead_source?: string | null;
  description?: string | null;
  lost_reason_id?: string | null;
  lost_note?: string | null;
  converted_at?: string | null;
  converted_contact_id?: string | null;
  converted_organization_id?: string | null;
  /** The link that decides "converted", never the timestamp (§3.3 / B6). */
  converted_deal_id?: string | null;
  /** CRM-M4b: the lead pipeline. Absent: the lead is on the default lead list. */
  pipeline_id?: string | null;
  /** CRM-X3. Null: nothing is planned. Absent: an older gateway. */
  next_activity?: NextActivity | null;
};

/**
 * The next open activity of a deal or a lead (CRM-X3, `core.attach_next_activity`):
 * the open task with the soonest due date, or the next call or meeting.
 * `all_day` is true for a task, whose `at` is a date at 00:00 UTC.
 */
export type NextActivity = {
  id: string;
  type: string;
  subject: string | null;
  at: string;
  all_day: boolean;
};

export type Deal = Provenance & {
  id: string;
  name: string;
  company_id?: string | null;
  /** The deal pipeline (CRM-Q2). Absent while the gateway has one implicit pipeline. */
  pipeline_id?: string | null;
  /** Projected by the gateway's LEFT JOIN — never client-side joined. */
  organization_name?: string | null;
  status_id?: string | null;
  /** The stage by name, projected by the gateway (CRM-X1). */
  status_name?: string | null;
  status_changed_at?: string | null;
  amount?: number | null;
  currency?: string;
  probability?: number | null;
  expected_close_date?: string | null;
  closed_at?: string | null;
  lost_reason_id?: string | null;
  lost_note?: string | null;
  next_step?: string | null;
  lead_id?: string | null;
  description?: string | null;
  /** CRM-X3. Null: nothing is planned. Absent: an older gateway. */
  next_activity?: NextActivity | null;
};

export type CrmRecord = Deal | Lead | Contact | Organization;

export type ListResponse<T = Record<string, unknown>> = {
  /** CRX 10c: set when "Best first" ranked the newest leads only. The number it ranks. */
  ranked_cap?: number;
  rows: T[];
  total: number;
};

export type PipelineLane = {
  status: Status;
  rows: Deal[];
  count: number;
  amount: number;
  /**
   * Σ(amount × probability/100) over the WHOLE lane, computed by the gateway
   * (WS-26f f3). Required rather than optional on purpose: `rows` is one page
   * of the lane, so a client that recomputed this would under-report exactly
   * the busy lane somebody is looking at — and an optional field would let
   * that mistake render as a blank instead of failing to compile.
   * Zero on lanes whose type is not open/ongoing (D-CRM-10).
   */
  weighted: number;
  /**
   * `amount` and `weighted` are in this currency ONLY: the primary one of the
   * lane (INR first, then code order). The lane's other currencies sit in
   * `others`, which is empty for a lane of one currency (HANDOFF H-333, task
   * 887). `count` is of every currency. Optional for the R6 window, when a new
   * bundle meets an older gateway: absent reads as INR and no others.
   */
  currency?: string;
  others?: MoneyTotals[];
  /**
   * The stage's place in the chosen pipeline. Null with no pipeline chosen,
   * and for a stage the pipeline does not list that still holds its deals.
   * Optional for the R6 window, when a new bundle meets an older gateway.
   */
  pipeline_position?: number | null;
};

export type Pipeline = { lanes: PipelineLane[] };

/** One stage of a deal pipeline, as `GET /crm/pipelines` sends it (CRM-Q2). */
export type PipelineStage = {
  id: string;
  name: string;
  position: number;
  type: StatusType;
  probability?: number | null;
  forecast_category?: string | null;
  /** CRM-M3b: the warning days of the stage in this pipeline. */
  max_dwell_days?: number | null;
};

/**
 * A deal pipeline. Not an object in Zoho: a property of a Deal, with its own
 * ordered stages (spec section 18.1). Named `DealPipeline` because `Pipeline`
 * above is the board payload.
 */
export type DealPipeline = {
  id: string;
  name: string;
  is_default: boolean;
  position: number;
  ext_url?: string | null;
  stages: PipelineStage[];
  /**
   * WS-CRM CRM-M4a: `deal` or `lead`. A lead pipeline's stages are lead
   * statuses. `GET /crm/pipelines` serves the deal ones, and `?kind=lead`
   * the lead ones. Left out by a gateway from before CRM-M4a.
   */
  kind?: "deal" | "lead";
  /** CRM-M4a: the deal pipeline that a lead pipeline feeds. Absent: the default one. */
  feeds_pipeline_id?: string | null;
};

export type Activity = {
  id: string;
  type: "note" | "call" | "meeting" | "task" | "status_change" | "system";
  subject?: string | null;
  body?: string | null;
  occurred_at?: string | null;
  due_at?: string | null;
  completed_at?: string | null;
  created_by?: string | null;
  created_at?: string | null;
  /** Set on an activity that Zoho owns (CRM-Z6). Null: only in Metorite. */
  ext_source?: string | null;
};

export type StatusChange = {
  id: string;
  from_status?: string | null;
  to_status: string;
  changed_by: string;
  changed_at?: string | null;
  dwell_seconds?: number | null;
};

/**
 * One email conversation on a CRM timeline (WS-26d-email).
 *
 * The unit is the THREAD, not the message: `thread_id` groups it and the
 * fields describe the newest message in it. `status` is the email app's own
 * per-thread classification (NEEDS_REPLY / AWAITING / FYI / DONE) and is null
 * for a thread nobody has classified.
 *
 * ⚠️ What is shown here is scoped to the SIGNED-IN CALLER's mailboxes, not to
 * the record: two colleagues opening the same lead may legitimately see
 * different threads, and somebody with no mailbox sees none. That is not a
 * bug report.
 */
export type EmailThread = {
  thread_id: string;
  account_id: string;
  message_id: string;
  subject?: string | null;
  snippet?: string | null;
  folder?: string | null;
  from_name?: string | null;
  from_email?: string | null;
  received_at?: string | null;
  status?: string | null;
};

/** A meeting of the Calendar on a deal or a contact (CRX 8c). */
export type Meeting = {
  id: string;
  title: string;
  location?: string | null;
  conference_url?: string | null;
  /** A timed meeting holds the two instants, an all-day one the two dates. */
  starts_at?: string | null;
  ends_at?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  all_day: boolean;
  status: string;
  owner_email: string;
  is_mine: boolean;
  at: string;
};

export type TimelineEntry = {
  /**
   * A CLOSED union, deliberately: it is the fence that makes the gateway's
   * `TimelineEntry.kind` and this type impossible to update one side of.
   * Adding a kind here without adding its payload field below (and a branch in
   * `timelineBranch`) is the shape of the bug this comment exists to prevent.
   */
  kind: "activity" | "status_change" | "email_thread" | "meeting";
  at?: string | null;
  /** 'lead' marks a deal inheriting its originating lead's history (§5.3). */
  origin: "own" | "lead";
  activity?: Activity | null;
  status_change?: StatusChange | null;
  email_thread?: EmailThread | null;
  meeting?: Meeting | null;
};

export type DealContact = {
  contact: Contact;
  role?: string | null;
  is_primary: boolean;
};

export type ConvertResult = {
  lead: Lead;
  contact?: Contact | null;
  organization?: Organization | null;
  deal: Deal;
  /** CRM-C6a: the lead values that the conversion mapping did not copy. */
  skipped?: SkippedValue[];
};
