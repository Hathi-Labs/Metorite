/**
 * The delete of a workflow and of an App Workshop app from AI Studio (task 5280).
 * A Studio package has its own delete in `packageDelete.ts`.
 *
 * Both use routes that exist. `DELETE /api/workflows/<id>` removes the workflow,
 * and the database cascade removes its versions and its triggers. Its runs have
 * no foreign key, so their records stay (migration 132).
 * `DELETE /api/apps/<slug>` has two steps. The first one archives the app. A
 * second one, by the owner, removes the row and its folder.
 *
 * Pure of React. Each sentence of a dialog must be true. Fence: `libraryDelete.test.ts`.
 */
import { refusalReason } from "./packageDelete";

export interface DeleteCopy {
  title: string;
  subject: string;
  body: string;
  note: string | null;
  confirmLabel: string;
}

export function workflowDeleteCopy(name: string): DeleteCopy {
  return {
    title: "Delete this workflow?",
    subject: name,
    body: "This deletes the workflow, its published versions and its triggers for good.\nIts webhook address and its schedules go too.\nYou cannot undo this.",
    note: "The records of its past runs are not deleted.",
    confirmLabel: "Delete workflow",
  };
}

/** May this member delete the app? The server is the judge, and this only hides a sure refusal. */
export function canDeleteWorkshopApp(app: { status: string; role: string }): boolean {
  return app.status === "archived" ? app.role === "own" : app.role === "own" || app.role === "edit";
}

export function workshopDeleteCopy(app: { name: string; status: string; role: string }): DeleteCopy {
  if (app.status === "archived") {
    return {
      title: "Delete this app for good?",
      subject: app.name,
      body: "This deletes the app, its versions, its data and its files.\nYou cannot undo this.",
      note: null,
      confirmLabel: "Delete for good",
    };
  }
  return {
    title: "Archive this app?",
    subject: app.name,
    body: "The first delete archives the app. It does not remove the app or its data.",
    note: app.role === "own"
      ? "To remove it for good, delete it again after this."
      : "Only the owner can remove it for good.",
    confirmLabel: "Archive app",
  };
}

export const OFFLINE_DELETE_LINE = "The server did not answer. Check your connection, then try again.";

/** The line for a refused delete: the words of the server, else the status. */
export function deleteRefusalLine(status: number, body: unknown): string {
  return refusalReason(body) ?? `The delete was refused (HTTP ${status}). Nothing was deleted.`;
}

export type DeleteEnd =
  | { ok: true; archived: boolean }
  | { ok: false; message: string };

/** One DELETE. A 404 means that the thing is already gone, so it counts as done. */
export async function sendDelete(url: string, fetchImpl: typeof fetch = fetch): Promise<DeleteEnd> {
  try {
    const res = await fetchImpl(url, { method: "DELETE" });
    if (res.status === 404) return { ok: true, archived: false };
    const body: unknown = res.status === 204 ? null : await res.json().catch(() => null);
    if (!res.ok) return { ok: false, message: deleteRefusalLine(res.status, body) };
    const status = body && typeof body === "object" ? (body as { status?: unknown }).status : null;
    return { ok: true, archived: status === "archived" };
  } catch {
    return { ok: false, message: OFFLINE_DELETE_LINE };
  }
}

export const workflowDeleteUrl = (id: string): string => `/api/workflows/${encodeURIComponent(id)}`;
export const workshopDeleteUrl = (slug: string): string => `/api/apps/${encodeURIComponent(slug)}`;
