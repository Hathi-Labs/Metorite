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

import { listMine, revoke, type AgentConnection } from "./agents";
import {
  BOX_DAYS_DEFAULT,
  BOX_NAME_MAX,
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

export const REMOVE_COMMAND = "foreman uninstall";

// ── The name (D3, D6) ──────────────────────────────────────────────────────

export const DEFAULT_MACHINE_NAME = "My machine";

const fold = (name: string) => name.trim().toLowerCase();

/** True when a live machine row of the member has this name, in any case. */
export function nameTaken(name: string, rows: readonly AgentConnection[]): boolean {
  return rows.some((r) => isBox(r) && fold(r.client_name ?? "") === fold(name));
}

/** The first free default name: "My machine", then "My machine 2". */
export function freeName(rows: readonly AgentConnection[]): string {
  let name = DEFAULT_MACHINE_NAME;
  for (let n = 2; nameTaken(name, rows); n += 1) name = `${DEFAULT_MACHINE_NAME} ${n}`;
  return name;
}

export function machineNameProblem(name: string): string | null {
  const n = name.trim();
  if (n.length === 0) return "Give the machine a name.";
  if (n.length > BOX_NAME_MAX) return `Use ${BOX_NAME_MAX} characters or fewer.`;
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
export const PROJECT_GONE = "You cannot see this project now. Choose another project, or none.";
export const FULL =
  "You reached the limit of connected agents and machines. Revoke one that you do not use, then try again.";
export const NO_ANSWER = `The connection to ${productName()} dropped. ${LATER}`;

export const CLOSED = "You closed the dialog before the setup was complete.";

/** The words of a refused mint. The gateway says "box token", and this form does not. */
function reasonOf({ status, code }: MintOutcome): string {
  if (code === "project_not_seen") return PROJECT_GONE;
  if (status === 422) return NAME_REFUSED;
  if (status === 409) return FULL;
  if (status === 401) return BOX_SIGNED_OUT;
  if (status === 403 || status === 404) return NOT_ON;
  return status === null || status >= 500 || status < 300 ? NO_ANSWER : `The machine was not set up (${status}). ${LATER}`;
}

/** The end of a message after a cleanup that failed. It names the row, and never says that nothing is left. */
export function uncleanWords(name: string): string {
  return `A part of the setup can still be there. Revoke “${name}” under My connected agents, or press Try again.`;
}

/** The end of a message after a lost answer with no row in the list. */
export function maybeWords(name: string): string {
  return `If “${name}” shows under My connected agents later, revoke it.`;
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

/** The rows that a lost mint can have made: all five marks, so no other row of the member is touched. */
export function lostRows(rows: readonly AgentConnection[], left: Leftover): AgentConnection[] {
  return rows.filter(
    (r) =>
      !left.before.has(r.id) &&
      isBox(r) &&
      r.client_name === left.name &&
      !r.last_used_at &&
      left.lost.some((kind) => sameScopes(r, kind)),
  );
}

/** Remove what a press left. `rest` is what is still there or not known, `null` when all is clean. */
async function cleanUp(left: Leftover): Promise<{ rest: Leftover | null; unclean: boolean }> {
  const ids: string[] = [];
  for (const id of left.ids) if (!(await revoked(id))) ids.push(id);
  if (left.lost.length === 0) {
    return ids.length ? { rest: { ...left, ids }, unclean: true } : { rest: null, unclean: false };
  }
  let rows: AgentConnection[] | null = null;
  try {
    rows = await listMine();
  } catch {
    rows = null;
  }
  if (rows === null) return { rest: { ...left, ids }, unclean: true };
  const found = lostRows(rows, left).filter((r) => !left.ids.includes(r.id));
  const lost = left.lost.filter((kind) => !found.some((r) => sameScopes(r, kind)));
  for (const row of found) if (!(await revoked(row.id))) ids.push(row.id);
  // A lost mint with no row can still arrive, so the next press looks again.
  const rest = ids.length || lost.length ? { ...left, ids, lost } : null;
  return { rest, unclean: ids.length > 0 };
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
      return { ok: false, message: uncleanWords(old.name), left: [...carried, ...others], changed: true };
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
  async function undo(why: string, ids: string[], lost: Kind[]): Promise<PairResult> {
    if (ids.length === 0 && lost.length === 0) return fail(why);
    const { rest, unclean } = await cleanUp({ name, before: known, ids, lost });
    const more = unclean ? ` ${uncleanWords(name)}` : rest ? ` ${maybeWords(name)}` : "";
    return { ok: false, message: why + more, left: rest ? [...carried, rest] : carried, changed: true };
  }

  const agent = await mintBoxTokenOutcome(forms.agent);
  if (!agent.result.ok) return undo(reasonOf(agent), [], agent.lost ? ["agent"] : []);
  const agentId = agent.result.value.connection_id;
  if (opts.closed?.()) return undo(CLOSED, [agentId], []);

  const runner = await mintBoxTokenOutcome(forms.runner);
  if (!runner.result.ok) return undo(reasonOf(runner), [agentId], runner.lost ? ["runner"] : []);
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

export const MACHINE_SEEN_WORDS: Record<BoxSeenState | "note", string> = {
  waiting: "Waiting for the machine...",
  connected: "Connected",
  note: "Agents start on this machine only after the last step.",
  timeout: "Still waiting. You can close this dialog. The machine shows in the list when it connects.",
  stopped: "The check stopped. You can close this dialog. The machine shows in the list when it connects.",
};
