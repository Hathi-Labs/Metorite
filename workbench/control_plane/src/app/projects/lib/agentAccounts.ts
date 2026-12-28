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
 *
 * FORGE-W10b (task 6154): `accountSummary` draws the masked name of the live
 * account ("Account v…@…, 47% of the week, resets 18 Dec") from its one-letter
 * `initial`. The server gives the accounts only to the person of the machine
 * while `AGENT_ACCOUNT_PRIVACY_ORGS` holds the org. Another reader gets `null`,
 * and the panel then says "Private" (FORGE-W10c, task 7011).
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
  "This account is live on two or more machines. They draw on one limit. Switch one machine to another account.";
export const ACCOUNT_NONE_TEXT = "No account on this machine";
/** FORGE-W10c. The person of the machine sees the accounts. This reader does not, on purpose. */
export const ACCOUNT_PRIVATE_TEXT = "Private";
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
  state: "live" | "no_live" | "none" | "private" | "not_reported";
  /** "Claude, Max 5x, 0123456789ab", or a state word. */
  title: string;
  /** FORGE-W10b: "Account v…@…, 47% of the week, resets 18 Dec", or `null` with no initial. */
  summary: string | null;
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

/** The day of a reset time ("18 Dec"), in the zone of the viewer, or `null`. */
function resetDay(iso: string | null, timeZone?: string): string | null {
  const at = Date.parse(iso ?? "");
  if (Number.isNaN(at)) return null;
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone }).format(at);
}

/**
 * FORGE-W10b. The masked name of the live account and its week:
 * "Account v…@…, 47% of the week, resets 18 Dec". A figure that the box did not
 * send drops out of the line. No initial gives `null`, so nothing new is drawn.
 */
export function accountSummary(live: MachineAccount, timeZone?: string): string | null {
  if (live.initial === null) return null;
  const parts = [`Account ${live.initial}…@…`];
  if (live.weekly_pct !== null) parts.push(`${Math.round(live.weekly_pct)}% of the week`);
  const day = resetDay(live.weekly_resets_at, timeZone);
  if (day !== null) parts.push(`resets ${day}`);
  return parts.join(", ");
}

/** The account part of one row. *shared* is `doubleUseIds` of the whole list. */
export function accountRowView(
  m: AgentMachine,
  nowMs: number,
  shared: ReadonlySet<string>,
  timeZone?: string,
): AccountRowView {
  const base = { summary: null, session: null, weekly: null, error: null, doubleUse: false };
  if (m.accounts === null || m.accounts === undefined) {
    return m.accounts_hidden
      ? { ...base, state: "private", title: ACCOUNT_PRIVATE_TEXT }
      : { ...base, state: "not_reported", title: MACHINE_NOT_REPORTED };
  }
  if (m.accounts.length === 0) return { ...base, state: "none", title: ACCOUNT_NONE_TEXT };
  const live = liveAccount(m);
  if (live === null) return { ...base, state: "no_live", title: ACCOUNT_NO_LIVE_TEXT };
  const parts = [PROVIDER_WORDS[live.provider], live.plan, live.id].filter((p): p is string => p !== null);
  return {
    state: "live",
    title: parts.join(", "),
    summary: accountSummary(live, timeZone),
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
 * The account room of a machine, in percent of the limit that is left.
 * The tighter of the 5-hour and weekly use counts, and the best live account
 * wins. `0`: no login, no live account, signed out or a used-up limit.
 * `null`: not known (no list, or no figure). Unknown is not "no room".
 */
export function accountRoom(m: Pick<AgentMachine, "accounts">): number | null {
  if (m.accounts === null || m.accounts === undefined) return null;
  const rooms = m.accounts
    .filter((a) => a.live)
    .map((a) => {
      if (a.usage_error === "signed_out") return 0;
      const used = [a.session_pct, a.weekly_pct].filter((p): p is number => p !== null);
      return used.length === 0 ? null : 100 - Math.max(...used);
    });
  if (rooms.length === 0) return 0;
  const known = rooms.filter((r): r is number => r !== null);
  const best = known.length === 0 ? 0 : Math.max(...known);
  return best > 0 ? best : rooms.includes(null) ? null : 0;
}

/** At this account room or less, the account is nearly used up. */
export const ACCOUNT_LOW_PCT = 10;

const isLow = (m: Pick<AgentMachine, "accounts">): boolean => {
  const room = accountRoom(m);
  return room !== null && room <= ACCOUNT_LOW_PCT;
};

/**
 * A box that cannot take work now: signed out, rate limited, or with a limit
 * that its row shows. The server's `_idle` rule refuses the first two too
 * (`capacity_advice.py`). An unknown state does not block.
 */
function isBlocked(m: Pick<AgentMachine, "sign_in_state" | "account_state" | "limits">): boolean {
  return m.sign_in_state === "signed_out" || m.account_state === "rate_limited" || (m.limits?.length ?? 0) > 0;
}

/**
 * The box with the most room: the `room_for` of the server (MCAP-4, machine
 * load and the quota state), only on a box that can take work.
 * An offline box, a null room, a room of 0, a blocked box (`isBlocked`) and an
 * account room of 0 never win. A box with a nearly used-up account ranks after
 * every other box. Then the most `room_for` wins. A tie goes to the most
 * account room (a known figure first), then the label, then the connection id.
 * Advice only: nothing starts.
 */
export function bestRoomAdvice(machines: readonly AgentMachine[]): RoomAdvice | null {
  const ranked = machines
    .filter((m) => !m.offline && typeof m.room_for === "number" && m.room_for > 0 && !isBlocked(m) && accountRoom(m) !== 0)
    .sort((a, b) => {
      const low = Number(isLow(a)) - Number(isLow(b));
      if (low !== 0) return low;
      if (a.room_for !== b.room_for) return (b.room_for ?? 0) - (a.room_for ?? 0);
      const account = (accountRoom(b) ?? -1) - (accountRoom(a) ?? -1);
      if (account !== 0) return account;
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
