/**
 * A prepared version of an app, for the Publish box (`ai_studio.md` §6.9 "The apps of other members", STU-MCP
 * S3d, task 6516).
 *
 * An outside agent migrated the data of an app that the organization or a group installed. The version
 * waits, and nothing changed yet. The owner reads the counts and the installs here, and one press makes
 * the version live, migrates the records and moves the installs. The press is a job: the same call
 * again reads it, so a repeat never starts a second one.
 * Pure of React. Fence: `preparedVersion.test.ts`.
 */
import { POLL_MS, MAX_POLLS } from "./dataBackups";
import { serverMessage } from "./draftSave";
import { namedApps } from "./installConsent";
import { cleanName, NO_ROLE_LOSES } from "./manifestDiff";
import { openedLines } from "./publish";

/** `label` is the words of the page for the table. */
export interface TableMove { table: string; label: string; kept: number; changed: number; added: number; removed: number }
export interface PreparedInstall { scope: string; version: number | null; widens: string[] }
export interface PreparedVersion {
  backupId: string;
  version: number;
  liveVersion: number | null;
  filesSha: string | null;
  consentHash: string;
  installs: PreparedInstall[];
  /** The people with a share of the app. They get the version at the press, with no install to update. */
  sharedPeople: number;
  removedTables: string[];
  moves: TableMove[];
  /** The sensitive fields that the press opens, before anything is live. */
  opens: string[];
  /** The open tables that take roles: a person with no role loses the records. */
  closes: string[];
  staleViews: string[];
  /** The workflows of this member, and the count of those of other members. */
  staleWorkflows: string[];
  otherWorkflows: number;
  dataChanged: boolean;
  review: string | null;
  needsApproval: boolean;
  canInstall: boolean;
}
export type PreparedRead = { kind: "ok"; prepared: PreparedVersion } | { kind: "gone" } | { kind: "failed" };
export type PressEnd =
  | { kind: "done"; version: number }
  | { kind: "unknown"; message: string }
  /** The server refused, and nothing changed. The caller reads the version again. */
  | { kind: "refused"; message: string };

export const PREPARED_FAILED = "The prepared version did not load. Check your connection, then press Try again.";
export const PRESS_UNKNOWN = "The server did not answer, so the publish may still run. Press Publish again to read its result.";
export const PRESS_LONG = "The publish still runs. Press Publish again in a moment to read its result.";
export const PRESS_REFUSED = "Studio could not publish this version. Nothing changed. Try again in a moment.";
export const ASK_FAILED = "Studio could not ask for the approval. Try again in a moment.";
export const DATA_CHANGED_LINE = "The records of this app changed after the agent prepared this version. Ask the agent to export the data and prepare it again.";
export const NO_RIGHT_LINE = "You cannot move the installs of this app, because you do not have the right to publish for your organization. Ask an admin for that right.";

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const whole = (v: unknown): number => (typeof v === "number" && Number.isInteger(v) && v >= 0 ? v : 0);
const text = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v : null);
const list = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const texts = (v: unknown): string[] => list(v).map(text).filter((t): t is string => t !== null);
const plural = (n: number, one: string): string => `${n.toLocaleString("en-US")} ${one}${n === 1 ? "" : "s"}`;
const url = (pkg: string, id: string, rest: string): string =>
  `/api/studio/packages/${encodeURIComponent(pkg)}/backups/${encodeURIComponent(id)}/${rest}`;

export function parsePrepared(raw: unknown): PreparedVersion | null {
  if (!isObject(raw) || !isObject(raw.version)) return null;
  const { version } = raw.version;
  const backupId = text(raw.backup_id);
  const consentHash = text(raw.consent_hash);
  if (typeof version !== "number" || !backupId || !consentHash) return null;
  const flows = list(raw.stale_workflows).filter(isObject);
  // The press agrees to these lines, so a read without them opens no press.
  if (!list(raw.installs).filter(isObject).every((i) => Array.isArray(i.widens))) return null;
  const labels = isObject(raw.labels) ? raw.labels : {};
  const labelOf = (table: string): string => cleanName(labels[table]) || table;
  // Two tables can share a label, so each of them then shows its name too.
  const shared = (label: string): boolean => Object.keys(labels).filter((t) => labelOf(t).trim().toLowerCase() === label.trim().toLowerCase()).length > 1;
  const named = (table: string): string => (shared(labelOf(table)) ? `${labelOf(table)} (${table})` : labelOf(table));
  // The owner agrees to these lines, so each name stays as the server wrote it. A label here could
  // hide a reach: a table `gmail` with the label "Notes" would hide `gmail.send`. \x60 is a
  // backtick. A bare one in the code hides the requests below from the scan of test_chat_parity.py.
  const quoted = (line: string): string => line.replace(/\x60([^\x60]+)\x60/g, (_, id: string) => `“${id}”`);
  // The server writes another app as its UUID, and nobody can agree to that. So its name and its owner stand here.
  const withApps = (lines: string[]): string[] => namedApps({ app_reads: raw.app_reads }, lines, raw.apps).widens ?? lines;
  const names = flows.map((w) => text(w.name)).filter((n): n is string => n !== null);
  return {
    backupId, version, consentHash, filesSha: text(raw.files_sha256),
    liveVersion: typeof raw.live_version === "number" ? raw.live_version : null,
    installs: list(raw.installs).filter(isObject).map((i) => ({
      scope: text(i.scope) ?? "", version: typeof i.version === "number" ? i.version : null,
      widens: withApps(texts(i.widens)).map(quoted),
    })),
    sharedPeople: whole(raw.shared_people),
    removedTables: texts(raw.removed_objects).map(named),
    moves: Object.entries(isObject(raw.migrated) ? raw.migrated : {}).filter(([, n]) => isObject(n)).map(([table, n]) => {
      const c = n as Record<string, unknown>;
      return { table, label: named(table), kept: whole(c.kept), changed: whole(c.changed), added: whole(c.added), removed: whole(c.removed) };
    }),
    opens: openedLines(isObject(raw.sync) ? raw.sync : {}, named),
    closes: texts(raw.closed_objects).map((t) => `«${named(t)}» closes: ${NO_ROLE_LOSES}.`),
    staleViews: list(raw.stale_views).filter(isObject).map((v) => text(v.name)).filter((n): n is string => n !== null),
    staleWorkflows: [...new Set(names)], otherWorkflows: flows.length - names.length,
    dataChanged: raw.data_changed === true, review: text(raw.review_status),
    needsApproval: raw.needs_approval === true, canInstall: raw.can_install === true,
  };
}

export async function readPrepared(pkg: string, id: string, fetchImpl: typeof fetch = fetch): Promise<PreparedRead> {
  try {
    const res = await fetchImpl(url(pkg, id, "prepared"));
    if (res.status === 404) return { kind: "gone" };
    const prepared = res.ok ? parsePrepared(await res.json().catch(() => null)) : null;
    return prepared ? { kind: "ok", prepared } : { kind: "failed" };
  } catch {
    return { kind: "failed" };
  }
}

const pause = (ms: number): Promise<void> => new Promise((go) => { setTimeout(go, ms); });

/** Publish the version that the owner read, or read the job of it, until it ends. */
export async function pressPrepared(
  pkg: string, seen: Pick<PreparedVersion, "backupId" | "version" | "filesSha" | "consentHash" | "installs">,
  deps: { fetchImpl?: typeof fetch; wait?: (ms: number) => Promise<void>; signal?: AbortSignal } = {},
): Promise<PressEnd> {
  const { fetchImpl = fetch, wait = pause, signal } = deps;
  const body = JSON.stringify({
    version: seen.version, consent_hash: seen.consentHash,
    installs: Object.fromEntries(seen.installs.map((i) => [i.scope, i.version])), ...(seen.filesSha ? { files_sha256: seen.filesSha } : {}),
  });
  for (let i = 0; i < MAX_POLLS; i++) {
    if (signal?.aborted) break;
    let status: number;
    let got: unknown;
    try {
      const res = await fetchImpl(url(pkg, seen.backupId, "publish"), {
        method: "POST", headers: { "Content-Type": "application/json" }, body, signal,
      });
      status = res.status;
      got = await res.json().catch(() => null);
    } catch {
      return { kind: "unknown", message: PRESS_UNKNOWN };
    }
    if (status >= 500) return { kind: "unknown", message: PRESS_UNKNOWN };
    if (status >= 400) return { kind: "refused", message: serverMessage(got) ?? PRESS_REFUSED };
    if (isObject(got) && got.state === "done") return { kind: "done", version: seen.version };
    if (!isObject(got) || got.state !== "running") return { kind: "unknown", message: PRESS_UNKNOWN };
    await wait(POLL_MS);
  }
  return { kind: "unknown", message: PRESS_LONG };
}

/** Ask another holder of the right to approve the version. Null when the request is in. */
export async function askApproval(pkg: string, version: number, fetchImpl: typeof fetch = fetch): Promise<string | null> {
  try {
    const res = await fetchImpl(`/api/studio/packages/${encodeURIComponent(pkg)}/versions/${version}/approval`, { method: "POST" });
    return res.ok ? null : serverMessage(await res.json().catch(() => null)) ?? ASK_FAILED;
  } catch {
    return ASK_FAILED;
  }
}

/** The counts of one table, in words. */
export function moveLine(m: TableMove): string {
  const parts = [
    m.changed ? `${plural(m.changed, "record")} changed` : "", m.added ? `${m.added.toLocaleString("en-US")} added` : "",
    m.removed ? `${m.removed.toLocaleString("en-US")} removed` : "", m.kept ? `${m.kept.toLocaleString("en-US")} kept as they are` : "",
  ].filter(Boolean);
  return `${m.label}: ${parts.length > 0 ? parts.join(", ") : "no records"}`;
}

export const scopeName = (scope: string): string =>
  scope === "org" ? "Your organization" : `The group ${scope.replace(/^group:/, "")}`;

/** Who gets the version with the press. */
export const installLine = (i: PreparedInstall, next: number): string =>
  `${scopeName(i.scope)} moves from ${i.version === null ? "an older version" : `version ${i.version}`} to version ${next}.`;

export const sharedLine = (people: number): string | null =>
  people > 0 ? `${people === 1 ? "1 person" : `${people.toLocaleString("en-US")} people`} you shared the app with ${people === 1 ? "gets" : "get"} this version too.` : null;

export function staleLine(p: Pick<PreparedVersion, "staleViews" | "staleWorkflows" | "otherWorkflows">): string | null {
  const parts = [
    p.staleViews.length > 0 ? `Check these saved views: ${p.staleViews.join(", ")}.` : "",
    p.staleWorkflows.length > 0 ? `Check these workflows of yours: ${p.staleWorkflows.join(", ")}.` : "",
    p.otherWorkflows > 0 ? `${plural(p.otherWorkflows, "workflow")} of other members ${p.otherWorkflows === 1 ? "starts" : "start"} on a table that goes.` : "",
  ].filter(Boolean);
  return parts.length > 0 ? parts.join(" ") : null;
}

/** Why the press is closed, or null when it is open. */
export function blockedLine(p: PreparedVersion): string | null {
  if (p.dataChanged) return DATA_CHANGED_LINE;
  return p.canInstall ? null : NO_RIGHT_LINE;
}
