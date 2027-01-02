// ── The AI agents view, as pure decisions (WS-55 EA-4b, D-EA-9) ────────────
//
// Spec: `project-docs/specs/external_agent_access.md` §5.4, §15 EA-4b and
// §17.1. `components/AgentsView.tsx` only draws what this module decides, so
// `agents.test.ts` runs every rule in the node-env vitest.
//
// Four BFF routes, each a relay of one gateway route:
//
//     GET    /api/agent-access/connections            the member's own
//     DELETE /api/agent-access/connections/<id>       revoke one of them
//     GET    /api/integrations/agent-connections      every one of the org
//     DELETE /api/integrations/agent-connections/<id> revoke any of them
//
// CLD-3b adds two for the member's Claude cloud place, at the end of the file.
//
// The two org routes need `feature:integrations` and `integrations:manage`.
// The gateway checks that. The page only hides what the member cannot use.

import { SCOPE_COPY } from "@/app/connect/authorize/consent";
import { claudeServerName, mcpServerName, mcpUrl, productName } from "@/lib/brand";
import { aProduct } from "@/lib/brandArticle";

/** The one address of the MCP server (spec §5.5). */
// AROH-3e (task 4808): the address comes from the brand's MCP host. A brand
// with no MCP host gets a placeholder. A member of one brand must never
// connect an agent to the server of another brand.
export const MCP_URL = mcpUrl() || "https://<your-mcp-address>/mcp";

/** The server name in the config of a client: the brand key ("metorite"). */
export const MCP_SERVER_NAME = mcpServerName();

/** The sentence under the command (task 5120). `.mcp.json` holds no token. */
export const CLAUDE_CODE_NOTE =
  "The command writes .mcp.json in your repo. It holds only the server name and address, and no token, so it is safe to commit.";

/** The optional step for a member who connected another organization before. */
export const CLAUDE_CODE_OPTIONAL =
  "Optional: if you already connected another organization, turn its server off for this project in /mcp.";

/**
 * The Claude Code command, word for word (spec §17.1, task 5120). `--scope
 * project` writes `.mcp.json` in the repo. `org` is the slug of the member's
 * organization (`access.organization.slug`). The server name is
 * `<brand>-<org>`.
 */
export function claudeCodeCommand(org?: string | null): string {
  return `claude mcp add --scope project --transport http ${claudeServerName(org)} ${MCP_URL}`;
}

/** The cache keys of the two lists. `invalidate(AGENTS_KEY_PREFIX)` wakes both. */
export const AGENTS_KEY_PREFIX = "agents:";
export const MY_AGENTS_KEY = "agents:mine";
export const ORG_AGENTS_KEY = "agents:org";

// ── The clients (spec §17.1) ───────────────────────────────────────────────

export type ClientState = "tested" | "untested" | "unsupported";

export interface ClientStep {
  text: string;
  /** A command the member copies. */
  code?: string;
  /** One sentence under the command. */
  note?: string;
}

export interface AgentClient {
  id: string;
  label: string;
  state: ClientState;
  stateLabel: string;
  steps: ClientStep[];
}

/** The client tabs of the connect card. §17.1 of the spec is the table of record. */
export function agentClients(org?: string | null): AgentClient[] {
  return [
    {
      id: "claude-code",
      label: "Claude Code",
      state: "tested",
      stateLabel: "Tested with 2.1.296",
      steps: [
        { text: "In a terminal, run this command:", code: claudeCodeCommand(org), note: CLAUDE_CODE_NOTE },
        { text: `In Claude Code, run /mcp, choose ${claudeServerName(org)}, then Authenticate.` },
        { text: `Your browser opens ${aProduct()} page. Check what the agent asks for, then approve.` },
        { text: CLAUDE_CODE_OPTIONAL },
      ],
    },
    {
      id: "claude-ai",
      label: "claude.ai / Claude Desktop",
      state: "untested",
      stateLabel: "Not tested yet",
      steps: [
        { text: "Open Settings, then Connectors, then Add custom connector." },
        { text: "Paste the address above." },
        { text: `Approve on the ${productName()} page that opens.` },
      ],
    },
    {
      id: "vscode",
      label: "VS Code",
      state: "untested",
      stateLabel: "Not tested yet",
      steps: [
        { text: "Add an HTTP MCP server with the address above." },
        { text: `VS Code may ask for a sign-in method that ${productName()} does not offer yet.` },
      ],
    },
    {
      id: "cursor",
      label: "Cursor",
      state: "unsupported",
      stateLabel: "Not supported yet",
      steps: [{ text: `Cursor cannot connect to ${productName()} yet.` }],
    },
  ];
}

/** The client tabs with no org. The ids and the states do not depend on the org. */
export const AGENT_CLIENTS: AgentClient[] = agentClients();

/** What an agent can do and cannot do, as the card says it. */
export const AGENT_CAN = [
  "Read your projects and tasks",
  "Search your tasks",
  "Move a task to another status, done included, but never to cancelled",
  "Link pull requests, commits and branches to a task",
  "Delete a task that you can delete, while the delete switch below is on",
];

export const AGENT_CANNOT = [
  "Cancel a task",
  "See anything that you cannot see",
  "Act after you revoke it",
];

// ── One connection ─────────────────────────────────────────────────────────

/** One live connection, as the gateway gives it. No token, no hash, no client id. */
export interface AgentConnection {
  id: string;
  member_email: string;
  client_name: string;
  client_origin: string;
  scopes: string[];
  pinned_projects: string[];
  /** The left-out list of D-EA-12. Absent on a gateway from before EA-17a. */
  left_out_projects?: string[];
  include_personal: boolean;
  /** What the agent asked for at the connect. `null` before EA-17a (EA-17c-2). */
  requested_scopes?: string[] | null;
  /** The scopes that Change access may turn on (EA-17c-1, D-EA-13). */
  ceiling_scopes?: string[];
  created_at: string;
  last_used_at: string | null;
  expires_at: string;
  /** `box` for a box token (EA-19d). Absent or `oauth` for an OAuth connection. */
  credential?: "oauth" | "box" | string;
  /** The address of the newest box call. Box only. */
  last_seen_addr?: string | null;
  /** When that address changed. The new-address mark reads it. Box only. */
  addr_changed_at?: string | null;
  /**
   * EA-20e (spec §10.10): nobody used this sign-in, and it ends on this day.
   * `works` is false when the tool can no longer sign in with it. Absent for
   * each other sign-in, and while the org has no end of unused sign-ins.
   */
  unused_end?: { ends_at: string; works: boolean };
  /** FORGE-W3 (spec §11.4): where this sign-in starts a run. Absent on an old gateway. */
  place?: AgentPlace | null;
}

/** The place of one connection, as the server names it. A screen prints it and makes no name of its own. */
export interface AgentPlace {
  name: string;
  detail: string | null;
  starts: "now" | "when_open" | "offline" | string;
  starts_text: string;
  offer: boolean;
  order: number;
  /** CLD-1: sent only while the org has the grouped picker (§19.1). */
  group?: "computers" | "machines" | "cloud" | string;
  kind?: string;
  state?: string;
  price?: string | null;
  /** FORGE-8c: on a hidden row of a machine, the id of the row that stands for that machine (§11.4). */
  same_as?: string;
  /** FORGE-8f: on an own machine with a Foreman, the ids of the projects with a folder there. `[]` is "no folder yet". */
  projects?: string[];
  /** FORGE-8f: on an own machine with a Foreman, why no agent can start there. Absent when one can. */
  agent_left?: string;
  /** Task 7328: the computers that ran with this sign-in in the last 30 days. */
  computers?: AgentComputer[];
  /** Task 7328: the agent program of an editor sign-in. Absent for a box. */
  program?: string;
  /** FORGE-READY (§21.6): can an agent start here now? Absent while `FORGE_READY_ORGS` is off. */
  ready?: boolean;
  /** Only when `ready` is false: why not. The words are the server's (§21.2). */
  left?: PlaceLeft;
}

/** One computer of a sign-in, from its runs. A name is a claim of the agent: display data only. */
export interface AgentComputer {
  /** `null` for runs that named no computer. */
  name: string | null;
  last_used_at: string;
  /** The sessions that work there now. */
  sessions: number;
}

/** Why no agent can start at a place now, and the next step (`agent_place_ready.words`). */
export interface PlaceLeft {
  code: string;
  text: string;
  step: string | null;
}

/**
 * The headline: the VERIFIED host the client document came from, as the
 * consent page names it (spec §10.5). The scheme goes, a port stays.
 */
export function agentHost(
  row: Pick<AgentConnection, "client_origin"> & Partial<Pick<AgentConnection, "credential" | "client_name">>,
): string {
  // A box has no client document and no host. Its name is the box name that
  // the member chose (EA-19d), so the row is headed by it.
  if (row.credential === "box" && row.client_name?.trim()) return row.client_name.trim();
  const origin = (row.client_origin || "").trim();
  const host = origin.replace(/^[a-z][a-z0-9+.-]*:\/\//i, "").replace(/\/+$/, "");
  return host || "Unknown agent";
}

/**
 * The name the agent gives itself, shown second and only as a claim. `null`
 * when it says nothing the host does not already say: approve stores the
 * host as the name when the document gives none.
 */
export function agentClaim(
  row: Pick<AgentConnection, "client_name" | "client_origin"> & Partial<Pick<AgentConnection, "credential">>,
): string | null {
  if (row.credential === "box") return null;
  const name = (row.client_name || "").trim();
  if (!name) return null;
  const host = agentHost(row);
  if (name === host || name === row.client_origin) return null;
  return `It calls itself “${name}”`;
}

/** Each scope in plain words, in the words of the consent page. */
export function scopeWords(scopes: readonly string[]): string[] {
  return scopes.map((s) => SCOPE_COPY[s]?.label ?? s);
}

export function pinsText(pins: readonly string[]): string {
  if (pins.length === 0) return "Every project you can see";
  return pins.length === 1 ? "Pinned to 1 project" : `Pinned to ${pins.length} projects`;
}

export function personalText(include: boolean): string {
  return include ? "Included" : "Not included";
}

const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });

/** A day, as "14 Oct 2026". An empty or bad value is "Never". */
export function dayText(iso: string | null | undefined): string {
  if (!iso) return "Never";
  const t = Date.parse(iso);
  return Number.isNaN(t) ? "Never" : DAY.format(new Date(t));
}

/** The mark on a sign-in that nobody used and that ends soon, or `null` (EA-20e). */
export function unusedEnd(row: Pick<AgentConnection, "unused_end">): { label: string; hint: string } | null {
  const end = row.unused_end;
  if (!end) return null;
  return {
    label: `Ends on ${dayText(end.ends_at)}`,
    hint: end.works
      ? "Nobody used it lately. To keep it, open the tool before that day."
      : "It can no longer sign in, so it leaves this list. You need to do nothing.",
  };
}

/** The rows that still show: every row but those the member just revoked. */
export function shownRows(
  rows: readonly AgentConnection[] | null | undefined,
  gone: ReadonlySet<string>,
): AgentConnection[] {
  return (rows ?? []).filter((r) => !gone.has(r.id));
}

/** The words of the revoke dialog. They must be true (ConfirmDialog's rule). */
export function revokeCopy(row: AgentConnection, admin: boolean): { title: string; body: string } {
  const who = admin ? `${row.member_email}'s agent` : "The agent";
  return {
    // Task 7328: the member disconnects their own sign-in. An admin revokes.
    title: admin ? "Revoke this agent?" : "Disconnect this sign-in?",
    body:
      `${who} loses access at once. Its next call fails, and it cannot renew its sign-in. ` +
      "To use it again, connect it again.",
  };
}

// ── The four requests ──────────────────────────────────────────────────────

export class AgentsError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "AgentsError";
    this.status = status;
  }
}

/**
 * The member's list: the rows, whether Change access is on (EA-17c-2), and
 * whether one press starts an agent (FORGE-9a). An older gateway sends
 * neither, and that reads as off.
 */
export interface MyAgents {
  connections: AgentConnection[];
  changeAccess: boolean;
  quickStart: boolean;
  /**
   * CLD-3b. The cloud places of the member. Absent while the server sends no
   * `cloud_places` key (`FORGE_PLACES_ORGS` is off), and then no screen shows a
   * cloud place. The server sends `[]` also when its own read failed, so an
   * empty list never proves that the member has none.
   */
  cloudPlaces?: CloudPlaceRow[];
  /** READY-4: `FORGE_READY_ORGS` holds the organization. Absent while it does not. */
  readyMode?: true;
}

/** One cloud place, as the server names it (`metorite_forge.md` §19.1). It is no connection. */
export interface CloudPlaceRow {
  cloud_place_id: string;
  name: string;
  detail: string | null;
  kind: string;
  starts_text: string;
}

/** The rows of the `cloud_places` key, or `undefined` when the key is absent. */
export function cloudPlaceRows(value: unknown): CloudPlaceRow[] | undefined {
  if (!Array.isArray(value)) return undefined;
  return value.filter(
    (row): row is CloudPlaceRow =>
      typeof row?.cloud_place_id === "string" && typeof row?.name === "string" && typeof row?.kind === "string",
  );
}

async function readBody(res: Response): Promise<MyAgents | null> {
  // 404: the agent flag is off for this deployment. Not an error to show.
  if (res.status === 404) return null;
  if (!res.ok) throw new AgentsError(`The list did not load (${res.status}).`, res.status);
  const body = (await res.json().catch(() => ({}))) as {
    connections?: AgentConnection[];
    change_access?: unknown;
    quick_start?: unknown;
    cloud_places?: unknown;
    ready_mode?: unknown;
  };
  const cloudPlaces = cloudPlaceRows(body.cloud_places);
  return {
    connections: Array.isArray(body.connections) ? body.connections : [],
    changeAccess: body.change_access === true,
    quickStart: body.quick_start === true,
    ...(cloudPlaces ? { cloudPlaces } : {}),
    ...(body.ready_mode === true ? { readyMode: true as const } : {}),
  };
}

async function readList(res: Response): Promise<AgentConnection[] | null> {
  return (await readBody(res))?.connections ?? null;
}

/**
 * FORGE-READY (§21.6). The work that a start is for: some tasks, or the project
 * of a task that does not exist yet. A place is ready for each of them.
 */
export interface PlaceScope {
  taskIds?: readonly string[];
  projectId?: string;
}

/** The most tasks of one read: the cap of a bulk ask. The gateway refuses more. */
export const MAX_SCOPE_TASKS = 20;

/** The query of a read for *scope*, or "" with none. It is the key of a kept answer too. */
export function placeScopeQuery(scope?: PlaceScope): string {
  const tasks = (scope?.taskIds ?? []).slice(0, MAX_SCOPE_TASKS).map((id) => ["task_id", id]);
  const parts = tasks.length ? tasks : scope?.projectId ? [["project_id", scope.projectId]] : [];
  return parts.length ? `?${new URLSearchParams(parts)}` : "";
}

/** The 404 of a route that is off (`_require_enabled`). Each other 404 names what is not there. */
const ROUTE_OFF = "Not Found";

/**
 * The member's own agents and the Change access flag. `null` when agent connections are off.
 *
 * With a *scope*, a 404 can also mean that the member cannot see the task any
 * more. That is no empty list, so it throws. The words of the answer tell the two
 * apart, so there is no second read.
 */
export async function listMyAgents(scope?: PlaceScope): Promise<MyAgents | null> {
  const query = placeScopeQuery(scope);
  const res = await fetch(`/api/agent-access/connections${query}`, { cache: "no-store" });
  if (query && res.status === 404) {
    const detail = ((await res.json().catch(() => null)) as { detail?: unknown } | null)?.detail;
    if (typeof detail === "string" && detail !== ROUTE_OFF) {
      throw new AgentsError("The list did not load (404).", 404);
    }
    return null;
  }
  return readBody(res);
}

/** The member's own agents. `null` when agent connections are off. */
export async function listMine(): Promise<AgentConnection[] | null> {
  return (await listMyAgents())?.connections ?? null;
}

/** Every agent connection of the org. Needs `integrations:manage`. */
export async function listOrg(): Promise<AgentConnection[] | null> {
  return readList(await fetch("/api/integrations/agent-connections", { cache: "no-store" }));
}

/**
 * Revoke one connection. `"gone"` when the gateway no longer knows it (404):
 * somebody revoked it first, or it expired. The row goes either way.
 */
export async function revoke(id: string, admin: boolean): Promise<"revoked" | "gone"> {
  const base = admin ? "/api/integrations/agent-connections" : "/api/agent-access/connections";
  const res = await fetch(`${base}/${encodeURIComponent(id)}`, { method: "DELETE" });
  if (res.status === 204 || res.ok) return "revoked";
  if (res.status === 404) return "gone";
  throw new AgentsError(`The agent was not revoked (${res.status}).`, res.status);
}

// ── The delete switch (WS-55 EA-6h, EA3-51) ───────────────────────────────
//
//     GET /api/auth/me/agent-access   the member's switch
//     PUT /api/auth/me/agent-access   set it, body {delete_enabled}
//
// One switch, on by default (EA-6i, the owner, 2026-10-30). The gateway
// answers `delete_enabled: true` for a member who has not chosen, so the card
// draws it on. With it on, a connected agent may delete a task that the
// member can delete. The gateway checks it on each delete.

/** The cache key of the switch. It shares the prefix, so a revoke wakes it too. */
export const AGENT_ACCESS_KEY = "agents:access";

export interface AgentAccess {
  delete_enabled: boolean;
}

/** The words of the card. They must be true of what the gateway does. */
export const DELETE_SWITCH_COPY = {
  title: "Let my AI agents delete tasks",
  // Metorite cannot make an agent app ask first. The app's own prompt asks,
  // and an app that allows the tool with no prompt asks nothing. So the card
  // says "most", and promises only what the gateway enforces.
  body:
    "A delete cannot be undone. Most agent apps ask you before each one. " +
    "The agent must name the exact task and say which subtasks go. The other subtasks stay.",
  on: "Your agents can delete tasks that you can delete.",
  off: "Your agents cannot delete tasks.",
  /** The error state of the card (DESIGN_SYSTEM §9): what, and what next. */
  loadError: "This setting did not load.",
  loadHint: "Try again. If it still does not load, reload the page. Until it loads, the switch stays as it was.",
  retry: "Try again",
} as const;

/** The line under the switch, for its state. */
export function deleteSwitchHint(on: boolean): string {
  return on ? DELETE_SWITCH_COPY.on : DELETE_SWITCH_COPY.off;
}

async function readAccess(res: Response, failed: string): Promise<AgentAccess> {
  if (!res.ok) throw new AgentsError(`${failed} (${res.status}).`, res.status);
  const body = (await res.json().catch(() => ({}))) as { delete_enabled?: unknown };
  // A body with no boolean is an error, never "off": the card must not draw
  // a state that the gateway did not give.
  if (typeof body.delete_enabled !== "boolean") throw new AgentsError(`${failed}.`, res.status);
  return { delete_enabled: body.delete_enabled };
}

/** The member's switch. `null` when agent connections are off (404). */
export async function readAgentAccess(): Promise<AgentAccess | null> {
  const res = await fetch("/api/auth/me/agent-access", { cache: "no-store" });
  if (res.status === 404) return null;
  return readAccess(res, "The setting did not load");
}

/** Set the switch. Returns what the gateway stored. */
export async function saveAgentAccess(on: boolean): Promise<AgentAccess> {
  const res = await fetch("/api/auth/me/agent-access", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ delete_enabled: on }),
  });
  return readAccess(res, "The setting was not saved");
}

// ── The Claude cloud place (CLD-3b, `metorite_forge.md` §19.3) ────────────
//
//     POST   /api/agent-access/cloud-places        add it, body {kind}
//     DELETE /api/agent-access/cloud-places/<id>   remove it
//
// The record holds no secret. It only makes "Claude cloud" a choice of the
// place picker. Adding it twice gives the same record, so a press after a list
// that did not load is safe.

/** The one kind that a screen can add today. */
export const CLAUDE_CLOUD = "claude_cloud";

/** The words of the block. */
export const CLOUD_PLACE_COPY = {
  title: "Claude cloud",
  body: "Start a task in a session on claude.ai. It uses your own Claude plan, and you press send there.",
  setup: "First, connect your Claude account one time:",
  add: "Add Claude cloud",
  added: "Added. You can pick it when you start an agent on a task.",
  remove: "Remove",
  addFailed: "Claude cloud was not added. Try again.",
  removeFailed: "Claude cloud was not removed. Try again.",
} as const;

/** The hash of the block, for the "Add a place" link of the picker. */
export const CLOUD_PLACE_ANCHOR = "claude-cloud";

/** Add the Claude cloud place of the member. */
export async function addCloudPlace(): Promise<void> {
  const res = await fetch("/api/agent-access/cloud-places", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ kind: CLAUDE_CLOUD }),
  });
  if (!res.ok) throw new AgentsError(CLOUD_PLACE_COPY.addFailed, res.status);
}

/** Remove a cloud place. A 404 means that it is gone already, so it counts as removed. */
export async function removeCloudPlace(id: string): Promise<void> {
  const res = await fetch(`/api/agent-access/cloud-places/${encodeURIComponent(id)}`, { method: "DELETE" });
  if (!res.ok && res.status !== 404) throw new AgentsError(CLOUD_PLACE_COPY.removeFailed, res.status);
}
