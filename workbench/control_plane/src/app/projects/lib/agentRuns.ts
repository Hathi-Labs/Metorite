/**
 * Agent runs on a task: the client half of EA-12c (`external_agent_access.md`
 * §12.1, D-EA-10).
 *
 * An outside agent works on a task inside a RUN. The run holds typed
 * ACTIVITIES. An `elicitation` asks the member a question, and the run waits
 * for a `prompt` that answers it. This file holds the wire types, the pure
 * rules the pill and the answer card read. The calls are `agentRunsApi` in
 * `api.ts`, so the F3 fence (`test_projects_ui_actions.py`) reads them.
 *
 * ⚠️ **The wire types are in THIS file only, on purpose.** EA-12c was built
 * before the EA-12a routes merged, against the shapes in the spec. One file
 * keeps the reconcile to one diff. Each guess about a shape is marked
 * "ASSUMED" below, and `normalizeRunDetail` reads both of the forms that
 * the detail route can plausibly take.
 *
 * The calls go through the one request seam for `/api/projects/*`. The BFF
 * proxy relays any path under it, so the routes need no proxy change. A POST
 * through it drops the cached Projects reads, so the board re-reads the task
 * and its pill.
 *
 * **The archive request (EA-6g, EA3-40).** An agent may ask to archive a
 * task. The server types that question (`content_metadata.request`), and only
 * the run's member answers it, through the archive approval route. The rules
 * of that card are at the end of this file.
 *
 * **Images on a question (CIV-14b, `external_agent_access.md` §12.9).** An
 * agent puts up to 4 images of the task on a question or a line. The server
 * keeps each one in `content.attachments`, and `activityImages` turns them
 * into rows that `AgentImageStrip` draws from the cookie serve route.
 *
 * Fence: `agentRuns.test.ts`.
 */

import type { ElicitationAnswers, ElicitationQuestion } from "@/lib/elicitationAnswer";

import type { AttachmentRow } from "./api";
import { attachmentImageUrl } from "./inlineUploads";
import { previewKind } from "./preview";
import type { TaskHeldBy } from "./agentHolder";
import type { RunRole } from "./agentMap";
import type { HostSource } from "./agentPlace";
import { SILENT_COPY, STOPPED_COPY } from "./stoppedAgents";


/* ── The wire types ──────────────────────────────────────────────────────── */

/** The derived state of the newest open run, on a task row (EA12-10). */
export type AgentState =
  | "queued"
  | "working"
  | "waiting"
  | "awaiting"
  | "answered"
  | "stopping"
  | "stale"
  | "failed";

export const AGENT_STATE_VALUES: readonly AgentState[] = [
  "queued",
  "working",
  "waiting",
  "awaiting",
  "answered",
  "stopping",
  "stale",
  "failed",
];

/**
 * The `state` of one run on the runs routes. An open run reads as its
 * pill state. A closed run reads as its status, so `completed` and
 * `stopped` occur here and never on a task row.
 */
export type AgentRunState = AgentState | "completed" | "stopped";

/**
 * The run statuses: Plane's eight, and `abandoned` and `released` of EA-14a.
 * `abandoned`: another session took the task over after the lease.
 * `released`: the holder gave the task up.
 */
export type AgentRunStatus =
  | "created"
  | "in_progress"
  | "awaiting"
  | "completed"
  | "stopping"
  | "stopped"
  | "failed"
  | "stale"
  | "abandoned"
  | "released";

/** A run is open while it can still take an agent write (EA12-6). */
export const OPEN_RUN_STATUSES: readonly AgentRunStatus[] = [
  "created",
  "in_progress",
  "awaiting",
  "stopping",
];

export type AgentActivityType =
  | "prompt"
  | "thought"
  | "action"
  | "response"
  | "elicitation"
  | "error"
  /** Task 5284. A person took a question that named nobody (`content.for`). */
  | "addressed";

export type AgentSignal = "continue" | "stop" | "select";

/** One option of a `select`. At most one is `recommended`. */
export interface AgentOption {
  id: string;
  label: string;
  description?: string | null;
  recommended?: boolean;
  /** SW-43b. A costly choice: the card asks "Are you sure?" before it sends it. */
  confirm?: boolean;
}

export interface AgentActivity {
  id: string;
  /** The cursor. Reads order by it (EA12-2). */
  seq: number;
  type: AgentActivityType;
  content: {
    body?: string | null;
    /** A prompt that answers a `select`: the picked option ids. */
    selected?: string[] | null;
    /** An `action`: the tool name. */
    action?: string | null;
    parameters?: Record<string, string> | null;
    /** EA-6g: the member's answer to an archive request archived the task. */
    archived?: boolean | null;
    /** SW-43. The member took this answer back. The server hides such a row. */
    withdrawn?: { at?: string | null; by?: string | null } | null;
    /** SW-43. On the marker prompt of a withdraw: the id of the answer it took back. */
    withdraws?: string | null;
    /** FORGE-6b. The server wrote this prompt, and not a person. */
    system?: boolean | null;
    /** The fixed text of Resume. A person pressed it, and nobody typed it. */
    resume?: boolean | null;
    /** SW-24. On a `response`: the note of an agent that stops. */
    handoff?: {
      done?: string | null;
      left?: string | null;
      evidence?: string | null;
      next?: string | null;
    } | null;
    /** CIV-14b. The images of the task that the agent put on this activity. */
    attachments?: AgentImage[] | null;
    /** AP-16. A question: the person it is for. An `addressed` row: the person who took it. */
    for?: string | null;
    /** Task 5284. An `addressed` row: the id of the question that a person took. */
    question?: string | null;
  };
  /**
   * The server's own facts. EA-6g: an archive request carries `request`.
   * No body of an agent can write it, so only the server types a request.
   */
  content_metadata?: { request?: ArchiveRequest | null } | null;
  signal?: AgentSignal | null;
  signal_metadata?: {
    options?: AgentOption[];
    allow_multiple?: boolean;
  } | null;
  /** The member email. */
  actor?: string | null;
  /** `mcp:<slug>` for an agent, null for a person. */
  actor_via?: string | null;
  /** The elicitation that a prompt answers. The server sets it. */
  in_reply_to?: string | null;
  created_at?: string | null;
  /**
   * SW-121e2. Only on `open_elicitation` of a run, and only with
   * `AGENT_ANSWER_ADDRESSEE_ORGS` on: nobody can answer the question.
   */
  addressee_gone?: boolean;
}

/**
 * CIV-14b. One image of an activity, as the server stores it: a file of the
 * run's task that is a PNG, JPEG, GIF or WebP image. It holds no address.
 */
export interface AgentImage {
  attachment_id: string;
  name: string;
  mime: string;
  size: number;
  /** The cookie serve route, which the gateway adds at each read. */
  url?: string | null;
}

export interface AgentRun {
  id: string;
  task_id: string;
  /** The member the agent acts as. */
  member_email: string;
  /** `mcp:<slug>`. */
  client_via: string;
  /**
   * EA-13d. The curated name of the stamp ("Claude Code"), from the one map
   * `CLIENT_LABELS` of the gateway. Optional because a gateway before EA-13d
   * does not send it. `runIdentity` falls back to `clientName(client_via)`.
   */
  client_name?: string | null;
  /** EA-13d. The host that the gateway verified, "claude.ai". Never self-declared. */
  client_host?: string | null;
  /**
   * WS-MCP SW-7b. The name that the agent gave its session, such as
   * "backend-worker-3". Display data only: the agent chose it, and it grants
   * nothing. `withAgentLabel` puts it beside the client name.
   */
  agent_label?: string | null;
  /**
   * WS-MCP SW-104 and SW-106. The machine, its kind and the model that the
   * agent reported for its session, or that its box token proved. Display
   * data only: the agent chose the text, and it grants nothing. `null` or
   * absent reads "Not reported" (`agentPlaceLine` of `agentCardLook.ts`).
   */
  agent_host?: string | null;
  agent_host_kind?: string | null;
  agent_model?: string | null;
  /**
   * Task 3887. `checked` when the run's own connection is a box token of the
   * organization, `reported` when the agent named the machine, else null. The
   * one rule of the map read. Display data only: it grants nothing.
   */
  host_source?: HostSource | null;
  /** SW-59a. The role that the session declared, or null. Display data only. */
  role?: RunRole | null;
  /** EA-14a. The display name of the run's member, for the holder line ("for <name>"). */
  member_name?: string | null;
  /**
   * EA-14a. True when an OPEN run has had no activity for longer than the
   * lease, so the next claim may take the task over. The gateway decides it.
   */
  lease_expired?: boolean;
  /**
   * SW-4. True when an OPEN run no longer keeps its task: its lease ended, or
   * its connection is revoked or expired. The same answer as `held_by.stale`.
   * A gateway before SW-4 does not send it, so `runHolderFree` falls back to
   * `lease_expired`.
   */
  holder_free?: boolean;
  /** FORGE-4c-3. May the reader end this start? Only a person's read of one `created` run has it. */
  may_end?: boolean;
  /** Task 7383. An agent took this start, and it wrote nothing yet. On the same read as `may_end`. */
  agent_has_it?: boolean;
  /** Task 7417. The machine refused this start, and that is final. The key is there only then. */
  start_refused?: true;
  status: AgentRunStatus;
  /** The derived state (`AGENT_RUN_STATE_SQL`). A closed run reads its status. */
  state?: AgentRunState | null;
  /** When the run row was made. A queued run has it before `started_at`. */
  created_at?: string | null;
  started_at?: string | null;
  ended_at?: string | null;
  external_link?: string | null;
  last_activity_at?: string | null;
  /** The newest act of an AGENT. FORGE-10c: a new one tells that a stopped agent is back. */
  last_agent_activity_at?: string | null;
  /**
   * The open elicitation, if any. ASSUMED key name: the spec says "the open
   * elicitation" and names no key, so both spellings are read.
   */
  open_elicitation?: AgentActivity | null;
  elicitation?: AgentActivity | null;
  /**
   * SW-43. The live answer of the member, and whether the member may still
   * take it back. The key is there only while the gateway flag is on.
   */
  answer?: { id: string; seq: number; changeable: boolean } | null;
  /**
   * EA-18b. May the reader answer the open question? The server's answer, from
   * `may_answer_run` (D-EA-14), on the one-run read. The key is there only
   * while `AGENT_QUESTIONS_ORGS` holds the org. Absent means the old rule, so
   * every member who sees the task may answer, and the panel reads it as true.
   */
  can_answer?: boolean;
  /**
   * Task 1045a (`agent_coordination.md` §3.2). The wait of a run that reads
   * `waiting`, else null. A gateway before 1045a does not send it.
   */
  waiting?: AgentWaiting | null;
  /**
   * Task 1045c. The open strand of the run (`stranded` of the runs wire,
   * SW-10a), else null. The sweep nudged the member and no word came since.
   */
  stranded?: AgentStranded | null;
  /**
   * LIMIT-1c (§3.12.20). The run waits on the Claude limit of its machine.
   * The key is there only while the gateway flag holds the organization. Read
   * it through `pausedLimitOf`.
   */
  paused_limit?: PausedLimit | null;
  /** FLEET-4: the future reset of a subscription limit, an ISO time, or null. */
  paused_resets_at?: string | null;
  /**
   * SW-64b (task 5620). The steers and pauses that the agent did not read in
   * 10 minutes. The key is there only while `AGENT_NOTICES_ORGS` holds the
   * organization. Read it through `steerNotRead`.
   */
  steer_unread?: SteerUnread | null;
  /**
   * SW-32 (task 1049). The checklist that the agent keeps on its run, or
   * null. Each `set_run_plan` call replaces the whole list. The text of a
   * step is the agent's own: draw it as text and nothing else.
   */
  plan?: AgentPlanStep[] | null;
  /**
   * FORGE-STEER (task 6527). How to reach the live session. The key is there
   * only for the run's own member, while `FORGE_STEER_ORGS` holds the
   * organization. Read it through `reachOf`.
   */
  reach?: unknown;
  /** FORGE-STEER. That member's newest message to the run, with its state. */
  steers?: unknown;
  /** The connection that the run was asked on. Display data only. */
  connection_id?: string | null;
  /** The box that the run runs on, from the server's record. Display data only. */
  box?: string | null;
  /**
   * FORGE-W5. The files and links that were added to the task while the run
   * lived. Only the read of ONE run carries it (`GET /agent-runs/{id}`).
   */
  results?: AgentResults | null;
}

/** One file result: the descriptor of `attachments.py`. */
export interface AgentResultFile {
  attachment_id: string;
  kind: "image" | "file";
  name: string;
  mime: string;
  size: number;
  added_by?: string | null;
  created_at?: string | null;
  url: string;
}

/** One link result: a row of `pm_task_refs`, with the facts of the GitHub App. */
export interface AgentResultLink {
  id: string;
  kind: string;
  provider: string;
  ref: string;
  repo: string | null;
  number: number | null;
  url: string | null;
  title: string | null;
  state: string | null;
  checks_state: string | null;
  merged_at?: string | null;
  created_at?: string | null;
}

export interface AgentResults {
  files: AgentResultFile[];
  links: AgentResultLink[];
}

/** The four statuses of a plan step (`agent_runs.PLAN_STATUSES`). */
export type AgentPlanStatus = "pending" | "inProgress" | "completed" | "canceled";

export interface AgentPlanStep {
  content: string;
  status: AgentPlanStatus;
}

/**
 * SW-32. What a task row says about a plan: the closed steps (`completed` and
 * `canceled`), all steps, and the step in progress. `agent_plan` of the row.
 */
export interface AgentPlanSummary {
  done: number;
  total: number;
  step: string | null;
}

/** "3 of 7", or null for no plan. A plan of no step reads as no plan. */
export function planProgressText(plan?: Pick<AgentPlanSummary, "done" | "total"> | null): string | null {
  if (!plan || !Number.isInteger(plan.total) || plan.total < 1) return null;
  const done = Math.min(Math.max(Math.trunc(plan.done) || 0, 0), plan.total);
  return `${done} of ${plan.total}`;
}

/** The summary of a plan that the run wire carries, as the gateway makes it. */
export function planSummary(plan?: AgentPlanStep[] | null): AgentPlanSummary | null {
  if (!plan || plan.length === 0) return null;
  const current = plan.find((s) => s.status === "inProgress");
  return {
    done: plan.filter((s) => s.status === "completed" || s.status === "canceled").length,
    total: plan.length,
    step: current?.content.trim() || null,
  };
}

/** `stranded` of the runs wire (`_stranded_out` in the gateway). */
export interface AgentStranded {
  reason?: string | null;
  nudged_at?: string | null;
  recovered_at?: string | null;
  /** Seconds since the last activity, when the gateway measured it. */
  idle_s?: number | null;
  /**
   * Client only. The time of the last word, in ms since the epoch.
   * `stampStrands` sets it once, when the reply arrives.
   */
  last_word_ms?: number | null;
}

/** The facts of a strand that a task row or the panel draws. */
export type AgentStrandFacts = Pick<AgentStranded, "nudged_at" | "idle_s" | "last_word_ms">;

/** The keys that carry a strand: the runs wire, and the task row (1045d). */
const STRAND_KEYS: ReadonlySet<string> = new Set(["stranded", "agent_stranded"]);

/**
 * Task 1045c. `idle_s` is true only at the moment of the read. So fix the time
 * of the last word when the reply arrives: `arrivedMs` minus `idle_s`. This
 * walks a reply and writes `last_word_ms` on each strand, in place. The one
 * request seam (`call` in `api.ts`) runs it, so a cached row keeps its time.
 */
export function stampStrands(body: unknown, arrivedMs: number): void {
  if (Array.isArray(body)) {
    for (const item of body) stampStrands(item, arrivedMs);
    return;
  }
  if (!body || typeof body !== "object") return;
  for (const [key, value] of Object.entries(body)) {
    if (STRAND_KEYS.has(key) && value && typeof value === "object") {
      const strand = value as AgentStranded;
      if (typeof strand.idle_s === "number" && Number.isFinite(strand.idle_s)) {
        strand.last_word_ms = arrivedMs - strand.idle_s * 1000;
      }
    } else {
      stampStrands(value, arrivedMs);
    }
  }
}

/**
 * Task 1045c. "No word since 14:31" for a stranded run. The time is the last
 * word (`last_word_ms`, from `stampStrands`), else the time of the nudge. It
 * never reads the clock, so the line does not move as the row ages. Local
 * time, HH:MM. Null for no strand.
 */
export function strandedLine(
  stranded: AgentStrandFacts | null | undefined,
): string | null {
  if (!stranded) return null;
  let at: number | null = null;
  if (typeof stranded.last_word_ms === "number" && Number.isFinite(stranded.last_word_ms)) {
    at = stranded.last_word_ms;
  } else if (stranded.nudged_at) {
    const t = Date.parse(stranded.nudged_at);
    at = Number.isNaN(t) ? null : t;
  }
  if (at === null) return "No word for a while";
  const d = new Date(at);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `No word since ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/**
 * What a `waiting` run waits on (the CHECK of the gateway migration). Each is
 * work that is not the agent's own. While its own sub-agents work, the run is
 * working (owner, 2026-11-07). `agent` is another (external) agent.
 */
export type AgentWaitingOn = "ci" | "review" | "deploy" | "member" | "agent";

/** The wait of a run (task 1045a): what, until when, and the agent's note. */
export interface AgentWaiting {
  on: AgentWaitingOn;
  /** ISO time when the wait ends. */
  until?: string | null;
  note?: string | null;
}

/* ── The Claude limit of a machine (LIMIT-1c) ────────────────────────────── */

/**
 * LIMIT-1c (task 4704, `agent_coordination.md` §3.12.20). Why a run waits on
 * the Claude capacity of its machine: `paused_limit` of the runs wire and of a
 * map session node. The server sends the key only while
 * `AGENT_LIMIT_ALERTS_ORGS` holds the organization. Display data only.
 */
export type PausedLimit = "usage_limit" | "credits_out" | "signed_out";

/** The words of a paused run that waits on a limit, the same on every surface. */
export const PAUSED_LIMIT_TEXT = "Paused: limit";
/** FLEET-3 (task 5083). The words of a paused run that waits on a sign-in. */
export const PAUSED_SIGN_IN_TEXT = "Paused: needs a sign-in";

const PAUSED_LIMIT_TITLES: Readonly<Record<PausedLimit, string>> = {
  usage_limit: "The Claude subscription of this machine reached its limit.",
  credits_out: "The API credits of this machine ran out.",
  signed_out: "A sign-in of this machine is gone. A person must sign in again.",
};

/** The checked word of the wire. A missing key, `null` and any other value read `null`. */
export function pausedLimitOf(value: unknown): PausedLimit | null {
  return value === "usage_limit" || value === "credits_out" || value === "signed_out" ? value : null;
}

/** FLEET-3. The words of the chip for each word: a sign-in, or a limit. */
export function pausedLimitText(limit: PausedLimit): string {
  return limit === "signed_out" ? PAUSED_SIGN_IN_TEXT : PAUSED_LIMIT_TEXT;
}

/**
 * The run after a fresh detail. A fresh run with no `paused_limit` key drops
 * the held one, so an old chip does not stay.
 */
export function mergeRun(held: AgentRun, fresh: AgentRun): AgentRun {
  const next = { ...held, ...fresh };
  if (!("paused_limit" in fresh)) delete next.paused_limit;
  if (!("paused_resets_at" in fresh)) delete next.paused_resets_at;
  // SW-64b: a fresh run with no `steer_unread` key drops the held line too.
  if (!("steer_unread" in fresh)) delete next.steer_unread;
  // FORGE-STEER: the same for the two keys of a flag that can go off.
  if (!("reach" in fresh)) delete next.reach;
  // FORGE-4c-3: only the read of a start has it, so an old answer never stays.
  if (!("may_end" in fresh)) delete next.may_end;
  if (!("agent_has_it" in fresh)) delete next.agent_has_it;
  if (!("start_refused" in fresh)) delete next.start_refused;
  if (!("steers" in fresh)) delete next.steers;
  return next;
}

/** The tip of the chip: which of the three kinds holds the run. */
export function pausedLimitTitle(limit: PausedLimit): string {
  return PAUSED_LIMIT_TITLES[limit];
}

/* ── Steer not read (SW-64b) ─────────────────────────────────────────────── */

/**
 * SW-64b (task 5620, `agent_coordination.md` §5.11). `steer_unread` of the
 * runs wire and of a map session node: how many steers and pauses of a person
 * the agent did not read in 10 minutes, and the oldest time. It holds no body
 * and no sender. Display data only.
 */
export interface SteerUnread {
  count: number;
  oldest_at: string | null;
}

/** The words of the line, the same on the run panel and the session card. */
export const STEER_NOT_READ_TEXT = "Steer not read";
/** The tip of the session card chip, which holds no count. */
export const STEER_NOT_READ_TITLE = "The agent did not read a steer in 10 minutes.";

/** The checked value of the wire. A missing key, `null` and a bad shape read `null`. */
export function steerUnreadOf(value: unknown): SteerUnread | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const row = value as Record<string, unknown>;
  const count = row.count;
  if (typeof count !== "number" || !Number.isInteger(count) || count < 0) return null;
  const at = typeof row.oldest_at === "string" && row.oldest_at ? row.oldest_at : null;
  return { count, oldest_at: at };
}

/** True when the line shows: a count above 0. A count of 0 or no key hides it. */
export function steerNotRead(value: unknown): boolean {
  return (steerUnreadOf(value)?.count ?? 0) > 0;
}

/** The tip of the line. It says how many, and never what the steer said. */
export function steerNotReadTitle(value: unknown): string {
  const count = steerUnreadOf(value)?.count ?? 0;
  const what = count === 1 ? "1 steer" : `${count} steers`;
  return `The agent did not read ${what} in 10 minutes.`;
}

/** The words for each `on`, for "waiting on CI". */
export const WAITING_ON_LABELS: Readonly<Record<AgentWaitingOn, string>> = {
  ci: "CI",
  review: "a review",
  deploy: "a deploy",
  member: "a person",
  agent: "another agent",
};

/**
 * "waiting on CI · about 25 min", from the wait of a run. The minutes round
 * up, so a wait of 30 seconds still reads "about 1 min". With no wait, or an
 * `on` the client does not know, it reads "waiting".
 */
export function waitingText(
  waiting?: Pick<AgentWaiting, "on" | "until"> | null,
  nowMs: number = Date.now(),
): string {
  const label = waiting && Object.prototype.hasOwnProperty.call(WAITING_ON_LABELS, waiting.on)
    ? WAITING_ON_LABELS[waiting.on]
    : null;
  if (!label) return "waiting";
  const until = Date.parse(waiting?.until ?? "");
  if (Number.isNaN(until)) return `waiting on ${label}`;
  const minutes = Math.max(1, Math.ceil((until - nowMs) / 60_000));
  return `waiting on ${label} · about ${minutes} min`;
}

/** What `GET /projects/agent-runs/{run_id}` gives, after `normalizeRunDetail`. */
export interface AgentRunDetail {
  run: AgentRun;
  activities: AgentActivity[];
  /** The `seq` to send as `after` next, or null when the run has none. */
  cursor: number | null;
}

/** The body of `POST /projects/agent-runs/{run_id}/activities` from a member. */
export interface AgentPromptBody {
  type: "prompt";
  body?: string;
  selected?: string[];
  signal?: "stop";
  idempotency_key: string;
}

/**
 * The body of `POST /projects/tasks/{task_id}/agent-runs` from a member
 * (EA-12d): one of their own live connections, and the first `prompt`.
 */
export interface AgentStartBody {
  connection_id: string;
  body: string;
  idempotency_key: string;
  /** FORGE-9c: start a NEW run, and answer 409 when the member has an open one. */
  new_run?: true;
}

/** The answer of a start. `created` is false when an open run answered. */
export interface AgentStartResult {
  run: AgentRun;
  created: boolean;
}

/* ── The wire readers ────────────────────────────────────────────────────── */

/**
 * Read the detail route in either shape. ASSUMED: the spec says "the run
 * and its activities", which can be `{run, activities}` or the run's own
 * fields with `activities` beside them.
 */
export function normalizeRunDetail(raw: unknown): AgentRunDetail {
  const body = (raw ?? {}) as Record<string, unknown>;
  const activities = Array.isArray(body.activities)
    ? (body.activities as AgentActivity[])
    : [];
  const run = (body.run && typeof body.run === "object" ? body.run : body) as AgentRun;
  const cursor = typeof body.cursor === "number" ? body.cursor : null;
  return { run, activities, cursor };
}

/** The runs list, in either `{rows}` or bare-array form. */
export function agentRunRows<T>(raw: unknown): T[] {
  return agentRunRowsOrNull<T>(raw) ?? [];
}

/** The same, and `null` for an answer that holds no list at all. */
export function agentRunRowsOrNull<T>(raw: unknown): T[] | null {
  if (Array.isArray(raw)) return raw as T[];
  const rows = (raw as { rows?: unknown } | null)?.rows;
  return Array.isArray(rows) ? (rows as T[]) : null;
}

/** A fresh idempotency key for one write. */
export function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `k-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
}

/* ── Names ───────────────────────────────────────────────────────────────── */

/**
 * WS-55 EA-13a (spec §12.2 item 1, EA3-45, EA3-47). The curated name of a
 * client stamp. A stamp is `mcp:<host>:<slug>` for a client with a metadata
 * document, or the legacy `mcp:<host>`. This map is `CLIENT_LABELS` of
 * `acb_auth/agent_oauth.py`, key for key. `tests/fixtures/agent_client_names.json`
 * holds both, and `agentRuns.test.ts` and `test_agent_client_stamp.py` fail
 * when either map differs from it.
 *
 * ⚠️ The self-declared `client_name` of a document never names a client here.
 * Any host can publish a document that says "Claude Code".
 */
export const CLIENT_LABELS: Readonly<Record<string, string>> = {
  "claude.ai:claude-code": "Claude Code",
  // The legacy host stamp. It is true for every client on that host.
  "claude.ai": "Claude",
};

/** WS-55 EA-19b (spec §10.9). The start of a box stamp. */
export const BOX_STAMP_PREFIX = "mcp:box:";

/** True for a box stamp, `mcp:box:<slug>-<8 hex>` (EA-19b). */
export function isBoxStamp(via?: string | null): boolean {
  return (via ?? "").trim().toLowerCase().startsWith(BOX_STAMP_PREFIX);
}

/**
 * The name of a client stamp. A known stamp reads its label. Else the label
 * of its host, else the host itself, so `mcp:evil.example:claude-code` reads
 * "evil.example". An empty value reads "Agent". EA-19b: a box stamp
 * `mcp:box:<slug>-<8 hex>` reads "Box <slug>", and `mcp:box:<8 hex>` reads
 * "Box". BOX-ON-3: a slug that holds `mbt-` and 8 more characters reads
 * "Box". The rule of `agent_oauth.client_label`.
 */
export function clientName(via?: string | null): string {
  const raw = (via ?? "").trim().toLowerCase();
  if (raw.startsWith(BOX_STAMP_PREFIX)) {
    const tail = raw.slice(BOX_STAMP_PREFIX.length);
    // BOX-ON-3: a stamp made from a name that held a box token reads "Box".
    // `mbt_` folds to `mbt-` in a slug. The rule of `agent_oauth._BOX_SLUG_TOKEN`.
    const named = /^(.+)-[0-9a-f]{8}$/.exec(tail);
    if (/mbt-[a-z0-9-]{8}/.test(named ? named[1] : tail)) return "Box";
    if (named) return `Box ${named[1]}`;
    return !tail || /^[0-9a-f]{8}$/.test(tail) ? "Box" : `Box ${tail}`;
  }
  const body = raw.startsWith("mcp:") ? raw.slice(4) : raw;
  // An own key only: `mcp:constructor` must not read a property of Object.
  const label = (key: string) =>
    Object.prototype.hasOwnProperty.call(CLIENT_LABELS, key) ? CLIENT_LABELS[key] : null;
  // A body with more than one colon is an IPv6 host stamp: the gateway adds
  // no slug to an IPv6 host, so the whole body is the host.
  const host = (body.match(/:/g) ?? []).length > 1 ? body : body.split(":")[0];
  return label(body) ?? label(host) ?? (host || "Agent");
}

/** WS-MCP SW-7b. The most characters of a session label, as the gateway caps it. */
export const AGENT_LABEL_MAX = 40;

/**
 * WS-MCP SW-7b (`agent_coordination.md` §3.7 item 2). The label of an agent
 * session, cleaned again here: no control or format character, one space for
 * each run of white space, and at most `AGENT_LABEL_MAX` characters. Null
 * when nothing is left. The gateway cleans it first, by the same rules.
 */
export function agentLabelText(label?: string | null): string | null {
  if (typeof label !== "string") return null;
  const text = label
    .replace(/[\p{Cc}\p{Cf}]/gu, (ch) => (/\s/.test(ch) ? " " : ""))
    .replace(/\s+/g, " ")
    .trim();
  const shown = Array.from(text).slice(0, AGENT_LABEL_MAX).join("").trim();
  return shown || null;
}

/**
 * WS-MCP SW-7b. The client name with the label of the session beside it:
 * "Claude Code (backend-worker-3)". The curated client name always comes
 * first, so a label never takes its place. With no label, the client name.
 */
export function withAgentLabel(client: string, label?: string | null): string {
  const shown = agentLabelText(label);
  return shown ? `${client} (${shown})` : client;
}

/* ── The honest timeline (EA-13b) ─────────────────────────────────────────── */

/** The `via` of a row that the GitHub App wrote (`github_integration.md` §12.4). */
export const GITHUB_VIA = "github";
/** The `created_by` of a row that the GitHub App wrote. */
export const GITHUB_ACTOR = "system:github";

/**
 * WS-55 EA-13b (spec §12.2 item 5, EA3-44). The ONE label of a `via` stamp:
 * the client label of EA-13a for `mcp:…`, and "GitHub" for `github`. Null
 * for every other stamp, the chat's `chat:projects-assistant` too, and for no
 * stamp, which is a person's own act.
 */
export function viaLabel(via?: string | null): string | null {
  const raw = (via ?? "").trim().toLowerCase();
  if (raw === GITHUB_VIA) return "GitHub";
  if (raw.startsWith("mcp:")) return clientName(raw);
  return null;
}

/** The parts of a timeline row that the stamp decides. */
export interface ActivityAttribution {
  /** "GitHub" for a row of the GitHub App. Null: the byline names the author. */
  who: string | null;
  /** `through Claude Code` for an act through an agent. Null for a person's act. */
  through: string | null;
  /** The sentence of a GitHub merge row, which replaces the row's text. */
  reason: string | null;
}

/** The fields of one timeline row that `activityAttribution` reads. */
export interface AttributedRow {
  created_by?: string | null;
  meta?: Record<string, unknown> | null;
}

/**
 * The byline and the text of one timeline row, by its stamp (EA3-44).
 *
 * - A row whose `meta.via` starts with `mcp:` reads "through <client>": a
 *   comment, a status move, an assignment, a claim and a link alike. So
 *   "Ravi through Claude Code" sits above "moved this to In review".
 * - A row of `system:github` reads "GitHub". Its merge row (§12.4 of
 *   `github_integration.md`) reads "GitHub moved this to Done after
 *   owner/repo#12 merged".
 * - A person's own row, and a chat row, get nothing.
 */
export function activityAttribution(row: AttributedRow): ActivityAttribution {
  const meta = row.meta ?? {};
  const via = typeof meta.via === "string" ? meta.via.trim().toLowerCase() : "";
  const fromGithub = (row.created_by ?? "").trim().toLowerCase() === GITHUB_ACTOR;
  return {
    who: fromGithub ? "GitHub" : null,
    through: via.startsWith("mcp:") ? `through ${clientName(via)}` : null,
    reason: fromGithub ? githubMergeReason(meta) : null,
  };
}

/**
 * "GitHub moved this to Done after owner/repo#12 merged", from the `github`
 * object of a merge row's meta. Null when the row names no pull request. The
 * lane name is `meta.to` when the row carries one, else "Done".
 */
export function githubMergeReason(meta: Record<string, unknown>): string | null {
  const gh = meta.github;
  if (!gh || typeof gh !== "object") return null;
  const { repo, number } = gh as { repo?: unknown; number?: unknown };
  if (typeof repo !== "string" || !repo.trim()) return null;
  if (typeof number !== "number" || !Number.isInteger(number) || number < 1) return null;
  const lane = typeof meta.to === "string" && meta.to.trim() ? meta.to.trim() : "Done";
  return `GitHub moved this to ${lane} after ${repo.trim()}#${number} merged`;
}

/** A member's display name: the directory label, else the address's local part. */
export function personName(
  email?: string | null,
  labels?: ReadonlyMap<string, string>,
): string {
  const raw = (email ?? "").trim();
  if (!raw) return "";
  const label = labels?.get(raw);
  if (label && label.trim()) return label.trim();
  const local = raw.split("@")[0] || raw;
  return local
    .split(/[._-]+/)
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

/** The first name only, for "Waiting for Priya". */
export function firstName(
  email?: string | null,
  labels?: ReadonlyMap<string, string>,
): string {
  return personName(email, labels).split(/\s+/)[0] ?? "";
}

/* ── The pill ────────────────────────────────────────────────────────────── */

export interface AgentPillFacts {
  /** `mcp:<slug>` of the run, when the caller knows it. */
  clientVia?: string | null;
  /** SW-7b. The label of the run's agent session. The card line shows it. */
  agentLabel?: string | null;
  /** The run's member, when the caller knows it. */
  memberEmail?: string | null;
  /** The newest thought, for the tooltip of "working". */
  thought?: string | null;
  /**
   * EA-13d (EA3-41). `agent_note` of the row: the first line of the newest
   * thought, response or question. It shows on hover, whatever the state.
   */
  note?: string | null;
  /**
   * EA-13d (EA3-50). The person who looks at the card. An `awaiting` run reads
   * "Needs you" to the run's member and "Waiting for <first name>" to everyone
   * else. Without it, the pill reads as it did before EA-13d.
   */
  viewerEmail?: string | null;
  /**
   * SW-121e3. The server says nobody can answer the open question
   * (`open_elicitation.addressee_gone`). An `awaiting` pill then reads
   * `ASK_AGAIN_TEXT`, neither "Needs you" nor "Waiting for <name>".
   */
  gone?: boolean;
  /**
   * FORGE-10c. The run panel read that the agent of this run stopped before it
   * finished (`isStopped`). The open state of the run is then old.
   */
  stopped?: boolean;
  /**
   * FORGE-4c-2. The run panel read that the machine of the agent is silent and
   * that no agent read the answer. The pill may not say that one picks it up.
   */
  silent?: boolean;
  /** Task 7417. An agent took the start, so the pill may not say that it waits in a queue. */
  taken?: boolean;
  labels?: ReadonlyMap<string, string>;
  /** Task 1045a. The wait of a `waiting` run: `agent_waiting` of the row. */
  waiting?: Pick<AgentWaiting, "on" | "until"> | null;
  /** Task 1045c. `agent_stranded` of the row: the open strand of the run. */
  stranded?: AgentStrandFacts | null;
  /** SW-32. The plan of the run, as `agent_plan` of the row. */
  plan?: AgentPlanSummary | null;
  /** The clock for the minutes of a wait. Tests pass it. */
  nowMs?: number;
}

/**
 * SW-121e3. True when the run of the task *taskId* waits on a question that
 * nobody can answer: the server's key `open_elicitation.addressee_gone`, on a
 * run that is still open. The task panel holds this fact in its own state, not
 * in the task row, so a save of the row cannot drop it. False for no run, a run
 * of another task, an ended or answered run, and a live question.
 */
export function runIsGone(
  run: Pick<AgentRun, "task_id" | "status" | "open_elicitation"> | null | undefined,
  taskId: string,
): boolean {
  if (!run || run.task_id !== taskId) return false;
  if (run.status !== "awaiting" && run.status !== "in_progress") return false;
  return run.open_elicitation?.addressee_gone === true;
}

/**
 * SW-121e3. The body of the reporting effect of `useRunGone`. It reports
 * (*taskId*, true) when *gone*, and gives back the cleanup that reports
 * (*taskId*, false). *callback* is read when it reports, so the newest
 * callback answers. Nothing reports for a run that is not gone.
 */
export function goneReport(
  callback: () => ((taskId: string, gone: boolean) => void) | undefined,
  taskId: string,
  gone: boolean,
): (() => void) | undefined {
  if (!gone) return undefined;
  callback()?.(taskId, true);
  return () => callback()?.(taskId, false);
}

/** SW-121e3. The pill of a question that nobody can answer. The agent must ask again. */
export const ASK_AGAIN_TEXT = "Ask again";
export const ASK_AGAIN_TITLE = "Nobody can answer this question. The agent must ask again.";

export interface AgentPillText {
  text: string;
  /** The tooltip. */
  title: string;
}

/**
 * The pill's words, by the table in §12.1. A task row carries only
 * `agent_state`, so a row with no client or member reads a generic name
 * ("Agent", "a person"). The task detail knows both, from the run.
 */
export function agentPillText(
  state: AgentState,
  facts: AgentPillFacts = {},
): AgentPillText {
  const client = clientName(facts.clientVia);
  // Before the note: the last words of a stopped agent say that it works.
  if (facts.stopped === true) return { text: `${client} stopped`, title: STOPPED_COPY.one(client) };
  if (facts.silent === true) return { text: SILENT_COPY.pill, title: SILENT_COPY.saved };
  const member = firstName(facts.memberEmail, facts.labels);
  const answer = pillText(state, facts, client, member);
  // The agent's newest line is the better hover than a sentence about the
  // state, so it takes the title when the row carries one (EA3-41).
  const note = facts.note?.trim();
  return note ? { ...answer, title: note } : answer;
}

/* ── Ready (FORGE-W8, `metorite_forge.md` §11.6a) ───────────────────────── */

/** The word of a task whose agent session ended and that the viewer did not open since. */
export const READY_TEXT = "Ready";
export const READY_TITLE = "The agent finished. Open the task to see the results.";

/** A count from the server, as a whole number that is not below zero. */
function countOf(n: unknown): number {
  return typeof n === "number" && Number.isFinite(n) && n > 0 ? Math.floor(n) : 0;
}

/** "1 link" or "2 links". Zero gives an empty string. */
function counted(n: number, one: string, many: string): string {
  return n === 0 ? "" : `${n} ${n === 1 ? one : many}`;
}

/**
 * The words of the Ready chip. A link is a row of Related that the session
 * added: a pull request, a web address or a task link (`agent_results.py`).
 * The server counts them together, so the chip says "link". A zero count is
 * left out, and with no result the chip says "Ready" alone.
 */
export function agentReadyText(counts: { files?: unknown; links?: unknown }): AgentPillText {
  const parts = [
    counted(countOf(counts.links), "link", "links"),
    counted(countOf(counts.files), "file", "files"),
  ].filter(Boolean);
  const text = parts.length ? `${READY_TEXT} · ${parts.join(", ")}` : READY_TEXT;
  return { text, title: READY_TITLE };
}

/** Whether *viewer* is the member of the run (case-insensitive). */
function isViewer(member?: string | null, viewer?: string | null): boolean {
  const who = (viewer ?? "").trim().toLowerCase();
  return Boolean(who) && (member ?? "").trim().toLowerCase() === who;
}

function pillText(
  state: AgentState,
  facts: AgentPillFacts,
  client: string,
  member: string,
): AgentPillText {
  switch (state) {
    case "awaiting":
      if (facts.gone === true) return { text: ASK_AGAIN_TEXT, title: ASK_AGAIN_TITLE };
      if (isViewer(facts.memberEmail, facts.viewerEmail)) {
        // EA3-50: the question is the viewer's to answer.
        return {
          text: "Needs you",
          title: `${client} asked a question and waits for your answer`,
        };
      }
      return {
        text: member ? `Waiting for ${member}` : "Waiting for an answer",
        title: `${client} asked a question and waits for an answer`,
      };
    case "answered":
      return {
        text: "Answered · agent picks up next",
        title: `${client} reads the answer at its next step`,
      };
    case "working":
      return {
        text: `${client} working`,
        title: facts.thought?.trim() || `${client} works on this task`,
      };
    case "waiting":
      // Task 1045a: the agent said that it waits, so the run is not idle.
      return {
        text: `${client} waiting`,
        title: `${client} ${waitingText(facts.waiting, facts.nowMs)}`,
      };
    case "queued":
      if (facts.taken === true) {
        return { text: `${client} has it`, title: "An agent has this task. Its first message is not here yet." };
      }
      return {
        text: `Queued for ${client}`,
        title: `${client} starts this session at its next start`,
      };
    case "stale":
      return {
        text: `${client} idle`,
        title: `${client} sent nothing for 5 minutes`,
      };
    case "stopping":
      return {
        text: "Stopping",
        title: `${client} stops at its next step`,
      };
    case "failed":
      return {
        text: "Agent failed",
        title: `The session of ${client} failed`,
      };
  }
}

/** A value from the wire → a known state, or null. Never throws. */
export function asAgentState(value: unknown): AgentState | null {
  return (AGENT_STATE_VALUES as readonly unknown[]).includes(value)
    ? (value as AgentState)
    : null;
}

/* ── The run panel ───────────────────────────────────────────────────────── */

export function isOpenRun(run: AgentRun): boolean {
  return (OPEN_RUN_STATUSES as readonly string[]).includes(run.status);
}

/**
 * The run the task detail shows, by the pill's rule (§12.1, "The task
 * pill"): an open `awaiting` run, else an open `answered` run, else the
 * newest open run. A newer run of another member must not hide a question.
 * With no open run, a newest run that failed shows until a newer run
 * exists (EA12-12). `runs` comes newest first.
 */
export function runToShow(runs: readonly AgentRun[]): AgentRun | null {
  const openRuns = runs.filter(isOpenRun);
  const open =
    openRuns.find((r) => r.state === "awaiting") ??
    openRuns.find((r) => r.state === "answered") ??
    openRuns[0];
  if (open) return open;
  const newest = runs[0];
  return newest && newest.status === "failed" ? newest : null;
}

/** Add new activities to the ones held, by `seq`, with no duplicate. */
export function mergeActivities(
  held: readonly AgentActivity[],
  incoming: readonly AgentActivity[],
): AgentActivity[] {
  const bySeq = new Map<number, AgentActivity>();
  for (const a of held) bySeq.set(a.seq, a);
  for (const a of incoming) bySeq.set(a.seq, a);
  return [...bySeq.values()].sort((a, b) => a.seq - b.seq);
}

/** The highest `seq` held, for the next `after`. */
export function lastSeq(activities: readonly AgentActivity[]): number | undefined {
  return activities.length ? activities[activities.length - 1].seq : undefined;
}

/** The newest `thought` or `action`, as one line. */
export function newestEphemeral(activities: readonly AgentActivity[]): string | null {
  const a = newestEphemeralActivity(activities);
  if (!a) return null;
  if (a.type === "action" && a.content.action?.trim()) return `Running ${a.content.action.trim()}`;
  return a.content.body?.trim() || null;
}

/**
 * The activity of the run panel's line: the newest thought with text, or the
 * newest action with a name or text. `newestEphemeral` reads its words, and
 * CIV-14b draws its images beside them.
 */
export function newestEphemeralActivity(
  activities: readonly AgentActivity[],
): AgentActivity | null {
  for (let i = activities.length - 1; i >= 0; i -= 1) {
    const a = activities[i];
    if (a.type === "thought" && a.content.body?.trim()) return a;
    if (a.type === "action") {
      // SW-32: a plan write is a heartbeat, not a line to read.
      if (a.content.action?.trim() === "set_run_plan") continue;
      if (a.content.action?.trim() || a.content.body?.trim()) return a;
    }
  }
  return null;
}

/* ── Images on a question (CIV-14b, §12.9) ───────────────────────────────── */

/** The most images that one activity carries (`agent_oauth.ACTIVITY_IMAGES_MAX`). */
export const AGENT_IMAGES_MAX = 4;

const ID_SHAPE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * The served path of a file: a path of this origin (one `/`, never `//`) that
 * ends in `/attachments/<id>/<name>`, with no query, fragment or backslash.
 */
const SERVED_PATH = /^\/(?!\/)[^?#\\]*\/attachments\/([0-9a-f-]{36})\/[^/?#\\]*$/i;

/**
 * The URL of one image: the cookie serve route that the gateway gives
 * (`attachments.served_url`, `GET /projects/attachments/{id}/{name}` through
 * the BFF proxy), so the member's session decides who reads it. It must be a
 * path of this origin that names the same id, or the image does not draw.
 * `attachmentImageUrl` then writes a name segment that needs no escape. Every
 * `/api/projects/` path of the Projects UI sits in the client
 * (`test_projects_ui_actions.py`), so the answer is the one source.
 */
export function agentImageUrl(image: AgentImage): string | null {
  const served = typeof image.url === "string" ? SERVED_PATH.exec(image.url) : null;
  if (!served || served[1].toLowerCase() !== image.attachment_id.toLowerCase()) return null;
  return attachmentImageUrl(image.url as string, image.name.trim() || "image");
}

/**
 * The images of an activity, as rows of the one attachment viewer. Each row
 * needs an id in the shape of an id and a type that the app shows as an
 * image. SVG never is one (`preview.ts`). At most `AGENT_IMAGES_MAX`, in the
 * order the agent sent them. The card never reads the bytes path of the MCP.
 */
export function activityImages(
  activity: Pick<AgentActivity, "content"> | null | undefined,
): AttachmentRow[] {
  const raw = activity?.content?.attachments;
  if (!Array.isArray(raw)) return [];
  const out: AttachmentRow[] = [];
  for (const item of raw) {
    if (!item || typeof item !== "object") continue;
    const id = typeof item.attachment_id === "string" ? item.attachment_id : "";
    const mime = typeof item.mime === "string" ? item.mime : "";
    if (!ID_SHAPE.test(id) || previewKind(mime) !== "image") continue;
    if (out.some((row) => row.attachment_id === id)) continue;
    const name = typeof item.name === "string" ? item.name : "";
    const size = typeof item.size === "number" && Number.isFinite(item.size) ? item.size : 0;
    const url = agentImageUrl({ attachment_id: id, name, mime, size, url: item.url });
    if (!url) continue;
    out.push({ attachment_id: id, kind: "image", name: name || "image", mime, size, url });
    if (out.length === AGENT_IMAGES_MAX) break;
  }
  return out;
}

/** The newest elicitation of the run, from the activities or the run row. */
export function latestElicitation(
  activities: readonly AgentActivity[],
  run?: AgentRun | null,
): AgentActivity | null {
  for (let i = activities.length - 1; i >= 0; i -= 1) {
    if (activities[i].type === "elicitation") return activities[i];
  }
  return run?.open_elicitation ?? run?.elicitation ?? null;
}

/** The member's prompt that answers this elicitation, if one exists. */
export function answerTo(
  activities: readonly AgentActivity[],
  elicitation: AgentActivity,
): AgentActivity | null {
  // SW-43. An answer that a marker prompt took back is no answer.
  const taken = new Set(
    activities.map((a) => a.content.withdraws).filter((id): id is string => Boolean(id)),
  );
  for (let i = activities.length - 1; i >= 0; i -= 1) {
    const a = activities[i];
    if (
      a.type === "prompt" &&
      a.in_reply_to === elicitation.id &&
      a.signal !== "stop" &&
      !a.content.withdrawn &&
      !taken.has(a.id)
    ) {
      return a;
    }
  }
  return null;
}

/** SW-43. The body of a withdraw: the answer to take back, and a fresh key. */
export interface WithdrawBody {
  answer_id: string;
  idempotency_key: string;
}

export function withdrawPayload(
  answerId: string,
  idempotencyKey: string = newIdempotencyKey(),
): WithdrawBody {
  return { answer_id: answerId, idempotency_key: idempotencyKey };
}

/**
 * SW-43. The line when the answer can no longer be taken back, because the
 * agent has read it. The member sends a comment to change the course.
 */
export function answerHeldLine(clientLabel: string): string {
  return `${clientLabel} has your answer. Reply below to change it.`;
}

/** The elicitation as the chat's question card reads it. */
export function cardQuestion(elicitation: AgentActivity): ElicitationQuestion {
  const options = elicitation.signal_metadata?.options ?? [];
  return {
    header: "Question",
    question: elicitation.content.body?.trim() || "The agent asks a question.",
    multiSelect: Boolean(elicitation.signal_metadata?.allow_multiple),
    allowFreeformInput: true,
    options: options.map((o) => ({
      label: o.label,
      description: o.description ?? null,
      recommended: Boolean(o.recommended),
    })),
  };
}

/** SW-43b. The words of the second step, before a costly option goes out. */
export const ARE_YOU_SURE = "Are you sure?";

function pickedOf(answers: ElicitationAnswers): { selected?: string[]; freeform?: string } {
  return answers.Question ?? Object.values(answers)[0] ?? {};
}

/**
 * SW-43b. The labels of the picked options that carry `confirm: true`. The
 * panel asks "Are you sure?" while this list is not empty, and sends nothing.
 */
export function confirmLabels(
  elicitation: AgentActivity,
  answers: ElicitationAnswers,
): string[] {
  const options = elicitation.signal_metadata?.options ?? [];
  return (pickedOf(answers).selected ?? []).filter((label) =>
    options.some((o) => o.label === label && o.confirm === true),
  );
}

/** SW-43b. The body of a replace: the answer to swap, the new options and a fresh key. */
export interface ReplaceBody {
  answer_id: string;
  selected?: string[];
  body?: string;
  idempotency_key: string;
}

export function replacePayload(
  answerId: string,
  elicitation: AgentActivity,
  answers: ElicitationAnswers,
  idempotencyKey: string = newIdempotencyKey(),
): ReplaceBody | null {
  const prompt = answerPayload(elicitation, answers, idempotencyKey);
  if (!prompt.selected?.length && !prompt.body) return null;
  const out: ReplaceBody = { answer_id: answerId, idempotency_key: idempotencyKey };
  if (prompt.selected?.length) out.selected = prompt.selected;
  if (prompt.body) out.body = prompt.body;
  return out;
}

/** SW-43b. True when any option of the question needs the "Are you sure?" step. */
export function hasConfirmOption(elicitation: AgentActivity | null | undefined): boolean {
  return (elicitation?.signal_metadata?.options ?? []).some((o) => o.confirm === true);
}

/**
 * The card's answer → the prompt body. The card picks by label, and the
 * wire wants option ids, so each label maps back to the id of its option.
 * The typed text goes in `body`.
 */
export function answerPayload(
  elicitation: AgentActivity,
  answers: ElicitationAnswers,
  idempotencyKey: string = newIdempotencyKey(),
): AgentPromptBody {
  const picked = answers.Question ?? Object.values(answers)[0] ?? {};
  const options = elicitation.signal_metadata?.options ?? [];
  const selected = (picked.selected ?? [])
    .map((label) => options.find((o) => o.label === label)?.id)
    .filter((id): id is string => Boolean(id));
  const body = picked.freeform?.trim();
  const out: AgentPromptBody = { type: "prompt", idempotency_key: idempotencyKey };
  if (selected.length) out.selected = selected;
  if (body) out.body = body;
  return out;
}

/** A free reply under the run. */
export function replyPayload(
  body: string,
  idempotencyKey: string = newIdempotencyKey(),
): AgentPromptBody {
  return { type: "prompt", body: body.trim(), idempotency_key: idempotencyKey };
}

/**
 * Stop. ASSUMED: EA12-7 says a prompt needs `selected`, `body` or both, so
 * the Stop carries a short body too. The comment row then reads it.
 */
export const STOP_BODY = "Stop requested.";

export function stopPayload(idempotencyKey: string = newIdempotencyKey()): AgentPromptBody {
  return {
    type: "prompt",
    signal: "stop",
    body: STOP_BODY,
    idempotency_key: idempotencyKey,
  };
}

/** The labels of the options that an answer picked. */
function pickedLabels(prompt: AgentActivity, elicitation: AgentActivity): string[] {
  const options = elicitation.signal_metadata?.options ?? [];
  return (prompt.content.selected ?? []).map((id) => options.find((o) => o.id === id)?.label ?? id).filter(Boolean);
}

/** The newest question and its answer, in words for a new agent, or null with no answer. */
export function answerWords(activities: readonly AgentActivity[]): { question: string; answer: string } | null {
  const question = latestElicitation(activities);
  const answer = question && answerTo(activities, question);
  if (!question || !answer) return null;
  const said = [pickedLabels(answer, question).join(", "), answer.content.body?.trim()].filter(Boolean).join("\n");
  return said ? { question: question.content.body?.trim() ?? "", answer: said } : null;
}

/** The first words of the server prompt of a new session (`HANDOFF_MARKER` of the gateway). An id follows. */
export const HANDOFF_MARKER = "ANSWER WATCHER HAND-OFF for run";

/** True for a prompt that the server wrote. No screen may offer it as the words of a person. */
export function isServerPrompt(a: AgentActivity): boolean {
  return a.type === "prompt" && (a.content.system === true || Boolean(a.content.body?.startsWith(HANDOFF_MARKER)));
}

/** The session that this one goes on from, as its server prompt names it, or null. */
export function handedFrom(activities: readonly AgentActivity[]): string | null {
  const body = activities.find(isServerPrompt)?.content.body ?? "";
  return body.startsWith(HANDOFF_MARKER) ? body.slice(HANDOFF_MARKER.length).trim().split(/\s/)[0] || null : null;
}

/** "Answered by Priya: Option A, Option B", the collapsed card's one line. */
export function answeredLine(
  prompt: AgentActivity,
  elicitation: AgentActivity,
  labels?: ReadonlyMap<string, string>,
): string {
  const who = personName(prompt.actor, labels) || "a member";
  const text = prompt.content.body?.trim();
  const parts = pickedLabels(prompt, elicitation);
  if (text) parts.push(`“${text.length > 80 ? `${text.slice(0, 79)}…` : text}”`);
  return `Answered by ${who}: ${parts.join(", ") || "no choice"}`;
}

/**
 * The state the panel shows now. The server's `state` wins. After a write
 * and before the re-read lands, the panel shows its own guess.
 */
export function panelState(run: AgentRun, optimistic?: AgentState | null): AgentState | null {
  if (optimistic) return optimistic;
  const state = asAgentState(run.state);
  if (state) return state;
  if (run.status === "failed") return "failed";
  return null;
}

/**
 * The words after a member's write fails, and whether the panel reads the
 * run again. A 409 means the run moved under the member: another member
 * answered first, or the agent stopped. A retry cannot help, so the panel
 * reads the run and shows the server's reason with no "Try again".
 */
export function writeFailure(
  status: number | undefined,
  message: string | undefined,
  failure: string,
): { text: string; reload: boolean } {
  const why = message?.trim() ?? "";
  if (status === 409) {
    return { text: why || "This session changed. It now shows the newest state.", reload: true };
  }
  return { text: `${failure}${why ? ` ${why}` : ""} Try again.`, reload: false };
}

/* ── The timeline ────────────────────────────────────────────────────────── */

/**
 * The byline mark of a comment that an agent run wrote (`meta.agent_kind`).
 * The run panel draws the interactive card, so the timeline row of an
 * elicitation stays text, with this mark, and never a second card.
 */
export function agentKindLabel(kind: unknown): string | null {
  switch (kind) {
    case "elicitation":
      return "Agent question";
    case "response":
      return "Agent reply";
    case "error":
      return "Agent error";
    case "prompt":
      return "Answer to agent";
    default:
      return null;
  }
}

/* ── The "Waiting on me" filter ──────────────────────────────────────────── */

/**
 * The fields a task row carries for agent runs. `agent_state` is in the
 * spec (EA12-10). ASSUMED and optional: `agent_client_via` and
 * `agent_member_email` name the run's client and member on the row, so a
 * row's pill can say "Waiting for Priya" and not "Waiting for an answer".
 * The run panel fills them in on the open task.
 */
export interface AgentRowFacts {
  agent_state?: AgentState | null;
  agent_client_via?: string | null;
  agent_member_email?: string | null;
  /** SW-7b. The label of the run's agent session, display data only. */
  agent_label?: string | null;
  /** SW-5. Who holds the task, from the gateway's `held_by`. Null for a free task. */
  held_by?: TaskHeldBy | null;
  assignees?: string[];
}

/**
 * §12.1: a task whose `agent_state` is `awaiting`, and whose run member is
 * the caller, or whose assignees include the caller. This slice filters the
 * rows already loaded. The server filters by the same rule (`agent_focus=waiting`),
 * so this is a paint-time guard (task #986).
 */
export function isWaitingOnMe(task: AgentRowFacts, me: string): boolean {
  if (task.agent_state !== "awaiting") return false;
  const who = me.trim().toLowerCase();
  if (!who) return false;
  if (task.agent_member_email?.trim().toLowerCase() === who) return true;
  return (task.assignees ?? []).some((a) => a.trim().toLowerCase() === who);
}

/**
 * What an empty board column, or an empty list, says while "Waiting on me"
 * is on. "Drop here" invited a drag into a lane that the filter emptied.
 */
export const WAITING_ON_ME_EMPTY = "Nothing waits on you";

/** The hint under the list's empty state while the filter is on. */
export const WAITING_ON_ME_HINT = "No agent waits for your answer on a task in this view.";

/* ── The run pill and the board's oversight (WS-55 EA-13d and EA-13e) ────── */

/**
 * The words of the run pill in the run panel's header (EA-13d, the item that
 * EA-13a deferred): `<client_name> · <host>`, for example "Claude Code ·
 * claude.ai". The name is the curated label and the host is the host that the
 * gateway verified when the member connected the client. A client that names
 * itself "Claude Code" on any other host reads as its own host, because the
 * label comes from the map and never from the client.
 */
export function runIdentity(
  run: Pick<AgentRun, "client_via" | "client_name" | "client_host" | "agent_label">,
): string {
  const name = run.client_name?.trim() || clientName(run.client_via);
  // SW-7b: the label of the session sits beside the client name.
  const shown = withAgentLabel(name, run.agent_label);
  // EA-19b: the pill of a box reads the label only. Its host is `box`.
  if (isBoxStamp(run.client_via)) return shown;
  const host = run.client_host?.trim() || hostOfStamp(run.client_via);
  return host && host.toLowerCase() !== name.toLowerCase() ? `${shown} \u00b7 ${host}` : shown;
}

/** The host part of a stamp, `mcp:claude.ai:claude-code` -> `claude.ai`. */
export function hostOfStamp(via?: string | null): string {
  const raw = (via ?? "").trim().toLowerCase();
  const body = raw.startsWith("mcp:") ? raw.slice(4) : raw;
  return (body.match(/:/g) ?? []).length > 1 ? body : body.split(":")[0];
}

/** The five counts of `GET /projects/{id}/agent-summary` (EA-13e). */
export interface AgentSummary {
  queued: number;
  working: number;
  waiting_on_you: number;
  in_review: number;
  merged_this_week: number;
}

/** The count buttons of the strip. The focus is the filter that a button sets. */
export type AgentFocus = "queued" | "working" | "waiting" | "review" | "merged";

export const AGENT_STRIP: readonly {
  focus: AgentFocus;
  field: keyof AgentSummary;
  label: string;
  icon: string;
  title: string;
}[] = [
  {
    focus: "waiting",
    field: "waiting_on_you",
    label: "Waiting on you",
    icon: "MessageCircleQuestion",
    title: "Tasks where an agent waits for your answer",
  },
  {
    focus: "working",
    field: "working",
    label: "Working",
    icon: "Bot",
    title: "Tasks that an agent works on now",
  },
  {
    focus: "queued",
    field: "queued",
    label: "Queued",
    icon: "CircleDashed",
    title: "Tasks with a request that no agent has picked up",
  },
  {
    focus: "review",
    field: "in_review",
    label: "In review",
    icon: "GitPullRequest",
    title: "Open tasks with an open or draft pull request",
  },
  {
    focus: "merged",
    field: "merged_this_week",
    label: "Merged this week",
    icon: "GitMerge",
    title: "Pull requests merged in the last 7 days",
  },
];

/** True when any count is not zero, which is when the strip draws. */
export function stripVisible(summary?: AgentSummary | null): boolean {
  return Boolean(summary) && AGENT_STRIP.some((item) => (summary?.[item.field] ?? 0) > 0);
}

/**
 * SW-5: the two hold filters of the board. They ride the same `agent_focus`
 * parameter, so the server takes one of them, or one strip focus, at a time.
 * `held`: an AI session holds the task now. `free`: none does, and the
 * server reads the `unheld` rule of the lease (`filters.unheld_clause`).
 */
export type HoldFocus = "held" | "free";

export const HOLD_FILTERS: readonly { focus: HoldFocus; label: string; icon: string; title: string }[] = [
  {
    focus: "held",
    label: "Held by an agent",
    icon: "Bot",
    title: "Tasks that an AI session holds now",
  },
  {
    focus: "free",
    label: "Free",
    icon: "CircleDashed",
    title: "Tasks that no AI session holds. An agent may claim them.",
  },
];

/** The one focus the page and the server take: a strip focus or a hold filter. */
export type AnyAgentFocus = AgentFocus | HoldFocus;

export function isHoldFocus(focus: AnyAgentFocus | null | undefined): focus is HoldFocus {
  return focus === "held" || focus === "free";
}

/** Does an AI session hold the task now? A held task whose lease ended is free. */
export function isHeldByAgent(task: AgentRowFacts): boolean {
  return Boolean(task.held_by) && task.held_by?.stale !== true;
}

/** The states that read as "working" on the strip and on the filter. */
const WORKING_AGENT_STATES: readonly string[] = ["working", "answered", "stale", "waiting"];

/** The row facts that the oversight filters read. */
export interface AgentOversightFacts extends AgentRowFacts {
  agent_worked?: boolean | null;
  completed_at?: string | null;
  pr?: { state?: string | null; merged_at?: string | null } | null;
}

/**
 * "Agent work" (EA3-49): the gateway's `agent_worked` flag, which reads the one
 * predicate of `agent_worked.py`. The toggle sends `agent_worked` to the
 * server, and this guards the paint of rows held from before a switch.
 */
export function isAgentWork(task: AgentOversightFacts): boolean {
  return task.agent_worked === true;
}

/**
 * The rows that a count button of the strip stands for. The strip counts over
 * the whole project on the server. The list filters by the SAME rule on the
 * server too (`agent_focus`, `filters.agent_focus_clause`), so the number and
 * the rows agree. This function only guards the paint: it drops a row held from
 * the read before a switch of focus (task #986).
 */
export function matchesAgentFocus(
  task: AgentOversightFacts,
  focus: AnyAgentFocus,
  me: string,
  nowMs: number = Date.now(),
): boolean {
  switch (focus) {
    case "held":
      return isHeldByAgent(task);
    case "free":
      return !isHeldByAgent(task);
    case "waiting":
      return isWaitingOnMe(task, me);
    case "queued":
      return task.agent_state === "queued";
    case "working":
      return WORKING_AGENT_STATES.includes(task.agent_state ?? "");
    case "review":
      return (task.pr?.state === "open" || task.pr?.state === "draft") && !task.completed_at;
    case "merged": {
      const at = Date.parse(task.pr?.merged_at ?? "");
      return task.pr?.state === "merged" && !Number.isNaN(at) && nowMs - at <= 7 * 86_400_000;
    }
  }
}

/** The lanes of "Group by agent state" (EA3-43), in this order. */
export const AGENT_LANES: readonly { key: string; label: string }[] = [
  { key: "awaiting", label: "Needs you" },
  { key: "answered", label: "Answered" },
  { key: "working", label: "Working" },
  { key: "waiting", label: "Waiting" },
  { key: "queued", label: "Queued" },
  { key: "stale", label: "Idle" },
  { key: "stopping", label: "Stopping" },
  { key: "failed", label: "Failed" },
  { key: "none", label: "No agent" },
];

/**
 * AMR-4: the word of an ended state that the Agents view draws. It is not a
 * lane of `AGENT_LANES`, so the "Agent work" board gets no new column.
 */
export const AGENT_ENDED_WORDS: Record<string, string> = { completed: "Done" };

/** The lane key of a task row: its state, or `none`. An unknown state is `none`. */
export function agentLaneKey(state?: string | null): string {
  return state && AGENT_LANES.some((lane) => lane.key === state) ? state : "none";
}

/** What an empty board column, or an empty list, says while "Agent work" is on. */
export const AGENT_WORK_EMPTY = "No agent work here";

/** The hint under the list's empty state while "Agent work" is on. */
export const AGENT_WORK_HINT = "No task in this view has an agent run or an act through an agent.";

/* ── The archive request (EA-6g, EA3-33 and EA3-40) ──────────────────────── */

/** The `kind` of a typed archive request, as the gateway writes it. */
export const ARCHIVE_REQUEST_KIND = "archive_task";

/** `content_metadata.request` of an archive request. */
export interface ArchiveRequest {
  kind: string;
  /** The server stamps it 24 hours after the request. */
  expires_at?: string | null;
}

/** The two answers of the run's member. They are the option ids too. */
export type ArchiveDecision = "approve" | "decline";

/** The body of `POST /projects/agent-runs/{run_id}/archive-approval`. */
export interface ArchiveApprovalBody {
  decision: ArchiveDecision;
  idempotency_key: string;
}

/** The answer of the approval route. `archived` is true after an approve. */
export interface ArchiveApprovalResult {
  activity?: AgentActivity | null;
  run?: AgentRun | null;
  created?: boolean;
  archived: boolean;
  /** The archived task row after an approve, else null. */
  task?: { archived_at?: string | null } | null;
}

/** The title of the member's card, in place of "Question". */
export const ARCHIVE_CARD_TITLE = "Archive request";

/** The line beside the member's Submit. */
export const ARCHIVE_HINT = "Approve archives this task. Its subtasks stay where they are.";

/**
 * What every member reads after the request expired. The run does not stay
 * stuck: the member may decline it, and any member may reply (fix round 1).
 */
export const ARCHIVE_EXPIRED_TEXT = "This archive request expired. Nothing was archived.";

/** The line under the expired text, for the run's member. */
export const ARCHIVE_EXPIRED_HINT = "Decline it to close it, or reply to the agent below.";

/** The typed archive request of an elicitation, or null for any other one. */
export function archiveRequestOf(activity?: AgentActivity | null): ArchiveRequest | null {
  if (!activity || activity.type !== "elicitation") return null;
  const request = activity.content_metadata?.request;
  return request && request.kind === ARCHIVE_REQUEST_KIND ? request : null;
}

/**
 * True when the request is past its `expires_at`. A stamp that does not
 * parse reads as expired, as the gateway reads it, so no button shows.
 */
export function archiveExpired(request: ArchiveRequest, now: number = Date.now()): boolean {
  const at = Date.parse(request.expires_at ?? "");
  return Number.isNaN(at) || now >= at;
}

/* ── One AI for each task: held by, and release (EA-14a) ──────────────────── */

/** The words of the release control and its confirm. One place, so a test reads them. */
export const RELEASE_COPY = {
  button: "Release",
  title: "Release this task?",
  confirm: "Release task",
  failure: "Could not release the task.",
} as const;

/** The confirm text. It names the client, and says what stays. */
export function releaseBody(clientLabel: string): string {
  return `${clientLabel} gives this task up. The assignees stay. The task moves back to To Do, or to In progress while a pull request is open. Another agent can then take it.`;
}

/**
 * The time of "since". The clock time for a hold of today, else the day and
 * the month. *timeZone* is for a test. The page leaves it out, so the member
 * reads their own clock. A stamp that does not parse gives null.
 */
export function sinceText(
  iso: string | null | undefined,
  nowMs: number = Date.now(),
  timeZone?: string,
): string | null {
  const at = Date.parse(iso ?? "");
  if (Number.isNaN(at)) return null;
  const day = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone });
  if (day.format(at) !== day.format(nowMs)) return day.format(at);
  return new Intl.DateTimeFormat("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone,
  }).format(at);
}

/**
 * SW-5. The ONE holder line of a held task: "Worked by <client> for <member>
 * since <time>". The task card and the run panel both draw it (task 3913), so
 * one fact has one wording. *labels* maps an address to a display name, as
 * the pill does. The gateway's own `member_name` comes next, then the address.
 * A hold with no start time drops "since". *agentLabel* is the SW-7b session
 * label, beside the client: "Worked by Claude Code (backend-worker-3) for ...".
 */
export function holderLine(
  held: TaskHeldBy,
  labels?: ReadonlyMap<string, string>,
  nowMs: number = Date.now(),
  timeZone?: string,
  agentLabel?: string | null,
): string {
  const who =
    labels?.get(held.member.trim().toLowerCase()) || held.member_name?.trim() || held.member;
  const client = held.client_name?.trim() || clientName(held.client_via);
  const since = sinceText(held.since, nowMs, timeZone);
  return `Worked by ${withAgentLabel(client, agentLabel)} for ${who}${since ? ` since ${since}` : ""}`;
}

/**
 * The holder line of the run panel: `holderLine` for an open run. "since" is
 * the run's `started_at`, the same stamp as the card's `held_by.since`
 * (`held_by_of` reads `COALESCE(started_at, created_at)` of that run).
 */
export function heldByLine(
  run: Pick<
    AgentRun,
    | "member_email"
    | "member_name"
    | "client_via"
    | "client_name"
    | "client_host"
    | "agent_label"
    | "started_at"
    | "created_at"
  >,
  labels?: ReadonlyMap<string, string>,
  nowMs: number = Date.now(),
  timeZone?: string,
): string {
  return holderLine(
    {
      member: run.member_email,
      member_name: run.member_name,
      client_via: run.client_via,
      client_name: run.client_name,
      // The card's `held_by.since` is COALESCE(started_at, created_at) of the
      // same run (`held_by_of`), so a queued run with no start reads the same.
      since: run.started_at ?? run.created_at ?? null,
    },
    labels,
    nowMs,
    timeZone,
    run.agent_label,
  );
}

/** The word beside the line when the lease ended. */
export const STALE_HOLD_TEXT = "stale";

/** SW-4. Whether the next claim can take the task: the server's holder-free answer. */
export function runHolderFree(run: Pick<AgentRun, "holder_free" | "lease_expired">): boolean {
  return run.holder_free ?? run.lease_expired ?? false;
}

/**
 * H-409 item 2 (task 748). The permission that lets a person release the
 * run of another member. It is the slug of the gateway's
 * `agent_runs.RELEASE_ADMIN_PERMISSION`, and a Python fence holds the two
 * equal. Ending a run is a write, so `admin:members:read` does not give it
 * (owner, Q5 of `agent_coordination.md` §8).
 */
export const RELEASE_ADMIN_PERMISSION = "admin:members:manage";

/**
 * May the caller release this run? The run's member, an assignee of the
 * task, or a holder of `RELEASE_ADMIN_PERMISSION` (`isAdmin`), as the
 * gateway checks. The server decides in the end.
 */
export function canReleaseRun(
  run: Pick<AgentRun, "member_email" | "status">,
  opts: { me?: string | null; isAdmin?: boolean; assignees?: readonly string[] | null },
): boolean {
  if (!(OPEN_RUN_STATUSES as readonly string[]).includes(run.status)) return false;
  if (opts.isAdmin) return true;
  const who = (opts.me ?? "").trim().toLowerCase();
  if (!who) return false;
  if (run.member_email.trim().toLowerCase() === who) return true;
  return (opts.assignees ?? []).some((a) => a.trim().toLowerCase() === who);
}

/** Is *me* the run's member? Only that member answers an archive request. */
export function isRunMember(run: Pick<AgentRun, "member_email">, me?: string | null): boolean {
  const who = (me ?? "").trim().toLowerCase();
  return Boolean(who) && run.member_email.trim().toLowerCase() === who;
}

/**
 * The archive request as the question card reads it: the server's two
 * options and no free text, because the approval takes a decision only.
 */
export function archiveCardQuestion(elicitation: AgentActivity): ElicitationQuestion {
  return { ...cardQuestion(elicitation), allowFreeformInput: false, multiSelect: false };
}

/** The card's answer → the decision, by the label of the picked option. */
export function archiveDecisionOf(
  elicitation: AgentActivity,
  answers: ElicitationAnswers,
): ArchiveDecision | null {
  const picked = answers.Question ?? Object.values(answers)[0] ?? {};
  const label = (picked.selected ?? [])[0];
  const id = (elicitation.signal_metadata?.options ?? []).find((o) => o.label === label)?.id;
  return id === "approve" || id === "decline" ? id : null;
}

/** The approval body, with a fresh key. */
export function archiveApprovalPayload(
  decision: ArchiveDecision,
  idempotencyKey: string = newIdempotencyKey(),
): ArchiveApprovalBody {
  return { decision, idempotency_key: idempotencyKey };
}

/** What every other member reads while the request waits: "Waiting for Priya". */
export function archiveWaitingText(
  run: Pick<AgentRun, "member_email">,
  labels?: ReadonlyMap<string, string>,
): string {
  const who = firstName(run.member_email, labels);
  return who ? `Waiting for ${who}` : "Waiting for the member of this run";
}

/**
 * SW-43. What the panel shows under an answer: the Withdraw button, the held
 * line, or nothing. Only the run's member sees either, because no other
 * member may withdraw. The held line shows only when a reply box shows too,
 * since it says "Reply below".
 *
 * SW-120: the live answer may be the answer of the person that the question
 * named (AP-16 ``for``). It is not the member's answer, so the member sees
 * neither the button nor "has your answer".
 */
export function withdrawShown(
  run: AgentRun,
  answer: AgentActivity | null | undefined,
  isMember: boolean,
  canReply: boolean,
): boolean {
  if (!answer || !run.answer || !isMember) return false;
  const by = answer.actor?.trim().toLowerCase();
  const member = run.member_email?.trim().toLowerCase();
  if (by && member && by !== member) return false;
  return run.answer.changeable || canReply;
}

/** SW-43. The id to withdraw: the live answer that the server names, never a local guess. */
export function withdrawTarget(run: AgentRun): string | null {
  const id = run.answer?.id;
  return id && !id.startsWith("local:") ? id : null;
}
