/**
 * Replace an app with an uploaded folder (STU-MCP S2b, task 6521, `ai_studio.md` §6.9 "S2b").
 *
 * The rules of the "Replace an app" half of the upload panel. `ReplaceAppPart.tsx` draws them.
 *
 * 1. `readReplaceApps` gives the apps that the member may replace: their own, while the server says
 *    `can_replace`. An empty list hides the choice.
 * 2. `checkReplace` asks what the overwrite changes. It writes nothing.
 * 3. `makeBackup` copies the records and the files first, when the shape of the live data changes.
 * 4. `replaceDraft` sends the folder through the overwrite route of S2. It never publishes.
 * 5. `backupZip` puts one backup in a zip, for the member's own coding agent.
 *
 * Fence: `folderReplace.test.ts`.
 */
import { productName } from "@/lib/brand";
import { APP_FILE, folderCheckOf, uploadRefusal, type FolderCheck, type UploadRefusal } from "./folderUpload";
import { MAX_POLLS, POLL_MS, listBackups, parseBackup, type DataBackup } from "./dataBackups";
import { serverMessage } from "./draftSave";
import { cleanName } from "./manifestDiff";

export interface ReplaceApp { id: string; name: string; live: boolean }

/** One change of the live tables that needs a migration, or that no publish takes. */
export interface ShapeChange { object: string; field: string | null; message: string }
export interface ReplaceChanges {
  added: string[]; changed: string[]; removed: string[];
  /** The logic files that the app keeps. */
  kept: string[];
  newParts: { object: string; field: string | null }[];
  /** STU-MCP S3h. Each part of a live field that the next publish changes in place. */
  edited: { object: string; field: string; part: string }[];
  shape: ShapeChange[];
  refused: ShapeChange[];
}
export interface ReplaceCheck { check: FolderCheck; base: string; changes: ReplaceChanges }

/** What the organization may do with the data. `failed`: the read did not work, so nothing is promised. */
export type DataRight = "none" | "backup" | "migrate" | "failed";

export const REPLACE_WORDS = {
  choice: "What should Studio do with this folder?",
  asNew: "Make a new app",
  asReplace: "Replace an app",
  pick: "Choose the app to replace",
  notLive: "Not published yet",
  same: "This folder is the same as the draft of the app. There is nothing to replace.",
  draftOnly: "Only the draft changes. The people who use the app see nothing until you press Publish.",
  notApp: "This app is not open to you any more, or your organization cannot replace an app. Choose another app.",
  stale: "The draft of this app changed after the check, so nothing was replaced. Studio checked the folder again. Read the changes, then press the button again.",
  failed: "Studio could not replace the draft. Try again.",
  shapeLead: "The data of the live app changes:",
  refusedLead: "Publish will refuse these changes. You can replace the draft and repair them in Studio:",
  backupFirst: "Studio first makes a backup of the records and the files, and it keeps the backup for 30 days. You can restore the app from it.",
  noBackup: "Your organization cannot back up the data of an app yet, so Publish will refuse the change of the data. The records stay as they are.",
  noMigrate: "Your organization cannot change the data of a live app yet, so Publish will refuse the change of the data. The records stay as they are.",
  rightUnknown: "Studio could not read whether a backup is possible. Press the button to try again.",
  backupFailed: "The backup did not finish, so the draft was not replaced. Try again in a moment.",
  backupTooLarge: "The data of this app is too large for a backup, so the draft was not replaced. Delete an old backup in the Backups list of an app, then try again.",
  backupLong: "The backup still runs, so the draft is not replaced yet. Press the button again in a minute.",
  replace: "Replace the draft",
  backupReplace: "Back up, then replace the draft",
  download: "Download the data",
  open: "Open the draft",
  replaceHeld: "Replace that app with this folder",
  downloadFailed: "Studio could not read the backup. Check your connection, then try again.",
} as const;

type Fetch = typeof fetch;
const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const strings = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
const rows = (v: unknown): Record<string, unknown>[] => (Array.isArray(v) ? v.filter(isObject) : []);
const text = (v: unknown): string | null => (typeof v === "string" && v ? v : null);
const pause = (ms: number): Promise<void> => new Promise((go) => { setTimeout(go, ms); });

/** The apps that the member may replace. A fault, a closed switch and an empty list all give none. */
export async function readReplaceApps(fetchImpl: Fetch = fetch): Promise<ReplaceApp[]> {
  try {
    const res = await fetchImpl("/api/studio/packages");
    const body: unknown = res.ok ? await res.json().catch(() => null) : null;
    if (!isObject(body) || body.can_replace !== true) return [];
    return rows(body.packages).filter((p) => typeof p.id === "string")
      .map((p) => ({ id: String(p.id), name: text(p.name) ?? "No name", live: typeof p.live_version === "number" }));
  } catch {
    return [];
  }
}

/** The words of the panel for a change that a migration carries. The words of the server say "cannot go yet". */
const SHAPE_WORDS: Partial<Record<string, (table: string, field: string) => string>> = {
  object_removed: (t) => `The table ${t} goes, with its records.`,
  field_removed: (t, f) => `${t} loses the field ${f}, with its values.`,
  field_changed: (t, f) => `The field ${f} of ${t} changes.`,
  required_over_records: (t, f) => `Each record of ${t} must have a value in the field ${f}.`,
  rules_refused: (t, f) => `Studio computes the field ${f} of ${t} again for each record.`,
};
const carried = (v: unknown, label: (name: string) => string): ShapeChange[] => shapes(v, label).map((p, i) => {
  const words = SHAPE_WORDS[String(rows(v)[i].kind)];
  return words && (p.field !== null || rows(v)[i].kind === "object_removed") ? { ...p, message: words(p.object, p.field ?? "") } : p;
});

/** The problems, with the label of the table in place of its name. A field with that name too keeps the text as it is. */
const shapes = (v: unknown, label: (name: string) => string): ShapeChange[] => rows(v).map((p) => {
  const object = text(p.object) ?? "";
  const field = text(p.field);
  const said = text(p.message) ?? "This part does not fit the live data.";
  const named = object && object !== field ? said.split(`\`${object}\``).join(label(object)) : said;
  return { object: label(object), field, message: named.replaceAll("`", "") };
});

function changesOf(raw: unknown): ReplaceChanges | null {
  if (!isObject(raw) || !isObject(raw.files) || !isObject(raw.data)) return null;
  const { files, data } = raw;
  const labels = new Map(Object.entries(isObject(data.labels) ? data.labels : {}));
  const label = (name: string): string => cleanName(labels.get(name)) || name;
  return {
    added: strings(files.added), changed: strings(files.changed), removed: strings(files.removed), kept: strings(files.kept),
    newParts: rows(data.added).map((p) => ({ object: label(text(p.object) ?? ""), field: text(p.field) })),
    edited: rows(data.edited).map((p) => ({ object: label(text(p.object) ?? ""), field: text(p.field) ?? "", part: text(p.part) ?? "" })),
    shape: carried(data.shape, label), refused: shapes(data.refused, label),
  };
}

export type CheckAnswer = { ok: true; found: ReplaceCheck | FolderCheck } | { ok: false; refusal: UploadRefusal };

/** The words of a refusal for this half. A 404 is about the app, and never about the upload itself. */
export function replaceRefusal(status: number, body: unknown): UploadRefusal {
  if (status === 404) return { kind: "failed", message: REPLACE_WORDS.notApp };
  const said = uploadRefusal(status, body);
  return said.kind === "failed" ? { kind: "failed", message: REPLACE_WORDS.failed } : said;
}

const NETWORK: UploadRefusal = { kind: "network", message: "Studio did not answer. Check your connection, then try again." };

/** What the overwrite of the draft of `pkg` with `files` changes. A folder with problems has no changes to show. */
export async function checkReplace(pkg: string, files: Record<string, string>, fetchImpl: Fetch = fetch): Promise<CheckAnswer> {
  try {
    const res = await fetchImpl(`/api/studio/packages/${encodeURIComponent(pkg)}/tree/check`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ files, replace: true }),
    });
    const body: unknown = await res.json().catch(() => null);
    if (res.status !== 200 || !isObject(body)) return { ok: false, refusal: replaceRefusal(res.status, body) };
    const check = folderCheckOf(body);
    const changes = changesOf(body.changes);
    if (!check.ok) return { ok: true, found: check };
    if (!changes || typeof body.base !== "string") return { ok: false, refusal: { kind: "failed", message: REPLACE_WORDS.failed } };
    return { ok: true, found: { check, base: body.base, changes } };
  } catch {
    return { ok: false, refusal: NETWORK };
  }
}

/** What the organization may do with the data of `pkg`. */
export async function readDataRight(pkg: string, fetchImpl: Fetch = fetch): Promise<DataRight> {
  const list = await listBackups(pkg, fetchImpl);
  if (list.kind === "failed") return "failed";
  if (list.kind === "off") return "none";
  return list.canRestore ? "migrate" : "backup";
}

/** True when the live data changes in a way that a publish cannot do alone. */
export const needsMigration = (c: ReplaceChanges): boolean => c.shape.length > 0;

/** The backup runs first only when the shape changes and the organization can make one. */
export const backsUpFirst = (c: ReplaceChanges, right: DataRight): boolean =>
  needsMigration(c) && (right === "backup" || right === "migrate");

/** The line about the backup, for a change of the shape. Null when the shape stays. */
export function backupLines(c: ReplaceChanges, right: DataRight): string[] {
  if (!needsMigration(c)) return [];
  if (right === "failed") return [REPLACE_WORDS.rightUnknown];
  if (right === "none") return [REPLACE_WORDS.noBackup];
  return right === "migrate" ? [REPLACE_WORDS.backupFirst] : [REPLACE_WORDS.backupFirst, REPLACE_WORDS.noMigrate];
}

/** True when the folder changes nothing. */
export const sameFolder = (c: ReplaceChanges): boolean => c.added.length + c.changed.length + c.removed.length === 0;

/** The new tables and fields, one line for each table. They need no migration. */
export function newPartLines(c: ReplaceChanges): string[] {
  const byTable = new Map<string, string[]>();
  for (const { object, field } of c.newParts) {
    const held = byTable.get(object) ?? [];
    if (field) held.push(field);
    byTable.set(object, held);
  }
  return [...byTable].map(([table, fields]) =>
    fields.length === 0 ? `New table ${table}.` : `New ${fields.length === 1 ? "field" : "fields"} in ${table}: ${fields.join(", ")}.`);
}

const EDIT_WORDS: Record<string, string> = {
  label: "gets a new label", options: "gets a new option list", required: "is optional after the publish",
};

/** The live fields that change in place, one line for each part. They need no migration. */
export const editedLines = (c: ReplaceChanges): string[] =>
  c.edited.map((e) => `The field ${e.field} in ${e.object} ${EDIT_WORDS[e.part] ?? "changes"}.`);

/** Send the overwrite. `stale`: the draft changed after the check, so nothing was written. */
export async function replaceDraft(
  pkg: string, base: string, files: Record<string, string>, fetchImpl: Fetch = fetch,
): Promise<{ kind: "done" } | { kind: "stale" } | { kind: "refused"; refusal: UploadRefusal }> {
  try {
    const res = await fetchImpl(`/api/studio/packages/${encodeURIComponent(pkg)}/tree`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ base, files, replace: true }),
    });
    const body: unknown = await res.json().catch(() => null);
    if (res.ok) return { kind: "done" };
    const detail = isObject(body) && isObject(body.detail) ? body.detail : {};
    if (res.status === 409 && detail.code === "draft_changed") return { kind: "stale" };
    return { kind: "refused", refusal: replaceRefusal(res.status, body) };
  } catch {
    return { kind: "refused", refusal: NETWORK };
  }
}

/** Make a backup and wait until it is ready. A string is the words of the failure. A copy that runs already is the answer. */
export async function makeBackup(
  pkg: string, deps: { fetchImpl?: Fetch; wait?: (ms: number) => Promise<void>; signal?: AbortSignal } = {},
): Promise<DataBackup | string> {
  const { fetchImpl = fetch, wait = pause, signal } = deps;
  const at = `/api/studio/packages/${encodeURIComponent(pkg)}/backups`;
  try {
    let res = await fetchImpl(`/api/studio/packages/${encodeURIComponent(pkg)}/backups`, { method: "POST", signal });
    for (let i = 0; i < MAX_POLLS; i++) {
      const body: unknown = await res.json().catch(() => null);
      if (!res.ok) return (res.status < 500 && res.status !== 404 ? serverMessage(body) : null) ?? REPLACE_WORDS.backupFailed;
      const backup = parseBackup(body);
      if (!backup) return REPLACE_WORDS.backupFailed;
      if (backup.state === "ready") return backup;
      if (backup.state === "failed") {
        return isObject(body) && body.failure === "too_large" ? REPLACE_WORDS.backupTooLarge : REPLACE_WORDS.backupFailed;
      }
      await wait(POLL_MS);
      if (signal?.aborted) return REPLACE_WORDS.backupFailed;
      res = await fetchImpl(`${at}/${encodeURIComponent(backup.id)}`, { signal });
    }
    return REPLACE_WORDS.backupLong;
  } catch {
    return REPLACE_WORDS.backupFailed;
  }
}

// ── "Download the data" ─────────────────────────────────────────────────────

/** The most bytes of files in one zip. The browser holds the zip in memory. */
export const MAX_ZIP_FILE_BYTES = 200 * 1024 * 1024;

export interface BackupZip {
  bytes: Uint8Array<ArrayBuffer>;
  /** The files that the zip leaves out, each with the reason. */
  left: string[];
}

/** A name that is safe in a zip on each system. */
export function zipName(raw: string): string {
  const flat = raw.replace(/[\u0000-\u001f\u007f<>:"/\\|?*]/g, "_").replace(/^\.+/, "_").replace(/[. ]+$/, "").trim();
  return flat.slice(-120) || "file";
}

/** The words for the coding agent. `name` is text of a person, so it is one plain line. */
export function agentReadme(pkg: string, name: string, backup: DataBackup, withheld: Record<string, string[]>, left: string[]): string {
  const hidden = Object.entries(withheld).filter(([, keys]) => keys.length > 0);
  return [
    `# The data of the app "${name.replace(/\s+/g, " ").slice(0, 120)}"`, "",
    `App id (package_id): ${pkg}`, `Backup id (backup_id): ${backup.id}`,
    `The backup goes on: ${backup.expiresAt ?? "it stays"}`, "",
    "## What is here", "",
    "- records/<table>.json holds each record of the live app, with its id.",
    "- files.json names each file, and files/ holds the bytes.",
    ...hidden.map(([table, keys]) => `- ${table}: the sensitive fields ${keys.join(", ")} are not in the records. ${productName()} keeps their values.`),
    ...(left.length > 0 ? ["- files.json marks each file that this zip leaves out."] : []), "",
    "## How to move the data to the new version", "",
    `Use the ${productName()} MCP. Nothing goes live before the last step.`, "",
    "1. Read the draft with studio_pull. It gives the tree_sha.",
    "2. A record that you do not send keeps its values, less the removed fields.",
    "3. Send the records that change with studio_import_data, with this backup_id and the tree_sha.",
    "4. Publish with studio_publish, with the tree_sha and this backup_id. Ask the member first.",
    "5. If the records changed after this backup, the publish says so. Make a new backup with studio_export_data, then send the records again.",
    "6. studio_restore_data with this backup_id puts the old version and the old data back.", "",
  ].join("\n");
}

async function json(url: string, fetchImpl: Fetch): Promise<Record<string, unknown>> {
  const res = await fetchImpl(url);
  const body: unknown = res.ok ? await res.json().catch(() => null) : null;
  if (!isObject(body)) throw new Error("read");
  return body;
}

/** Read one backup through its read routes, and put it in a zip. Throws when a read of the records fails. */
export async function backupZip(
  pkg: string, name: string, backup: DataBackup, fetchImpl: Fetch = fetch, limit = MAX_ZIP_FILE_BYTES,
): Promise<BackupZip> {
  const at = `/api/studio/packages/${encodeURIComponent(pkg)}/backups/${encodeURIComponent(backup.id)}`;
  const { zipSync, strToU8 } = await import("fflate");
  const out: Record<string, Uint8Array | [Uint8Array, { level: 0 }]> = {};
  const left: string[] = [];
  const withheld: Record<string, string[]> = {};
  const listed: Record<string, unknown>[] = [];
  const doc = (v: unknown) => strToU8(`${JSON.stringify(v, null, 2)}\n`);
  let held = 0;
  for (const table of rows((await json(at, fetchImpl)).objects).map((o) => String(o.name))) {
    const query = `object=${encodeURIComponent(table)}`;
    const records: unknown[] = [];
    let after: string | null = null;
    do {
      const page = await json(`${at}/records?${query}${after ? `&cursor=${encodeURIComponent(after)}` : ""}`, fetchImpl);
      records.push(...rows(page.records));
      withheld[table] = strings(page.withheld);
      after = text(page.next_cursor);
    } while (after);
    out[`records/${zipName(table)}.json`] = doc({ table, withheld: withheld[table], records });
    do {
      const page = await json(`${at}/files?${query}${after ? `&cursor=${encodeURIComponent(after)}` : ""}`, fetchImpl);
      for (const f of rows(page.files)) {
        const id = String(f.id);
        const size = typeof f.size_bytes === "number" ? f.size_bytes : 0;
        const label = text(f.name) ?? id;
        const skip = async (): Promise<string | null> => {
          if (f.withheld === true) return `It prints a sensitive value, so it stays in ${productName()}.`;
          if (held + size > limit) return "The zip is full.";
          const res = await fetchImpl(`${at}/files/${encodeURIComponent(id)}`).catch(() => null);
          if (!res?.ok) return res?.status === 410 ? `${productName()} lost its bytes.` : "The download failed.";
          const bytes = new Uint8Array(await res.arrayBuffer());
          held += bytes.length;
          out[`files/${zipName(table)}/${id}-${zipName(label)}`] = [bytes, { level: 0 }];
          return null;
        };
        const why = await skip();
        if (why) left.push(`${label}: ${why}`);
        listed.push({ ...f, table, ...(why ? { left_out: why } : { path: `files/${zipName(table)}/${id}-${zipName(label)}` }) });
      }
      after = text(page.next_cursor);
    } while (after);
  }
  out["files.json"] = doc(listed);
  out["backup.json"] = doc({
    package_id: pkg, backup_id: backup.id, app_version: backup.appVersion, created_at: backup.createdAt, expires_at: backup.expiresAt, withheld,
  });
  out["README.md"] = strToU8(agentReadme(pkg, name, backup, withheld, left));
  return { bytes: zipSync(out, { level: 6 }) as Uint8Array<ArrayBuffer>, left };
}

/** The file name of the zip. */
export const zipFileName = (name: string): string =>
  `${name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60) || "app"}-data.zip`;

/** The name that the folder gives the app, when it differs from the name of now. */
export function newName(files: Record<string, string>, now: string): string | null {
  try {
    const app: unknown = JSON.parse(files[APP_FILE] ?? "");
    const name = isObject(app) ? text(app.name)?.trim() : null;
    return name && name !== now ? name : null;
  } catch {
    return null;
  }
}
