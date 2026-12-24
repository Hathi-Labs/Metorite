/**
 * The Draft / Live switch of the Studio IDE (STU-RUN-2, task 6019, `ai_studio.md` §6.3). No React.
 *
 * **Draft** is the newest code on test data. Nothing of it reaches a record (`makeTestDoor`). **Live** is the
 * published version, the one that people use, on the real data. The gateway picks that version
 * (`getLivePackage`), so no client value says which code runs.
 *
 * `draftDiffers` says if the draft differs from the live version. It compares the two hashes that the gateway
 * computed for each side, and it answers null while one of them is not known. It never guesses.
 */
import type { TabDef } from "@/components/Tabs";

import { decodePageState } from "./pageState";
import { enterPage, mergePageQuery } from "./usePageState";

export type AppView = "draft" | "live";

/** The hint beside the switch while nothing is published. */
export const NOT_LIVE_YET = "Not published yet";
/** The mark of each view. They answer the question of the owner: what is the mock-up, and what is the real app. */
export const TEST_COPY = "Test copy";
export const REAL_APP = "The real app";
/** The button that opens the Publish dialog from the switch. */
export const PUBLISH_CHANGES = "Publish changes";
/** The link to the published app on its own page. */
export const OPEN_LIVE_APP = "Open the live app";
/** The words of a Live view whose read failed. */
export const LIVE_FAILED = "The live app did not load. Check the connection, then try again.";

/** The line over the app in Live. The line of Draft is `TEST_LINE` (`sampleRows.ts`). */
export function liveViewLine(version: number): string {
  return `Live v${version} · real data. What you do here is saved.`;
}

/** The two segments of the switch. With nothing published, Live does not open. */
export function appViewTabs(liveVersion: number | null): TabDef[] {
  return [
    { id: "draft", label: "Draft", note: "The newest version, on test data" },
    liveVersion === null
      ? { id: "live", label: "Live", note: NOT_LIVE_YET, disabled: true }
      : { id: "live", label: `Live v${liveVersion}`, note: "The version that people use, on real data" },
  ];
}

/** The view that shows: the pick, and always Draft while nothing is published. */
export function shownView(picked: AppView, liveVersion: number | null): AppView {
  return liveVersion === null ? "draft" : picked;
}

/** The pick of the switch, and the app that the member made it for. */
export interface ViewPick {
  pkg: string;
  view: AppView;
}

/**
 * The pick for the app on screen. A pick of another app is no pick, so each app starts on Draft. Else Live would stay
 * picked for an app with nothing published, and that app would turn to its real data at its first publish.
 */
export function pickFor(held: ViewPick, pkg: string): ViewPick {
  return held.pkg === pkg ? held : { pkg, view: "draft" };
}

/** The hashes of one side: the manifest, and the code files. `undefined` is not known, and `null` is no files. */
export interface VersionHashes {
  manifest: string | null | undefined;
  files: string | null | undefined;
  /** STU-ART-4: the logo and the graphics. `manifest_hash` leaves them out. `undefined` is not known. */
  pictures?: string;
}

/** The logo and the graphics of a manifest, as one comparable text. A missing map and an empty one are the same. */
export function picturesOf(manifest: unknown): string | undefined {
  if (!isObject(manifest)) return undefined;
  const assets = isObject(manifest.assets) ? manifest.assets : {};
  return JSON.stringify([manifest.logo ?? null, Object.keys(assets).sort().map((n) => {
    const ref = assets[n];
    return [n, isObject(ref) ? ref.stamp ?? null : null, isObject(ref) ? ref.kind ?? null : null];
  })]);
}

/**
 * True when the draft differs from the live version, false when the two are the same, and null while it is not
 * known. One difference is enough to say true. Both must be known to say false.
 */
export function draftDiffers(draft: VersionHashes, live: VersionHashes | null): boolean | null {
  if (!live || !draft.manifest || !live.manifest) return null;
  if (draft.manifest !== live.manifest) return true;
  if (draft.pictures !== undefined && live.pictures !== undefined && draft.pictures !== live.pictures) return true;
  if (draft.files === undefined || live.files === undefined) return null;
  return draft.files !== live.files;
}

/** The hashes of the stored draft, as the IDE read them. Files that the page did not read are not known. */
export function draftHashes(
  manifestHash: string | null, filesOn: boolean, loaded: { sha: string | null } | null, manifest?: unknown,
): VersionHashes {
  return { manifest: manifestHash, files: filesOn && loaded ? loaded.sha : undefined, pictures: picturesOf(manifest) };
}

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** The hashes of one published version. An answer with no `files_sha256` key (an older gateway) says "not known". */
export function readVersionHashes(body: unknown): VersionHashes {
  const b = isObject(body) ? body : {};
  return {
    manifest: typeof b.manifest_hash === "string" ? b.manifest_hash : undefined,
    files: typeof b.files_sha256 === "string" || b.files_sha256 === null ? b.files_sha256 : undefined,
    pictures: picturesOf(isObject(b.version) ? b.version.manifest : undefined),
  };
}

/** Read the hashes of version `version` of `pkg`. Throws on a failed read, and the caller then knows nothing. */
export async function getVersionHashes(pkg: string, version: number, fetchImpl: typeof fetch = fetch): Promise<VersionHashes> {
  const res = await fetchImpl(`/api/studio/packages/${pkg}/versions/${version}`);
  if (!res.ok) throw new Error("The live version did not load.");
  return readVersionHashes(await res.json().catch(() => ({})));
}

/**
 * The query of the IDE after a change of the switch. Draft and Live hold different rows, so an open record, a pick
 * and a filter of one view mean nothing in the other. The page of the app stays.
 */
export function switchedQuery(current: string): string {
  const s = decodePageState(current);
  const next = enterPage(s, s.page ?? "");
  return mergePageQuery(current, s.page ? next : { ...next, page: undefined });
}
