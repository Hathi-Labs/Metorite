/**
 * WT-6a (one_assistant_context.md §9.4) — the Undo of an archive that a chat
 * card approved.
 *
 * In a held chat, `archive_task` and `archive_project` run behind their card
 * only while `HELD_CLASS_C_ORGS` holds the org. After the write, the tool
 * sends one `confirmation_undo` event (`ask_tools.publish_card_undo`). It
 * names the card's `request_id`, the row and the row's version after the
 * archive. The receipt line of that card then offers Undo.
 *
 * Undo is a command for `lib/undo.ts`, in the style of `taskUndo.ts`. The
 * BROWSER calls the existing unarchive route under the member's own session
 * and RLS, with the version as `If-Match`. A 412 means somebody changed the
 * row since. Then Undo says so once, restores nothing, and the entry is dead.
 * A 409 wrote nothing either, and the member may click Undo again.
 * The event carries no token, and the model names no part of it.
 *
 * WS-39 EM-5: the plan card of `propose_plan` offers Undo too, with the kind
 * "plan" and no version. The browser calls the undo of the plan door, which
 * takes back what nobody changed and leaves the rest. Its own rules are the
 * `plan` arms below.
 *
 * Pure: the network is `ArchiveIo`, so these rules are tests and not clicks.
 * Fence: `src/lib/archiveUndo.test.ts`.
 */

import { STALE_MESSAGE, isStale } from "@/app/projects/lib/taskUndo";
import { projectsApi } from "@/app/projects/lib/api";
import { type PlanUndoAnswer, planUndoLeft, planUndoWords } from "@/lib/planUndo";
import { PROJECTS_CHANGED_EVENT } from "@/lib/projectsEvents";
import type { UndoEntry } from "@/lib/undo";

export { STALE_MESSAGE };

/** The event name. The server owns it (`CONFIRMATION_UNDO` in `ask_tools.py`). */
export const CONFIRMATION_UNDO = "confirmation_undo";

export type ArchiveKind = "task" | "project" | "plan";

/** What an archive receipt can restore. */
export interface ArchiveUndo {
  kind: ArchiveKind;
  id: string;
  /** The row's `updated_at` after the archive: the `If-Match` of the Undo. A plan has "". */
  version: string;
}

/** Where a receipt's Undo is. "ready" and "failed" offer the button. */
export type ArchiveUndoState =
  | "ready" | "busy" | "done" | "stale" | "failed" | "refused"
  /** A plan went back, and some work stays because somebody changed it. */
  | "partly";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const STAMP = /^\d{4}-\d{2}-\d{2}T[0-9:.]+(Z|[+-]\d{2}:?\d{2})$/;

/**
 * The event's request id and its row, or null for a value the receipt cannot
 * use. The id must be a UUID, because it goes into a path. The version must
 * carry a UTC offset, because the gateway refuses any other `If-Match`.
 */
export function archiveUndoFromEvent(
  value: unknown,
): { requestId: string; undo: ArchiveUndo } | null {
  if (!value || typeof value !== "object") return null;
  const v = value as Record<string, unknown>;
  const requestId = typeof v.request_id === "string" ? v.request_id : "";
  const kind = v.kind;
  const id = typeof v.id === "string" ? v.id.toLowerCase() : "";
  if (kind === "plan") return requestId && UUID.test(id) ? { requestId, undo: { kind, id, version: "" } } : null;
  const version = typeof v.version === "string" ? v.version : "";
  if (!requestId || (kind !== "task" && kind !== "project")) return null;
  if (!UUID.test(id) || !STAMP.test(version)) return null;
  return { requestId, undo: { kind, id, version } };
}

export interface ArchiveIo {
  /** POST the unarchive route of the row, with `If-Match`. Throws `{status}`. */
  unarchive: (kind: "task" | "project", id: string, ifMatch: string) => Promise<unknown>;
  /** The undo of a saved plan, by `projectsApi.undoPlan`. Throws `{status, detail}`. */
  undoPlan: (id: string) => Promise<unknown>;
}

/** The status of a failed call, or null for a network fault. */
const statusOf = (err: unknown): number | null => {
  const s = (err as { status?: unknown } | null)?.status;
  return typeof s === "number" ? s : null;
};

/**
 * Run the unarchive once. "done" restored the row. "stale" is a 412: the row
 * changed since, and nothing was restored. "failed" is a 409, a 5xx or a
 * network fault, and the member may try again. A 409 is a lock that another
 * write held (`core.transient_as_409`): the route wrote nothing. "refused" is
 * any other 4xx (the row is gone, or the member cannot see it now), and Undo
 * stops. *say* gets the words of the server's answer for a plan.
 */
export async function runArchiveUndo(
  io: ArchiveIo, undo: ArchiveUndo, say: (said: string) => void = () => undefined,
): Promise<ArchiveUndoState> {
  if (undo.kind === "plan") return runPlanUndo(io, undo.id, say);
  try {
    await io.unarchive(undo.kind, undo.id, undo.version);
    return "done";
  } catch (err) {
    if (isStale(err)) return "stale";
    const status = statusOf(err);
    if (status === 409) return "failed";
    if (status !== null && status >= 400 && status < 500) return "refused";
    return "failed";
  }
}

/**
 * The undo of a plan, once. "partly" kept work that somebody changed. A 409
 * with `undo_expired` (24 hours) and each other 4xx stop the Undo. Any other 409
 * is a lock, and the member may try again.
 */
async function runPlanUndo(io: ArchiveIo, id: string, say: (said: string) => void): Promise<ArchiveUndoState> {
  try {
    const answer = (await io.undoPlan(id)) as PlanUndoAnswer | null;
    say(planUndoWords(answer));
    return planUndoLeft(answer) ? "partly" : "done";
  } catch (err) {
    const status = statusOf(err);
    const detail = (err as { detail?: { error?: unknown } } | null)?.detail;
    if (status === 409 && detail?.error !== PLAN_UNDO_EXPIRED) return "failed";
    return status !== null && status >= 400 && status < 500 ? "refused" : "failed";
  }
}

/** The error code of an undo after 24 hours (`plan_apply.UNDO_EXPIRED`). */
export const PLAN_UNDO_EXPIRED = "undo_expired";

/**
 * The command of one receipt, for `lib/undo.ts`. `undo` runs the unarchive,
 * once at a time: a second call while one runs gets the same promise. After
 * "done", "stale" or "refused" the entry is spent, and a later call does
 * nothing. `redo` does nothing: an archive again needs a new card.
 */
export function archiveUndoEntry(
  io: ArchiveIo,
  undo: ArchiveUndo,
  label: string,
  onState: (state: ArchiveUndoState, said?: string) => void,
): UndoEntry {
  let spent = false;
  let inFlight: Promise<void> | null = null;
  const run = async () => {
    if (spent) return;
    onState("busy");
    let said = "";
    const state = await runArchiveUndo(io, undo, (text) => { said = text; });
    if (state !== "failed") spent = true;
    if (said) onState(state, said);
    else onState(state);
  };
  return {
    label,
    undo: () => {
      if (!inFlight) inFlight = run().finally(() => (inFlight = null));
      return inFlight;
    },
    redo: () => undefined,
  };
}

/** The unarchive route of each kind, under `/api/projects` (the session proxy). */
export function unarchivePath(kind: "task" | "project", id: string): string {
  return kind === "task"
    ? `/api/projects/tasks/${id}/unarchive`
    : `/api/projects/nodes/${id}/unarchive`;
}

/**
 * The browser's io: the same-origin proxy, which sends the member's own
 * session to the gateway and passes `If-Match` on. No token of the server.
 */
export function browserArchiveIo(fetchFn: typeof fetch = fetch): ArchiveIo {
  return {
    async unarchive(kind, id, ifMatch) {
      const res = await fetchFn(`/api/projects/${kind === "task" ? "tasks" : "nodes"}/${encodeURIComponent(id)}/unarchive`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "If-Match": ifMatch },
      });
      if (!res.ok) throw Object.assign(new Error(`unarchive ${res.status}`), { status: res.status });
      return res.json().catch(() => null);
    },
    async undoPlan(id) {
      // The client of the Projects screens. It drops each cached Projects read.
      const answer = await projectsApi.undoPlan(id);
      // The plan left the project, so an open Projects screen reads again.
      if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent(PROJECTS_CHANGED_EVENT, { detail: { eventId: `undo-plan-${id}` } }));
      }
      return answer;
    },
  };
}

/** The words of an archive receipt after its Undo, or null to keep the line. */
export function archiveUndoText(state: ArchiveUndoState | undefined, label: string, kind: ArchiveKind = "task", said = ""): string | null {
  if (kind === "plan") return planUndoText(state, label, said);
  switch (state) {
    case "busy":
      return `Restoring… ${label}`;
    case "done":
      return `Restored · ${label}`;
    case "stale":
      return `Approved · ${label}. ${STALE_MESSAGE}`;
    case "refused":
      return `Approved · ${label}. Undo could not restore it. Restore it from the Archive view.`;
    case "failed":
      return `Approved · ${label}. Undo did not go through. Try again.`;
    default:
      return null;
  }
}

/** The words of a plan receipt after its Undo, or null to keep the line. */
function planUndoText(state: ArchiveUndoState | undefined, label: string, said: string): string | null {
  switch (state) {
    case "busy":
      return `Undoing… ${label}`;
    case "done":
    case "partly":
      return `${label}. ${said || planUndoWords(null)}`;
    case "refused":
      return `Approved · ${label}. It is too late to undo it, or you cannot open it now. Change the tasks by hand.`;
    case "failed":
      return `Approved · ${label}. Undo did not go through. Try again.`;
    default:
      return null;
  }
}

/** True when the line offers the Undo button. */
export function archiveUndoOffered(state: ArchiveUndoState | undefined): boolean {
  return state === "ready" || state === "failed";
}
