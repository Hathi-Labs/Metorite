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

import { CLAUDE_CLOUD, type AgentConnection, type CloudPlaceRow, type PlaceLeft } from "@/app/integrations/lib/agents";
import { type PlaceFacts, STEP_WORDS, placeStepLeft } from "@/app/integrations/lib/runAgents";
import { prChipTone, type PrChipTone } from "@/lib/statusAccent";

import type { AgentActivity, AgentResultFile, AgentResultLink, AgentResults, AgentRun, AgentStartBody } from "./agentRuns";
import { answerWords, handedFrom, isOpenRun, isServerPrompt } from "./agentRuns";
import { type NotReadyPlace, offeredPlaces, pickableRows, placeOf } from "./agentPlaces";
import { MAX_INSTRUCTION, askableConnections, cleanInstruction } from "./askAgent";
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
export interface BlockPlace extends PlaceFacts {
  /** The connection id. The start route picks by this and by nothing else. */
  id: string;
  name: string;
  detail: string | null;
  starts: PlaceStarts;
  startsText: string;
  order: number;
  /** CLD-1: the group of the picker. Absent from a server with no groups. */
  group?: string;
  /** FORGE-8d-1: the hidden connections of the same machine (`withAliases`). */
  aliases?: readonly string[];
  /** An agent may not start here, so the picker does not draw the text in green (FORGE-4c-2). */
  unsure?: true;
}

const STARTS: readonly PlaceStarts[] = ["now", "when_open", "offline"];

function startsOf(value: unknown): PlaceStarts {
  return STARTS.includes(value as PlaceStarts) ? (value as PlaceStarts) : "when_open";
}

/**
 * The places of a member, in the order of §11.4. FORGE-W3 owns the name, the
 * order and the offer (`agentPlaces.ts`), so this makes none of its own. Rows
 * that may not write to Projects are out. A gateway that sends no `place`
 * gives the plain reading of W3: a row that starts when the member opens it.
 */
export function placesOf(rows: readonly AgentConnection[] | null | undefined): BlockPlace[] {
  return offeredPlaces(askableConnections(rows)).map((row, index) => {
    const view = placeOf(row);
    return {
      id: row.id,
      name: view.name,
      detail: view.detail,
      // A ready place starts now, by the one rule of the server (FORGE-READY).
      starts: row.place?.ready ? "now" : row.place ? startsOf(row.place.starts) : "when_open",
      startsText: view.startsText ?? "",
      order: index,
      group: row.place?.group,
      projects: row.place?.projects,
      agent_left: row.place?.agent_left,
    };
  });
}

/**
 * FORGE-8d-1. The same places, each with the ids of the hidden rows that name
 * it in `place.same_as` (§11.4). A claim moves a run to the agent token of a
 * machine, and that row is not in the list. `rows` is the full list. One hop
 * only: a row that names another hidden row gives nothing.
 */
export function withAliases(places: BlockPlace[], rows: readonly AgentConnection[]): BlockPlace[] {
  return places.map((place) => {
    const aliases = rows.filter((r) => r.id !== place.id && r.place?.same_as === place.id).map((r) => r.id);
    return aliases.length ? { ...place, aliases } : place;
  });
}

/**
 * CLD-3b (`metorite_forge.md` §19.4). A Claude cloud place. It has no
 * connection, so it is a type of its own with no `id`. Then the compiler
 * refuses a code path that sends its id as a `connection_id`.
 */
export interface CloudPlace {
  cloudPlaceId: string;
  id?: undefined;
  name: string;
  detail: string | null;
  starts: "when_open";
  startsText: string;
  group: "cloud";
}

/** One row of the picker: a connection that starts, or a hand-off to claude.ai. */
export type PickPlace = BlockPlace | CloudPlace;

export function isCloudPlace(place: PickPlace): place is CloudPlace {
  return "cloudPlaceId" in place;
}

/** The key of a row in the picker, and never an id to send. */
export function pickKey(place: PickPlace): string {
  return isCloudPlace(place) ? `cloud:${place.cloudPlaceId}` : place.id;
}

/** The computers of the ready mode (FORGE-READY, §21.6): those to pick, and the known ones that are not ready. */
export interface ReadyPlaces {
  places: BlockPlace[];
  notReady: NotReadyPlace[];
}

/**
 * The rows of the picker (§19.2). In the ready mode it holds the ready places
 * and the Claude cloud places, and nothing else (`pickableRows`). `cloud` is `undefined` while the server sends
 * no `cloud_places` key, and then this is `placesOf` and nothing more.
 *
 * With a Claude cloud place, a connection of the kind `claude_cloud` stays out:
 * it is the same claude.ai, and a member would read two rows for one place. It
 * goes from the picker only, so a session on it keeps its name on the card.
 */
export function pickerPlaces(
  rows: readonly AgentConnection[] | null | undefined,
  cloud: readonly CloudPlaceRow[] | undefined,
): PickPlace[] {
  const claude = (cloud ?? []).filter((row) => row.kind === CLAUDE_CLOUD);
  const may = pickableRows(rows ?? []);
  if (claude.length === 0) return placesOf(may);
  return [
    ...placesOf(may.filter((row) => row.place?.kind !== CLAUDE_CLOUD)),
    ...claude.map(
      (row): CloudPlace => ({
        cloudPlaceId: row.cloud_place_id,
        name: row.name,
        detail: row.detail,
        starts: "when_open",
        startsText: row.starts_text,
        group: "cloud",
      }),
    ),
  ];
}

/** CLD-1: the groups of the picker, in the order of the screen (§19.1). */
const GROUPS = ["computers", "machines", "cloud"] as const;

export type PlaceGroup = (typeof GROUPS)[number];

/**
 * The places in their groups, each group in the server's order. An empty group
 * is out. A server with no groups gives one section with no heading, so the
 * list reads as before. A group that this page does not know reads as a
 * computer.
 */
export function placeGroups<P extends PickPlace>(
  places: readonly P[],
): { group: PlaceGroup | null; places: P[] }[] {
  if (!places.some((p) => p.group)) return [{ group: null, places: [...places] }];
  const groupOf = (p: P): PlaceGroup =>
    GROUPS.includes(p.group as PlaceGroup) ? (p.group as PlaceGroup) : "computers";
  return GROUPS.map((group) => ({ group, places: places.filter((p) => groupOf(p) === group) })).filter(
    (section) => section.places.length > 0,
  );
}

/**
 * The first choice. A place that the member picked on this screen always wins.
 * Then the last place of this member on this project, when it starts now or is
 * a cloud place. Then the first place that starts now. Then the last place,
 * and then the first one. So an old sign-in, where a press starts nothing, never
 * hides a computer that starts now (task 7309).
 * CLD-3b: a cloud place is the first choice only when there is no connection.
 */
export function chooseStart<P extends PickPlace>(
  places: readonly P[],
  lastKey?: string | null,
  pickedKey?: string | null,
): P | null {
  const picked = pickedKey ? places.find((p) => pickKey(p) === pickedKey) : undefined;
  if (picked) return picked;
  const last = lastKey ? places.find((p) => pickKey(p) === lastKey) : undefined;
  if (last && (last.starts === "now" || isCloudPlace(last))) return last;
  return (
    places.find((p) => p.starts === "now") ??
    last ??
    places.find((p) => !isCloudPlace(p)) ??
    places[0] ??
    null
  );
}

/**
 * The program that a member opens, from the name of a sign-in: "Claude Code,
 * signed in 21 Nov 2026" gives "Claude Code". The date tells nobody what to open.
 */
export function openNameOf(name: string): string {
  return name.replace(/, signed in [^,]*$/, "") || name;
}

/** A press on this place starts nothing by itself: it leaves a request. */
export function waitsForMember(place: PickPlace | null): boolean {
  return place !== null && place.starts === "when_open" && !isCloudPlace(place);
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

/**
 * The idempotency key of a start. A retry of the SAME words on the SAME machine
 * (after a timeout) keeps its key, so the server never starts a second session.
 * Another text or machine gets a new key, and so does the next start after a
 * success (the caller drops `prev` then).
 */
export function startKey(
  prev: { sig: string; key: string } | null,
  placeId: string,
  body: string,
  make: () => string,
): { sig: string; key: string } {
  const sig = `${placeId}\u0000${body}`;
  return prev && prev.sig === sig ? prev : { sig, key: make() };
}

/**
 * The body of a start from the Ask line (FORGE-9d). It always asks for a NEW
 * run. With a run open, the gateway answers 409 and the line shows that text,
 * so a press never writes the words on a run as the answer to its question.
 */
export function askLineBody(placeId: string, body: string, key: string): AgentStartBody {
  return { connection_id: placeId, body, idempotency_key: key, new_run: true };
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
 * The place of a connection, also when the connection is a hidden token of
 * that machine (`withAliases`). A claim moves a run from the machine to the
 * token of its agent, so a run at work names that token (FORGE-10d).
 */
export function placeOfConnection(
  places: readonly BlockPlace[] | null | undefined,
  connectionId: string | null | undefined,
): BlockPlace | undefined {
  if (!connectionId) return undefined;
  return places?.find((p) => p.id === connectionId) ?? places?.find((p) => p.aliases?.includes(connectionId));
}

/**
 * The name of the machine of a session: its place when the connection is
 * known (`placeOfConnection`), else the machine that the agent reported, else
 * the box. Null when nothing names one.
 *
 * A place that waits until the member opens it is a sign-in of a program, and
 * its name is the program ("Claude Code"). It is no machine, so it never
 * answers "which computer?" (task 7309).
 */
export function machineNameOf(
  run: Pick<AgentRun, "connection_id" | "agent_host" | "box">,
  places: readonly BlockPlace[] | null | undefined,
): string | null {
  const place = placeOfConnection(places, run.connection_id);
  if (place && place.starts !== "when_open") return place.name;
  return placeText(run.agent_host) ?? placeText(run.box) ?? null;
}

/* ── Starting ────────────────────────────────────────────────────────────── */

/** After this many milliseconds with no agent, the block says it did not start. */
export const STARTING_LIMIT_MS = 90_000;
/** The same for a machine that is off: the server drops the start then (`ORDER_TTL_HOURS`). */
export const OFFLINE_LIMIT_MS = 24 * 3_600_000;

/** The step of the CLI that a start waits for on a machine that calls, or null. */
function cliStep(place: (Pick<BlockPlace, "starts"> & PlaceFacts) | null, projectId: string): string | null {
  const left = place?.starts === "now" ? placeStepLeft(place, projectId) : null;
  return left && left !== "folder" ? STEP_WORDS[left].step : null;
}

/** True while the machine cannot start the agent yet: it is off, or a step of the CLI is left. */
export function machineWaits(place: (Pick<BlockPlace, "starts"> & PlaceFacts) | null, projectId: string): boolean {
  return place?.starts === "offline" || cliStep(place, projectId) !== null;
}

export type StartingView =
  | { kind: "starting"; name: string }
  | { kind: "waits"; name: string }
  | { kind: "offline"; name: string }
  /** A step of the CLI is left on the machine. `late`: after 90 seconds, Try again shows too. */
  | { kind: "step"; name: string; step: string; late: boolean }
  | { kind: "stalled"; name: string }
  /** An agent took the start, and it wrote nothing yet (task 7383). */
  | { kind: "taken"; name: string };

/**
 * What the Starting state says. A start that an agent took waits for no person
 * and no clock, so it comes first. A place that starts when the member opens it
 * waits with no clock. A machine that is off gets 24 hours to come back, and so
 * does one whose CLI is missing or signed out (FORGE-4c-3). Any other place
 * stalls after 90 seconds, also one with no folder.
 */
export function startingView(
  run: Pick<AgentRun, "created_at" | "agent_has_it">,
  place: (Pick<BlockPlace, "name" | "starts"> & PlaceFacts) | null,
  fallbackName: string,
  nowMs: number,
  projectId: string,
): StartingView {
  const name = place?.name || fallbackName;
  if (run.agent_has_it) return { kind: "taken", name };
  if (place?.starts === "when_open") return { kind: "waits", name };
  const made = Date.parse(run.created_at ?? "");
  const age = Number.isFinite(made) ? nowMs - made : 0;
  const offline = place?.starts === "offline";
  const step = cliStep(place, projectId);
  if (age >= (offline || step ? OFFLINE_LIMIT_MS : STARTING_LIMIT_MS)) return { kind: "stalled", name };
  if (step) return { kind: "step", name, step, late: age >= STARTING_LIMIT_MS };
  return { kind: offline ? "offline" : "starting", name };
}

/** A start whose machine cannot take it any more (§21.7): why, and the first other ready place. */
export interface AwayStart {
  left: PlaceLeft;
  other: BlockPlace | null;
}

/**
 * The codes that say nothing about a start that waits. `room`: the machine can
 * be full BECAUSE it runs this very agent, which did not claim the run yet. A
 * press would then stop it. `not_checked`: the server could not read the machine.
 */
const NO_NEWS: ReadonlySet<string> = new Set(["room", "not_checked"]);

/**
 * The codes of a machine that stopped calling Metorite, or whose program is old.
 * It did not refuse the start, so it can take it within 24 hours of the request.
 * With another code the machine itself can have refused, and that is final.
 * Not `no_foreman`: that machine never took a start, so no order waits for it.
 */
const STILL_WAITS: ReadonlySet<string> = new Set(["offline", "foreman_old"]);

/** Can the machine of the start still take it, when it is ready again? A machine that refused it never does. */
export function canStillStart(left: Pick<PlaceLeft, "code">, made: string | null | undefined, nowMs: number, refused = false): boolean {
  return !refused && STILL_WAITS.has(left.code) && nowMs - Date.parse(made ?? "") < OFFLINE_LIMIT_MS;
}

/** FORGE-READY (§21.7). `left` is of the machine of the start. Null: the start goes on as before. */
export function awayStart(
  connectionId: string | null | undefined, left: PlaceLeft | null, ready: ReadyPlaces | null,
): AwayStart | null {
  if (!ready || !left || NO_NEWS.has(left.code)) return null;
  return { left, other: ready.places.find((p) => p.id !== connectionId) ?? null };
}

/** How many sessions back `wordsToSend` looks. Each restart adds one. */
const MAX_BACK = 20;

/**
 * The words for Try again and Change, all of them words of the person. A
 * session that the server started holds no such words: its prompt only names
 * the session before it. So this reads back to that one, with `read`, and gives
 * the newest answer and then the first instruction. A failed read throws, and
 * then the caller stops nothing.
 */
export async function wordsToSend(
  held: readonly AgentActivity[],
  read: (runId: string) => Promise<readonly AgentActivity[]>,
): Promise<string> {
  let activities = held;
  let answer = answerWords(activities);
  for (let i = 0, before = handedFrom(activities); before && i < MAX_BACK; i += 1, before = handedFrom(activities)) {
    activities = await read(before);
    answer ??= answerWords(activities);
  }
  const first = activities.find(
    (a) => a.type === "prompt" && !a.in_reply_to && a.signal !== "stop" && !isServerPrompt(a) &&
      !a.content.resume && a.content.body?.trim(),
  );
  const wish = first?.content.body?.trim() ?? "";
  const own = wish === BLOCK_COPY.defaultBody ? "" : wish;
  if (!answer) return own;
  // A long text loses its end, so the answer comes first, and the question can lose its end.
  const said = `My answer: ${answer.answer}`;
  if (said.length > MAX_INSTRUCTION) return answer.answer.slice(0, MAX_INSTRUCTION);
  const asked = answer.question ? `${said}\nQuestion: ${answer.question}` : said;
  return [asked, own].filter(Boolean).join("\n\n").slice(0, MAX_INSTRUCTION);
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
