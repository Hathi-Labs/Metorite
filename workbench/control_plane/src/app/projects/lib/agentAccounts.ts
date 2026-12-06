/**
 * FLEET-11 (task 5093, `agent_coordination.md` §3.14). Pure rules for the
 * account part of the Machines panel: the live account of a machine, the
 * double-use warning, and the advice of "most room".
 *
 * ⚠️ The key of an account is its 12-hex hub id (FLEET-8). It is the one id
 * that two machines can share. The warning proves only this: two machines
 * report the same hub id as live in their last list. It cannot prove that
 * both lanes run now, and it cannot see a machine that sends no list.
 * Every value is untrusted display data of the box. The page draws it as text.
 */
import {
  type AgentMachine,
  type AccountUsageError,
  type MachineAccount,
  MACHINE_NOT_REPORTED,
  machineName,
  resetClock,
} from "./agentMachines";

export const ACCOUNT_DOUBLE_USE_TEXT =
  "This account is live on two or more machines. Both draw on one limit. Switch one machine to another account.";
export const ACCOUNT_NONE_TEXT = "No account on this machine";
export const ACCOUNT_NO_LIVE_TEXT = "No live account";

const PROVIDER_WORDS: Record<MachineAccount["provider"], string> = {
  claude: "Claude",
  codex: "Codex",
  gemini: "Gemini",
};

const ERROR_WORDS: Record<AccountUsageError, string> = {
  signed_out: "Use not read: signed out",
  token_expired: "Use not read: the sign-in ran out",
  renewing: "Use not read: the sign-in renews",
  unreachable: "Use not read: the account service did not answer",
  unavailable: "Use not read: not available",
};

/** The live account of a machine, or `null`. A list with two live marks gives the first. */
export function liveAccount(m: Pick<AgentMachine, "accounts">): MachineAccount | null {
  return m.accounts?.find((a) => a.live) ?? null;
}

/**
 * The hub ids that are live on two or more DIFFERENT machines. A machine with
 * no list (null, also a list older than 30 minutes) adds nothing. A saved
 * account (`live` false) adds nothing. The same id twice on one machine counts once.
 */
export function doubleUseIds(machines: readonly AgentMachine[]): Set<string> {
  const seen = new Map<string, Set<string>>();
  for (const m of machines) {
    const live = liveAccount(m);
    if (live === null) continue;
    const boxes = seen.get(live.id) ?? new Set<string>();
    boxes.add(m.connection_id);
    seen.set(live.id, boxes);
  }
  return new Set([...seen].filter(([, boxes]) => boxes.size > 1).map(([id]) => id));
}

export interface AccountFigure {
  label: string;
  /** `null`: the box did not report it. The page draws "Not reported", never zero. */
  pct: number | null;
  /** `null` when the bar already says "Not reported" and no reset time is known: the line is not drawn. */
  reset: string | null;
}

export interface AccountRowView {
  state: "live" | "no_live" | "none" | "not_reported";
  /** "Claude, Max 5x, 0123456789ab", or a state word. */
  title: string;
  session: AccountFigure | null;
  weekly: AccountFigure | null;
  error: string | null;
  doubleUse: boolean;
}

function figure(label: string, pct: number | null, iso: string | null, nowMs: number, timeZone?: string): AccountFigure {
  const at = resetClock(iso, nowMs, timeZone);
  const reset = at !== null ? `Resets ${at}` : pct === null ? null : MACHINE_NOT_REPORTED;
  return { label, pct, reset };
}

/** The account part of one row. *shared* is `doubleUseIds` of the whole list. */
export function accountRowView(
  m: AgentMachine,
  nowMs: number,
  shared: ReadonlySet<string>,
  timeZone?: string,
): AccountRowView {
  const base = { session: null, weekly: null, error: null, doubleUse: false };
  if (m.accounts === null || m.accounts === undefined) {
    return { ...base, state: "not_reported", title: MACHINE_NOT_REPORTED };
  }
  if (m.accounts.length === 0) return { ...base, state: "none", title: ACCOUNT_NONE_TEXT };
  const live = liveAccount(m);
  if (live === null) return { ...base, state: "no_live", title: ACCOUNT_NO_LIVE_TEXT };
  const parts = [PROVIDER_WORDS[live.provider], live.plan, live.id].filter((p): p is string => p !== null);
  return {
    state: "live",
    title: parts.join(", "),
    session: figure("5-hour", live.session_pct, live.session_resets_at, nowMs, timeZone),
    weekly: figure("Weekly", live.weekly_pct, live.weekly_resets_at, nowMs, timeZone),
    error: live.usage_error === null ? null : ERROR_WORDS[live.usage_error],
    doubleUse: shared.has(live.id),
  };
}

export interface RoomAdvice {
  connection_id: string;
  text: string;
}

/**
 * The box with the most room, by the `room_for` of the server (MCAP-4). That
 * figure already counts the quota state of the box (`room_limit` "quota").
 * It does not count the account use of FLEET-8. A null room never wins, an
 * offline box never wins and a room of 0 gives no advice. A tie goes to the
 * first label, then the first connection id. Advice only: nothing starts.
 */
export function bestRoomAdvice(machines: readonly AgentMachine[]): RoomAdvice | null {
  const ranked = machines
    .filter((m) => !m.offline && typeof m.room_for === "number" && m.room_for > 0)
    .sort((a, b) => {
      if (a.room_for !== b.room_for) return (b.room_for ?? 0) - (a.room_for ?? 0);
      const label = machineName(a).localeCompare(machineName(b), undefined, { sensitivity: "base" });
      return label !== 0 ? label : a.connection_id.localeCompare(b.connection_id);
    });
  const best = ranked[0];
  if (!best) return null;
  const n = best.room_for as number;
  return {
    connection_id: best.connection_id,
    text: `Most room: ${machineName(best)}, room for ${n} more ${n === 1 ? "agent" : "agents"}`,
  };
}
