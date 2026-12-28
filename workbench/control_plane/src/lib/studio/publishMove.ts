/**
 * The publish that moves the data of a live app, for the member in the Publish box (STU-MCP S2b, task 6521,
 * `ai_studio.md` §6.9 "S2b", item 6).
 *
 * A plain publish refuses a draft that changes or removes a published table or field. The server then says
 * what goes (`moveOf`), and the box offers this press. It is the publish of S3b: a backup, and then one
 * transaction that writes the version and moves each record. A refusal changes nothing. The Backups list of
 * the app brings the old version back.
 *
 * Which backup: the newest unused one of the live version that holds the records of a coding agent, because
 * a publish with another one drops them. Else the newest unused one, else a new one. ⚠️ An agent can send
 * records while the box is open. So each press reads the list again, and when the records of the agent are
 * not the ones that the box named, it publishes nothing and the box shows the new list. The press also sends
 * what the box named (`seen`), and the server compares it under the lock of the backup.
 * Pure of React. Fence: `publishMove.test.ts`.
 */
import { MAX_POLLS, POLL_MS, listBackups, lostRead, type BackupList, type DataBackup } from "./dataBackups";
import { serverMessage, serverProblems } from "./draftSave";
import { makeBackup } from "./folderReplace";
import { cleanName } from "./manifestDiff";
import { PUBLISH_FAILED, PUBLISH_STALE, publishedOf, syncProblems, type DataMove, type PublishResult } from "./publish";

interface Picked { id: string; staged: number; removed: number }
export interface MoveOffer extends DataMove {
  /** The backup that the press uses, or null for a new one. */
  backup: Picked | null;
  /** An agent sent records for an older live version. No publish takes them. */
  ignored: boolean;
  /** The backup of a press with no answer. When a publish used it, the next press reads that result. */
  resume?: string;
}

export const MOVE_PRESS = "Back up the data and publish";
export const MOVE_LONG = "The publish still runs. Press the button again in a moment to read its result.";
export const MOVE_NO_ANSWER = "The publish got no answer. It may have worked. Press the button again to read its result.";
export const MOVE_AGENT_STALE =
  "The records changed after your coding agent copied them, so nothing was published. Ask the agent to export the data again and to send its records again. To publish without its records, delete that backup in the Backups list of the app.";
export const MOVE_AGENT_NEW = "The records from your coding agent changed while this box was open. Nothing was published. Read the list, then press the button again.";
export const MOVE_AGENT_FIX = "Ask your coding agent to send records that fit, or change the draft.";
export const MOVE_BUSY = "The records changed during the backup, so nothing was published. Press the button again in a moment.";
export const MOVE_LIVE = "The live app changed while this box was open. Nothing was published. Press Publish again to see what goes now.";
export const MOVE_SWITCHED_OFF = "Your organization cannot move the data of an app now, so nothing was published.";
export const MOVE_OFF_UNKNOWN = "Studio could not read the result of the last press. It may have worked. Press the button again in a moment.";
export const MOVE_OFF = "Studio could not read the backups of this app, so nothing was published. Press the button again in a moment.";

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const pause = (ms: number): Promise<void> => new Promise((go) => { setTimeout(go, ms); });
const count = (n: number): string => (n === 1 ? "1 record" : `${n} records`);

/** The backup of a list that a publish of now can use. */
export function pickBackup(rows: readonly DataBackup[], liveVersion: number | null): Picked | null {
  const fit = rows.filter((b) => b.state === "ready" && !b.used && b.appVersion !== null && b.appVersion === liveVersion);
  const best = fit.find((b) => b.staged > 0) ?? fit[0];
  return best ? { id: best.id, staged: best.staged, removed: best.stagedRemoved } : null;
}

/** `unread`: the list did not load. `off`: the organization cannot move data now. `gone`: the live version changed. */
export type Offered = MoveOffer | "unread" | "off" | "gone";

function offerOf(list: BackupList, move: DataMove): Offered {
  if (list.kind === "failed") return "unread";
  if (list.kind === "off" || !list.canRestore) return "off";
  if (list.liveVersion !== move.liveVersion) return "gone";
  const backup = pickBackup(list.rows, list.liveVersion);
  const ignored = !backup?.staged && list.rows.some((b) => b.state === "ready" && !b.used && b.staged > 0);
  return { tables: move.tables, fields: move.fields, liveVersion: move.liveVersion, backup, ignored };
}

/** The offer for a refused publish, as the backups are now. */
export async function offerMove(pkg: string, move: DataMove, fetchImpl: typeof fetch = fetch): Promise<Offered> {
  return offerOf(await listBackups(pkg, fetchImpl), move);
}

/** True when both offers publish the same records of an agent. */
const sameRecords = (a: Picked | null, b: Picked | null): boolean =>
  (a?.staged ?? 0) === (b?.staged ?? 0) && (a?.removed ?? 0) === (b?.removed ?? 0) && (!a?.staged || a.id === b?.id);

/** What the press does, before the press. `labels` gives the words of the page for a table. */
export function moveLines(o: MoveOffer, labels: ReadonlyMap<string, string> = new Map()): string[] {
  const table = (name: string): string => cleanName(labels.get(name) ?? name);
  const fields = new Map<string, string[]>();
  for (const f of o.fields) fields.set(f.table, [...(fields.get(f.table) ?? []), `"${cleanName(f.field)}"`]);
  const { staged = 0, removed = 0 } = o.backup ?? {};
  const sent = staged - removed;
  return [
    "You can publish this draft with a move of the data. Studio backs up the records and the files first, and it keeps the backup for 30 days.",
    ...o.tables.map((t) => `The table "${table(t)}" and its records go from the live app.`),
    ...[...fields].map(([t, keys]) => `The values of ${keys.join(", ")} go from "${table(t)}".`),
    ...(sent > 0 ? [`Your coding agent sent ${count(sent)} for this change, and the publish uses ${sent === 1 ? "it" : "them"}.`] : []),
    ...(removed > 0 ? [`Your coding agent asks to remove ${count(removed)}, and the publish removes ${removed === 1 ? "it" : "them"}.`] : []),
    ...(o.ignored ? ["Your coding agent sent records for an older version of the app. This publish does not use them."] : []),
    `Each ${staged > 0 ? "other " : ""}record keeps its other values. If a record does not fit the draft, nothing is published.`,
    "To go back, open Backups in the menu of the app and press Restore.",
  ];
}

function refused(status: number, detail: Record<string, unknown>, body: unknown, offer: MoveOffer): PublishResult {
  if (status === 422) {
    const problems = serverProblems(body);
    const first = problems[0] ? ` ${problems[0].message}` : ` ${serverMessage(body) ?? ""}`;
    return { kind: "problems", problems, message: `Studio refused to publish this draft. Nothing was published.${first.trimEnd()}${problems.length > 1 ? ` The Problems panel holds all ${problems.length}.` : ""}` };
  }
  if (detail.code === "tables_removed" && Array.isArray(detail.tables)) {
    const names = detail.tables.filter(isObject).map((t) => t.object).filter((n): n is string => typeof n === "string");
    return { kind: "problems", problems: [], message: "More tables go with this draft. Nothing was published. Read the list, then press the button again.",
      move: { tables: [...new Set([...offer.tables, ...names])], fields: offer.fields, liveVersion: offer.liveVersion } };
  }
  if (detail.code === "objects_out_of_sync" || detail.code === "records_do_not_fit") {
    const problems = syncProblems(body).map((p) => ({ ...p, message: p.message.replaceAll("`", "") }));
    const first = problems[0] ? ` ${problems[0].message}` : "";
    const more = problems.length > 1 ? ` The Problems panel holds all ${problems.length}.` : "";
    const next = detail.code === "records_do_not_fit" ? MOVE_AGENT_FIX : "Change the draft, then publish it again.";
    return { kind: "problems", problems, message: `Nothing was published.${first}${more} ${next}` };
  }
  return { kind: "failed", message: serverMessage(body)?.replaceAll("`", "") ?? PUBLISH_FAILED };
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
  const renew: PublishResult = { kind: "problems", problems: [], message: MOVE_AGENT_NEW, move: { tables: offer.tables, fields: offer.fields, liveVersion: offer.liveVersion } };
  /** The offer of now, or the end of the press. */
  const again = (list: BackupList): MoveOffer | PublishResult => {
    const now = offerOf(list, offer);
    if (typeof now === "string") return { kind: "failed", message: { gone: MOVE_LIVE, off: MOVE_SWITCHED_OFF, unread: MOVE_OFF }[now] };
    return sameRecords(now.backup, offer.backup) ? now : renew;
  };
  // The press before this one can have worked. Then its backup is used, and the server gives that result again.
  // In each other case nothing went live, so this press starts from the same list. A second read could be newer.
  let id: string | null = null;
  const list = await listBackups(pkg, fetchImpl);
  if (offer.resume !== undefined) {
    if (list.kind !== "rows") return { kind: "unknown", message: MOVE_OFF_UNKNOWN, backupId: offer.resume };
    if (list.rows.some((b) => b.id === offer.resume && b.used)) id = offer.resume;
  }
  if (id === null) {
    const now = again(list);
    if ("kind" in now) return now;
    id = now.backup?.id ?? null;
  }
  const agent = (offer.backup?.staged ?? 0) > 0;
  let fresh = false;
  /** The server said that this job runs, so a lost read is no refusal of it. */
  let ran = false;
  /** What the box named for the backup of this press. A new backup holds no record of an agent. */
  const named = () => ({
    live_version: offer.liveVersion, staged: fresh ? 0 : offer.backup?.staged ?? 0, staged_removed: fresh ? 0 : offer.backup?.removed ?? 0,
  });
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
          backup_id: id, remove_objects: offer.tables, seen: named(),
        }),
      });
      body = await res.json().catch(() => null);
    } catch {
      return { kind: "unknown", message: MOVE_NO_ANSWER, backupId: id };
    }
    const detail = isObject(body) && isObject(body.detail) ? body.detail : {};
    // A 5xx with a code is an answer of Studio: that job ended, and nothing went live.
    if (res.status >= 500 && typeof detail.code === "string") return refused(res.status, detail, body, offer);
    if (res.status >= 500) return { kind: "unknown", message: MOVE_NO_ANSWER, backupId: id };
    if (!res.ok) {
      if (ran && lostRead(res.status, body)) return { kind: "unknown", message: MOVE_NO_ANSWER, backupId: id };
      if (detail.code === "draft_changed") return { kind: "stale", message: PUBLISH_STALE };
      if (detail.code === "staged_changed") return renew;
      if (detail.code === "live_changed") return { kind: "failed", message: MOVE_LIVE };
      if (typeof detail.code === "string" && NEW_BACKUP.has(detail.code)) {
        if (agent) return detail.code === "data_changed" ? { kind: "failed", message: MOVE_AGENT_STALE } : renew;
        if (fresh) return { kind: "failed", message: MOVE_BUSY };
        // The agent can send records during this press too.
        const now = again(await listBackups(pkg, fetchImpl));
        if ("kind" in now) return now;
        id = null;
        continue;
      }
      return refused(res.status, detail, body, offer);
    }
    if (isObject(body) && body.state === "prepared") return { kind: "prepared", backupId: id };
    if (isObject(body) && body.state === "running") { ran = true; await wait(POLL_MS); continue; }
    return publishedOf(pkg, body);
  }
  return { kind: "unknown", message: MOVE_LONG, backupId: id ?? undefined };
}
