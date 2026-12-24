// ── The /integrations client ──────────────────────────────────────────────
//
// Every request goes through the BFF at /api/integrations/*. Errors keep their
// status and the server's own message, because the MCP guard explains its
// refusals (a private address, a non-https URL) and the form shows them.

import {
  parseBooksStatus,
  parseSalesforceStatus,
  pickErrorText,
  salesforceErrorText,
  startErrorText,
  type BooksStatus,
  type SalesforceForm,
  type SalesforceStatus,
} from "./apiConnect";
import {
  GRANT_CHANGED_CODE,
  GRANT_REFUSED,
  isGrantRefusal,
  parseMcpOAuthClient,
  refusalText,
  startErrorMessage,
  type Connection,
  type McpOAuthClient,
  type McpSwitches,
  type OwnClientBody,
} from "./connections";
import {
  LOAD_FAILED,
  SAVE_FAILED,
  parseAccessItem,
  parseAccessList,
  type AccessGroup,
  type AccessItem,
  type AccessList,
  type AccessPerson,
  type RuleBody,
} from "./whoCanUse";
import { connectGuideOf } from "./connectGuide";
import { accessStateOf, linkDownloadMacosOf, linkDownloadOf, linkFlagOf, type AccessState } from "./connectorPairing";
import {
  MODEL_FAILED,
  actMessage,
  parseMcpModel,
  type ActMessage,
  type McpModel,
  type VerdictBody,
} from "./mcpModel";
import { parseConnectionUsers, type ConnectionUsers } from "./usedBy";
import { parseMcpBrief, parseMcpUse, type McpBrief, type McpUse } from "./mcpUse";
import { productName } from "@/lib/brand";

export class IntegrationsError extends Error {
  status: number;
  /** The machine code of an object `detail`, such as `member_connection`. */
  code?: string;
  setupHref?: string;
  constructor(message: string, status: number, code?: string, setupHref?: string) {
    super(message);
    this.name = "IntegrationsError";
    this.status = status;
    this.code = code;
    this.setupHref = setupHref;
  }
}

/**
 * Task 5189: the refusal of a grant that changed while the page was open. Its
 * words make no promise. A caller that reads the access again shows
 * `GRANT_CHANGED` instead (`useGrantRefusal`).
 */
export function grantChanged(): IntegrationsError {
  return new IntegrationsError(GRANT_REFUSED, 403, GRANT_CHANGED_CODE);
}

/** True when `err` is a permission refusal. The caller then reads the access again. */
export function isGrantChange(err: unknown): boolean {
  return err instanceof IntegrationsError && err.code === GRANT_CHANGED_CODE;
}

async function fail(res: Response): Promise<never> {
  const body = (await res.json().catch(() => ({}))) as { detail?: { code?: string; setup_href?: string } };
  // Task 5189: a permission check gets plain words, never "Forbidden: missing permission".
  if (isGrantRefusal(body, res.status)) throw grantChanged();
  const d = body?.detail && typeof body.detail === "object" ? body.detail : undefined;
  throw new IntegrationsError(refusalText(body, res.status), res.status, d?.code, d?.setup_href);
}

/**
 * The connection list. `null` means the read model is not built yet (404), so
 * the page shows the old views. Any other failure throws.
 */
export async function getConnections(): Promise<Connection[] | null> {
  const res = await fetch("/api/integrations/connections");
  if (res.status === 404) return null;
  if (!res.ok) return fail(res);
  const body = (await res.json().catch(() => ({}))) as { connections?: Connection[] };
  const rows = Array.isArray(body.connections) ? body.connections : [];
  // LCJ-1: the same response carries `connect_guide`. It rides on the list as a
  // hidden property, so the page needs no second read and no caller changes.
  Object.defineProperty(rows, "connectGuide", { value: connectGuideOf(body), enumerable: false });
  return rows;
}

/** LCJ-1: `connect_guide` of the connections read that filled the list. False when absent. */
export function connectGuideOn(list: readonly Connection[] | null | undefined): boolean {
  return (list as { connectGuide?: boolean } | null | undefined)?.connectGuide === true;
}

/** CONN-10c (task 6331): the words of the Add menu when the read of the computer signal failed. */
export const LINK_FLAG_FAILED = "Connect a computer did not load. Reload the page to try again.";

/**
 * LNK-4: true when `LINK_CONNECTOR_ORGS` holds the org of the session. The
 * connections read carries it. A 404 (the route is dark) reads as false.
 *
 * CONN-10c (task 6331): any other failure THROWS. Before, a failed read gave
 * false, and the Add menu hid "Connect a computer" with no word, also for an
 * org on the flag. Now the cache holds the error, and the menu says that the
 * entry did not load (`LINK_FLAG_FAILED`). The menu still never shows an entry
 * that the server did not offer.
 */
export async function getLinkConnectorsFlag(): Promise<boolean> {
  let res: Response;
  try {
    res = await fetch("/api/integrations/connections", { cache: "no-store" });
  } catch {
    throw new Error(LINK_FLAG_FAILED);
  }
  if (res.status === 404) return false;
  if (!res.ok) throw new Error(LINK_FLAG_FAILED);
  const body: unknown = await res.json().catch(() => undefined);
  if (body === undefined) throw new Error(LINK_FLAG_FAILED);
  return linkFlagOf(body);
}

/**
 * LNK-5: true when `LINK_DOWNLOAD_ON` is on. The connections read carries it.
 * Any failure reads as false, so the dialog never offers a download that the
 * server did not offer.
 */
export async function getLinkDownloadFlag(): Promise<boolean> {
  try {
    const res = await fetch("/api/integrations/connections", { cache: "no-store" });
    if (!res.ok) return false;
    return linkDownloadOf(await res.json().catch(() => null));
  } catch {
    return false;
  }
}

/**
 * CONN-11f: true when `LINK_DOWNLOAD_MACOS_ON` and `LINK_DOWNLOAD_ON` are on.
 * Any failure reads as false, so no macOS button leads to a 404.
 */
export async function getLinkDownloadMacosFlag(): Promise<boolean> {
  try {
    const res = await fetch("/api/integrations/connections", { cache: "no-store" });
    if (!res.ok) return false;
    return linkDownloadMacosOf(await res.json().catch(() => null));
  } catch {
    return false;
  }
}

/**
 * IN-10a: what uses one connection. `null` when the route is dark or the row has
 * no list. A failed read throws.
 */
export async function getConnectionUsers(id: string): Promise<ConnectionUsers | null> {
  const res = await fetch(`/api/integrations/connections/${encodeURIComponent(id)}/users`);
  // A failed read throws, so the caller tells it from a dark route (`null`).
  if (!res.ok) throw new Error("The list of what uses this connection did not load.");
  return parseConnectionUsers(await res.json().catch(() => null));
}

/**
 * CSY-9: what the chat reads about one MCP server, from the gateway's
 * `server_brief`. A failed read throws, and the panel says so.
 */
export async function getMcpBrief(name: string): Promise<McpBrief> {
  const res = await fetch(`/api/integrations/mcp/${encodeURIComponent(name)}/brief`);
  if (!res.ok) throw new Error("What the chat reads did not load.");
  const out = parseMcpBrief(await res.json().catch(() => null));
  if (!out) throw new Error("What the chat reads did not load.");
  return out;
}

/** CSY-9: the chat use of one MCP server in 7 days (CSY-8). A failed read throws. */
export async function getMcpUse(name: string): Promise<McpUse> {
  const res = await fetch(`/api/integrations/mcp/${encodeURIComponent(name)}/use`);
  if (!res.ok) throw new Error("The chat use did not load.");
  const out = parseMcpUse(await res.json().catch(() => null));
  if (!out) throw new Error("The chat use did not load.");
  return out;
}

/**
 * SEM-16a: the model of one MCP server, as a diff of its draft. `null` with the
 * flag off. A failed read throws, and the panel says so.
 */
export async function getMcpModel(name: string): Promise<McpModel | null> {
  const res = await fetch(`/api/integrations/mcp/${encodeURIComponent(name)}/model`);
  if (!res.ok) throw new Error(MODEL_FAILED);
  const body = await res.json().catch(() => null);
  if (body && typeof body === "object" && (body as { state?: unknown }).state === "off") return null;
  const out = parseMcpModel(body);
  if (!out) throw new Error(MODEL_FAILED);
  return out;
}

async function modelAct(res: Promise<Response>, ok: ActMessage): Promise<ActMessage> {
  try {
    const answer = await res;
    const body = await answer.json().catch(() => ({}));
    return actMessage(answer.status, (body as { detail?: unknown }).detail, ok);
  } catch {
    return "failed";
  }
}

/** SEM-16a: Accept or Reject one item of a draft. Ids only. It never throws. */
export function setMcpModelPart(name: string, version: number, body: VerdictBody): Promise<ActMessage> {
  return modelAct(
    fetch(`/api/integrations/mcp/${encodeURIComponent(name)}/model/${encodeURIComponent(String(version))}/part`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ section: body.section, key: body.key, item_id: body.item_id, verdict: body.verdict }),
    }),
    body.verdict === "accept" ? "accepted" : "rejected",
  );
}

/** SEM-16a: approve a draft. The gateway takes the role from the session. It never throws. */
export function approveMcpModel(name: string, version: number): Promise<ActMessage> {
  return modelAct(
    fetch(`/api/integrations/mcp/${encodeURIComponent(name)}/model/${encodeURIComponent(String(version))}/approve`, {
      method: "POST",
    }),
    "approved",
  );
}

/** SEM-16a: "Read it again". It never throws. */
export async function readMcpModelAgain(name: string): Promise<ActMessage> {
  try {
    const res = await fetch(`/api/integrations/mcp/${encodeURIComponent(name)}/model/read-again`, { method: "POST" });
    const body = (await res.json().catch(() => ({}))) as { state?: unknown; detail?: unknown };
    if (res.ok) return body.state === "live" ? "live" : "queued";
    return actMessage(res.status, body.detail, "queued");
  } catch {
    return "failed";
  }
}

export async function disconnect(id: string): Promise<void> {
  const res = await fetch(`/api/integrations/connections/${encodeURIComponent(id)}/disconnect`, {
    method: "POST",
  });
  if (!res.ok) return fail(res);
}

/**
 * WS-20 WA-C4b: save a new Meta token for a company WhatsApp number. The token
 * goes in the body only. A refusal throws with the words of the gateway.
 */
export async function reconnectCompanyNumber(accountId: string, token: string): Promise<void> {
  const res = await fetch(`/api/whatsapp/org/numbers/${encodeURIComponent(accountId)}/reconnect`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ access_token: token }),
  });
  if (!res.ok) return fail(res);
}

export interface McpTestResult {
  ok: boolean;
  tools: number | null;
  error: string | null;
}

/** The server tests with the headers it stored. The browser sends none. */
export async function testMcp(name: string): Promise<McpTestResult> {
  const res = await fetch(`/api/integrations/mcp/${encodeURIComponent(name)}/test`, {
    method: "POST",
  });
  if (!res.ok) return fail(res);
  return (await res.json()) as McpTestResult;
}

/**
 * Set the two switches of one MCP server: "always confirm" (H-300) and the
 * read-only key (MCP-C2). Both keys go in one PATCH, so the gateway checks
 * the pair that the admin sees, and never a half of it.
 *
 * It answers the pair that the gateway saved. The gateway answers each key
 * that the body named, so an answer that names neither key as a boolean
 * falls back to the pair that was sent.
 */
export async function setMcpSwitches(name: string, switches: McpSwitches): Promise<McpSwitches> {
  const res = await fetch(`/api/integrations/mcp/${encodeURIComponent(name)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      always_confirm: switches.always_confirm,
      read_only_key: switches.read_only_key,
    }),
  });
  if (!res.ok) return fail(res);
  const body = (await res.json().catch(() => ({}))) as Partial<Record<keyof McpSwitches, unknown>>;
  return {
    always_confirm:
      typeof body.always_confirm === "boolean" ? body.always_confirm : switches.always_confirm,
    read_only_key: typeof body.read_only_key === "boolean" ? body.read_only_key : switches.read_only_key,
  };
}

/**
 * CSY-7: save the description of one MCP server. The chat reads it. It
 * answers the text that the gateway stored (trimmed).
 */
export async function setMcpDescription(name: string, description: string): Promise<string> {
  const res = await fetch(`/api/integrations/mcp/${encodeURIComponent(name)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ description }),
  });
  if (!res.ok) return fail(res);
  const body = (await res.json().catch(() => ({}))) as { description?: unknown };
  return typeof body.description === "string" ? body.description : description.trim();
}

/**
 * WS-54 IN-8c: start the OAuth consent of one MCP server, and get the
 * provider's sign-in URL. The gateway signs the state and builds the URL,
 * and the BFF passes on an https URL only. The caller sends the browser
 * there. IN-8e: the body names the company's own client, and only then is
 * there a body.
 */
export async function startMcpOAuth(name: string, own: OwnClientBody | null = null): Promise<string> {
  const res = await fetch(`/api/integrations/mcp/${encodeURIComponent(name)}/oauth/start`, {
    method: "POST",
    ...(own ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(own) } : {}),
  });
  const body = (await res.json().catch(() => ({}))) as { url?: unknown; detail?: unknown };
  if (!res.ok) {
    const code = typeof body.detail === "string" ? body.detail : undefined;
    throw new IntegrationsError(startErrorMessage(code), res.status, code);
  }
  // The BFF checked it. A second check costs nothing.
  if (typeof body.url !== "string" || !body.url.startsWith("https://")) {
    throw new IntegrationsError(startErrorMessage("failed"), 502, "failed");
  }
  return body.url;
}

/**
 * IN-8e: the form of the company's own client of one MCP server. `null` when
 * the gateway does not serve it (404: the flag is off) or the member may not
 * manage integrations (403). The answer never holds a secret.
 */
export async function getMcpOAuthClient(name: string): Promise<McpOAuthClient | null> {
  const res = await fetch(`/api/integrations/mcp/${encodeURIComponent(name)}/oauth/client`, {
    cache: "no-store",
  });
  if (res.status === 404 || res.status === 403) return null;
  if (!res.ok) return fail(res);
  return parseMcpOAuthClient(await res.json().catch(() => null));
}

/**
 * INT-UX (§3.10.4): true when the company's own app is off for the org. The
 * form route answers `not_available` then. Any other answer means on, also
 * `no_server` for a server that is not added yet.
 */
export async function mcpOwnAppOff(name: string): Promise<boolean> {
  const res = await fetch(`/api/integrations/mcp/${encodeURIComponent(name)}/oauth/client`, {
    cache: "no-store",
  });
  if (res.ok) return false;
  const body = (await res.json().catch(() => ({}))) as { detail?: unknown };
  return body.detail === "not_available";
}

// ── Zoho Books, the first API connection (API-5) ──────────────────────────
//
// The gateway route answers 404 for an org that `API_CONNECTIONS_ORGS` does
// not hold, and 403 without `integrations:manage`. Both read as `null`: the
// console then offers the old "Add API" only.

/** The status of the org's Zoho Books connection, or `null` when it is not open to this member. */
export async function getBooksStatus(): Promise<BooksStatus | null> {
  const res = await fetch("/api/integrations/api/zoho_books", { cache: "no-store" });
  if (res.status === 404 || res.status === 403) return null;
  if (!res.ok) return fail(res);
  return parseBooksStatus(await res.json().catch(() => ({})));
}

/** The status with the choices of this admin's own pending pick. */
export async function getBooksPick(pick: string): Promise<BooksStatus | null> {
  const res = await fetch(`/api/integrations/api/zoho_books?pick=${encodeURIComponent(pick)}`, {
    cache: "no-store",
  });
  if (res.status === 404 || res.status === 403) return null;
  if (!res.ok) return fail(res);
  return parseBooksStatus(await res.json().catch(() => ({})));
}

/**
 * Start the Zoho Books consent. The gateway signs the state and builds the
 * URL, and the BFF passes on an https URL only. The caller sends the browser
 * there. A refusal carries its short code.
 */
export async function startBooks(): Promise<string> {
  const res = await fetch("/api/integrations/api/zoho_books/start", { method: "POST" });
  const body = (await res.json().catch(() => ({}))) as { url?: unknown; detail?: unknown };
  if (!res.ok) {
    const code = typeof body.detail === "string" ? body.detail : undefined;
    throw new IntegrationsError(startErrorText(code), res.status, code);
  }
  if (typeof body.url !== "string" || !body.url.startsWith("https://")) {
    throw new IntegrationsError(startErrorText("failed"), 502, "failed");
  }
  return body.url;
}

/** Finish a consent that found several organizations, with one of them. */
export async function pickBooks(pick: string, organizationId: string): Promise<BooksStatus> {
  const res = await fetch("/api/integrations/api/zoho_books/pick", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ pick, zoho_organization_id: organizationId }),
  });
  const body: unknown = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = (body as { detail?: unknown } | null)?.detail;
    const code = typeof detail === "string" ? detail : undefined;
    throw new IntegrationsError(pickErrorText(code), res.status, code);
  }
  return parseBooksStatus(body);
}

/**
 * P2 of the API-5 review: the admin closes the pick sheet, so the gateway
 * revokes the pending token and drops the entry. Best effort: it never throws,
 * and the sheet never waits for it. `keepalive` lets it finish after a reload.
 */
export async function cancelBooks(pick: string): Promise<void> {
  try {
    await fetch("/api/integrations/api/zoho_books/cancel", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pick }),
      keepalive: true,
    });
  } catch {
    // Redis drops the entry after 600 s anyway.
  }
}

/**
 * The same cancel, for a tab that closes (`pagehide`). A beacon is a POST.
 * The body is a plain string, so it goes as text/plain. Chrome refuses a Blob
 * of type application/json (crbug 490015). The relay reads the text.
 */
export function cancelBooksBeacon(pick: string): void {
  try {
    navigator.sendBeacon("/api/integrations/api/zoho_books/cancel", JSON.stringify({ pick }));
  } catch {
    // Best effort, as above.
  }
}

// ── Salesforce, a host for each customer (API-11) ─────────────────────────

/** The status of the org's Salesforce connection, or `null` when it is not open to this member. */
export async function getSalesforceStatus(): Promise<SalesforceStatus | null> {
  const res = await fetch("/api/integrations/api/salesforce", { cache: "no-store" });
  if (res.status === 404 || res.status === 403) return null;
  if (!res.ok) return fail(res);
  return parseSalesforceStatus(await res.json().catch(() => ({})));
}

/**
 * Connect Salesforce with the org's own app. The gateway gets a token, reads
 * once, then saves. A refusal carries its short code, never a value.
 */
export async function connectSalesforce(form: SalesforceForm): Promise<SalesforceStatus> {
  const res = await fetch("/api/integrations/api/salesforce/connect", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      domain: form.domain.trim(),
      client_id: form.clientId,
      client_secret: form.clientSecret,
    }),
  });
  const body: unknown = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = (body as { detail?: unknown } | null)?.detail;
    const code = typeof detail === "string" ? detail : undefined;
    throw new IntegrationsError(salesforceErrorText(code), res.status, code);
  }
  return parseSalesforceStatus(body);
}

export async function addMcp(body: Record<string, unknown>): Promise<void> {
  const res = await fetch("/api/integrations/mcp", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) return fail(res);
}

/** Task 5186: the code of the 409 when an add names a server that the org has. */
export const MCP_NAME_TAKEN = "name_taken";

/**
 * One press of Add or Replace in an MCP add form (task 5186).
 *
 * An add sends `create_only: true`, so the gateway never replaces a server
 * that the form did not know about. A second admin or a stale list can cause
 * that. The gateway then answers 409 `name_taken`, and this returns "taken":
 * the form shows its replace ask. A replace that the member confirmed sends
 * no `create_only`. Any other refusal throws, as `addMcp` does.
 */
export async function addMcpServer(
  body: Record<string, unknown>,
  { replacing }: { replacing: boolean },
): Promise<"added" | "taken"> {
  try {
    await addMcp(replacing ? body : { ...body, create_only: true });
    return "added";
  } catch (err) {
    const taken =
      !replacing && err instanceof IntegrationsError && err.status === 409 && err.code === MCP_NAME_TAKEN;
    if (taken) return "taken";
    throw err;
  }
}

// ── Who can use an integration (ACC-2) ────────────────────────────────────
//
// The routes sit under `/admin`, so they go through the `/api/admin` relay.
// The GET answers 404 for an org that `INTEGRATION_ACCESS_ORGS` does not hold,
// and 403 without `integrations:manage` and `admin:access:manage`. Both read
// as `null`: the console then shows no control.

const ACCESS_URL = "/api/admin/integration-access";

/** The server's own words for a refusal, or `fallback`. Never a bare status. */
async function refusal(res: Response, fallback: string): Promise<IntegrationsError> {
  const body = (await res.json().catch(() => ({}))) as { detail?: unknown };
  if (isGrantRefusal(body, res.status)) return grantChanged();
  const said = body?.detail ? refusalText(body, res.status) : fallback;
  return new IntegrationsError(said, res.status);
}

export async function getIntegrationAccess(): Promise<AccessList | null> {
  return readIntegrationAccess(true);
}

/**
 * The read before a save (task 5189). A 404 is `null`, as above. A 403 throws
 * the permission refusal, because the member opened the editor with the right.
 */
export async function getIntegrationAccessToSave(): Promise<AccessList | null> {
  return readIntegrationAccess(false);
}

async function readIntegrationAccess(forbiddenIsNull: boolean): Promise<AccessList | null> {
  const res = await fetch(ACCESS_URL, { cache: "no-store" });
  if (res.status === 404 || (forbiddenIsNull && res.status === 403)) return null;
  if (!res.ok) throw await refusal(res, LOAD_FAILED);
  return parseAccessList(await res.json().catch(() => ({})));
}

/**
 * LNK-4: the access read, with the status kept. 404 is "off" (the org is off
 * the flag), 403 is "no_manage" (flag on, no `admin:access:manage`). Any other
 * failure THROWS, so a caller never reads a broken read as "off".
 */
export async function getIntegrationAccessState(): Promise<AccessState> {
  const res = await fetch(ACCESS_URL, { cache: "no-store" });
  const state = accessStateOf(res.status);
  if (state === null) throw await refusal(res, LOAD_FAILED);
  return state;
}

/**
 * Set, change or clear the rule of one service. A refusal (422, 409, 403, 500)
 * carries the gateway's own words, so the admin knows what to correct.
 */
export async function setIntegrationAccess(service: string, rule: RuleBody): Promise<AccessItem> {
  const res = await fetch(`/api/admin/integration-access/${encodeURIComponent(service)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(rule),
  });
  if (!res.ok) throw await refusal(res, SAVE_FAILED);
  const item = parseAccessItem(await res.json().catch(() => null));
  if (!item) {
    throw new IntegrationsError(`${productName()} could not read the saved rule. Open this page again.`, 502);
  }
  return item;
}

/** The teams of the organization, for the picker. */
export async function getAccessGroups(): Promise<AccessGroup[]> {
  const res = await fetch("/api/admin/groups", { cache: "no-store" });
  if (!res.ok) throw await refusal(res, "Could not read the teams.");
  const rows: unknown = await res.json().catch(() => null);
  if (!Array.isArray(rows)) throw new IntegrationsError("Could not read the teams.", 502);
  return rows as AccessGroup[];
}

/** The members of the organization, for the picker. A removed member is not here. */
export async function getAccessPeople(): Promise<AccessPerson[]> {
  const res = await fetch("/api/admin/members", { cache: "no-store" });
  if (!res.ok) throw await refusal(res, "Could not read the people.");
  const rows: unknown = await res.json().catch(() => null);
  if (!Array.isArray(rows)) throw new IntegrationsError("Could not read the people.", 502);
  return rows as AccessPerson[];
}
