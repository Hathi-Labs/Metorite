// ── Box tokens in Integrations, AI agents, as pure decisions ───────────────
//
// WS-55 EA-19d. Spec: `project-docs/specs/external_agent_access.md` §10.9
// (questions 3, 4 and 5) and §15. `components/BoxConnect.tsx` only draws what
// this module decides, so `box.test.ts` runs every rule in the node-env vitest.
//
// Four BFF routes (`app/api/agent-access/box-tokens/relay.ts`):
//
//     POST /api/agent-access/box-tokens/check            the one-time ticket
//     POST /api/agent-access/box-tokens                  mint, spends the ticket
//     POST /api/agent-access/box-tokens/<id>/rotate      rotate, spends a ticket
//     POST /api/agent-access/box-tokens/revoke-all       an admin revokes all
//
// ⚠️ The mint and the rotate answer the raw token ONCE. This module hands it
// to the caller and keeps no copy. It never goes in a URL, in storage, in a
// log or in a cached list. The caller holds it in dialog state and drops it
// when the dialog closes.
//
// The box flag `agent_box_tokens_enabled` ships off. With it off, check, mint
// and rotate answer 404. The flow turns that into `{ ok: false, off: true }`
// and never throws on it.

import { OFFLINE_ACCESS, READ_SCOPE, scopeRows, type ScopeRow } from "@/app/connect/authorize/consent";

import { type AgentConnection } from "./agents";
import { brand, mcpUrl, productName, type Brand } from "@/lib/brand";
import { MACHINE_HEALTH_WIN_DIR, machineHealthNames } from "@/lib/machineHealthNames";

/** The default and the largest lifetime of a box token, in days (§10.9 q. 4). */
export const BOX_DAYS_DEFAULT = 90;
export const BOX_DAYS_MAX = 365;
export const BOX_NAME_MAX = 100;

/** The line the page shows when the flag is off (the 404 of check or mint). */
export const BOX_OFF_MESSAGE = "Box tokens are not turned on for your organization.";

export const BOX_TOKEN_WARNING = "Copy the token now. It cannot be shown again.";
export const BOX_TOKEN_CARE = "Do not paste the token into a chat or a screenshot.";
/**
 * Step 4. On a box with no Claude Code the script asks to install it BEFORE it
 * asks for the token, and that answer is hidden too. A member who pastes the
 * token at the first question loses it, so the step says where to paste.
 */
export const BOX_PASTE_NOTE =
  "Nothing shows while you paste. On a box with no Claude Code, the script first asks to install it. " +
  "Type y there. Paste the token only at the second prompt.";
export const BOX_NAME_HINT = "This name is the machine name on the Agents map.";

// ── The steps for a fresh box (BOX-ON-0, task 4779) ────────────────────────

/** The path that serves the connect script (`app/connect-box.sh/route.ts`). */
export const BOX_SCRIPT_PATH = "/connect-box.sh";

/**
 * The MCP address that the connect script of brand `b` writes, or `null`.
 *
 * It reads the brand it gets, and not the build-wide `MCP_URL`. A brand with no
 * app host or no MCP host has no connect script. Do not guess an address: a
 * member of one brand must never connect an agent to the server of another.
 */
export function boxMcpUrl(b: Brand = brand()): string | null {
  return b.app_host ? mcpUrl(b) || null : null;
}

/**
 * The one command of a box, from the host of the BUILD brand. A rotation needs
 * `--replace`, because the box holds an entry already.
 *
 * ⚠️ IT HOLDS NO BOX NAME AND NO TOKEN. A member runs this text in a shell, and
 * a name is free text. `bash <(curl …)` and not a pipe: the input of the script
 * stays the terminal.
 */
export function boxConnectCommand(host: string, rotate: boolean = false): string {
  return `bash <(curl -fsSL https://${host}${BOX_SCRIPT_PATH})${rotate ? " --replace" : ""}`;
}

/** The command of this build, or `null` when the brand has no connect script. */
export function buildBoxCommand(rotate: boolean = false, b: Brand = brand()): string | null {
  return boxMcpUrl(b) ? boxConnectCommand(b.app_host, rotate) : null;
}

/** One command of a step, with the name that its copy button reads out. */
export interface BoxStepCommand {
  command: string;
  label: string;
}

/** One step of the connect list. The token is never part of a command. */
export interface BoxStep {
  id: "sign-in" | "tools" | "connect" | "paste" | "check";
  title: string;
  commands: readonly BoxStepCommand[];
  note?: string;
}

/** The five steps. `command` is `null` while the brand has no connect script. */
export function boxSteps(command: string | null, rotate: boolean = false): readonly BoxStep[] {
  return [
    {
      id: "sign-in",
      title: "Sign in to the box as the user who runs the agents.",
      commands: [{ command: "ssh you@your-box", label: "Copy the sign-in command" }],
      note: "Put your user name and the address of your box in place of the example.",
    },
    {
      id: "tools",
      title: "Install Claude Code if it is missing, and check Python 3.",
      commands: [
        { command: "curl -fsSL https://claude.ai/install.sh | bash", label: "Copy the install command" },
        { command: "python3 --version", label: "Copy the Python check" },
      ],
    },
    {
      id: "connect",
      title: "Run the connect command.",
      commands: command ? [{ command, label: "Copy the connect command" }] : [],
      note: !command
        ? `This ${productName()} address has no connect command yet. Ask your administrator.`
        : rotate
          ? "--replace puts the new token in place of the old one."
          : "Add --replace if this box signed in before.",
    },
    {
      id: "paste",
      title: "Paste the token at the hidden prompt.",
      commands: [],
      note: BOX_PASTE_NOTE,
    },
    {
      id: "check",
      title: "Check the result.",
      commands: [],
      note:
        "The script ends with Connected. The box shows on the Agents map under its name " +
        "when its first agent starts work.",
    },
  ];
}

export const WRITE_SCOPE = "projects:write";

/**
 * The scope switches of the dialog: the scopes that the consent copy lists
 * (`SCOPE_COPY`), without `offline_access`, because a box has no refresh token.
 */
export function boxScopeRows(): ScopeRow[] {
  return scopeRows([READ_SCOPE, WRITE_SCOPE, "context:read"]).filter((r) => r.scope !== OFFLINE_ACCESS);
}

/** The scopes a new dialog starts with (§10.9 q. 2). */
export const DEFAULT_BOX_SCOPES: readonly string[] = [READ_SCOPE, WRITE_SCOPE];

/**
 * Turn one scope on or off. Read is needed for the others, so turning it off
 * clears them, and turning another one on also turns read on. Same rule as
 * `toggleScope` of the consent page.
 */
export function toggleBoxScope(chosen: readonly string[], scope: string): string[] {
  const next = new Set(chosen);
  if (next.has(scope)) {
    next.delete(scope);
    if (scope === READ_SCOPE) next.clear();
  } else {
    next.add(scope);
    next.add(READ_SCOPE);
  }
  return boxScopeRows()
    .map((r) => r.scope)
    .filter((s) => next.has(s));
}

export interface BoxForm {
  name: string;
  scopes: readonly string[];
  days: number;
  includePersonal: boolean;
  /** MCAP-5a: a machine reporter token. It holds `box:runner` and no other scope. */
  runner: boolean;
  /** What the member had chosen before the runner switch went on. The switch off puts it back. */
  before: { scopes: readonly string[]; includePersonal: boolean };
  /** FORGE-8d-1: the projects of the token. Absent on the "Connect a box" form, which sends no such key. */
  pinnedProjects?: readonly string[];
}

export const EMPTY_BOX_FORM: BoxForm = {
  name: "",
  scopes: DEFAULT_BOX_SCOPES,
  days: BOX_DAYS_DEFAULT,
  includePersonal: false,
  runner: false,
  before: { scopes: DEFAULT_BOX_SCOPES, includePersonal: false },
};

// ── The machine reporter (MCAP-5a, task 5122) ──────────────────────────────

/** The one scope of a runner token. The gateway refuses it beside any other (422 `box_runner_alone`). */
export const RUNNER_SCOPE = "box:runner";
export const RUNNER_LABEL = "Machine reporter";
export const RUNNER_DETAIL = "This machine reports its health and its Claude limits to the Agents map.";
export const MACHINE_HISTORY_NOTE =
  "Your shell may keep this command in its history. Clear it after the run if other people use this account.";
export const RUNNER_ALONE_NOTE = "A runner token holds this one scope. The other choices are off.";

/**
 * Turn the machine reporter on or off. On: the scopes and the personal switch
 * clear, because a runner token stands alone. Off: the usual start returns.
 */
export function setRunner(form: BoxForm, on: boolean): BoxForm {
  if (on === form.runner) return form;
  return on
    ? {
        ...form,
        runner: true,
        scopes: [],
        includePersonal: false,
        before: { scopes: form.scopes, includePersonal: form.includePersonal },
      }
    : { ...form, runner: false, scopes: form.before.scopes, includePersonal: form.before.includePersonal };
}

/** The reporter needs the box-health flag of the org and an MCP address for the brand. */
export function runnerAvailable(flagOn: boolean, b: Brand = brand()): boolean {
  return flagOn && boxMcpUrl(b) !== null;
}

/**
 * Is the box-health flag on for this org? The proxy of the Agents map answers
 * 404 while `AGENT_BOX_HEALTH_ORGS` leaves the org out (`app/api/agent-machines`).
 * Only a good answer says "on". A 404, any other status and a network error
 * all say "off", so the switch never offers a token that the server refuses.
 */
export async function probeMachineReporter(fetcher: typeof fetch = fetch): Promise<boolean> {
  try {
    const res = await fetcher("/api/agent-machines", { cache: "no-store" });
    return res.ok;
  } catch {
    return false;
  }
}

/** The first thing wrong with a name, or `null`. The gateway checks it again. */
export function nameProblem(name: string): string | null {
  const n = name.trim();
  if (n.length === 0) return "Give the box a name.";
  if (n.length > BOX_NAME_MAX) return `Use ${BOX_NAME_MAX} characters or fewer.`;
  return null;
}

export function daysProblem(days: number): string | null {
  if (!Number.isInteger(days) || days < 1 || days > BOX_DAYS_MAX) {
    return `Choose from 1 to ${BOX_DAYS_MAX} days.`;
  }
  return null;
}

/** The first thing wrong with the form, or `null` when it can be sent. */
export function formProblem(form: BoxForm): string | null {
  return (
    nameProblem(form.name) ??
    daysProblem(form.days) ??
    (form.runner || form.scopes.includes(READ_SCOPE) ? null : "Choose a scope.")
  );
}

/** The body of the check and of the mint (without the ticket). */
export function boxBody(form: BoxForm) {
  return {
    name: form.name.trim(),
    // A runner token sends `box:runner` and nothing else, whatever the other state holds.
    scopes: form.runner ? [RUNNER_SCOPE] : [...form.scopes],
    days: form.days,
    include_personal: form.runner ? false : form.includePersonal,
    // A runner token reads no project, so it never holds a pin.
    ...(form.pinnedProjects && !form.runner ? { pinned_projects: [...form.pinnedProjects] } : {}),
  };
}

// ── The copy command of a machine reporter ─────────────────────────────────

/**
 * Where a box fetches `machine_health_report.py` and its timer files, below the
 * app host of the build brand.
 *
 * `app/machine-health/[name]/route.ts` serves it: five fixed names, baked from
 * `scripts/machine_health_report.py` and `scripts/machine_health/` at build
 * time (`lib/machineHealthNames.ts`). `proxy.ts` opens exactly those paths.
 * Fence: `lib/machineHealthFiles.test.ts`.
 */
export const MACHINE_HEALTH_SOURCE_PATH = "/machine-health";

export type MachineOs = "linux" | "macos" | "windows";
export const MACHINE_OS_LABELS: Record<MachineOs, string> = {
  linux: "Linux",
  macos: "macOS",
  windows: "Windows",
};
export const MACHINE_OS_ORDER: readonly MachineOs[] = ["linux", "macos", "windows"];

/** A box token is `token_urlsafe` text. Anything else never goes into a shell line. */
const RUNNER_TOKEN_RE = /^[A-Za-z0-9._~-]{16,200}$/;

/**
 * The label of the machine for the env file: the box name with each character
 * outside letters, digits, space, dot, dash and underscore dropped. A name is
 * free text and the command is shell text, so no quote or `$` may pass.
 */
export function machineLabel(name: string): string {
  const clean = name.replace(/[^A-Za-z0-9 ._-]/g, "").replace(/\s+/g, " ").trim().slice(0, 64);
  return clean || "this-machine";
}

export interface MachineCommandInput {
  /** The MCP address of the brand (`boxMcpUrl`). */
  mcpUrl: string;
  /** The raw runner token. It goes into the env file, and into no argument. */
  token: string;
  /** The box name, cleaned by `machineLabel`. */
  label: string;
  /** The folder that serves the script and the unit files, with no end slash. */
  sourceBase: string;
}

/**
 * One command for one OS, or `null` when the token or the address would not be
 * safe in a shell line. The token sits in a quoted here-document, so it is in
 * no process argument. The env file is made under umask 077 (Windows: an ACL
 * for the user alone) BEFORE the token is written to it. Each step follows the
 * install notes in `scripts/machine_health/`.
 */
export function machineHealthCommand(
  os: MachineOs,
  input: MachineCommandInput,
  b: Brand,
): string | null {
  const { mcpUrl, token, sourceBase } = input;
  // ONE branch on the brand: every name the member sees comes from here.
  const n = machineHealthNames(b.key, b.product_name);
  const sed = n.rewrite ? ` | sed '${n.rewrite}'` : "";
  const label = machineLabel(input.label);
  if (!RUNNER_TOKEN_RE.test(token)) return null;
  if (!/^https:\/\/[A-Za-z0-9.\-:]+(\/[A-Za-z0-9._~\-/]*)?$/.test(mcpUrl)) return null;
  if (!/^https:\/\/[A-Za-z0-9.\-:]+(\/[A-Za-z0-9._~\-/]*)?$/.test(sourceBase)) return null;
  const env = [
    "METORITE_MCP_URL=" + mcpUrl,
    "METORITE_BOX_TOKEN=" + token,
    "MACHINE_LABEL=" + label,
  ];
  if (os === "windows") {
    return [
      `$d="$env:APPDATA\\${MACHINE_HEALTH_WIN_DIR}"; $l="$env:LOCALAPPDATA\\${n.winLibDir}"`,
      "New-Item -ItemType Directory -Force $d,$l | Out-Null",
      'icacls $d /inheritance:r /grant:r "${env:USERDOMAIN}\\${env:USERNAME}:(OI)(CI)F" | Out-Null',
      `[IO.File]::WriteAllText("$d\\machine-health.env", (${env.map((l) => `'${l}'`).join(",")}) -join "\`n", (New-Object Text.UTF8Encoding $false))`,
      "$env:PIP_USER=1; py -3 -m pip install psutil",
      `Invoke-WebRequest ${sourceBase}/machine_health_report.py -OutFile "$l\\machine_health_report.py"`,
      `$x=(Invoke-WebRequest ${sourceBase}/metorite-machine-health.xml).Content${n.winRewrite}.Replace('METORITE_CURRENT_USER',"$env:USERDOMAIN\\$env:USERNAME")`,
      `Register-ScheduledTask -TaskName "${n.winTask}" -Xml $x -Force`,
      'py -3 "$l\\machine_health_report.py"',
    ].join("\n");
  }
  const lines = [
    "(",
    "set -e; umask 077",
    `e="$HOME/.config/metorite"; b="$HOME/${n.libDir}"`,
    'mkdir -p "$e" "$b"',
    // The token goes into the shell history of this user, as into the mode-600
    // env file. Its scope is box:runner only, so it reads no project.
    `cat > "$e/machine-health.env" <<'${n.heredoc}'`,
    ...env,
    n.heredoc,
    `curl -fsSL ${sourceBase}/machine_health_report.py -o "$b/machine_health_report.py"`,
  ];
  if (os === "linux") {
    lines.push(
      'u="$HOME/.config/systemd/user"; mkdir -p "$u"',
      `curl -fsSL ${sourceBase}/metorite-machine-health.service${sed ? `${sed} >` : " -o"} "$u/${n.unit}.service"`,
      `curl -fsSL ${sourceBase}/metorite-machine-health.timer${sed ? `${sed} >` : " -o"} "$u/${n.unit}.timer"`,
      "systemctl --user daemon-reload",
      'loginctl enable-linger "$USER" 2>/dev/null || echo "Run: sudo loginctl enable-linger $USER, so the reporter runs after you log out."',
      `systemctl --user enable --now ${n.unit}.timer`,
      'python3 "$b/machine_health_report.py"',
    );
  } else {
    lines.push(
      "PIP_USER=1 /usr/bin/python3 -m pip install psutil",
      `mkdir -p "$HOME/${n.macLogs}" "$HOME/Library/LaunchAgents"`,
      `curl -fsSL ${sourceBase}/com.metorite.machine-health.plist${sed} | sed "s#METORITE_HOME#$HOME#g" > "$HOME/Library/LaunchAgents/${n.plist}.plist"`,
      `launchctl unload "$HOME/Library/LaunchAgents/${n.plist}.plist" 2>/dev/null || true`,
      `launchctl load "$HOME/Library/LaunchAgents/${n.plist}.plist"`,
      '/usr/bin/python3 "$b/machine_health_report.py"',
    );
  }
  lines.push(")");
  return lines.join("\n");
}

/** The three commands of one new runner token, or `null` when this brand has no MCP address. */
export function buildMachineCommands(
  token: string,
  name: string,
  b: Brand = brand(),
): Record<MachineOs, string | null> | null {
  const mcp = boxMcpUrl(b);
  if (!mcp) return null;
  const input = { mcpUrl: mcp, token, label: name, sourceBase: `https://${b.app_host}${MACHINE_HEALTH_SOURCE_PATH}` };
  return {
    linux: machineHealthCommand("linux", input, b),
    macos: machineHealthCommand("macos", input, b),
    windows: machineHealthCommand("windows", input, b),
  };
}

// ── One row ────────────────────────────────────────────────────────────────

export const DAY_MS = 86_400_000;
export const AMBER_DAYS = 14;
export const RED_DAYS = 3;
export const NEW_ADDRESS_MS = DAY_MS;

export function isBox(row: Pick<AgentConnection, "credential">): boolean {
  return row.credential === "box";
}

/**
 * The label of the last use, in plain words (task 7328). An editor sign-in is
 * stamped when it renews its access, about once an hour while it works.
 */
export function lastUsedLabel(): string {
  return "Last used";
}

export type ExpiryColor = "amber" | "red" | null;

export interface ExpiryView {
  /** A `statusAccent` colour name, or `null` for the quiet default. */
  color: ExpiryColor;
  text: string;
}

/** "Expires in N days": amber from 14 days out, red from 3 days out (§10.9 q. 4). */
export function expiryView(expiresAt: string | null | undefined, now: number = Date.now()): ExpiryView {
  const t = expiresAt ? Date.parse(expiresAt) : NaN;
  if (Number.isNaN(t)) return { color: null, text: "" };
  const ms = t - now;
  if (ms <= 0) return { color: "red", text: "Expired" };
  const days = Math.ceil(ms / DAY_MS);
  const text = days === 1 ? "Expires in 1 day" : `Expires in ${days} days`;
  if (days <= RED_DAYS) return { color: "red", text };
  if (days <= AMBER_DAYS) return { color: "amber", text };
  return { color: null, text };
}

export const NEW_ADDRESS_HINT = 'Use "Rotate now" or Revoke if this was not your box';
export const NEW_ADDRESS_HINT_OTHER = "Revoke this connection if the address is not expected.";

/** The new-address mark: the last seen address, when it changed in the last 24 hours. */
export function newAddress(
  row: Pick<AgentConnection, "credential" | "last_seen_addr" | "addr_changed_at">,
  now: number = Date.now(),
  own: boolean = true,
): { addr: string; hint: string } | null {
  if (!isBox(row) || !row.addr_changed_at) return null;
  const t = Date.parse(row.addr_changed_at);
  if (Number.isNaN(t) || now - t > NEW_ADDRESS_MS || t - now > 60_000) return null;
  return { addr: row.last_seen_addr || "unknown address", hint: own ? NEW_ADDRESS_HINT : NEW_ADDRESS_HINT_OTHER };
}

export const ROTATE_TIP = "Make a new token. The old token works for 24 more hours.";
export const ROTATE_NOW_TIP = "Make a new token. The old token stops at once.";

/** An admin sees "Revoke all box tokens" when the org list holds a box. A member never does. */
export function showRevokeAll(canManageOrg: boolean, rows: readonly AgentConnection[] | null | undefined): boolean {
  return canManageOrg && (rows ?? []).some(isBox);
}

export function revokeAllCopy(): { title: string; body: string } {
  return {
    title: "Revoke all box tokens?",
    body:
      "Every box token of your organization stops at once. Each box must get a new token. " +
      "Other agent connections stay.",
  };
}

// ── The requests ───────────────────────────────────────────────────────────

/** What a mint or a rotate answers. The `token` is shown once and never kept. */
export interface IssuedBoxToken {
  token: string;
  connection_id: string;
  name: string;
  scopes: string[];
  expires_at: string;
}

export type BoxResult<T> = { ok: true; value: T } | { ok: false; off: boolean; message: string };

const FAILED = "The token was not made. Try again.";

/** Which act asked. A 404 means "flag off" for a mint only. */
export type BoxOp = "mint" | "rotate" | "revoke";

export const BOX_UNREACHABLE = `${productName()} could not reach its server. Nothing changed. Try again in a minute.`;
export const BOX_SIGNED_OUT = "Your session ended. Sign in again, then retry.";
export const BOX_GONE = "This connection no longer exists. Refresh the list.";
export const BOX_CROSS_SITE = "The request was refused as unsafe. Reload the page, then retry.";

/** The BFF's own codes (`box-tokens/relay.ts`), in words that say what to do. */
const BFF_CODES: Record<string, string> = {
  unavailable: BOX_UNREACHABLE,
  bad_gateway: BOX_UNREACHABLE,
  unauthenticated: BOX_SIGNED_OUT,
  cross_site: BOX_CROSS_SITE,
  length_required: BOX_CROSS_SITE,
  bad_body: BOX_CROSS_SITE,
  too_large: BOX_CROSS_SITE,
};

async function readJson(res: Response): Promise<Record<string, unknown>> {
  const body = (await res.json().catch(() => ({}))) as unknown;
  return body && typeof body === "object" ? (body as Record<string, unknown>) : {};
}

/** The words of a refusal: the gateway's own description, else a plain line. */
function refusal(
  res: Response,
  body: Record<string, unknown>,
  op: BoxOp,
): { ok: false; off: boolean; message: string } {
  if (res.status === 404) {
    // Only the mint (check or mint) reads a 404 as "flag off". A rotate or a
    // revoke that gets 404 names a row that is gone, as in another tab.
    return op === "mint"
      ? { ok: false, off: true, message: BOX_OFF_MESSAGE }
      : { ok: false, off: false, message: BOX_GONE };
  }
  const detail = body.detail;
  const inner = detail && typeof detail === "object" ? (detail as Record<string, unknown>) : body;
  const described = inner.error_description;
  if (typeof described === "string" && described) return { ok: false, off: false, message: described };
  const code = typeof inner.error === "string" ? inner.error : "";
  const known = BFF_CODES[code];
  if (known) return { ok: false, off: false, message: known };
  if (res.status === 401) return { ok: false, off: false, message: BOX_SIGNED_OUT };
  if (res.status === 502 || res.status === 503 || res.status === 504) {
    return { ok: false, off: false, message: BOX_UNREACHABLE };
  }
  const fallback = op === "revoke" ? "The box tokens were not revoked. Try again." : FAILED;
  return { ok: false, off: false, message: `${fallback} (${res.status})` };
}

async function post(path: string, body: unknown): Promise<{ res: Response; json: Record<string, unknown> }> {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    cache: "no-store",
  });
  return { res, json: await readJson(res) };
}

function isIssued(v: Record<string, unknown>): v is Record<string, unknown> & IssuedBoxToken {
  return typeof v.token === "string" && v.token.length > 0 && typeof v.connection_id === "string";
}

/**
 * Is the box flag on? An empty check answers 404 with the flag off (the gateway
 * dependency runs before the body) and 422 with it on, and it makes no ticket.
 * Only a 404 says "off". Any other answer, and a network error, say "on", so a
 * fault never hides the button.
 */
export async function probeBoxTokens(): Promise<boolean> {
  const status = await boxProbeStatus();
  return status !== 404;
}

/**
 * The same probe for a caller that must be SURE (FORGE-8d-1). Only the 422 says
 * "on": the gateway read the empty body, so the flag let the request in. Any
 * other answer, and a network error, are not known, and read as off.
 */
export async function boxTokensSurelyOn(): Promise<boolean> {
  return (await boxProbeStatus()) === 422;
}

/** The status of the empty check, or `null` with no answer. */
async function boxProbeStatus(): Promise<number | null> {
  try {
    return (await post("/api/agent-access/box-tokens/check", {})).res.status;
  } catch {
    return null;
  }
}

/** The outcome of one mint, with what the caller needs to undo it (FORGE-8d-1). */
export interface MintOutcome {
  result: BoxResult<IssuedBoxToken>;
  /**
   * True when the mint was sent and its answer proves nothing: no answer, a
   * 5xx, or a good status with a body that we cannot read. The gateway may hold
   * a new row then. A refusal (4xx) writes nothing, and so does a failed check.
   */
  lost: boolean;
  /** The status of the last answer, or `null` with no answer. */
  status: number | null;
  /** The code of a refusal of the gateway, such as `project_not_seen`. */
  code: string | null;
  /**
   * The time of the server just before the mint, from the `Date` header of the
   * check, or `null`. Never the clock of this device.
   */
  checkedAt: number | null;
}

function serverTime(res: Response): number | null {
  const at = Date.parse(res.headers.get("date") ?? "");
  return Number.isNaN(at) ? null : at;
}

function codeOf(json: Record<string, unknown>): string | null {
  const error = (json.detail as Record<string, unknown> | undefined)?.error;
  return typeof error === "string" ? error : null;
}

/** Check, then mint with the ticket, and say if a row can be there with no token shown. */
export async function mintBoxTokenOutcome(form: BoxForm): Promise<MintOutcome> {
  const body = boxBody(form);
  let sent = false;
  let checkedAt: number | null = null;
  try {
    const check = await post("/api/agent-access/box-tokens/check", body);
    checkedAt = serverTime(check.res);
    if (!check.res.ok) {
      return { result: refusal(check.res, check.json, "mint"), lost: false, status: check.res.status, code: codeOf(check.json), checkedAt };
    }
    if (typeof check.json.ticket !== "string") {
      return { result: { ok: false, off: false, message: FAILED }, lost: false, status: check.res.status, code: null, checkedAt };
    }
    sent = true;
    const mint = await post("/api/agent-access/box-tokens", { ...body, ticket: check.json.ticket });
    if (!mint.res.ok) {
      const refused = mint.res.status >= 400 && mint.res.status < 500;
      return { result: refusal(mint.res, mint.json, "mint"), lost: !refused, status: mint.res.status, code: codeOf(mint.json), checkedAt };
    }
    if (!isIssued(mint.json)) {
      return { result: { ok: false, off: false, message: FAILED }, lost: true, status: mint.res.status, code: null, checkedAt };
    }
    return { result: { ok: true, value: mint.json }, lost: false, status: mint.res.status, code: null, checkedAt };
  } catch {
    return { result: { ok: false, off: false, message: BOX_UNREACHABLE }, lost: sent, status: null, code: null, checkedAt };
  }
}

/** Check, then mint with the ticket. */
export async function mintBoxToken(form: BoxForm): Promise<BoxResult<IssuedBoxToken>> {
  return (await mintBoxTokenOutcome(form)).result;
}

/** The outcome of one rotation. `lost`: the token of the machine may have changed, and nobody saw the new one. */
export type RotateOutcome = Pick<MintOutcome, "result" | "lost" | "status">;

/**
 * Check, then rotate with the ticket, and say if the answer was lost
 * (FORGE-8d-3, P10). `now` kills the old token at once.
 *
 * ⚠️ NEVER SEND IT AGAIN BY ITSELF. `rotate_box_token` first revokes each token
 * except the newest live one. After a lost answer the newest one is the token
 * that nobody saw, so a second rotation kills the token that the machine uses.
 */
export async function rotateBoxTokenOutcome(
  connectionId: string,
  opts: { days?: number; now: boolean },
): Promise<RotateOutcome> {
  const days = opts.days ?? BOX_DAYS_DEFAULT;
  const base = { days, now: opts.now };
  let sent = false;
  try {
    const check = await post("/api/agent-access/box-tokens/check", { ...base, connection_id: connectionId });
    const status = check.res.status;
    if (!check.res.ok) return { result: refusal(check.res, check.json, "rotate"), lost: false, status };
    if (typeof check.json.ticket !== "string") {
      return { result: { ok: false, off: false, message: FAILED }, lost: false, status };
    }
    sent = true;
    const rotate = await post(`/api/agent-access/box-tokens/${encodeURIComponent(connectionId)}/rotate`, {
      ...base,
      ticket: check.json.ticket,
    });
    if (!rotate.res.ok) {
      const refused = rotate.res.status >= 400 && rotate.res.status < 500;
      return { result: refusal(rotate.res, rotate.json, "rotate"), lost: !refused, status: rotate.res.status };
    }
    if (!isIssued(rotate.json)) {
      return { result: { ok: false, off: false, message: FAILED }, lost: true, status: rotate.res.status };
    }
    return { result: { ok: true, value: rotate.json }, lost: false, status: rotate.res.status };
  } catch {
    return { result: { ok: false, off: false, message: BOX_UNREACHABLE }, lost: sent, status: null };
  }
}

/** Check, then rotate with the ticket. `now` kills the old token at once. */
export async function rotateBoxToken(
  connectionId: string,
  opts: { days?: number; now: boolean },
): Promise<BoxResult<IssuedBoxToken>> {
  return (await rotateBoxTokenOutcome(connectionId, opts)).result;
}

/** An admin revokes every box token. Stays live with the flag off. Gives the count. */
export async function revokeAllBoxTokens(): Promise<BoxResult<number>> {
  try {
    const { res, json } = await post("/api/agent-access/box-tokens/revoke-all", {});
    if (!res.ok) return refusal(res, json, "revoke");
    return { ok: true, value: typeof json.revoked === "number" ? json.revoked : 0 };
  } catch {
    return { ok: false, off: false, message: BOX_UNREACHABLE };
  }
}

/** "3 box tokens revoked", "1 box token revoked", "No box tokens to revoke". */
export function revokedText(count: number): string {
  if (count === 0) return "No box tokens to revoke";
  return count === 1 ? "1 box token revoked" : `${count} box tokens revoked`;
}
