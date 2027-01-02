/**
 * The machine record on the Agents map (MCAP-3, task 4490,
 * `agent_coordination.md` §3.12.19).
 *
 * `GET /agent-machines` (SW-77b) is the read. Each value is untrusted display
 * data of the box. A value that the box does not know is `null` or absent, and
 * the map says "Not reported" for it. It never says zero.
 *
 * ⚠️ The map copies no formula. "Room for N" and its limit come from the
 * server (MCAP-4). While they are absent, the row says "Not reported".
 *
 * LIMIT-1c (task 4704, §3.12.20): `limits` holds the Claude capacity that the
 * machine ran out of. The server sends the key only while the flag holds the
 * organization, as a list or as `null`. No key and `null` both draw no badge.
 */
import { productName } from "@/lib/brand";
import { type StatusAccent, accentForHue } from "@/lib/statusAccent";

import { ageWords } from "./agentBaton";
import { type MachineState, parseMachineStates } from "./machineStateRows";
import { PAUSED_LIMIT_TEXT, type PausedLimit } from "./agentRuns";
import type { LensSession } from "./agentLenses";
import { NO_MACHINE_WORD, type MachineTone, sessionsOfMachine } from "./agentTree";

/** SW-77b: the words of the quota of an account. */
export type QuotaState = "ok" | "near_limit" | "limited" | "unknown";

/** MCAP-4: the limit that binds "room for N". */
export type RoomLimit = "ram" | "cpu" | "disk" | "quota" | "offline" | "not_reported";

/** LIMIT-1b: the kinds of a Claude limit. FLEET-3 (task 5083) adds `signed_out`. */
export type LimitKind = "subscription" | "api_credits" | "signed_out";

/** FLEET-3: the sign-ins of a `signed_out` limit. */
export type LimitSignIn = "claude" | "metorite";

/** LIMIT-1b: one open limit of a machine. The account comes masked from the box. */
export interface MachineLimit {
  kind: LimitKind;
  since: string | null;
  resets_at: string | null;
  account_masked: string | null;
  lanes: string[];
  /** FLEET-3: the sign-ins that are gone, sorted. Only `signed_out` holds one. */
  sign_in?: LimitSignIn[];
}

/** FLEET-9: the word of the test call of a switch. */
export type SwitchTest = "passed" | "failed" | "not_run";

/**
 * FLEET-9b (task 5157, §3.14 rule F7): the newest account switch of a machine.
 * The server masks `from` and `to`. The page shows them as they come.
 * FORGE-W10b (task 6154): with the person-only rule on, a reader who is not
 * the person of the machine gets `null` for both, and keeps the time, the
 * test and the state.
 */
export interface LastSwitch {
  at: string | null;
  from: string | null;
  to: string | null;
  /** `null`: a word that this page does not know. */
  test: SwitchTest | null;
  state: "passed" | "failed" | null;
}

/** FLEET-8: the providers of an account. */
export type AccountProvider = "claude" | "codex" | "gemini";

/** FLEET-8: the closed words of a use that the box could not read. */
export type AccountUsageError = "signed_out" | "token_expired" | "renewing" | "unreachable" | "unavailable";

/**
 * FLEET-8 (task 5089, §3.14 rule F4): one account of a machine. `id` is the
 * 12-hex hub id, the one key across machines. No address and no token.
 * A figure that the box does not know is `null`.
 */
export interface MachineAccount {
  id: string;
  provider: AccountProvider;
  plan: string | null;
  live: boolean;
  session_pct: number | null;
  session_resets_at: string | null;
  weekly_pct: number | null;
  weekly_resets_at: string | null;
  usage_error: AccountUsageError | null;
  /**
   * FORGE-W10b (task 6154): the first character of the address, one
   * lower-case letter or digit, else `null`. Never a name or a domain. An old
   * report and a reader who is not the person of the machine get `null`.
   */
  initial: string | null;
}

/**
 * CLI-3a (task 6676, `metorite_forge.md` §20.5): one coding CLI of a machine.
 * `agent` is the key of the Foreman adapter. `null`: no version reported.
 * `needs_update` (CLI-4a, §20.8): the CLI refused to start because it is too
 * old. The version that it needs, or "unknown". No key: no such refusal.
 */
export interface MachineCli {
  agent: string;
  version: string | null;
  needs_update?: string;
}

/**
 * One row of the read. The MCAP-1 fields and the MCAP-4 fields are optional:
 * an old server sends none of them.
 */
export interface AgentMachine {
  connection_id: string;
  member_email: string;
  reported_at: string;
  offline: boolean;
  mem_free_mb: number | null;
  disk_free_mb: number | null;
  load_1m: number | null;
  sessions: number | null;
  sign_in_state: string | null;
  account_state: string | null;
  quota_state: QuotaState | null;
  ci_lane_busy: number | null;
  leases: Record<string, number>;
  idle_counts: Record<string, unknown>;
  // MCAP-1 (frozen contract).
  mem_total_mb?: number | null;
  mem_free_min_15m_mb?: number | null;
  cpu_count?: number | null;
  cpu_pct?: number | null;
  cpu_pct_peak_15m?: number | null;
  disk_total_mb?: number | null;
  disk_busy_pct?: number | null;
  os?: "linux" | "windows" | "macos" | null;
  host_label?: string | null;
  reporter_version?: string | null;
  // MCAP-4.
  room_for?: number | null;
  room_limit?: RoomLimit | null;
  // LIMIT-1b. Absent: the flag is off. `null`: none to show. An empty list: no limit.
  limits?: MachineLimit[] | null;
  // FLEET-9. Absent or `null`: no switch to show.
  last_switch?: LastSwitch | null;
  // FLEET-8. `null`: the box sent no list, or the list is older than 30 minutes. An empty list: no login.
  accounts?: MachineAccount[] | null;
  accounts_at?: string | null;
  // FORGE-W10c. `true`: the server hid a list from this reader. Absent: it hid nothing.
  accounts_hidden?: boolean;
  // CLI-3a. Absent: the flag is off. `null`: the machine sent no list.
  clis?: MachineCli[] | null;
}

export interface AgentMachines {
  machines: AgentMachine[];
  offline_after_s: number;
  truncated: boolean;
  /** MCAP-6: the state of each machine. Absent while `AGENT_MACHINE_STATE_ORGS` leaves the organization out. Null when the server could not read them. */
  states?: MachineState[] | null;
}

const QUOTA_STATES: readonly string[] = ["ok", "near_limit", "limited", "unknown"];
const ROOM_LIMITS: readonly string[] = ["ram", "cpu", "disk", "quota", "offline", "not_reported"];
const OS_WORDS: readonly string[] = ["linux", "windows", "macos"];

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const str = (v: unknown): string | null => (typeof v === "string" && v !== "" ? v : null);

/** The order of the badges, as the server ranks them: empty API credits, a sign-in, then the subscription. */
const LIMIT_KINDS: readonly LimitKind[] = ["api_credits", "signed_out", "subscription"];
const SIGN_INS: readonly LimitSignIn[] = ["claude", "metorite"];

/** FLEET-3. The known sign-ins of a raw list, sorted, each once. */
function parseSignIn(raw: unknown): LimitSignIn[] {
  return Array.isArray(raw) ? SIGN_INS.filter((word) => raw.includes(word)) : [];
}

/** The limits of one row: the known kinds, one of each. No list reads `null`. */
function parseLimits(raw: unknown): MachineLimit[] | null {
  if (!Array.isArray(raw)) return null;
  const out: MachineLimit[] = [];
  for (const kind of LIMIT_KINDS) {
    const r = raw.find((item): item is Record<string, unknown> => typeof item === "object" && item !== null && item.kind === kind);
    if (!r) continue;
    const resets = str(r.resets_at);
    out.push({
      kind,
      since: str(r.since),
      resets_at: resets !== null && !Number.isNaN(Date.parse(resets)) ? resets : null,
      account_masked: str(r.account_masked),
      lanes: Array.isArray(r.lanes) ? r.lanes.filter((lane): lane is string => typeof lane === "string" && lane !== "") : [],
      ...(kind === "signed_out" ? { sign_in: parseSignIn(r.sign_in) } : {}),
    });
  }
  return out;
}

const SWITCH_TESTS: readonly string[] = ["passed", "failed", "not_run"];

/**
 * FLEET-9. The switch record of one row. FORGE-W10b: a record with no names
 * keeps its time, test and state. A record with no name, no time and no state
 * reads `null`, because it has nothing to show.
 */
function parseLastSwitch(raw: unknown): LastSwitch | null {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) return null;
  const r = raw as Record<string, unknown>;
  const rawAt = str(r.at);
  const at = rawAt !== null && !Number.isNaN(Date.parse(rawAt)) ? rawAt : null;
  const test = str(r.test);
  const state = r.state === "passed" || r.state === "failed" ? r.state : null;
  const from = str(r.from);
  const to = str(r.to);
  if (from === null && to === null && at === null && state === null) return null;
  return {
    at,
    from,
    to,
    test: test !== null && SWITCH_TESTS.includes(test) ? (test as SwitchTest) : null,
    state,
  };
}

const ACCOUNT_PROVIDERS: readonly string[] = ["claude", "codex", "gemini"];
const USAGE_ERRORS: readonly string[] = ["signed_out", "token_expired", "renewing", "unreachable", "unavailable"];
const HUB_ID = /^[0-9a-f]{12}$/;
/** FORGE-W10b: the initial of an account, `agent_oauth.BOX_ACCOUNT_INITIAL_PATTERN`. */
const ACCOUNT_INITIAL = /^[a-z0-9]$/;

const validTime = (v: unknown): string | null => {
  const t = str(v);
  return t !== null && !Number.isNaN(Date.parse(t)) ? t : null;
};
/** A use percent: a number from 0 to 100, else `null`. */
const usePct = (v: unknown): number | null => {
  const n = num(v);
  return n !== null && n >= 0 && n <= 100 ? n : null;
};

/**
 * FLEET-8. The accounts of one row. No list reads `null`. An item with no
 * 12-hex id or with an unknown provider is dropped, and an id counts once.
 */
function parseAccounts(raw: unknown): MachineAccount[] | null {
  if (!Array.isArray(raw)) return null;
  const out: MachineAccount[] = [];
  for (const item of raw) {
    if (typeof item !== "object" || item === null) continue;
    const r = item as Record<string, unknown>;
    const id = str(r.id);
    const provider = str(r.provider);
    if (id === null || !HUB_ID.test(id) || provider === null || !ACCOUNT_PROVIDERS.includes(provider)) continue;
    if (out.some((a) => a.id === id)) continue;
    const error = str(r.usage_error);
    out.push({
      id,
      provider: provider as AccountProvider,
      plan: str(r.plan),
      live: r.live === true,
      session_pct: usePct(r.session_pct),
      session_resets_at: validTime(r.session_resets_at),
      weekly_pct: usePct(r.weekly_pct),
      weekly_resets_at: validTime(r.weekly_resets_at),
      usage_error: error !== null && USAGE_ERRORS.includes(error) ? (error as AccountUsageError) : null,
      initial: typeof r.initial === "string" && ACCOUNT_INITIAL.test(r.initial) ? r.initial : null,
    });
  }
  return out;
}

/** The names of the known CLI keys, as `foreman agents` names them. */
const CLI_LABELS: ReadonlyMap<string, string> = new Map([
  ["claude", "Claude Code"],
  ["codex", "Codex CLI"],
  ["gemini", "Gemini CLI"],
  ["antigravity", "Antigravity CLI"],
  ["copilot", "Copilot CLI"],
  ["opencode", "OpenCode"],
]);

/** The shape of `needs_update`. It is the pattern of the server (`CLI_NEEDS_UPDATE_PATTERN`). */
const NEEDS_UPDATE = /^(?:unknown|[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6})$/;

/** The CLIs of one row: each item with a key, one time for each key. No list reads `null`. */
function parseClis(raw: unknown): MachineCli[] | null {
  if (!Array.isArray(raw)) return null;
  const out: MachineCli[] = [];
  for (const item of raw) {
    if (typeof item !== "object" || item === null) continue;
    const r = item as Record<string, unknown>;
    const agent = str(r.agent);
    if (agent === null || out.some((c) => c.agent === agent)) continue;
    const needs = str(r.needs_update);
    out.push({
      agent,
      version: str(r.version),
      ...(needs !== null && NEEDS_UPDATE.test(needs) ? { needs_update: needs } : {}),
    });
  }
  return out;
}

function parseMachine(raw: unknown): AgentMachine | null {
  if (typeof raw !== "object" || raw === null) return null;
  const r = raw as Record<string, unknown>;
  const id = str(r.connection_id);
  const member = str(r.member_email);
  if (!id || !member) return null;
  const quota = str(r.quota_state);
  const limit = str(r.room_limit);
  const os = str(r.os);
  const leases: Record<string, number> = {};
  if (typeof r.leases === "object" && r.leases !== null) {
    for (const [k, v] of Object.entries(r.leases)) {
      const n = num(v);
      if (n !== null) leases[k] = n;
    }
  }
  return {
    connection_id: id,
    member_email: member,
    reported_at: str(r.reported_at) ?? "",
    offline: r.offline === true,
    mem_free_mb: num(r.mem_free_mb),
    disk_free_mb: num(r.disk_free_mb),
    load_1m: num(r.load_1m),
    sessions: num(r.sessions),
    sign_in_state: str(r.sign_in_state),
    account_state: str(r.account_state),
    quota_state: quota && QUOTA_STATES.includes(quota) ? (quota as QuotaState) : null,
    ci_lane_busy: num(r.ci_lane_busy),
    leases,
    idle_counts: typeof r.idle_counts === "object" && r.idle_counts !== null ? (r.idle_counts as Record<string, unknown>) : {},
    mem_total_mb: num(r.mem_total_mb),
    mem_free_min_15m_mb: num(r.mem_free_min_15m_mb),
    cpu_count: num(r.cpu_count),
    cpu_pct: num(r.cpu_pct),
    cpu_pct_peak_15m: num(r.cpu_pct_peak_15m),
    disk_total_mb: num(r.disk_total_mb),
    disk_busy_pct: num(r.disk_busy_pct),
    os: os && OS_WORDS.includes(os) ? (os as AgentMachine["os"]) : null,
    host_label: str(r.host_label),
    reporter_version: str(r.reporter_version),
    room_for: num(r.room_for),
    room_limit: limit && ROOM_LIMITS.includes(limit) ? (limit as RoomLimit) : null,
    // The key stays distinct: the reread of the hook starts only when it is there.
    ...("limits" in r ? { limits: parseLimits(r.limits) } : {}),
    last_switch: parseLastSwitch(r.last_switch),
    accounts: parseAccounts(r.accounts),
    accounts_at: validTime(r.accounts_at),
    ...(r.accounts_hidden === true ? { accounts_hidden: true } : {}),
    ...("clis" in r ? { clis: parseClis(r.clis) } : {}),
  };
}

/** The answer of `GET /agent-machines`, or `null` when it holds no list. */
export function parseAgentMachines(raw: unknown): AgentMachines | null {
  if (typeof raw !== "object" || raw === null) return null;
  const r = raw as Record<string, unknown>;
  if (!Array.isArray(r.machines)) return null;
  const machines = r.machines.map(parseMachine).filter((m): m is AgentMachine => m !== null);
  const states = r.states === null ? null : parseMachineStates(r.states);
  return { machines, offline_after_s: num(r.offline_after_s) ?? 180, truncated: r.truncated === true, ...(states === undefined ? {} : { states }) };
}

/* ── The words ───────────────────────────────────────────────────────────── */

export const MACHINES_BUTTON = "Machines";
export const MACHINES_TITLE = "Machines";
export const MACHINES_COPY = "Your machines. An admin sees every machine in the organization.";
export const MACHINES_EMPTY = "No machine reports yet.";
export const MACHINES_READ_FAILED = "The machines could not be read. Try again in a moment.";
export const MACHINE_NOT_REPORTED = "Not reported";
export const MACHINE_CLIS_TITLE = "Coding CLIs";

/**
 * "Claude Code 2.1.357". An unknown key shows as it is. No claim that a version is the newest.
 * CLI-4a adds "Needs an update", because the CLI itself refused to start (§20.8).
 */
export function cliWords(cli: MachineCli): string {
  const name = CLI_LABELS.get(cli.agent) ?? cli.agent;
  const line = cli.version === null ? `${name}, version not reported` : `${name} ${cli.version}`;
  if (cli.needs_update === undefined) return line;
  return cli.needs_update === "unknown"
    ? `${line}. Needs an update.`
    : `${line}. Needs an update: ${cli.needs_update} or newer.`;
}

/** "Machines (3)": the words of the button. Without a count, a failed read says only "Machines". */
export function machinesButtonText(count: number | null): string {
  return count === null ? MACHINES_BUTTON : `${MACHINES_BUTTON} (${count})`;
}

/**
 * MCAP-6d. The tip of the button. The strip counts the machines with an agent
 * on the map, and this count holds a machine with no work too, so the tip says how many.
 */
export function machinesButtonTip(count: number | null, resting: number): string {
  const text = machinesButtonText(count);
  return resting > 0 ? `${text}. ${resting} ${resting === 1 ? "has" : "have"} no work.` : text;
}

/** The words of one machine: its label, else "Machine not named". */
export function machineName(m: Pick<AgentMachine, "host_label">): string {
  return m.host_label ?? NO_MACHINE_WORD;
}

/** RAM used, in percent, or `null` when the box reports no total or no free figure. */
export function ramUsedPct(m: Pick<AgentMachine, "mem_total_mb" | "mem_free_mb">): number | null {
  const total = m.mem_total_mb;
  if (total === null || total === undefined || total <= 0 || m.mem_free_mb === null) return null;
  const used = ((total - m.mem_free_mb) / total) * 100;
  return Math.min(100, Math.max(0, used));
}

/** Seconds since the last report, or `null` when no report time reads. */
export function reportAgeS(m: Pick<AgentMachine, "reported_at">, nowMs: number): number | null {
  const at = Date.parse(m.reported_at);
  return Number.isNaN(at) ? null : Math.max(0, Math.round((nowMs - at) / 1000));
}

/** "Offline 12 min", or "Offline" when no report time reads. */
export function offlineWords(m: Pick<AgentMachine, "reported_at">, nowMs: number): string {
  const age = reportAgeS(m, nowMs);
  return age === null ? "Offline" : `Offline ${ageWords(age)}`;
}

/** The words of the quota chip, and whether it takes the warning tone. */
export function quotaChip(state: QuotaState | null): { text: string; warn: boolean } {
  if (state === "near_limit") return { text: "Quota near limit", warn: true };
  if (state === "limited") return { text: "Quota reached", warn: true };
  if (state === "ok") return { text: "Quota ok", warn: false };
  return { text: "Quota not reported", warn: false };
}

/**
 * "Room for 3" or "Not reported". The server decides N (MCAP-4). The map
 * copies no formula. ⚠️ The limit word of `room_limit` ("limited by RAM") waits
 * for decision B3 of §3.12.19, so the row does not draw it yet.
 */
export function roomWords(m: Pick<AgentMachine, "room_for">): string {
  return m.room_for === null || m.room_for === undefined ? MACHINE_NOT_REPORTED : `Room for ${m.room_for}`;
}

/**
 * The order of the panel. A machine with `room_for` comes first, most room
 * first, then by label. Then the machines that report no room, by label.
 * Offline machines come last, by label.
 */
export function sortMachines(machines: readonly AgentMachine[]): AgentMachine[] {
  const rank = (m: AgentMachine): number => (m.offline ? 2 : m.room_for === null || m.room_for === undefined ? 1 : 0);
  return [...machines].sort((a, b) => {
    const by = rank(a) - rank(b);
    if (by !== 0) return by;
    if (rank(a) === 0 && a.room_for !== b.room_for) return (b.room_for ?? 0) - (a.room_for ?? 0);
    const label = machineName(a).localeCompare(machineName(b), undefined, { sensitivity: "base" });
    return label !== 0 ? label : a.connection_id.localeCompare(b.connection_id);
  });
}

/* ── The last switch (FLEET-9b) ──────────────────────────────────────────── */

/** "Last switch at 09:30". Another day names the day too, by `resetClock`. */
export function switchTimeWords(s: Pick<LastSwitch, "at">, nowMs: number, timeZone?: string): string {
  const at = resetClock(s.at, nowMs, timeZone);
  return at === null ? "Last switch, time not reported" : `Last switch at ${at}`;
}

/**
 * The two account names, as the server masked them. FORGE-W10b: with no name
 * at all, the answer is `null`, and the row shows the state only.
 */
export function switchAccountWords(s: Pick<LastSwitch, "from" | "to">): string | null {
  if (s.from === null && s.to === null) return null;
  const none = "an account not reported";
  return `From ${s.from ?? none} to ${s.to ?? none}`;
}

/** The words of the test call. */
export function switchTestWords(test: SwitchTest | null): string {
  if (test === "passed") return "Test call passed";
  if (test === "failed") return "Test call failed";
  if (test === "not_run") return "Test call not run";
  return "Test result unknown";
}

/**
 * The badge of the switch. A failed switch can hold a passed test call, so the
 * state decides the words. The success tone needs both to pass.
 */
export function switchStateBadge(s: Pick<LastSwitch, "state" | "test">): {
  text: string;
  tone: "success" | "destructive" | "neutral";
} {
  if (s.state === "failed") return { text: "Switch failed", tone: "destructive" };
  if (s.state === "passed") return { text: "Switch passed", tone: s.test === "passed" ? "success" : "neutral" };
  return { text: "Switch state unknown", tone: "neutral" };
}

/* ── The Claude limit (LIMIT-1c) ─────────────────────────────────────────── */

export const LIMIT_REACHED_TEXT = "Claude limit reached";
export const CREDITS_OUT_TEXT = "API credits out";
/** FLEET-3 (task 5083): a sign-in of the machine is gone. It has no reset time. */
export const NEEDS_SIGN_IN_TEXT = "Needs a sign-in";

/** The word of each sign-in. The product name comes from the brand layer. */
const signInName = (word: LimitSignIn): string => (word === "claude" ? "Claude" : productName());

/**
 * "09:30": the reset time on the clock of the viewer. A reset of another day
 * names the day too ("3 Dec 09:30"), so a weekly limit never reads as today.
 * *timeZone* is for a test. The page leaves it out.
 */
export function resetClock(iso: string | null, nowMs: number, timeZone?: string): string | null {
  const at = Date.parse(iso ?? "");
  if (Number.isNaN(at)) return null;
  const clock = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone }).format(at);
  const day = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone });
  return day.format(at) === day.format(nowMs) ? clock : `${day.format(at)} ${clock}`;
}

/**
 * FLEET-4 (task 5084). The words of the chip on a task card and on the task
 * page: what the person must wait for or do. The time is on the viewer's own
 * clock, by `resetClock`. A subscription limit with no known reset keeps
 * `PAUSED_LIMIT_TEXT`.
 */
export function pausedTaskText(
  limit: PausedLimit,
  resetsAt?: string | null,
  nowMs: number = Date.now(),
  timeZone?: string,
): string {
  if (limit === "credits_out") return "Needs credits";
  if (limit === "signed_out") return NEEDS_SIGN_IN_TEXT;
  const resets = resetClock(resetsAt ?? null, nowMs, timeZone);
  return resets === null ? PAUSED_LIMIT_TEXT : `Resumes at ${resets}`;
}

/** The words of the badge of one limit. */
export function limitWords(limit: Pick<MachineLimit, "kind" | "resets_at">, nowMs: number, timeZone?: string): string {
  if (limit.kind === "api_credits") return CREDITS_OUT_TEXT;
  if (limit.kind === "signed_out") return NEEDS_SIGN_IN_TEXT;
  const resets = resetClock(limit.resets_at, nowMs, timeZone);
  return resets === null ? LIMIT_REACHED_TEXT : `${LIMIT_REACHED_TEXT}, resets ${resets}`;
}

/** The words and the account, for a screen reader and a tip. */
export function limitSpoken(limit: Pick<MachineLimit, "kind" | "resets_at" | "account_masked" | "sign_in">, nowMs: number): string {
  let words = limitWords(limit, nowMs);
  // FLEET-3: name each sign-in that is gone.
  const signIns = limit.kind === "signed_out" ? (limit.sign_in ?? []) : [];
  if (signIns.length > 0) words = `${words}: ${signIns.map((w) => signInName(w)).join(" and ")}`;
  return limit.account_masked ? `${words}, account ${limit.account_masked}` : words;
}

/** The later of two reset times. One unknown time makes the answer unknown. */
function laterReset(a: string | null, b: string | null): string | null {
  if (a === null || b === null) return null;
  return Date.parse(a) >= Date.parse(b) ? a : b;
}

/**
 * The limits of a machine node of the map: those of each record that holds a
 * session of the node, by THE match (`sessionsOfMachine`). One badge for each
 * kind, so a node holds at most three. Two accounts share the badge of a kind,
 * which then names both and the later reset time.
 */
export function limitsOfSessions(
  machines: readonly AgentMachine[],
  sessions: readonly Pick<LensSession, "person" | "host">[],
): MachineLimit[] {
  const found = machines.filter((m) => m.limits?.length && sessionsOfMachine(sessions, m).length > 0).flatMap((m) => m.limits ?? []);
  return LIMIT_KINDS.flatMap((kind): MachineLimit[] => {
    const own = found.filter((l) => l.kind === kind);
    if (own.length === 0) return [];
    const accounts = [...new Set(own.flatMap((l) => (l.account_masked ? [l.account_masked] : [])))].sort();
    return [
      {
        ...own[0],
        resets_at: own.map((l) => l.resets_at).reduce(laterReset),
        account_masked: accounts.length > 0 ? accounts.join(", ") : null,
        lanes: [...new Set(own.flatMap((l) => l.lanes))],
        ...(kind === "signed_out" ? { sign_in: SIGN_INS.filter((w) => own.some((l) => l.sign_in?.includes(w))) } : {}),
      },
    ];
  });
}

/** The classes of a tone. "ok" has no accent: the bar uses the primary fill. */
export function toneAccent(tone: MachineTone): StatusAccent | null {
  if (tone === "critical") return accentForHue("red");
  if (tone === "warning") return accentForHue("amber");
  return null;
}

/* ── MCAP-2 (task 4398): the hover card of the host chip ─────────────────── */

/**
 * MCAP-2. The machine record of one session: the record of the same member
 * with the same label, by THE match (`sessionsOfMachine`, B6). `null` when no
 * record matches, as for "Machine not named".
 */
export function machineOfSession(
  machines: readonly AgentMachine[] | null | undefined,
  session: Pick<LensSession, "person" | "host">,
): AgentMachine | null {
  return machines?.find((m) => sessionsOfMachine([session], m).length > 0) ?? null;
}

/** MCAP-2. The words of the limit that binds "room for N". Offline and "not reported" add none. */
const ROOM_LIMIT_WORDS: Partial<Record<RoomLimit, string>> = {
  ram: "limited by RAM",
  cpu: "limited by CPU",
  disk: "limited by disk",
  quota: "limited by quota",
};

/** MCAP-2. "Room for 2 more agents (limited by RAM)", or "Not reported". The server decides N and the limit (MCAP-4). */
export function roomRowWords(m: Pick<AgentMachine, "room_for" | "room_limit">): string {
  if (m.room_for === null || m.room_for === undefined) return MACHINE_NOT_REPORTED;
  const base = `Room for ${m.room_for} more ${m.room_for === 1 ? "agent" : "agents"}`;
  const limit = m.room_limit ? ROOM_LIMIT_WORDS[m.room_limit] : undefined;
  return limit ? `${base} (${limit})` : base;
}

const pct = (v: number): string => `${Math.round(v)}%`;
const gb = (mb: number): string => `${(mb / 1024).toFixed(1)} GB`;

/** MCAP-2. "34%, peak 71% in 15 min". */
function cpuWords(m: AgentMachine): string {
  const now = m.cpu_pct;
  if (now === null || now === undefined) return MACHINE_NOT_REPORTED;
  const peak = m.cpu_pct_peak_15m;
  return peak === null || peak === undefined ? pct(now) : `${pct(now)}, peak ${pct(peak)} in 15 min`;
}

/** MCAP-2. "9.8 GB of 16.0 GB (61%)". */
function ramWords(m: AgentMachine): string {
  const used = ramUsedPct(m);
  const total = m.mem_total_mb;
  if (used === null || total === null || total === undefined || m.mem_free_mb === null) return MACHINE_NOT_REPORTED;
  return `${gb(total - m.mem_free_mb)} of ${gb(total)} (${pct(used)})`;
}

/** MCAP-2. The quota row: the words of the panel's quota chip, else "Not reported". */
function quotaWords(state: QuotaState | null): string {
  return state === null || state === "unknown" ? MACHINE_NOT_REPORTED : quotaChip(state).text;
}

/** MCAP-2. "1 min ago", or "Offline for 12 min". */
export function lastReportWords(m: Pick<AgentMachine, "reported_at" | "offline">, nowMs: number): string {
  const age = reportAgeS(m, nowMs);
  if (m.offline) return age === null ? "Offline" : `Offline for ${ageWords(age)}`;
  return age === null ? MACHINE_NOT_REPORTED : `${ageWords(age)} ago`;
}

/** MCAP-2. One row of the hover card and of the dock's Health line. */
export interface MachineRow {
  term: string;
  value: string;
}

/** MCAP-2. The terms of the rows, in order. */
export const MACHINE_ROW_TERMS = ["CPU", "RAM", "Disk busy", "Quota", "Agents", "Last report", "Room"] as const;

/**
 * MCAP-2 (§3.12.19 MCAP-2 rule 2). The rows of the hover card, in order. A
 * field that the machine does not send reads "Not reported", never zero.
 */
export function machineRows(m: AgentMachine, nowMs: number): MachineRow[] {
  const disk = m.disk_busy_pct;
  return [
    { term: "CPU", value: cpuWords(m) },
    { term: "RAM", value: ramWords(m) },
    { term: "Disk busy", value: disk === null || disk === undefined ? MACHINE_NOT_REPORTED : pct(disk) },
    { term: "Quota", value: quotaWords(m.quota_state) },
    { term: "Agents", value: m.sessions === null || m.sessions < 0 ? MACHINE_NOT_REPORTED : String(m.sessions) },
    { term: "Last report", value: lastReportWords(m, nowMs) },
    { term: "Room", value: roomRowWords(m) },
  ];
}
