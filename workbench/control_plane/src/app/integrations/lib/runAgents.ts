// ── "Run agents on this machine", as pure decisions (FORGE-8d-1, task 6831) ─
//
// Spec: `project-docs/specs/metorite_forge.md` §4.2 and §14.2 (D1 to D14).
// `components/RunAgentsHere.tsx` only draws what this module decides, so
// `runAgents.test.ts` runs every rule in the node-env vitest.
//
// One press makes the TWO tokens of a machine: one for its agents, and one for
// the program that starts them. It adds no route. It uses the box-token routes
// of `box.ts` and the list and the revoke of `agents.ts`.
//
// ⚠️ NO ORPHAN (D7). Two mints are two requests, and the second one can fail.
// So `makePair` gives no token until both exist, and it revokes what it made
// when it cannot finish. When it cannot revoke either, it says which name to
// revoke, and the next press cleans up before it makes anything.
//
// ⚠️ The raw tokens pass through `makePair` to the caller. This module keeps no
// copy. They never go in a URL, in storage, in a log or in a cached list.

import { READ_SCOPE } from "@/app/connect/authorize/consent";
import { brand, productName, type Brand } from "@/lib/brand";

import { listMine, revoke, type AgentConnection, type AgentPlace } from "./agents";
import {
  BOX_DAYS_DEFAULT,
  BOX_SIGNED_OUT,
  EMPTY_BOX_FORM,
  RUNNER_SCOPE,
  WRITE_SCOPE,
  boxTokensSurelyOn,
  isBox,
  mintBoxTokenOutcome,
  probeMachineReporter,
  setRunner,
  type BoxForm,
  type IssuedBoxToken,
  type MachineOs,
  type MintOutcome,
} from "./box";
import type { BoxSeenState } from "./boxSeen";

// ── The gate of the entry (D1) ─────────────────────────────────────────────

/** The paths of the installer (FORGE-8b, `lib/foremanInstallNames.ts`). */
export const INSTALL_SH = "/foreman/install.sh";
export const INSTALL_PS1 = "/foreman/install.ps1";

/** Does this app serve the installer? A 200 only. The switch of the deployment is off otherwise. */
export async function probeInstaller(): Promise<boolean> {
  try {
    const res = await fetch(INSTALL_SH, { method: "HEAD", cache: "no-store", redirect: "error" });
    return res.status === 200;
  } catch {
    return false;
  }
}

/**
 * May the page offer the dialog? ALL four switches, and each one must say yes:
 * `FORGE_ORGS` (`quickStart` of the list), the box tokens, the machine reports
 * (`AGENT_BOX_HEALTH_ORGS`) and the installer. An unknown answer reads as off.
 * With `FORGE_ORGS` off it sends no request, so the page is as it was.
 */
export async function runAgentsReady(quickStart: boolean, b: Brand = brand()): Promise<boolean> {
  if (!quickStart || !installCommand("linux", b)) return false;
  const answers = await Promise.all([boxTokensSurelyOn(), probeMachineReporter(), probeInstaller()]);
  return answers.every(Boolean);
}

// ── The commands (D8, D10) ─────────────────────────────────────────────────

/**
 * The one install command of a system, or `null` for a brand with no app host.
 *
 * ⚠️ It takes no name, no token and no project. A member runs this text in a
 * shell, and a name is free text.
 */
export function installCommand(os: MachineOs, b: Brand = brand()): string | null {
  if (!b.app_host) return null;
  return os === "windows"
    ? `irm https://${b.app_host}${INSTALL_PS1} | iex`
    : `bash <(curl --proto '=https' -fsSL https://${b.app_host}${INSTALL_SH})`;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** The last command. Only a real UUID goes in. The folder and the short name stay for the member to type. */
export function allowCommand(projectId: string | null): string {
  const id = projectId && UUID.test(projectId) ? projectId.toLowerCase() : "<project id>";
  return `foreman allow "<folder>" --project ${id} --label "<short name>"`;
}

/** What a person must know beside `allowCommand`. The setup dialog and the task card show it. */
export const FOLDER_NOTE =
  "Put your own folder and a short name in place of the examples. If the machine does not know the command, use the full one that the installer printed. Add --commands at the end if agents may use commands there, such as tests.";
/** Allows new agents again after `foreman watch --off`. Such a machine reports no folder. */
export const WATCH_ON_COMMAND = "foreman watch --on";

export const REMOVE_COMMAND = "foreman uninstall";
/** The screen of the program, and its state on a server with no display. */
export const OPEN_COMMAND = "foreman open";
export const STATUS_COMMAND = "foreman watch --status";

/** The tabs of the first step (FORGE-8f). A server is a Linux with other notes. */
export type SetupSystem = "windows" | "macos" | "linux" | "server";
export const SETUP_SYSTEMS: readonly { id: SetupSystem; label: string; os: MachineOs }[] = [
  { id: "windows", label: "Windows", os: "windows" },
  { id: "macos", label: "Mac", os: "macos" },
  { id: "linux", label: "Linux", os: "linux" },
  { id: "server", label: "Server", os: "linux" },
];

/** The tab that opens first: the system of this browser. The member can set up another machine. */
export function systemOf(userAgent: string): SetupSystem {
  if (/Windows/.test(userAgent)) return "windows";
  if (/Mac OS X|Macintosh/.test(userAgent) && !/iPhone|iPad/.test(userAgent)) return "macos";
  return "linux";
}

/**
 * The one value to paste (F1): the agent token, the runner token and the project,
 * with a dot between them. `readCode` of the program reads it.
 *
 * ⚠️ It holds two raw tokens. It goes in the field and the clipboard, and never
 * in a command, a URL or a log.
 */
export function setupCode(pair: MachinePair, projectId: string): string {
  return [pair.agent.token, pair.runner.token, projectId.toLowerCase()].join(".");
}

// ── The name (D3, D6) ──────────────────────────────────────────────────────

export const DEFAULT_MACHINE_NAME = "My machine";

/** The longest name that a screen shows whole. `NAME_MAX` of `agent_places.py`. */
export const MACHINE_NAME_MAX = 60;

// `_SPACE` and `_CONTROL` of `agent_places.py`. The `\s` of Python is not the one of JavaScript.
const SPACE = /[\t-\r\x1c-\x20\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+/g;
const HIDDEN = /[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]/g;

/** `_plain` of `agent_places.py`: one line, with no control and no hidden character. */
const plain = (name: string) => name.replace(SPACE, " ").replace(HIDDEN, "").replace(SPACE, " ").replace(/^ | $/g, "");

/** `_cut` of `agent_places.py`, in code points as Python counts: at a word when one fits. */
function cut(name: string): string {
  const chars = [...name];
  if (chars.length <= MACHINE_NAME_MAX) return name;
  const hard = chars.slice(0, MACHINE_NAME_MAX).join("");
  const word = hard.lastIndexOf(" ");
  const head = chars[MACHINE_NAME_MAX] !== " " && word > 0 ? hard.slice(0, word) : hard;
  return head.replace(/[ ,.:;-]+$/, "") || hard;
}

/**
 * The name by which the server pairs the two tokens of a machine
 * (`make_places`). ⚠️ Keep it equal: a weaker rule here lets two machines read
 * as one there. Fence: `runAgents.test.ts` and `test_agent_place.py` share the
 * cases of `machineNames.json`.
 */
export function pairingName(name: string): string {
  return (cut(plain(name)) || "Box").toLowerCase();
}

/** True when the server would read a live machine row of the member as this machine. */
export function nameTaken(name: string, rows: readonly AgentConnection[]): boolean {
  return rows.some((r) => isBox(r) && pairingName(r.client_name ?? "") === pairingName(name));
}

/** The first free default name: "My machine", then "My machine 2". */
export function freeName(rows: readonly AgentConnection[]): string {
  let name = DEFAULT_MACHINE_NAME;
  for (let n = 2; nameTaken(name, rows); n += 1) name = `${DEFAULT_MACHINE_NAME} ${n}`;
  return name;
}

export function machineNameProblem(name: string): string | null {
  const n = name.trim();
  if (plain(n).length === 0) return "Give the machine a name.";
  if ([...n].length > MACHINE_NAME_MAX) return `Use ${MACHINE_NAME_MAX} characters or fewer.`;
  return null;
}

// ── The two forms (D4, D5) ─────────────────────────────────────────────────

type Kind = "agent" | "runner";

const SCOPES: Record<Kind, readonly string[]> = {
  agent: [READ_SCOPE, WRITE_SCOPE],
  runner: [RUNNER_SCOPE],
};

/** The form of each token. Both hold the same trimmed name. */
export function pairForms(name: string, projectId: string | null): Record<Kind, BoxForm> {
  const base: BoxForm = {
    ...EMPTY_BOX_FORM,
    name: name.trim(),
    scopes: SCOPES.agent,
    days: BOX_DAYS_DEFAULT,
    includePersonal: false,
  };
  return {
    agent: { ...base, pinnedProjects: projectId ? [projectId] : [] },
    runner: setRunner(base, true),
  };
}

// ── The press (D7) ─────────────────────────────────────────────────────────

/** The two tokens of one machine. The dialog holds them until it closes. */
export interface MachinePair {
  agent: IssuedBoxToken;
  runner: IssuedBoxToken;
}

/** What one failed press can have left. The next press cleans it first. */
export interface Leftover {
  name: string;
  /** The ids of the member's list before that press. A row in here is never touched. */
  before: ReadonlySet<string>;
  /** Rows that the press made and could not revoke. */
  ids: readonly string[];
  /** Mints with no answer. Each one can have a row with no token shown. */
  lost: readonly Kind[];
  /** The server time just before the lost mint, or `null` when no answer gave one. */
  at: number | null;
}

export type PairResult =
  | { ok: true; pair: MachinePair }
  | {
      ok: false;
      message: string;
      /** Give it to the next press. Empty when nothing can be left. */
      left: readonly Leftover[];
      /** True when the list of the member can differ now. */
      changed: boolean;
    };

const LATER = "Try again in a minute.";
export const NOT_READ = `${productName()} could not read your list of agents, so it did not start. ${LATER}`;
export const NOT_ON = "This is not turned on for your organization.";
export const TAKEN = "You have a machine with this name. Choose another name.";
export const NAME_REFUSED = "This name is not allowed. Use a short name with normal letters, such as My laptop.";
export const PROJECT_GONE = "You cannot see this project now. Choose another project.";
export const FULL =
  "You reached the limit of connected agents and machines. Revoke one that you do not use, then try again.";
export const NO_ANSWER = `The connection to ${productName()} dropped. ${LATER}`;

export const CLOSED = "You closed the dialog before the setup was complete.";

/** The words of a refused mint. The gateway says "box token", and this form does not. */
function reasonOf({ status, code }: MintOutcome): string {
  if (code === "project_not_seen") return PROJECT_GONE;
  // Only the refusal of the name has no code. Each other one says what this server does not take.
  if (status === 422) return code === null ? NAME_REFUSED : NOT_ON;
  if (status === 409) return FULL;
  if (status === 401) return BOX_SIGNED_OUT;
  if (status === 403 || status === 404) return NOT_ON;
  return status === null || status >= 500 || status < 300 ? NO_ANSWER : `The machine was not set up (${status}). ${LATER}`;
}

/** The end of a message after a cleanup that failed. It names the row, and never says that nothing is left. */
export function uncleanWords(name: string): string {
  return `A part of the setup can still be there. Disconnect “${name}” under Connected computers, or press Try again.`;
}

/** The end of a message when a row can be of this press, or a good one of another window. */
export function unsureWords(name: string): string {
  return `A part of the setup can still be there. Check “${name}” under Connected computers. Disconnect it if you did not set it up in another window, or close this dialog to keep it.`;
}

/** The words for a member who closed the dialog. No button of the form is there now. */
export function closedWords(left: readonly Leftover[]): string {
  const names = [...new Set(left.map((l) => `“${l.name}”`))].join(" and ");
  return `A part of the setup can still be there. Look for ${names} under Connected computers, and disconnect it if you do not use it.`;
}

/** The end of a message after a lost answer with no row in the list. */
export function maybeWords(name: string): string {
  return `If “${name}” shows under Connected computers later, disconnect it.`;
}

/** Revoke one row. "gone" is as good as "revoked". */
async function revoked(id: string): Promise<boolean> {
  try {
    await revoke(id, false);
    return true;
  } catch {
    return false;
  }
}

function sameScopes(row: AgentConnection, kind: Kind): boolean {
  const want = SCOPES[kind];
  return row.scopes.length === want.length && want.every((s) => row.scopes.includes(s));
}

/** The rows that a lost mint of *kind* can have made: all five marks, so no other row of the member is touched. */
export function lostRows(rows: readonly AgentConnection[], left: Leftover, kind: Kind): AgentConnection[] {
  return rows.filter(
    (r) =>
      !left.before.has(r.id) &&
      !left.ids.includes(r.id) &&
      isBox(r) &&
      r.client_name === left.name &&
      !r.last_used_at &&
      sameScopes(r, kind),
  );
}

/** A mint follows its check at once. The slack is for the whole seconds of the header and two server clocks. */
const MINT_WINDOW_MS = 60_000;
const MINT_SLACK_MS = 5_000;

/** A time of the server, or `null`. One with no zone would read in the zone of this device. */
export function serverStamp(at: string): number | null {
  const t = /(?:Z|[+-]\d\d:?\d\d)$/.test(at) ? Date.parse(at) : NaN;
  return Number.isNaN(t) ? null : t;
}

/** Was the row made at the time of the press? Both times are of the server. Unknown is no. */
export function nearPress(row: AgentConnection, at: number | null): boolean {
  const born = serverStamp(row.created_at);
  if (at === null || born === null) return false;
  const made = born - at;
  return made >= -MINT_SLACK_MS && made <= MINT_WINDOW_MS;
}

/** Why the cleanup is not whole: a revoke or a read failed, or a row can be a good one of another window. */
type Unclean = "stuck" | "unsure" | null;

const wordsOf = (why: Exclude<Unclean, null>, name: string) => (why === "stuck" ? uncleanWords(name) : unsureWords(name));

/** Remove what a press left. `rest` is what is still there or not known, `null` when all is clean. */
async function cleanUp(left: Leftover): Promise<{ rest: Leftover | null; unclean: Unclean }> {
  const ids: string[] = [];
  for (const id of left.ids) if (!(await revoked(id))) ids.push(id);
  if (left.lost.length === 0) {
    return ids.length ? { rest: { ...left, ids }, unclean: "stuck" } : { rest: null, unclean: null };
  }
  let rows: AgentConnection[] | null = null;
  try {
    rows = await listMine();
  } catch {
    rows = null;
  }
  if (rows === null) return { rest: { ...left, ids }, unclean: "stuck" };
  const lost: Kind[] = [];
  let unsure = false;
  for (const kind of left.lost) {
    const found = lostRows(rows, left, kind);
    if (found.length === 1 && nearPress(found[0], left.at)) {
      if (!(await revoked(found[0].id))) ids.push(found[0].id);
      continue;
    }
    // No row: a lost mint can still arrive, so the next press looks again.
    // ⚠️ Two rows, or one of another time: one can be a good token of another
    // window. Revoke none, and name it.
    lost.push(kind);
    unsure ||= found.length > 0;
  }
  const rest = ids.length || lost.length ? { ...left, ids, lost } : null;
  return { rest, unclean: ids.length ? "stuck" : unsure ? "unsure" : null };
}

/**
 * Make the two tokens of one machine, or none.
 *
 * `left` is what the presses before left. It goes first, so a second press never
 * makes a third live row. `closed` says that the member closed the dialog:
 * nobody can read the tokens then, so the press undoes itself.
 */
export async function makePair(
  ask: { name: string; projectId: string | null },
  opts: { left?: readonly Leftover[]; closed?: () => boolean } = {},
): Promise<PairResult> {
  const name = ask.name.trim();
  const carried: Leftover[] = [];
  for (const old of opts.left ?? []) {
    const { rest, unclean } = await cleanUp(old);
    if (rest) carried.push(rest);
    // Make nothing while a row of an old press can be live.
    if (unclean) {
      const others = opts.left!.slice(opts.left!.indexOf(old) + 1);
      return { ok: false, message: wordsOf(unclean, old.name), left: [...carried, ...others], changed: true };
    }
  }
  const fail = (message: string): PairResult => ({
    ok: false,
    message,
    left: carried,
    changed: (opts.left ?? []).length > 0,
  });

  let before: AgentConnection[] | null;
  try {
    before = await listMine();
  } catch {
    return fail(NOT_READ);
  }
  if (before === null) return fail(NOT_ON);
  if (nameTaken(name, before)) return fail(TAKEN);

  const known = new Set(before.map((r) => r.id));
  const forms = pairForms(name, ask.projectId);

  /** Undo what this press made, and say so in words that are true. */
  async function undo(why: string, ids: string[], lost: Kind[], at: number | null = null): Promise<PairResult> {
    if (ids.length === 0 && lost.length === 0) return fail(why);
    const { rest, unclean } = await cleanUp({ name, before: known, ids, lost, at });
    const more = unclean ? ` ${wordsOf(unclean, name)}` : rest ? ` ${maybeWords(name)}` : "";
    return { ok: false, message: why + more, left: rest ? [...carried, rest] : carried, changed: true };
  }

  const agent = await mintBoxTokenOutcome(forms.agent);
  if (!agent.result.ok) return undo(reasonOf(agent), [], agent.lost ? ["agent"] : [], agent.checkedAt);
  const agentId = agent.result.value.connection_id;
  if (opts.closed?.()) return undo(CLOSED, [agentId], []);

  const runner = await mintBoxTokenOutcome(forms.runner);
  if (!runner.result.ok) return undo(reasonOf(runner), [agentId], runner.lost ? ["runner"] : [], runner.checkedAt);
  if (opts.closed?.()) return undo(CLOSED, [agentId, runner.result.value.connection_id], []);

  return { ok: true, pair: { agent: agent.result.value, runner: runner.result.value } };
}

// ── "Connected" (D11) ──────────────────────────────────────────────────────

/**
 * The program on the machine calls now. Only the server's own `place` says so.
 * `last_used_at` is no proof: a health report uses the same token.
 */
export function machineSeen(row: AgentConnection): boolean {
  return row.place?.offer === true && row.place.starts === "now";
}

/** What an own machine said of itself. An absent key means "not known". */
export type PlaceFacts = Pick<AgentPlace, "projects" | "agent_left">;

/** The start needs exactly this project (`agent_run_starts.py`), so a parent project does not count. */
function hasFolder(place: PlaceFacts | null | undefined, projectId: string): boolean {
  return (place?.projects ?? []).some((id) => id.toLowerCase() === projectId.toLowerCase());
}

/** An agent can start for this project: the machine calls, a CLI there is signed in, and the project has a folder. */
export function machineReady(row: AgentConnection, projectId: string): boolean {
  return machineSeen(row) && hasFolder(row.place, projectId) && !row.place?.agent_left;
}

/** The one step that is left on a machine that calls. */
export type StepLeft = "folder" | "signed_out" | "agent_missing";

/** The folder comes first, as in the installer. A gateway that names no folders gives no answer, so this says none. */
export function stepLeft(row: AgentConnection, projectId: string): StepLeft | null {
  return machineSeen(row) && row.place ? placeStepLeft(row.place, projectId) : null;
}

/** The same rule for a place that starts now. The task card reads it too (FORGE-4c-2). */
export function placeStepLeft(place: PlaceFacts, projectId: string): StepLeft | null {
  if (!Array.isArray(place.projects)) return null;
  if (!hasFolder(place, projectId)) return "folder";
  const left = place.agent_left;
  if (!left) return null;
  return left === "signed_out" ? "signed_out" : "agent_missing";
}

export const MACHINE_SEEN_WORDS: Record<BoxSeenState | "note", string> = {
  waiting: "Waiting for the machine...",
  connected: "Ready",
  note: "Open a task and press “Ask an agent”.",
  timeout: "Still waiting. You can close this dialog. The machine shows in the list when it connects.",
  stopped: "The check stopped. You can close this dialog. The machine shows in the list when it connects.",
};

export const STEP_WORDS: Record<StepLeft, { step: string; after: string }> = {
  folder: { step: "choose a folder on it", after: "you choose a folder on the machine" },
  signed_out: { step: "sign in to Claude Code on it", after: "you sign in to Claude Code on the machine" },
  agent_missing: { step: "install Claude Code on it and sign in", after: "you install Claude Code on the machine and sign in" },
};

/** The row of the machine was there and is gone. Such a machine never connects (task 7041). */
export const REVOKED_WORDS: typeof MACHINE_SEEN_WORDS = {
  ...MACHINE_SEEN_WORDS,
  stopped: "The access of this machine was revoked, so no agent can start on it. To use it, close this dialog and set it up again.",
};

/** The Foreman reads the sign-ins again after this time (`AGENTS_EVERY_MS` of `forge.mjs`). */
export const SIGN_IN_READ_MINUTES = 5;

/** The words while one step is left. The machine is there, so no text says that it did not connect. */
export function leftWords(left: StepLeft): typeof MACHINE_SEEN_WORDS {
  const slow = left !== "folder";
  const ended =
    `This dialog does not check any more. Agents can start ${slow ? `about ${SIGN_IN_READ_MINUTES} minutes ` : ""}` +
    `after ${STEP_WORDS[left].after}.`;
  return {
    ...MACHINE_SEEN_WORDS,
    waiting:
      `The machine is connected. One step is left: ${STEP_WORDS[left].step}.` +
      (slow ? ` After that, it can take about ${SIGN_IN_READ_MINUTES} minutes until this dialog shows it.` : ""),
    timeout: ended,
    stopped: ended,
  };
}
