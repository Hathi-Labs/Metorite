/**
 * The door of the saved views of a Studio app (STU-AF-10b-2, `ai_studio.md` AF-10b row).
 *
 * Four requests over the routes of AF-10a (`gateway/routes/studio/views.py`), through the BFF
 * catch-all `/api/studio/[[...path]]`:
 *
 * - `GET /api/studio/packages/{id}/views?object=<name>`: the views that the member reads.
 * - `POST /api/studio/packages/{id}/views`: save a view (201).
 * - `PATCH /api/studio/packages/{id}/views/{view_id}`: rename, change, share or unshare.
 * - `DELETE /api/studio/packages/{id}/views/{view_id}`: delete a view.
 *
 * The server decides who may do what. A failed request throws `ViewDoorError` with the sentence of
 * the server, or a plain sentence of its own. The chat tool `studio_view_manage` (AF-10b-3) sends
 * the same four routes, so `chat_parity.py` names it on each row.
 *
 * The cache prefix is `studio-views:`. No other app uses it. A key is `studio-views:<pkg>:<object>`.
 * Fence: `savedViewsDoor.test.ts`.
 */
import { toSeamView, type Spec, type StudioSavedView, type WireView } from "./savedViewRows";

/** The cache prefix of every Studio view list. */
export const STUDIO_VIEWS_PREFIX = "studio-views:";

/** The scope of one list: the package and the object. */
export function studioViewScope(pkg: string, object: string): string {
  return `${pkg}:${object}`;
}

/** A request that failed. The message is a plain sentence. */
export class ViewDoorError extends Error {
  constructor(message: string, readonly status: number, readonly code: string | null = null) {
    super(message);
    this.name = "ViewDoorError";
  }
}

const isPlain = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

/** The sentence and the code of a refusal. The server's own sentence wins when it sends one. */
/** The 404 sentence of a request on one view. */
export const VIEW_GONE = "That view is gone. Reload the page.";
/** The 404 sentence of a save. No view exists yet, so the app is what the member cannot reach. */
export const SAVE_UNREACHABLE = "This app is not open to you now, so the view was not saved. Reload the page.";

export function refusalOfView(status: number, body: unknown, fallback: string, gone: string = VIEW_GONE): ViewDoorError {
  const detail = isPlain(body) ? body.detail : undefined;
  const message = isPlain(detail) && typeof detail.message === "string" && detail.message.trim()
    ? detail.message.trim()
    : typeof detail === "string" && detail.trim() ? detail.trim() : null;
  const code = isPlain(detail) && typeof detail.code === "string" ? detail.code : null;
  // A 404 names no reason on purpose (the private view of another member reads as gone).
  if (status === 404) return new ViewDoorError(gone, status, code);
  return new ViewDoorError(message ?? fallback, status, code);
}

async function bodyOf(res: Response): Promise<unknown> {
  return res.json().catch(() => ({}));
}

const ok = (status: number): boolean => status >= 200 && status < 300;

/** The views of one object that the member reads, as seam views. */
export async function listStudioViews(
  pkg: string, object: string, fetchImpl: typeof fetch = fetch,
): Promise<StudioSavedView[]> {
  const res = await fetchImpl(
    `/api/studio/packages/${encodeURIComponent(pkg)}/views?object=${encodeURIComponent(object)}`,
  );
  const body = await bodyOf(res);
  if (!ok(res.status)) throw refusalOfView(res.status, body, "The saved views did not load. Reload the page.");
  const raw = isPlain(body) && Array.isArray(body.views) ? body.views : [];
  return raw.filter(isPlain).map((w) => toSeamView(w as unknown as WireView)).filter((v) => v.id !== "");
}

/** What a new view holds. */
export interface NewStudioView {
  object: string;
  name: string;
  shared: boolean;
  spec: Spec;
}

/** Save a view. Gives the saved view. */
export async function createStudioView(
  pkg: string, view: NewStudioView, fetchImpl: typeof fetch = fetch,
): Promise<StudioSavedView> {
  const res = await fetchImpl(`/api/studio/packages/${encodeURIComponent(pkg)}/views`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(view),
  });
  const body = await bodyOf(res);
  if (!ok(res.status)) throw refusalOfView(res.status, body, "The view was not saved. Try again.", SAVE_UNREACHABLE);
  return toSeamView((isPlain(body) && isPlain(body.view) ? body.view : {}) as unknown as WireView);
}

/** A change to a view. Each key is optional. */
export interface StudioViewPatch {
  name?: string;
  shared?: boolean;
  spec?: Spec;
  position?: number;
}

/** Change a view: its name, its spec, its position or its share flag. */
export async function patchStudioView(
  pkg: string, viewId: string, change: StudioViewPatch, fetchImpl: typeof fetch = fetch,
): Promise<StudioSavedView> {
  const res = await fetchImpl(
    `/api/studio/packages/${encodeURIComponent(pkg)}/views/${encodeURIComponent(viewId)}`,
    { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(change) },
  );
  const body = await bodyOf(res);
  if (!ok(res.status)) throw refusalOfView(res.status, body, "The view did not change. Try again.");
  return toSeamView((isPlain(body) && isPlain(body.view) ? body.view : {}) as unknown as WireView);
}

/** Delete a view. */
export async function deleteStudioView(
  pkg: string, viewId: string, fetchImpl: typeof fetch = fetch,
): Promise<void> {
  const res = await fetchImpl(
    `/api/studio/packages/${encodeURIComponent(pkg)}/views/${encodeURIComponent(viewId)}`,
    { method: "DELETE" },
  );
  if (!ok(res.status)) throw refusalOfView(res.status, await bodyOf(res), "The view was not deleted. Try again.");
}

/** A list read that failed. It is an empty list with a mark, so the shared read caches it as data. */
export type ViewList = StudioSavedView[] & { failed?: true };

/** The list, or an empty list marked `failed` when the read fails. Never throws. */
export function listStudioViewsOrFailed(
  pkg: string, object: string, fetchImpl: typeof fetch = fetch,
): Promise<ViewList> {
  return listStudioViews(pkg, object, fetchImpl).catch(() => Object.assign([] as StudioSavedView[], { failed: true as const }));
}

/** True when the list is the mark of a failed read. */
export function listFailed(views: readonly unknown[]): boolean {
  return (views as { failed?: unknown }).failed === true;
}
