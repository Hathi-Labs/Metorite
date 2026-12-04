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
  /** MIR-2c: true when the object is in the include list, or the list is empty. */
  included: boolean;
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
  /** The names the admin chose. An empty list means every object (MIR-2c). */
  include: string[];
  /** The sorted names of the last run, or null before the first run. */
  discovered: string[] | null;
  /** MIR-2d: the label of each discovered name. Empty for an older run. */
  labels: Record<string, string>;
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

function names(value: unknown): string[] {
  return (Array.isArray(value) ? value : []).slice(0, OBJECTS_MAX).flatMap((v) => {
    const t = text(v);
    return t ? [t] : [];
  });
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
      return name ? [{ name, count: count(o.count), done: o.done === true, skipped: text(o.skipped), included: o.included !== false }] : [];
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
    include: names(body.include),
    discovered: Array.isArray(body.discovered) ? names(body.discovered) : null,
    labels: labelsOf(body.labels),
  };
}

/** A map with no prototype, so a name such as "constructor" finds no inherited value. */
function labelsOf(raw: unknown): Record<string, string> {
  const out: Record<string, string> = Object.create(null);
  const rec = record(raw);
  if (!rec) return out;
  for (const [k, v] of Object.entries(rec)) {
    const t = text(v);
    if (t) out[k] = t;
  }
  return out;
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

// ── MIR-2c: the objects to include ───────────────────────────────────────

/** The names that start checked: the list, or every object when it is empty. */
export function initialPicked(state: MirrorState): string[] {
  const all = state.discovered ?? [];
  if (!state.include.length) return all;
  const chosen = new Set(state.include);
  return all.filter((n) => chosen.has(n));
}

/** The body of Save. Every box checked sends [], which means every object. */
export function includeBody(picked: readonly string[], state: MirrorState): { objects: string[] } {
  const all = state.discovered ?? [];
  const chosen = new Set(picked);
  const objects = all.filter((n) => chosen.has(n));
  return { objects: objects.length === all.length ? [] : objects };
}

/** True when the boxes differ from the saved list. */
export function includeChanged(picked: readonly string[], state: MirrorState): boolean {
  const saved = new Set(initialPicked(state));
  const now = new Set(picked);
  return saved.size !== now.size || [...now].some((n) => !saved.has(n));
}

/** Save is off while nothing changed, while no box is checked, and while a request runs. */
export function saveLocked(picked: readonly string[], state: MirrorState, busy: boolean): boolean {
  return busy || state.active || picked.length === 0 || !includeChanged(picked, state);
}

export type IncludeOutcome =
  | "saved"
  | "bad_body"
  | "unknown_object"
  | "run_first"
  | "invalid"
  | "not_available"
  | "failed";

/** The outcome of Save, from the status and the body of its answer. */
export function includeOutcome(status: number, body: unknown): IncludeOutcome {
  if (status === 200) return "saved";
  const code = codeOf(body);
  if (status === 422 && code === "bad_body") return "bad_body";
  if (status === 422 && code === "unknown_object") return "unknown_object";
  if (status === 422) return "invalid";
  if (status === 409 && code === "run_first") return "run_first";
  if (status === 404 || status === 403) return "not_available";
  return "failed";
}

/** Send the list. It never throws: each answer is one outcome. */
export async function saveInclude(objects: string[]): Promise<IncludeOutcome> {
  try {
    const res = await fetch("/api/integrations/api/salesforce/mirror/include", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ objects }),
    });
    return includeOutcome(res.status, await res.json().catch(() => null));
  } catch {
    return "failed";
  }
}

/** One plain sentence for each answer of Save. No raw code, no input echo. */
export const INCLUDE_MESSAGES: Record<IncludeOutcome, MirrorMessage> = {
  saved: { tone: "success", text: "The list is saved. The next sync reads only the objects that you chose." },
  bad_body: { tone: "destructive", text: "The list was not saved. Reload the page and try again." },
  unknown_object: {
    tone: "warning",
    text: "An object in the list is not in the last sync. Reload the list, then choose again.",
  },
  run_first: { tone: "warning", text: "The list needs a newer sync. Press Sync, then choose again." },
  invalid: { tone: "destructive", text: "The list was not saved. Check the objects and try again." },
  not_available: SYNC_MESSAGES.not_available,
  failed: { tone: "destructive", text: "The list was not saved. Try again." },
};

/** The line that shows after a run from before MIR-2b, which stored no object names. */
export const OLD_RUN_NO_DISCOVERED =
  "The last sync ran before this list existed. Press Sync to fill the list.";
/**
 * True when the last run finished well and still stored no object names. A run
 * that ends "ok" always discovers, so only a run from before MIR-2b fits. A
 * first run that runs, stops or fails before discovery keeps NO_DISCOVERED.
 */
export function oldRunWithoutList(state: MirrorState): boolean {
  return state.discovered === null && state.run?.status === "ok";
}
/** The line that shows before the first sync, in place of the list. */
export const NO_DISCOVERED = "The list of objects shows after the first sync. Press Sync to start.";

/** Save: send the list, read the state again, then give the sentence. */
export async function includeFlow(deps: {
  save: () => Promise<IncludeOutcome>;
  reread: () => Promise<void>;
}): Promise<MirrorMessage> {
  const outcome = await deps.save();
  await deps.reread();
  return INCLUDE_MESSAGES[outcome];
}
