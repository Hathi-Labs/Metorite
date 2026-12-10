/**
 * The pure rules of the agent block of the task card (FORGE-W5,
 * `metorite_forge.md` §11.6). The components only draw them, so
 * `agentBlock.test.ts` runs each rule in the node-env vitest.
 *
 * **Places.** `GET /agent-access/connections` gives each row a `place`
 * (§11.4, FORGE-W3). This file reads it and never makes a name of its own.
 * While a gateway sends no `place`, a row gets a plain fallback, so the block
 * still works.
 *
 * **States.** Ask, Starting, Works, Asks and Finished. `blockState` picks one
 * from the run, and the rest of the file holds the facts of each.
 */

import { agentHost, type AgentConnection } from "@/app/integrations/lib/agents";
import { prChipTone, type PrChipTone } from "@/lib/statusAccent";

import type { AgentResultFile, AgentResultLink, AgentResults, AgentRun } from "./agentRuns";
import { isOpenRun } from "./agentRuns";
import { askableConnections, cleanInstruction, connectionLabel } from "./askAgent";
import { BLOCK_COPY } from "./agentBlockCopy";
import { placeText } from "./agentPlace";
import { readableSize } from "./preview";

/* ── Places ──────────────────────────────────────────────────────────────── */

/** When a place starts the work (§11.4). */
export type PlaceStarts = "now" | "when_open" | "offline";

/**
 * One place where an agent can start, as the block reads it. The contract is
 * `place` of §11.4: `{name, detail, starts, starts_text, offer, order}`.
 */
export interface BlockPlace {
  /** The connection id. The start route picks by this and by nothing else. */
  id: string;
  name: string;
  detail: string | null;
  starts: PlaceStarts;
  startsText: string;
  order: number;
}

/** The `place` field that FORGE-W3 adds to a connection row. */
interface WirePlace {
  name?: string | null;
  detail?: string | null;
  starts?: string | null;
  starts_text?: string | null;
  offer?: boolean | null;
  order?: number | null;
}

const STARTS: readonly PlaceStarts[] = ["now", "when_open", "offline"];

function startsOf(value: unknown): PlaceStarts {
  return STARTS.includes(value as PlaceStarts) ? (value as PlaceStarts) : "when_open";
}

/** One row as a place, or null when the row is not offered. */
export function placeOf(
  row: AgentConnection,
  all: readonly AgentConnection[],
  index: number,
): BlockPlace | null {
  const wire = (row as AgentConnection & { place?: WirePlace | null }).place ?? null;
  if (wire) {
    if (wire.offer === false) return null;
    const name = (wire.name ?? "").trim();
    return {
      id: row.id,
      name: name || connectionLabel(row, all),
      detail: wire.detail?.trim() || null,
      starts: startsOf(wire.starts),
      startsText: (wire.starts_text ?? "").trim(),
      order: typeof wire.order === "number" ? wire.order : index,
    };
  }
  // A gateway from before §11.4: a box answers at once, an editor when opened.
  const box = row.credential === "box";
  return {
    id: row.id,
    name: connectionLabel(row, all),
    detail: box ? "Server" : agentHost(row),
    starts: box ? "now" : "when_open",
    startsText: box ? "Starts right away" : "Starts when you open it",
    order: index,
  };
}

/** The places of a member, in the order of §11.4. Rows that may not write are out. */
export function placesOf(rows: readonly AgentConnection[] | null | undefined): BlockPlace[] {
  const usable = askableConnections(rows);
  const out: BlockPlace[] = [];
  usable.forEach((row, index) => {
    const place = placeOf(row, usable, index);
    if (place) out.push(place);
  });
  return out.sort((a, b) => a.order - b.order);
}

/**
 * The first choice: the last place of this member on this project if it is
 * still offered, else the first place that starts now, else the first one.
 */
export function chooseStart(
  places: readonly BlockPlace[],
  lastId?: string | null,
): BlockPlace | null {
  const last = lastId ? places.find((p) => p.id === lastId) : undefined;
  return last ?? places.find((p) => p.starts === "now") ?? places[0] ?? null;
}

/* ── The last machine of a member, for each project ─────────────────────── */

type Store = Pick<Storage, "getItem" | "setItem">;

export const lastPlaceKey = (email: string, projectId: string): string =>
  `metorite.agent-ask:${email.trim().toLowerCase()}:${projectId}`;

function storeOf(store?: Store): Store | null {
  if (store) return store;
  return typeof window === "undefined" ? null : window.localStorage;
}

export function readLastPlace(email: string, projectId: string, store?: Store): string | null {
  try {
    return storeOf(store)?.getItem(lastPlaceKey(email, projectId)) || null;
  } catch {
    return null;
  }
}

export function writeLastPlace(email: string, projectId: string, id: string, store?: Store): void {
  try {
    storeOf(store)?.setItem(lastPlaceKey(email, projectId), id);
  } catch {
    // A full or blocked store: the choice lasts for this page only.
  }
}

/** The start body text: the member's words, or "Work on this task". */
export function instructionOf(text: string): string {
  return cleanInstruction(text) ?? BLOCK_COPY.defaultBody;
}

/* ── The state ───────────────────────────────────────────────────────────── */

export type BlockState = "ask" | "starting" | "works" | "asks" | "finished";

/**
 * The run that the block shows: an open run by the rule of `runToShow`, else
 * the newest run when it finished or failed. A stopped or released run shows
 * nothing, so the member sees the Ask line again. `done` hides a finished run
 * of a task that is closed.
 */
export function blockRunOf(
  runs: readonly AgentRun[],
  openRun: AgentRun | null,
  taskDone = false,
): AgentRun | null {
  if (openRun) return openRun;
  const newest = runs[0];
  if (!newest) return null;
  if (newest.status === "failed") return newest;
  if (newest.status === "completed" && !taskDone) return newest;
  return null;
}

/** The state of the block. `questionOpen` is an open question of the agent. */
export function blockState(run: AgentRun | null, questionOpen: boolean): BlockState {
  if (!run) return "ask";
  if (!isOpenRun(run)) return "finished";
  if (run.status === "created") return "starting";
  if (questionOpen) return "asks";
  return "works";
}

/**
 * The name of the machine of a session: its place when the connection is
 * known, else the machine that the agent reported, else the box. Null when
 * nothing names one.
 */
export function machineNameOf(
  run: Pick<AgentRun, "connection_id" | "agent_host" | "box">,
  places: readonly BlockPlace[] | null | undefined,
): string | null {
  const place = run.connection_id ? places?.find((p) => p.id === run.connection_id) : undefined;
  if (place) return place.name;
  return placeText(run.agent_host) ?? placeText(run.box) ?? null;
}

/* ── Starting ────────────────────────────────────────────────────────────── */

/** After this many milliseconds with no agent, the block says it did not start. */
export const STARTING_LIMIT_MS = 90_000;

export type StartingView =
  | { kind: "starting"; name: string }
  | { kind: "waits"; name: string }
  | { kind: "stalled"; name: string };

/**
 * What the Starting state says. A place that starts when the member opens it
 * waits with no clock. Any other place stalls after 90 seconds.
 */
export function startingView(
  run: Pick<AgentRun, "created_at">,
  place: Pick<BlockPlace, "name" | "starts"> | null,
  fallbackName: string,
  nowMs: number,
): StartingView {
  const name = place?.name || fallbackName;
  if (place?.starts === "when_open") return { kind: "waits", name };
  const made = Date.parse(run.created_at ?? "");
  const age = Number.isFinite(made) ? nowMs - made : 0;
  return age >= STARTING_LIMIT_MS ? { kind: "stalled", name } : { kind: "starting", name };
}

/* ── Results ─────────────────────────────────────────────────────────────── */

export type ResultTone = PrChipTone;

export interface ResultTile {
  key: string;
  type: "pull_request" | "link" | "file";
  icon: string;
  title: string;
  /** The second line: "Pull request 4310", a file type, or a host. */
  meta: string;
  /** The third line: the state in words, or the size. */
  note: string | null;
  tone: ResultTone;
  href: string | null;
  file: AgentResultFile | null;
}

/** "Open, tests passed", "Tests failed", "Merged". The words of a pull request. */
export function prStateWords(state?: string | null, checks?: string | null): string | null {
  if (state === "merged") return "Merged";
  if (state === "closed") return "Closed";
  if (state !== "open" && state !== "draft") return null;
  const head = state === "draft" ? "Draft" : "Open";
  if (checks === "failing") return "Tests failed";
  if (checks === "passing") return `${head}, tests passed`;
  if (checks === "pending") return `${head}, tests running`;
  return head;
}

/** The tone of a pull request, from `statusAccent.ts`. A passing open one reads success. */
export function prTone(state?: string | null, checks?: string | null): ResultTone {
  if (state === "open" || state === "draft") {
    if (checks === "passing") return "success";
  }
  return prChipTone(state, checks);
}

function httpsHost(link?: string | null): string | null {
  if (!link) return null;
  try {
    const url = new URL(link);
    return url.protocol === "https:" ? url.host : null;
  } catch {
    return null;
  }
}

/** A word and an icon for a file, from its name and its type. */
export function fileLook(file: Pick<AgentResultFile, "name" | "mime">): { icon: string; word: string } {
  const ext = (file.name.split(".").pop() ?? "").toLowerCase();
  const mime = (file.mime ?? "").toLowerCase();
  if (ext === "pdf" || mime === "application/pdf") return { icon: "FileText", word: "PDF" };
  if (["ppt", "pptx", "odp", "key"].includes(ext)) return { icon: "Presentation", word: "Slides" };
  if (["xls", "xlsx", "ods", "csv", "tsv"].includes(ext)) return { icon: "FileSpreadsheet", word: "Spreadsheet" };
  if (["doc", "docx", "odt", "rtf"].includes(ext)) return { icon: "FileText", word: "Document" };
  if (mime.startsWith("image/")) return { icon: "Image", word: "Image" };
  if (["md", "txt", "log"].includes(ext)) return { icon: "FileText", word: "Text" };
  if (["zip", "gz", "tar", "7z"].includes(ext)) return { icon: "FileArchive", word: "Archive" };
  return { icon: "File", word: "File" };
}

/** The most tiles that the block draws. The rest read "and 3 more". */
export const MAX_TILES = 6;

function linkTile(link: AgentResultLink): ResultTile {
  const pr = link.kind === "pull_request";
  const href = link.url && /^https:\/\//i.test(link.url) ? link.url : null;
  if (pr) {
    return {
      key: `link:${link.id}`,
      type: "pull_request",
      icon: link.state === "merged" ? "GitMerge" : "GitPullRequest",
      title: link.title?.trim() || link.ref,
      meta: BLOCK_COPY.pullRequest(link.number),
      note: prStateWords(link.state, link.checks_state),
      tone: prTone(link.state, link.checks_state),
      href,
      file: null,
    };
  }
  return {
    key: `link:${link.id}`,
    type: "link",
    icon: "Link",
    title: link.title?.trim() || link.ref || link.url || BLOCK_COPY.link,
    meta: BLOCK_COPY.link,
    note: httpsHost(link.url),
    tone: "muted",
    href,
    file: null,
  };
}

function fileTile(file: AgentResultFile): ResultTile {
  const look = fileLook(file);
  return {
    key: `file:${file.attachment_id}`,
    type: "file",
    icon: look.icon,
    title: file.name,
    meta: look.word,
    note: readableSize(file.size),
    tone: "muted",
    href: null,
    file,
  };
}

/** The tiles of a run: pull requests first, then other links, then files. */
export function resultTiles(results?: AgentResults | null): ResultTile[] {
  if (!results) return [];
  const links = (results.links ?? []).map(linkTile);
  const prs = links.filter((t) => t.type === "pull_request");
  const others = links.filter((t) => t.type !== "pull_request");
  return [...prs, ...others, ...(results.files ?? []).map(fileTile)];
}

/* ── The summary ─────────────────────────────────────────────────────────── */

/**
 * The summary of a finished session: the body of its newest `response`. An
 * empty one gives null, and the block says so in words.
 */
export function summaryOf(
  activities: ReadonlyArray<{ type: string; content: { body?: string | null } }>,
): string | null {
  for (let i = activities.length - 1; i >= 0; i -= 1) {
    const a = activities[i];
    if (a.type === "response" && a.content.body?.trim()) return a.content.body.trim();
  }
  return null;
}

/** How long a session took, as "18 min", "2 h 5 min" or "under a minute". */
export function tookText(start?: string | null, end?: string | null): string | null {
  const a = Date.parse(start ?? "");
  const b = Date.parse(end ?? "");
  if (!Number.isFinite(a) || !Number.isFinite(b) || b < a) return null;
  const minutes = Math.round((b - a) / 60_000);
  if (minutes < 1) return "under a minute";
  if (minutes < 60) return `${minutes} min`;
  const rest = minutes % 60;
  return `${Math.floor(minutes / 60)} h${rest ? ` ${rest} min` : ""}`;
}
