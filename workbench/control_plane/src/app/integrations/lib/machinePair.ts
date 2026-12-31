// ── The two tokens of one machine, as pure decisions (FORGE-8d-3, task 6932) ─
//
// Spec: `project-docs/specs/metorite_forge.md` §14.2 (P1 to P14).
// `components/MachinePair.tsx` and `AgentsView.tsx` only draw what this module
// decides, so `machinePair.test.ts` runs every rule in the node-env vitest.
//
// A machine that runs agents has two box tokens (§4.2): the "box token" of its
// agents, and the "runner token" of the program that starts them. The member
// sees one row, and one press rotates or revokes both. It adds no route. A pair
// act is two requests, so this module says what is true after half of it.
//
// ⚠️ ANY DOUBT IS NO PAIR (P1). A wrong pair revokes the token of another
// machine. A name proves only the choice of the member, so a name alone never
// pairs, and an editor sign-in never does. ⚠️ The link `place.same_as` can be a
// name alone too: the server gives it for two equal names. So two rows with one
// name pair only when they are also of one press.
//
// ⚠️ NO SECOND SEND (P10). After a lost answer of a rotation the server can hold
// a token that nobody saw. A second rotation then kills the token that the
// machine uses. So only a press sends again, and the words say what it does.
//
// ⚠️ The raw tokens pass through here to the caller. This module keeps no copy.
// They never go in a URL, in storage, in a log or in a cached list.

import { READ_SCOPE } from "@/app/connect/authorize/consent";
import { productName } from "@/lib/brand";

import { AgentsError, listMyAgents, revoke, type AgentConnection } from "./agents";
import {
  BOX_DAYS_DEFAULT,
  RUNNER_SCOPE,
  WRITE_SCOPE,
  isBox,
  newAddress,
  rotateBoxTokenOutcome,
  type IssuedBoxToken,
  type RotateOutcome,
} from "./box";
import type { BoxSeenState } from "./boxSeen";
import { pairingName, serverStamp } from "./runAgents";

// ── The pair (P1) ──────────────────────────────────────────────────────────

/** The two rows of one machine. */
export interface MachineRows {
  agent: AgentConnection;
  runner: AgentConnection;
}

/** The two mints of one press are two requests, one after the other. */
export const NEW_PAIR_MS = 2 * 60_000;

/** The token of the program: `box:runner`, and no other scope. */
export function isRunnerToken(row: AgentConnection): boolean {
  return isBox(row) && row.scopes.length === 1 && row.scopes[0] === RUNNER_SCOPE;
}

/** The token of the agents. The Foreman refuses one that may not read and change tasks. */
function isAgentToken(row: AgentConnection): boolean {
  return (
    isBox(row) &&
    row.scopes.includes(READ_SCOPE) &&
    row.scopes.includes(WRITE_SCOPE) &&
    !row.scopes.includes(RUNNER_SCOPE)
  );
}

const nameOf = (row: AgentConnection) => pairingName(row.client_name ?? "");

/** Two rows with one name, made by one press: no third live box token has the name, and the times are near. */
function onePress(rows: readonly AgentConnection[], one: AgentConnection, other: AgentConnection): boolean {
  const named = rows.filter((r) => isBox(r) && nameOf(r) === nameOf(one));
  if (named.length !== 2 || !named.includes(one) || !named.includes(other)) return false;
  const born = [serverStamp(one.created_at), serverStamp(other.created_at)];
  return born[0] !== null && born[1] !== null && Math.abs(born[0] - born[1]) <= NEW_PAIR_MS;
}

/**
 * Rule A: the server says that one row stands for the other, and for no third
 * one. With two names the link is an order claim. With one name it can be the
 * name alone, and a plain box of another server can have that name.
 */
function linked(rows: readonly AgentConnection[], one: AgentConnection, other: AgentConnection): boolean {
  if (one.place?.same_as !== other.id || other.place?.same_as) return false;
  if (rows.filter((r) => r.place?.same_as === other.id).length !== 1) return false;
  return nameOf(one) !== nameOf(other) || onePress(rows, one, other);
}

/** Rule B: a pair of one press that never called, so the server has no link yet. */
function brandNew(rows: readonly AgentConnection[], agent: AgentConnection, runner: AgentConnection): boolean {
  if (runner.last_used_at !== null) return false;
  const ids = [agent.id, runner.id];
  if (agent.place?.same_as || runner.place?.same_as) return false;
  if (rows.some((r) => r.place?.same_as && ids.includes(r.place.same_as))) return false;
  return onePress(rows, agent, runner);
}

/**
 * The machines of the member's OWN list, each with its two tokens. Give it the
 * full list, because rule A counts every row. `quickStart` is `FORGE_ORGS`, as
 * the list says it: with it off there is no pair.
 */
export function machinePairs(rows: readonly AgentConnection[], quickStart: boolean): MachineRows[] {
  if (!quickStart) return [];
  const pairs: MachineRows[] = [];
  for (const runner of rows.filter(isRunnerToken)) {
    for (const agent of rows.filter(isAgentToken)) {
      if (agent.member_email !== runner.member_email) continue;
      if (linked(rows, agent, runner) || linked(rows, runner, agent) || brandNew(rows, agent, runner)) {
        pairs.push({ agent, runner });
      }
    }
  }
  return pairs;
}

/** One line of the list: a machine, or a row as before. */
export type ListItem = { pair: MachineRows } | { row: AgentConnection };

/** The list, with each pair at the place of its first row. A token that is `gone` leaves its partner alone. */
export function listItems(
  rows: readonly AgentConnection[],
  pairs: readonly MachineRows[],
  gone: ReadonlySet<string>,
): ListItem[] {
  const whole = pairs.filter((p) => !gone.has(p.agent.id) && !gone.has(p.runner.id));
  const drawn = new Set<string>();
  const items: ListItem[] = [];
  for (const row of rows) {
    if (gone.has(row.id) || drawn.has(row.id)) continue;
    const pair = whole.find((p) => p.agent.id === row.id || p.runner.id === row.id);
    if (pair) {
      drawn.add(pair.agent.id).add(pair.runner.id);
      items.push({ pair });
    } else {
      items.push({ row });
    }
  }
  return items;
}

/**
 * P13. A runner token of a machine with a Foreman, and no pair. The server
 * offers only that kind of runner token (§11.4), so a plain health reporter
 * keeps its panel of today.
 */
export function runnerAlone(row: AgentConnection, pairs: readonly MachineRows[], quickStart: boolean): boolean {
  return (
    quickStart &&
    isRunnerToken(row) &&
    row.place?.offer === true &&
    !pairs.some((p) => p.runner.id === row.id)
  );
}

// ── The one row (P2) ───────────────────────────────────────────────────────

export function machineName(pair: MachineRows): string {
  return pair.runner.place?.name?.trim() || pair.runner.client_name;
}

function earlier(a: string, b: string): string {
  return Date.parse(b) < Date.parse(a) ? b : a;
}

function later(a: string | null, b: string | null): string | null {
  if (!a || !b) return a || b;
  return Date.parse(b) > Date.parse(a) ? b : a;
}

/**
 * The row that stands for the machine. Its id and its grant are of the BOX
 * TOKEN, so the chips are of that token and no other (P2).
 */
export function machineRow(pair: MachineRows, now: number = Date.now()): AgentConnection {
  const { agent, runner } = pair;
  const moved = [agent, runner]
    .filter((r) => newAddress(r, now))
    .sort((a, b) => Date.parse(b.addr_changed_at!) - Date.parse(a.addr_changed_at!))[0];
  return {
    ...agent,
    client_name: machineName(pair),
    created_at: earlier(agent.created_at, runner.created_at),
    last_used_at: later(agent.last_used_at, runner.last_used_at),
    expires_at: earlier(agent.expires_at, runner.expires_at),
    last_seen_addr: moved?.last_seen_addr ?? null,
    addr_changed_at: moved?.addr_changed_at ?? null,
  };
}

/** The two tokens (P4). The setup dialog shows one code that holds both, so a member meets these names first here. */
export const TOKEN_LABEL = { agent: "Box token", runner: "Runner token" } as const;
export type TokenKind = keyof typeof TOKEN_LABEL;

export const TOKEN_USE: Record<TokenKind, string> = {
  agent: "The agents on this machine use it.",
  runner: "The program that starts the agents uses it.",
};

/** The server keeps only the newest token of before. When the machine never got it, the machine has a dead one. */
export const ROTATE_BOTH_TIP =
  "Make two new tokens. The old tokens work for 24 hours at most. " +
  "If the machine does not have the tokens of the last Rotate yet, its tokens stop at once.";
export const ROTATE_BOTH_NOW_TIP = "Make two new tokens. The old tokens stop at once.";

/** The confirm of one Revoke below "Show the two tokens". */
export function tokenRevokeCopy(kind: TokenKind): { title: string; body: string } {
  return kind === "agent"
    ? {
        title: "Revoke the box token?",
        body: "The agents on this machine lose access at once. The runner token stays. To use the machine again, set it up again.",
      }
    : {
        title: "Revoke the runner token?",
        body: "No agent starts on this machine then. The box token stays, and it still works. To use the machine again, set it up again.",
      };
}

/**
 * The list of an administrator has no link between two rows, so it stays two
 * rows. This line says that one Revoke is only half of a machine. `null` when no
 * other box token of that member has the name, and with `FORGE_ORGS` off.
 */
export function twinNote(
  row: AgentConnection,
  rows: readonly AgentConnection[],
  quickStart: boolean,
): string | null {
  if (!quickStart || !isBox(row)) return null;
  const name = pairingName(row.client_name ?? "");
  const twin = rows.some(
    (r) =>
      r.id !== row.id &&
      isBox(r) &&
      r.member_email === row.member_email &&
      pairingName(r.client_name ?? "") === name,
  );
  return twin ? "Another token of this member with this name stays live. Revoke it too to stop the machine." : null;
}

// ── Look again (P5) ────────────────────────────────────────────────────────

/** The ids of a pair, as the member saw it at the press. */
export interface PairIds {
  agent: string;
  runner: string;
}

export const idsOf = (pair: MachineRows): PairIds => ({ agent: pair.agent.id, runner: pair.runner.id });

const LATER = "Try again in a minute.";
export const LIST_NOT_READ = `${productName()} could not read your list of agents, so it sent nothing. ${LATER}`;
export const PAIR_CHANGED =
  "Your list of agents changed, so nothing was sent. Close this, and look at the list again.";
/** The same in the dialog that holds a new token. A close there loses the token. */
export const PAIR_CHANGED_KEEP =
  "Your list of agents changed, so nothing was sent. Copy the box token before you close this.";

type Look = { rows: AgentConnection[]; whole: boolean };

/** The list of now, and if the two ids are still one pair. `null` when the read failed. */
async function look(ids: PairIds): Promise<Look | null> {
  try {
    const mine = await listMyAgents();
    if (!mine) return null;
    const whole = machinePairs(mine.connections, mine.quickStart).some(
      (p) => p.agent.id === ids.agent && p.runner.id === ids.runner,
    );
    return { rows: mine.connections, whole };
  } catch {
    return null;
  }
}

// ── The lock (P8) ──────────────────────────────────────────────────────────

/** Take every id, or none. A press that gets `false` sends nothing. */
export function takeLock(held: Set<string>, ids: readonly string[]): boolean {
  if (ids.some((id) => held.has(id))) return false;
  for (const id of ids) held.add(id);
  return true;
}

export function freeLock(held: Set<string>, ids: readonly string[]): void {
  for (const id of ids) held.delete(id);
}

// ── Revoke both (P6, P7) ───────────────────────────────────────────────────

export function machineRevokeCopy(half: boolean): { title: string; body: string } {
  return half
    ? {
        title: "Revoke the token that is left?",
        body: "The runner token is off, so no agent starts on this machine.",
      }
    : {
        title: "Disconnect this machine?",
        body:
          "Both tokens of this machine stop at once. No agent starts there, and an agent that works there loses access. " +
          "To use the machine again, set it up again.",
      };
}

export interface RevokeResult {
  /** True only when no token of the machine can live. */
  done: boolean;
  /** The ids that the server said are off. The next press does not send them. */
  off: readonly string[];
  /** The runner token is off, and the box token is not. */
  half: boolean;
  /** A request went out, so the pair can be gone from the list by our own act. */
  begun: boolean;
  message: string | null;
}

/** Revoke one id. `unsure`: no answer that proves anything came back. */
async function off(id: string): Promise<"off" | "refused" | "unsure"> {
  try {
    // "gone" is as good as "revoked".
    await revoke(id, false);
    return "off";
  } catch (err) {
    return err instanceof AgentsError && err.status >= 400 && err.status < 500 ? "refused" : "unsure";
  }
}

/** The words of a half revoke. They never say that the machine is revoked. */
function halfWords(kind: TokenKind, refused: boolean): string {
  if (kind === "agent") {
    return refused
      ? "The machine stopped, but one token still works: the box token. Press Try again to revoke it."
      : "The machine stopped, but one token can still work: the box token. The server did not answer. Press Try again to revoke it.";
  }
  return refused
    ? "The runner token did not stop, and the box token was not touched. Press Try again."
    : "The server did not answer, so the runner token can still work. The box token was not touched. Press Try again.";
}

/**
 * Revoke the runner token, then the box token. The runner goes first: with it
 * off, no agent starts, also when the second request fails.
 *
 * `last` is the answer of the press before. It lets a press go on with the token
 * that is left. ⚠️ Only an answer of the server says that a token is off. A
 * token that is absent from the list is sent too, and a 404 counts as done. So
 * a list that came back empty by a fault never reads as "revoked".
 */
export async function revokePair(ids: PairIds, last: RevokeResult | null = null): Promise<RevokeResult> {
  const before = last ?? { done: false, off: [], half: false, begun: false, message: null };
  const now = await look(ids);
  if (now === null) return { ...before, message: LIST_NOT_READ };
  const both = [ids.agent, ids.runner].every((id) => now.rows.some((r) => r.id === id));
  if (!now.whole && (both || !before.begun)) return { ...before, message: PAIR_CHANGED };

  const done = [...before.off];
  for (const kind of ["runner", "agent"] as const) {
    if (done.includes(ids[kind])) continue;
    const answer = await off(ids[kind]);
    if (answer !== "off") {
      return { done: false, off: done, half: kind === "agent", begun: true, message: halfWords(kind, answer === "refused") };
    }
    done.push(ids[kind]);
  }
  return { done: true, off: done, half: false, begun: true, message: null };
}

// ── Rotate both (P8, P9, P10) ──────────────────────────────────────────────

/** The new tokens of one rotation. The dialog holds them until it closes. */
export interface NewTokens {
  /** The name of the machine. */
  name: string;
  /** Rotate now: the old tokens stopped. */
  now: boolean;
  /** `null` in the dialog of a runner token alone (P13). */
  agent: IssuedBoxToken | null;
  runner: IssuedBoxToken | null;
  /** The pair, for the second try of the runner token. */
  ids: PairIds | null;
  /** What is known of the runner token when it did not come. */
  trouble: RunnerTrouble | null;
  /** New tokens that came after a lost answer. The machine can hold a dead token then, also after a plain Rotate. */
  late: readonly TokenKind[];
}

export interface RunnerTrouble {
  message: string;
  /** An answer was lost, so the token of the machine may have changed. It stays true for each later try. */
  lost: boolean;
}

export const TRY_AGAIN = "“Try again”";

/**
 * The words after a lost answer. `again` is the act that would send it once
 * more. ⚠️ Do not say "nothing changed" and do not say "try again" alone: the
 * next rotation stops the token that the machine uses now.
 */
export function lostWords(kind: TokenKind, now: boolean, again: string): string {
  const token = TOKEN_LABEL[kind].toLowerCase();
  return (
    `The answer did not arrive, so the ${token} may have changed.` +
    (now ? " The token on the machine may have stopped already." : "") +
    ` ${again} stops the token on the machine at once, until you give the machine the new one.`
  );
}

/** Why the server did not rotate, with no word about the other token. */
function whyNot({ result, status }: RotateOutcome): string {
  if (result.ok) return "";
  // The shared words of a server that is away end with "Nothing changed". Here a first token can have changed.
  return status === null || status >= 500 ? `${productName()} did not answer.` : result.message;
}

export type RotateResult = { ok: true; tokens: NewTokens } | { ok: false; message: string; sent: boolean };

/**
 * One rotation, with the memory of the lost answers. `lost` holds the ids whose
 * last answer was lost, and this function keeps it. `late` says that the token on
 * the machine may be dead: the rotation before made a newer one that nobody saw.
 */
export async function rotateOne(
  id: string,
  now: boolean,
  lost: Set<string>,
): Promise<{ out: RotateOutcome; late: boolean }> {
  const late = lost.has(id);
  const out = await rotateBoxTokenOutcome(id, { days: BOX_DAYS_DEFAULT, now });
  if (out.result.ok) lost.delete(id);
  else if (out.lost) lost.add(id);
  return { out, late };
}

/** The runner half of a rotation. It never throws, so it never takes the box token away. */
async function rotateRunner(
  id: string,
  now: boolean,
  memory: Set<string>,
): Promise<{ runner: IssuedBoxToken | null; trouble: RunnerTrouble | null; late: boolean }> {
  const { out, late } = await rotateOne(id, now, memory);
  if (out.result.ok) return { runner: out.result.value, trouble: null, late };
  const lost = memory.has(id);
  return {
    runner: null,
    late: false,
    trouble: {
      lost,
      message: lost ? lostWords("runner", now, TRY_AGAIN) : `The runner token did not change. ${whyNot(out)}`,
    },
  };
}

/** Rotate the box token, then the runner token, with the same days and the same `now`. */
export async function rotatePair(
  pair: MachineRows,
  now: boolean,
  lost: Set<string> = new Set(),
): Promise<RotateResult> {
  const ids = idsOf(pair);
  const seen = await look(ids);
  if (seen === null) return { ok: false, message: LIST_NOT_READ, sent: false };
  if (!seen.whole) return { ok: false, message: PAIR_CHANGED, sent: false };
  const { out: agent, late } = await rotateOne(ids.agent, now, lost);
  if (!agent.result.ok) {
    const message = agent.lost
      ? `${lostWords("agent", now, "A new Rotate")} The runner token did not change.`
      : `Nothing changed. ${whyNot(agent)}`;
    return { ok: false, message, sent: true };
  }
  const rest = await rotateRunner(ids.runner, now, lost);
  const kinds: TokenKind[] = [...(late ? (["agent"] as const) : []), ...(rest.late ? (["runner"] as const) : [])];
  return { ok: true, tokens: { name: machineName(pair), now, agent: agent.result.value, ids, ...rest, late: kinds } };
}

/** "Try again" in the dialog: the runner token only (P9). It keeps the box token, whatever happens. */
export async function retryRunner(tokens: NewTokens, memory: Set<string>): Promise<NewTokens> {
  if (!tokens.ids || tokens.runner) return tokens;
  const lost = memory.has(tokens.ids.runner);
  const seen = await look(tokens.ids);
  if (seen === null || !seen.whole) {
    const why = seen === null ? LIST_NOT_READ : PAIR_CHANGED_KEEP;
    const known = lost ? ` ${lostWords("runner", tokens.now, TRY_AGAIN)}` : " The runner token did not change.";
    return { ...tokens, trouble: { lost, message: why + known } };
  }
  const rest = await rotateRunner(tokens.ids.runner, tokens.now, memory);
  return { ...tokens, ...rest, late: rest.late ? [...tokens.late, "runner"] : tokens.late };
}

// ── The dialog (P11, P12) ──────────────────────────────────────────────────

/** ⚠️ A command takes no token and no name. The Foreman asks for the token at a hidden prompt. */
export const CONNECT_COMMAND: Record<TokenKind, string> = {
  agent: "foreman connect",
  runner: "foreman connect --runner",
};

/**
 * What happened to the old tokens. It speaks of a token that changed, and of no
 * other. ⚠️ "24 hours" is false for a token of `late`: the server revoked it when
 * it made the new one.
 */
export function oldTokenWords({ now, agent, runner, late }: Pick<NewTokens, "now" | "agent" | "runner" | "late">): string {
  const shown: TokenKind[] = [...(agent ? (["agent"] as const) : []), ...(runner ? (["runner"] as const) : [])];
  const both = shown.length === 2;
  const name = (kind: TokenKind) => TOKEN_LABEL[kind].toLowerCase();
  const old = both ? "old tokens" : `old ${name(shown[0])}`;
  const them = both ? "ones" : "one";
  if (now) return `The ${old} stopped. Give the machine the new ${them} now.`;
  const dead = shown.filter((kind) => late.includes(kind));
  if (dead.length === shown.length) {
    return `The ${both ? "tokens" : "token"} on the machine may have stopped already. Give the machine the new ${them} now.`;
  }
  if (dead.length > 0) {
    const live = shown.find((kind) => !late.includes(kind))!;
    return (
      `The ${name(dead[0])} on the machine may have stopped already. ` +
      `The old ${name(live)} works for 24 hours at most. Give the machine the new ones now.`
    );
  }
  return (
    `The ${old} ${both ? "work" : "works"} for 24 hours at most. Give the machine the new ${them} before that. ` +
    (both
      ? "If the machine did not get the tokens of the last Rotate, its tokens stopped already."
      : "If the machine did not get the token of the last Rotate, its token stopped already.")
  );
}

/**
 * The line of the poll. It looks at the stamp of the RUNNER token only.
 * `machineSeen` proves nothing here, because the Foreman called before the
 * rotation too. A plain Rotate keeps the old token alive, so a call proves only
 * a call.
 */
export function rotatedSeenWords(now: boolean): Record<BoxSeenState | "note", string> {
  return {
    waiting: "Waiting for the machine...",
    connected: now ? "The new runner token works" : "The machine called",
    note: now
      ? "The old runner token stopped, so this call used the new one. This check does not see the box token."
      : "This call can come from the old runner token. This check does not see the box token.",
    timeout: "Still waiting. After you copy each token, you can close this dialog.",
    stopped: "The check stopped. After you copy each token, you can close this dialog.",
  };
}
