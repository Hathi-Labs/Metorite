/**
 * The files of the custom screen of one `code` view (L1b D2 and D4, task 4877,
 * `ai_studio_rows/L1.md`).
 *
 * The screen `<name>` is the folder `screens/<name>/` of the files of a version.
 * {@link screenSubtree} strips that prefix, so `screens/<name>/index.tsx` becomes the
 * `index.tsx` of `CustomScreen`. A relative import that leaves the folder finds no file
 * and gives `compile_failed` (L1a D2).
 *
 * {@link screenUrl} picks the route by the `access` of the package answer. A viewer
 * (J2a) reads `GET /api/studio/packages/{id}/screen`: the screen files of the APPROVED
 * installed version, and nothing else. The owner reads the draft files of G8a and draws
 * them as the author. Both go through the one studio proxy (`app/api/studio`).
 *
 * The client does not check `files_sha256`. The hash is an opaque id of the version.
 * Fence: `screenFiles.test.ts`.
 */
import { STUDIO_CODE_ERRORS } from "./codeErrors";
import type { PackageAccess } from "./realDoor";
import { SCREEN_ENTRY, type ScreenFiles } from "./screenCompile";

/** The first folder of a screen path. The gateway twin is `packages_store.SCREENS_DIR`. */
export const SCREENS_DIR = "screens";

/** What the cell draws after the read. */
export type ScreenLoad =
  | { kind: "ok"; files: ScreenFiles }
  /** The version holds no `index.tsx` for this screen. */
  | { kind: "missing" }
  /** The gateway refused the read: the org paused code, or the version is not approved. */
  | { kind: "refused"; code: "code_paused" | "not_approved"; message: string }
  /** No such app, or the gate is closed: the one 404 body. */
  | { kind: "off" }
  | { kind: "failed"; message: string };

/** The words of a read that got no answer. */
export const SCREEN_READ_FAILED = "The screen could not be read. Try again in a moment.";

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** The route of the screen files: the viewer read of L1b, or the draft files of G8a for each other answer. */
export function screenUrl(pkg: string, access: PackageAccess): string {
  const id = encodeURIComponent(pkg);
  return access === "viewer" ? `/api/studio/packages/${id}/screen` : `/api/studio/packages/${id}/files`;
}

/**
 * The cache key of one screen read. The `version` is the `sha` of the draft files in the IDE. A cell that
 * mounted before Mira wrote the file read `missing`, so a new `sha` must read again (STU-CF-R2, task 5548).
 */
export function screenCacheKey(pkg: string, access: PackageAccess, name: string, version: string | null = null): string {
  return `studio:screen:${access}:${pkg}:${name}:${version ?? ""}`;
}

/** The files under `screens/<name>/`, with that prefix stripped. A value that is not text never shows. */
export function screenSubtree(files: unknown, name: string): Record<string, string> {
  const out: Record<string, string> = {};
  if (!isObject(files) || !name) return out;
  const prefix = `${SCREENS_DIR}/${name}/`;
  for (const [path, text] of Object.entries(files)) {
    if (typeof text === "string" && path.startsWith(prefix) && path.length > prefix.length) {
      out[path.slice(prefix.length)] = text;
    }
  }
  return out;
}

/** Read the files of the screen `name` of `pkg`, by the route that `access` picks. */
export async function loadScreen(
  pkg: string, access: PackageAccess, name: string, fetchImpl: typeof fetch = fetch,
): Promise<ScreenLoad> {
  let res: Response;
  try {
    res = await fetchImpl(screenUrl(pkg, access), { credentials: "same-origin" });
  } catch {
    return { kind: "failed", message: SCREEN_READ_FAILED };
  }
  if (res.status === 404) return { kind: "off" };
  const body: unknown = await res.json().catch(() => null);
  if (res.status === 403) {
    const detail = isObject(body) && isObject(body.detail) ? body.detail : {};
    const code = detail.code === "not_approved" ? "not_approved" : "code_paused";
    return { kind: "refused", code, message: STUDIO_CODE_ERRORS[code] };
  }
  if (!res.ok || !isObject(body)) return { kind: "failed", message: SCREEN_READ_FAILED };
  const files = screenSubtree(body.files, name);
  if (!Object.hasOwn(files, SCREEN_ENTRY)) return { kind: "missing" };
  return { kind: "ok", files: Object.freeze(files) };
}
