/**
 * WS-55 SW-11a — "Needs attention", as pure rules.
 *
 * Spec: `project-docs/specs/external_agent_access.md` §12.7.
 *
 * The server decides every row, every count and who may act
 * (`routes/projects/needs_attention.py`). This module only says how the list,
 * the header badge and the two acts word what the server sent. It computes no
 * rule of its own, so the board and the chat read one answer.
 *
 * ⚠️ **`can_act` is the server's.** It is the rule of Release (EA-14a). The
 * run panel's own Release button reads the same permission slug
 * (`agentRuns.RELEASE_ADMIN_PERMISSION`, H-409 item 2), and this list does
 * not add a third rule.
 *
 * Fence: `needsAttention.test.ts`.
 */
import type { AccentHue } from "@/lib/statusAccent";

import { clientName, newIdempotencyKey } from "./agentRuns";
import { taskLabel, waitedFor } from "./waiting";

/**
 * The four kinds, in the order the server sends them and the list draws them.
 * `no_lead` (WS-MCP SW-44) names a project, not a task: an app project with
 * open tasks and no lead. Only a member who may set its lead gets the row.
 */
export const ATTENTION_KINDS = ["stalled", "dangling", "blocked", "no_lead"] as const;
export type AttentionKind = (typeof ATTENTION_KINDS)[number];

/**
 * The acts. `resume` and `close_run` write. `open_blocker` only opens a task,
 * and `open_project` only opens a project.
 */
export type AttentionAction = "resume" | "close_run" | "open_blocker" | "open_project";

/** One row of `GET /projects/needs-attention`. A field that does not apply is null. */
export interface AttentionBlocker {
  id: string;
  number: number | null;
  title: string | null;
}

export interface AttentionRow {
  kind: AttentionKind;
  /** Null on a `no_lead` row, which names a project. */
  task_id: string | null;
  task_number: number | null;
  title: string;
  project_id: string;
  project_name: string | null;
  parent_task_id: string | null;
  category: string | null;
  archived: boolean;
  owner: string | null;
  owner_name: string | null;
  since: string | null;
  age_hours: number | null;
  run_id: string | null;
  run_status: string | null;
  client_via: string | null;
  client_name: string | null;
  /** The strand reason of a stalled row, or why the task of a dangling row is closed. */
  reason: string | null;
  blocker_id: string | null;
  blocker_number: number | null;
  blocker_title: string | null;
  /** Every parked blocker of a blocked row, the oldest link first. The `blocker_*` fields name the first. */
  blockers?: AttentionBlocker[] | null;
  blocker_count?: number | null;
  action: AttentionAction;
  actions: AttentionAction[];
  /** The rule of Release, decided by the server. */
  can_act: boolean;
  /** The caller owns the row: the run's member, or an assignee of the blocked task. */
  yours: boolean;
  /**
   * The run's agent connection is revoked or expired. No session of that
   * client can come back, so the server offers Close the run only.
   */
  connection_gone?: boolean;
  /** A stalled row the caller may resume: `can_act`, and a live connection. */
  can_resume?: boolean;
  /** The open tasks of a `no_lead` project and the projects below it. */
  open_tasks?: number | null;
  /**
   * EOS-5. The open tasks that a stalled row blocks and that the reader can
   * see. Present only while the early nudge is on for the org.
   */
  blocks_open?: number | null;
}

/** The whole answer of the route. */
export interface AttentionPage {
  rows: AttentionRow[];
  counts: Record<AttentionKind, number>;
  total: number;
  listed: number;
  offset: number;
  limit: number;
  capped: boolean;
}

/** What `POST /projects/agent-runs/{id}/resume` answers. */
export interface ResumeResult {
  resumed: boolean;
  created: boolean;
}

/** The largest page the route serves. The list asks for all of it. */
export const ATTENTION_LIMIT = 200;

/** The heading, the one plain line and the dot hue of each kind. */
export const KIND_COPY: Readonly<
  Record<AttentionKind, { heading: string; hint: string; hue: AccentHue }>
> = {
  stalled: {
    heading: "Stalled agent runs",
    hint:
      "An agent stopped working, and no session came back after one nudge. Resume asks an agent to continue. Close the run frees the task for anyone.",
    hue: "amber",
  },
  dangling: {
    heading: "Agent runs on closed tasks",
    hint: "The task is done, cancelled or archived, and its agent run is still open.",
    hue: "red",
  },
  blocked: {
    heading: "Blocked by parked work",
    hint: "The blocker sits in the backlog, and nobody holds it.",
    hue: "blue",
  },
  no_lead: {
    heading: "App projects with no lead",
    hint: "This app project has open tasks and no lead of its own. Open the project and name its lead.",
    hue: "violet",
  },
};

/**
 * EOS-5. The line under the stalled heading when the group holds a
 * `quiet_blocking` row. That run has no recovery record, and its agent can
 * still come back, so the line must not invite a close of a live run.
 */
export const STALLED_QUIET_HINT =
  "A row that says it blocks open work has no recovery record yet, and it offers no Resume. Unless the row says its connection ended, the agent may still come back. Ask the owner of the run before you close it. On any other row, no session came back after one nudge. There, Resume asks an agent to continue, and Close the run frees the task.";

/** The label of each act. One act has one label, everywhere. */
export const ACTION_LABEL: Readonly<Record<AttentionAction, string>> = {
  resume: "Resume",
  close_run: "Close the run",
  open_blocker: "Open the blocker",
  open_project: "Open project",
};

/** The icon of each act. Lucide names, through `<Icon>`. */
export const ACTION_ICON: Readonly<Record<AttentionAction, string>> = {
  resume: "Play",
  close_run: "LogOut",
  open_blocker: "ArrowUpRight",
  open_project: "FolderOpen",
};

/**
 * What each act does, for the tooltip of its button (spec §12.7). Resume
 * keeps the task held: the same agent goes on, or a new one (READY-4,
 * `metorite_forge.md` §21.12). Close the run frees it.
 */
export const ACTION_HINT: Readonly<Record<AttentionAction, string>> = {
  resume: "Ask an agent to continue this work. An agent run keeps the task.",
  close_run: "End this run and free the task for anyone. The task moves to its lane.",
  open_blocker: "Open the task that blocks this one.",
  open_project: "Open this project. Its settings name its lead.",
};

/** The line of a stalled row whose agent connection is revoked or expired. */
export const CONNECTION_GONE =
  "The agent's connection is revoked or expired, so it cannot resume. Close the run to free the task.";

/** READY-4: the line after a Resume that no computer can take now. */
export const RESUME_ELSEWHERE = "Close the run to start on another computer.";

/** What a row says when the caller may not take its act. */
export const CANNOT_ACT =
  "Only the run's member, an assignee of the task or an admin can act on this run.";

/** The words of the toggle beside the view switch. */
export const LENS_LABEL = "Needs attention";

/**
 * The header badge, or null when nothing needs attention: "1 needs
 * attention", "3 need attention". The badge then draws nothing.
 */
export function badgeText(total: number | null | undefined): string | null {
  if (typeof total !== "number" || !Number.isFinite(total) || total <= 0) return null;
  return total === 1 ? "1 needs attention" : `${total} need attention`;
}

/** Read the route's answer defensively. A shape it cannot read is an empty page. */
export function attentionPage(raw: unknown): AttentionPage {
  const body = (raw && typeof raw === "object" ? raw : {}) as Partial<AttentionPage>;
  const rows = Array.isArray(body.rows) ? body.rows.filter(isRow) : [];
  const counts = { stalled: 0, dangling: 0, blocked: 0, no_lead: 0 };
  for (const kind of ATTENTION_KINDS) {
    const n = (body.counts as Record<string, unknown> | undefined)?.[kind];
    counts[kind] = typeof n === "number" && Number.isFinite(n) ? n : 0;
  }
  const total = typeof body.total === "number" ? body.total : rows.length;
  return {
    rows,
    counts,
    total,
    listed: typeof body.listed === "number" ? body.listed : rows.length,
    offset: typeof body.offset === "number" ? body.offset : 0,
    limit: typeof body.limit === "number" ? body.limit : ATTENTION_LIMIT,
    capped: body.capped === true,
  };
}

function isRow(value: unknown): value is AttentionRow {
  const row = value as Partial<AttentionRow> | null;
  if (!row || typeof row.kind !== "string") return false;
  if (!(ATTENTION_KINDS as readonly string[]).includes(row.kind)) return false;
  // A `no_lead` row names a project. Every other kind names a task.
  return row.kind === "no_lead"
    ? typeof row.project_id === "string"
    : typeof row.task_id === "string";
}

/** One section of the list: a kind with its rows, in the server's order. */
export interface AttentionGroup {
  kind: AttentionKind;
  heading: string;
  hint: string;
  hue: AccentHue;
  rows: AttentionRow[];
  /** The exact count of the kind, which can exceed the rows when it is capped. */
  count: number;
}

/** The sections with rows, in the order of `ATTENTION_KINDS`. */
export function attentionGroups(page: AttentionPage): AttentionGroup[] {
  return ATTENTION_KINDS.map((kind) => {
    const rows = page.rows.filter((r) => r.kind === kind);
    const quiet = kind === "stalled" && rows.some((r) => r.reason === "quiet_blocking");
    return {
      kind,
      ...KIND_COPY[kind],
      ...(quiet ? { hint: STALLED_QUIET_HINT } : {}),
      rows,
      count: page.counts[kind],
    };
  }).filter((group) => group.rows.length > 0);
}

/** A stable key for a row: one run, or one link. */
export function rowKey(row: AttentionRow): string {
  if (row.kind === "no_lead") return `no_lead:${row.project_id}`;
  return `${row.kind}:${row.run_id ?? row.blocker_id ?? ""}:${row.task_id}`;
}

/** "#12 Fix the extruder", or the name of a `no_lead` project. */
export function rowTitle(row: AttentionRow): string {
  if (row.kind === "no_lead") return row.project_name || row.title || "A project";
  return taskLabel(row);
}

/** The client of a run row, in the one name map. */
function client(row: AttentionRow): string {
  return row.client_name || clientName(row.client_via) || "The agent";
}

/**
 * The age of a quiet row. It is listed from 30 minutes, so under 2 hours it
 * reads in minutes. Whole hours would say "under an hour", then "1 hour".
 */
function quietFor(hours: number | null | undefined): string {
  if (typeof hours !== "number" || !Number.isFinite(hours) || hours >= 2) return waitedFor(hours);
  return `${Math.round(hours * 60)} minutes`;
}

/** Why the row is here, and since when, in one line. */
export function rowDetail(row: AttentionRow): string {
  if (row.kind === "no_lead") {
    const n = typeof row.open_tasks === "number" ? row.open_tasks : 0;
    return `${n === 1 ? "1 open task" : `${n} open tasks`}, and no lead.`;
  }
  const age = waitedFor(row.age_hours);
  if (row.kind === "stalled") {
    // EOS-5. An early quiet run that blocks open work has no recovery record
    // yet, so the line says what it holds up. The wire does not say whether
    // an answer waits unread, so the line names no author of the silence.
    if (row.reason === "quiet_blocking") {
      const n = typeof row.blocks_open === "number" ? row.blocks_open : 0;
      return `No activity on the run of ${client(row)} for ${quietFor(row.age_hours)}. It blocks ${n === 1 ? "1 open task" : `${n} open tasks`}.`;
    }
    const said =
      row.reason === "answer_unread"
        ? `${client(row)} did not read the answer for ${age}.`
        : `${client(row)} sent nothing for ${age}.`;
    return said;
  }
  if (row.kind === "dangling") {
    const why =
      row.reason === "archived" ? "archived" : row.reason === "cancelled" ? "cancelled" : "done";
    return `The task is ${why}. The run of ${client(row)} is still open, quiet for ${age}.`;
  }
  const all = row.blockers ?? [];
  if (all.length > 1) {
    const list = all
      .map((b) => taskLabel({ task_number: b.number, title: b.title ?? "a task" }))
      .join(", ");
    return `Blocked by ${all.length} tasks for ${age}: ${list}. They are in the backlog, and nobody holds them.`;
  }
  const blocker = taskLabel({
    task_number: row.blocker_number,
    title: row.blocker_title ?? "a task",
  });
  return `Blocked by ${blocker} for ${age}. It is in the backlog, and nobody holds it.`;
}

/** "Alice Archer", "You", or "No owner". *labels* maps an address to a name. */
export function ownerText(row: AttentionRow, labels?: ReadonlyMap<string, string>): string {
  if (row.yours) return "You";
  if (!row.owner) return "No owner";
  return row.owner_name && row.owner_name !== row.owner
    ? row.owner_name
    : labels?.get(row.owner.toLowerCase()) ?? row.owner;
}

/**
 * The acts a row offers the caller, the next one first. A run act shows only
 * when the server says the caller may take it. Opening a blocker is a read,
 * so it always shows.
 */
export function rowActions(row: AttentionRow): AttentionAction[] {
  const acts = row.actions?.length ? row.actions : [row.action];
  return acts.filter(
    (act) =>
      act === "open_blocker" ||
      act === "open_project" ||
      (row.can_act && !(act === "resume" && row.connection_gone === true)),
  );
}

/** True when a row has a run act that the caller may not take. */
export function runActBlocked(row: AttentionRow): boolean {
  return (row.kind === "stalled" || row.kind === "dangling") && !row.can_act;
}

/** The confirm of Close the run. It names the client, and what stays. */
export function closeRunCopy(row: AttentionRow): {
  title: string;
  body: string;
  confirm: string;
} {
  return {
    title: "Close this agent run?",
    body: `The run of ${client(row)} ends, and the agent stops on this task. The assignees stay. The task moves to its lane: To Do, or In progress while a pull request is open.`,
    confirm: ACTION_LABEL.close_run,
  };
}

/** The body of Resume: a fresh key, so a retry of one press writes once. */
export function resumeBody(idempotencyKey: string = newIdempotencyKey()): {
  idempotency_key: string;
} {
  return { idempotency_key: idempotencyKey };
}

/** What the list says when it holds nothing. */
export const EMPTY_COPY = {
  message: "Nothing needs attention in this project.",
  hint: "Stalled agent runs, runs on closed tasks, and work blocked by a parked task show here.",
} as const;

/** The line under a list that holds only part of a kind. */
export function cappedLine(page: AttentionPage): string | null {
  if (!page.capped && page.listed <= page.rows.length) return null;
  return `Showing ${page.rows.length} of ${page.total}. The oldest come first.`;
}
