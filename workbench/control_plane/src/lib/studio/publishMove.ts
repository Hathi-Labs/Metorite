/**
 * The publish that moves the data of a live app, for the member in the Publish box (STU-MCP S2b, task 6521,
 * `ai_studio.md` §6.9 "S2b", item 6).
 *
 * A plain publish refuses a draft that changes or removes a published table or field. The box then offers
 * this press. It is the publish of S3b: a backup, and then one transaction that writes the version and moves
 * each record. A refusal changes nothing. The Backups list of the app brings the old version back.
 *
 * Which backup: the newest unused one of the live version that holds the records of a coding agent, because
 * a publish with another one drops them. Else the newest unused one, else a new one. When the records changed
 * after a backup with no records of an agent, the press makes a new one and tries once more.
 * Pure of React. Fence: `publishMove.test.ts`.
 */
import { MAX_POLLS, POLL_MS, listBackups, type DataBackup } from "./dataBackups";
import { serverMessage } from "./draftSave";
import { makeBackup } from "./folderReplace";
import { cleanName } from "./manifestDiff";
import {
  PUBLISH_FAILED, PUBLISH_STALE, PUBLISH_UNKNOWN, publishedOf, syncProblems, type DataMove, type PublishResult,
} from "./publish";

export interface MoveOffer extends DataMove {
  /** The backup that the press uses, or null for a new one. */
  backup: { id: string; staged: number } | null;
}

export const MOVE_PRESS = "Back up the data and publish";
export const MOVE_LONG = "The publish still runs. Press the button again in a moment to read its result.";
export const MOVE_AGENT_STALE =
  "The records changed after your coding agent copied them, so nothing was published. Ask the agent to export the data again, then to send its records again.";
export const MOVE_AGENT_FIX = "Ask your coding agent to send records that fit, or change the draft.";

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const pause = (ms: number): Promise<void> => new Promise((go) => { setTimeout(go, ms); });

/** The backup of a list that a publish of now can use. */
export function pickBackup(rows: readonly DataBackup[], liveVersion: number | null): MoveOffer["backup"] {
  const fit = rows.filter((b) => b.state === "ready" && !b.used && b.appVersion !== null && b.appVersion === liveVersion);
  const best = fit.find((b) => b.staged > 0) ?? fit[0];
  return best ? { id: best.id, staged: best.staged } : null;
}

/** The offer for a refused publish, or null while the organization cannot move data. */
export async function offerMove(pkg: string, move: DataMove, fetchImpl: typeof fetch = fetch): Promise<MoveOffer | null> {
  const list = await listBackups(pkg, fetchImpl);
  if (list.kind !== "rows" || !list.canRestore) return null;
  return { ...move, backup: pickBackup(list.rows, list.liveVersion) };
}

/** What the press does, before the press. `labels` gives the words of the page for a table. */
export function moveLines(o: MoveOffer, labels: ReadonlyMap<string, string> = new Map()): string[] {
  const table = (name: string): string => cleanName(labels.get(name) ?? name);
  const fields = new Map<string, string[]>();
  for (const f of o.fields) fields.set(f.table, [...(fields.get(f.table) ?? []), `«${cleanName(f.field)}»`]);
  return [
    "You can publish this draft with a move of the data. Studio backs up the records and the files first, and it keeps the backup for 30 days.",
    ...o.tables.map((t) => `The table «${table(t)}» and its records go from the live app.`),
    ...[...fields].map(([t, keys]) => `The values of ${keys.join(", ")} go from «${table(t)}».`),
    o.backup && o.backup.staged > 0
      ? `Your coding agent sent ${o.backup.staged === 1 ? "1 record" : `${o.backup.staged} records`} for this change, and the publish uses ${o.backup.staged === 1 ? "it" : "them"}. Each other record keeps its other values.`
      : "Each record keeps its other values. If a record does not fit the draft, nothing is published.",
    "To go back, open Backups in the menu of the app and press Restore.",
  ];
}

function refused(detail: Record<string, unknown>, body: unknown, offer: MoveOffer): PublishResult {
  const words = serverMessage(body)?.replaceAll("`", "") ?? PUBLISH_FAILED;
  if (detail.code === "tables_removed" && Array.isArray(detail.tables)) {
    const names = detail.tables.filter(isObject).map((t) => t.object).filter((n): n is string => typeof n === "string");
    return { kind: "problems", problems: [], message: "More tables go with this draft. Nothing was published. Read the list, then press the button again.",
      move: { tables: [...new Set([...offer.tables, ...names])], fields: offer.fields } };
  }
  if (detail.code === "objects_out_of_sync" || detail.code === "records_do_not_fit") {
    const problems = syncProblems(body).map((p) => ({ ...p, message: p.message.replaceAll("`", "") }));
    const first = problems[0] ? ` ${problems[0].message}` : "";
    const more = problems.length > 1 ? ` The Problems panel holds all ${problems.length}.` : "";
    return { kind: "problems", problems, message: `Nothing was published.${first}${more} ${MOVE_AGENT_FIX}` };
  }
  return { kind: "failed", message: words };
}

/** The refusals that a new backup repairs. */
const NEW_BACKUP = new Set(["data_changed", "no_backup", "backup_used", "backup_not_ready"]);

/** Back up the data when no backup fits, publish with it, and read the job until it ends. Never throws. */
export async function publishWithData(
  pkg: string, draft: { notes: string; basedOn: string; filesBasedOn: string | null; offer: MoveOffer },
  deps: { fetchImpl?: typeof fetch; wait?: (ms: number) => Promise<void> } = {},
): Promise<PublishResult> {
  const { fetchImpl = fetch, wait = pause } = deps;
  const { offer } = draft;
  let id = offer.backup?.id ?? null;
  let fresh = false;
  for (let i = 0; i < MAX_POLLS; i++) {
    if (id === null) {
      const made = await makeBackup(pkg, { fetchImpl, wait });
      if (typeof made === "string") return { kind: "failed", message: made.replace("the draft was not replaced", "nothing was published").replace("the draft is not replaced yet", "nothing is published yet") };
      id = made.id;
      fresh = true;
    }
    let res: Response;
    let body: unknown;
    try {
      res = await fetchImpl(`/api/studio/packages/${pkg}/versions`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          notes: draft.notes.trim(), based_on: draft.basedOn, ...(draft.filesBasedOn ? { files_based_on: draft.filesBasedOn } : {}),
          backup_id: id, remove_objects: offer.tables,
        }),
      });
      body = await res.json().catch(() => null);
    } catch {
      return { kind: "unknown", message: PUBLISH_UNKNOWN };
    }
    if (res.status >= 500) return { kind: "unknown", message: PUBLISH_UNKNOWN };
    const detail = isObject(body) && isObject(body.detail) ? body.detail : {};
    if (!res.ok) {
      if (detail.code === "draft_changed") return { kind: "stale", message: PUBLISH_STALE };
      if (typeof detail.code === "string" && NEW_BACKUP.has(detail.code)) {
        if (offer.backup && offer.backup.staged > 0) return { kind: "failed", message: MOVE_AGENT_STALE };
        if (!fresh) { id = null; continue; }
      }
      return refused(detail, body, offer);
    }
    if (isObject(body) && body.state === "prepared") return { kind: "prepared", backupId: id };
    if (isObject(body) && body.state === "running") { await wait(POLL_MS); continue; }
    return publishedOf(pkg, body);
  }
  return { kind: "unknown", message: MOVE_LONG };
}
