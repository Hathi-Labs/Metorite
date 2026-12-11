/**
 * The files of the custom screen of one `code` view (L1b D2 and D4, task 4877, and L1b-2 D9,
 * task 5543, `ai_studio_rows/L1.md`).
 *
 * L1b-2 D9: the screen `<name>` is the file `screens/<Name>.tsx`, as Mira and the IDE write it
 * (G16 B). Its compile map is each `.ts` and `.tsx` file outside `modules/`, at its own path, so
 * a helper file anywhere beside it compiles. The old shape `screens/<name>/index.tsx` still draws,
 * over the same map. {@link screenSource} reads the one path rule of `draftScreens.ts`, which the
 * draft preview reads too.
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
import { compileMap, screenEntry } from "./draftScreens";
import type { PackageAccess } from "./realDoor";
import type { ScreenFiles } from "./screenCompile";

/** The first folder of a screen path. The gateway twin is `packages_store.SCREENS_DIR`. */
export const SCREENS_DIR = "screens";

/** The compile map of one screen, and its entry: the file whose default export is the screen. */
export interface ScreenSource {
  files: ScreenFiles;
  entry: string;
}

/** What the cell draws after the read. */
export type ScreenLoad =
  | ({ kind: "ok" } & ScreenSource)
  /** The version holds no `screens/<Name>.tsx` and no `screens/<name>/index.tsx` for this screen. */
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
 * On the page of a live app the `version` is {@link liveScreenVersion}, so a publish reads the screen again.
 */
export function screenCacheKey(pkg: string, access: PackageAccess, name: string, version: string | null = null): string {
  return `studio:screen:${access}:${pkg}:${name}:${version ?? ""}`;
}

/**
 * The `version` of a screen on the page of a live app: the number of the published version. It says WHEN the
 * page reads the screen again, and not which files it gets. A viewer reads the files of that version. The
 * OWNER reads the draft files ({@link screenUrl}), so for the owner one number can stand for many sets of
 * files: a save of the draft runs on the owner's page at the next read. A save does not move the number, so
 * a member who types in the live app keeps the screen while Mira edits. Null while nothing is live.
 */
export function liveScreenVersion(liveVersion: number | undefined): string | null {
  return liveVersion === undefined ? null : `live:${liveVersion}`;
}

/** The screen that a cell draws now: its files, and the text that tells two screens apart. */
export interface HeldScreen {
  /** The screen that the files belong to: the access, the package and the name. */
  of: string;
  text: string;
  source: ScreenSource;
}

/** The text of a good read, or null for each other answer. Equal text is the same screen. */
export function screenText(load: ScreenLoad | undefined): string | null {
  return load?.kind === "ok" ? JSON.stringify([load.entry, load.files]) : null;
}

/**
 * The screen that the cell draws after `load`. A read that runs, and a read that failed, keep the screen that
 * shows, so a new version never blanks the cell. Files that did not change keep the SAME object, so the frame
 * does not mount again and the member loses no typed text. Each other answer (missing, refused, off) drops it.
 */
export function nextScreen(prev: HeldScreen | null, of: string, load: ScreenLoad | undefined, text: string | null): HeldScreen | null {
  const same = prev !== null && prev.of === of ? prev : null;
  if (load === undefined || load.kind === "failed") return same;
  if (load.kind !== "ok" || text === null) return null;
  return same && same.text === text ? same : { of, text, source: { files: load.files, entry: load.entry } };
}

/**
 * The compile map and the entry of the screen `name` in `files`, or null when no entry exists.
 * The map is each text file of `isScreenSource` (`draftScreens.ts`). A module file, `AGENTS.md`
 * and a value that is not text never show.
 */
export function screenSource(files: unknown, name: string): ScreenSource | null {
  if (!isObject(files) || !name) return null;
  const map = compileMap(files);
  const entry = screenEntry(map, name);
  return entry === null ? null : { files: map, entry };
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
  const source = screenSource(body.files, name);
  if (!source) return { kind: "missing" };
  return { kind: "ok", ...source };
}
