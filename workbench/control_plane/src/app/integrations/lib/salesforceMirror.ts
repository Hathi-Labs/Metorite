/**
 * The Salesforce mirror on the connection sheet (MIR-2a,
 * `project-docs/specs/crm_connectors.md` §4.8 and §7.6): the client of the
 * three BFF routes, and every rule of the section as a pure function.
 *
 * `components/SalesforceMirror.tsx` only draws what this file decides. The
 * routes need `integrations:manage`, and a dark org gets 404. The client
 * reads a 404 or a 403 as `null`, and the sheet then shows no section (S1).
 *
 * **Every value of the gateway is untrusted text.** The parser keeps only
 * the keys that it knows, and each with its type. React escapes the text.
 * A word for a person never comes from the server: each answer maps to one
 * plain sentence here. Fence: `components/SalesforceMirror.test.tsx`.
 */

import { productName } from "@/lib/brand";
import type { FlowState } from "@/lib/statusAccent";

// ── The shapes (salesforce_mirror.state and delete_copy) ─────────────────

export interface MirrorObject {
  name: string;
  count: number;
  done: boolean;
  /** The skip code of this object, or null. */
  skipped: string | null;
}

export interface MirrorSkip {
  name: string;
  code: string;
}

export interface MirrorRun {
  status: string;
  code: string | null;
  started_at: string | null;
  finished_at: string | null;
  written: number;
  failed: number;
}

export interface MirrorBudget {
  spent: number;
  allowance: number;
  left: number;
}

export interface MirrorState {
  active: boolean;
  run: MirrorRun | null;
  objects: MirrorObject[];
  skipped: MirrorSkip[];
  budget: MirrorBudget;
}

export interface MirrorRemoved {
  records: number;
  fields: number;
  cursors: number;
}

/** The longest name or code that the section draws. A longer one is cut. */
export const TEXT_MAX = 120;
/** The most objects that the section draws. The gateway lists every one. */
export const OBJECTS_MAX = 500;

function text(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const t = value.trim();
  if (!t) return null;
  return t.length > TEXT_MAX ? `${t.slice(0, TEXT_MAX)}…` : t;
}

function count(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? Math.floor(value) : 0;
}

function record(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : null;
}

/** The state of the GET, with only the keys the section draws. */
export function parseMirrorState(raw: unknown): MirrorState {
  const body = record(raw) ?? {};
  const run = record(body.run);
  const budget = record(body.budget) ?? {};
  const objects = (Array.isArray(body.objects) ? body.objects : [])
    .slice(0, OBJECTS_MAX)
    .map(record)
    .filter((o): o is Record<string, unknown> => o !== null)
    .flatMap((o) => {
      const name = text(o.name);
      return name ? [{ name, count: count(o.count), done: o.done === true, skipped: text(o.skipped) }] : [];
    });
  const skipped = (Array.isArray(body.skipped) ? body.skipped : [])
    .slice(0, OBJECTS_MAX)
    .map(record)
    .filter((o): o is Record<string, unknown> => o !== null)
    .flatMap((o) => {
      const name = text(o.name);
      return name ? [{ name, code: text(o.code) ?? "unknown" }] : [];
    });
  return {
    active: body.active === true,
    run: run
      ? {
          status: text(run.status) ?? "unknown",
          code: text(run.code),
          started_at: text(run.started_at),
          finished_at: text(run.finished_at),
          written: count(run.written),
          failed: count(run.failed),
        }
      : null,
    objects,
    skipped,
    budget: { spent: count(budget.spent_24h), allowance: count(budget.allowance), left: count(budget.left) },
  };
}

/** The counts of the DELETE answer. */
export function parseRemoved(raw: unknown): MirrorRemoved {
  const removed = record(record(raw)?.removed) ?? {};
  return {
    records: count(removed.crm_module_records),
    fields: count(removed.crm_field_defs),
    cursors: count(removed.crm_sync_cursors),
  };
}

// ── The client ────────────────────────────────────────────────────────────

/** The sentence of a failed read. */
export const READ_FAILED = "Could not read the Salesforce copy. Try again.";

export class MirrorReadError extends Error {
  constructor() {
    super(READ_FAILED);
    this.name = "MirrorReadError";
  }
}

/** The state, or null when the org may not see the mirror (S1). */
export async function getMirrorState(): Promise<MirrorState | null> {
  const res = await fetch("/api/integrations/api/salesforce/mirror", { cache: "no-store" });
  if (res.status === 404 || res.status === 403) return null;
  if (!res.ok) throw new MirrorReadError();
  return parseMirrorState(await res.json().catch(() => ({})));
}

export type SyncOutcome = "started" | "no_connection" | "run_active" | "too_many_runs" | "not_available" | "failed";

function codeOf(body: unknown): string | null {
  const detail = record(body)?.detail;
  return typeof detail === "string" ? detail : null;
}

/** The outcome of a Sync, from the status and the body of its answer. */
export function syncOutcome(status: number, body: unknown): SyncOutcome {
  if (status === 202 || status === 200) return "started";
  const code = codeOf(body);
  if (status === 409 && code === "no_connection") return "no_connection";
  if (status === 409 && code === "run_active") return "run_active";
  if (status === 429) return "too_many_runs";
  if (status === 404 || status === 403) return "not_available";
  return "failed";
}

/** Start a run. It never throws: each answer is one outcome. */
export async function startMirrorSync(): Promise<SyncOutcome> {
  try {
    const res = await fetch("/api/integrations/api/salesforce/mirror/sync", { method: "POST" });
    return syncOutcome(res.status, await res.json().catch(() => null));
  } catch {
    return "failed";
  }
}

export type DeleteOutcome =
  | { kind: "removed"; removed: MirrorRemoved }
  | { kind: "run_active" }
  | { kind: "not_available" }
  | { kind: "failed" };

/** The outcome of a Delete, from the status and the body of its answer. */
export function deleteOutcome(status: number, body: unknown): DeleteOutcome {
  if (status === 200) return { kind: "removed", removed: parseRemoved(body) };
  if (status === 409 && codeOf(body) === "run_active") return { kind: "run_active" };
  if (status === 404 || status === 403) return { kind: "not_available" };
  return { kind: "failed" };
}

/** Delete the copy. It never throws: each answer is one outcome. */
export async function deleteMirror(): Promise<DeleteOutcome> {
  try {
    const res = await fetch("/api/integrations/api/salesforce/mirror", { method: "DELETE" });
    return deleteOutcome(res.status, await res.json().catch(() => null));
  } catch {
    return { kind: "failed" };
  }
}

// ── The words ─────────────────────────────────────────────────────────────

export type MessageTone = "success" | "warning" | "destructive";

export interface MirrorMessage {
  tone: MessageTone;
  text: string;
}

/** S3: one plain sentence for each answer of Sync. */
export const SYNC_MESSAGES: Record<SyncOutcome, MirrorMessage> = {
  started: { tone: "success", text: "The sync started. The counts change as it reads each object." },
  no_connection: { tone: "warning", text: "Connect Salesforce first. The sync needs a working connection." },
  run_active: { tone: "warning", text: "A sync runs now. Wait for it to finish, then try again." },
  too_many_runs: { tone: "warning", text: "Too many syncs run now. Try again in a few minutes." },
  not_available: { tone: "destructive", text: "The Salesforce copy is not open to this organization." },
  failed: { tone: "destructive", text: "The sync did not start. Try again." },
};

function plural(n: number, one: string, many: string): string {
  return `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;
}

/** S4: the sentence after a Delete. */
export function deleteMessage(outcome: DeleteOutcome): MirrorMessage {
  switch (outcome.kind) {
    case "removed": {
      const r = outcome.removed;
      return {
        tone: "success",
        text:
          `Deleted ${plural(r.records, "record", "records")}, ` +
          `${plural(r.fields, "field definition", "field definitions")} and ` +
          `${plural(r.cursors, "sync point", "sync points")} from ${productName()}.`,
      };
    }
    case "run_active":
      return { tone: "warning", text: "A sync runs now. Wait for it to finish, then delete the copy." };
    case "not_available":
      return SYNC_MESSAGES.not_available;
    default:
      return { tone: "destructive", text: `${productName()} did not delete the copy. Try again.` };
  }
}

/** The words of the confirm before a Delete (S4). */
export function deleteConfirmCopy(state: MirrorState | null): { title: string; body: string; note: string } {
  const records = (state?.objects ?? []).reduce((sum, o) => sum + o.count, 0);
  return {
    title: "Delete the Salesforce copy?",
    body:
      `This deletes each Salesforce record, field definition and sync point that ${productName()} copied. ` +
      "Salesforce keeps all its data. You cannot undo this.",
    note: `The copy holds ${plural(records, "record", "records")} now. A later sync can copy them again.`,
  };
}

/** The run status as a flow state of the one vocabulary, and its word. */
export function runVisual(status: string): { state: FlowState; word: string } {
  switch (status) {
    case "running":
      return { state: "running", word: "Running" };
    case "ok":
      return { state: "ok", word: "Done" };
    case "stopped":
      return { state: "waiting", word: "Stopped" };
    case "failed":
      return { state: "failed", word: "Failed" };
    default:
      return { state: "idle", word: "Unknown" };
  }
}

/** Sync and Delete are off while a run is active or a request is on its way. */
export function actionsLocked(state: MirrorState | null, busy: boolean): boolean {
  return busy || !state || state.active;
}

// ── The two flows ─────────────────────────────────────────────────────────

/** Sync: start a run, then read the state again, then give the sentence. */
export async function syncFlow(deps: {
  start: () => Promise<SyncOutcome>;
  reread: () => Promise<void>;
}): Promise<MirrorMessage> {
  const outcome = await deps.start();
  await deps.reread();
  return SYNC_MESSAGES[outcome];
}

/**
 * Delete, after the confirm: delete the copy, then read the state again, then
 * give the sentence. The section calls it only from the confirm's button.
 */
export async function deleteFlow(deps: {
  remove: () => Promise<DeleteOutcome>;
  reread: () => Promise<void>;
}): Promise<MirrorMessage> {
  const outcome = await deps.remove();
  await deps.reread();
  return deleteMessage(outcome);
}
