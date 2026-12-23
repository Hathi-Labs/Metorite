// The Integrations console rules (IN-2): filters, words, actions, copy, access.
import { describe, expect, it } from "vitest";

import { NO_ACCESS, type Access } from "@/lib/access";
import {
  appPills,
  approvalLine,
  consoleAccess,
  detailRows,
  orgKeyConfigured,
  reconnectHref,
  rowLabel,
  testMessage,
  disconnectFailure,
  disconnectCopy,
  errorMessage,
  filterConnections,
  lastSyncLabel,
  mcpBody,
  mcpName,
  needsAttention,
  managesLine,
  openAppLabel,
  panelPlan,
  refusalText,
  scopeLabel,
  statusPills,
  EMPTY_MCP_FORM,
  type Connection,
} from "./connections";
import { SERVICE_PARAM, parseView, viewHref } from "./views";

import { row } from "./testRows";

const ROWS: Connection[] = [
  row(),
  row({ id: "m1", kind: "mailbox", provider: "gmail", label: "dana@x.test", owning_app: "email", scope: "member", owner: "dana@x.test", status: "needs_reconnect", can_disconnect: false }),
  row({ id: "w1", kind: "whatsapp", provider: "whatsapp", label: "+91 99", owning_app: "whatsapp", status: "error", last_error: "token_expired" }),
  row({ id: "s1", kind: "mcp", provider: "mcp", label: "Search", owning_app: "integrations", status: "configured", detail: { name: "brave-search", url: "https://x.test" } }),
];

describe("filters", () => {
  it("filters by app and by status, and by both", () => {
    expect(filterConnections(ROWS, "email", "all").map((r) => r.id)).toEqual(["m1"]);
    expect(filterConnections(ROWS, "all", "error").map((r) => r.id)).toEqual(["w1"]);
    expect(filterConnections(ROWS, "crm", "error")).toEqual([]);
    expect(filterConnections(ROWS, "all", "all")).toHaveLength(4);
  });

  it("draws a pill only for an app that has rows, with counts", () => {
    const pills = appPills(ROWS.filter((r) => r.owning_app !== "whatsapp"));
    expect(pills.map((p) => p.id)).toEqual(["all", "crm", "email", "integrations"]);
    expect(pills[0].count).toBe(3);
  });

  it("counts statuses inside the chosen app", () => {
    expect(statusPills(ROWS, "all").map((p) => p.id)).toEqual([
      "all", "connected", "configured", "needs_reconnect", "error",
    ]);
    expect(statusPills(ROWS, "email").map((p) => p.id)).toEqual(["all", "needs_reconnect"]);
  });

  it("counts the rows that need an admin", () => {
    expect(needsAttention(ROWS)).toBe(2);
  });
});

describe("words", () => {
  it("maps an error code to a human line, and never shows a bare code", () => {
    expect(errorMessage("token_expired")).toBe("The sign-in expired. Connect again.");
    expect(errorMessage("weird_new_code")).toContain("weird_new_code");
    expect(errorMessage("weird_new_code")).toMatch(/^The last sync failed/);
    expect(errorMessage(null)).toBe("");
  });

  it("names the scope and the last sync", () => {
    expect(scopeLabel(row())).toBe("Company");
    expect(scopeLabel(ROWS[1])).toBe("dana@x.test");
    const now = Date.parse("2026-10-11T12:00:00Z");
    expect(lastSyncLabel("2026-10-11T11:56:00Z", now)).toBe("4m ago");
    expect(lastSyncLabel(null, now)).toBe("Never");
  });

  it("turns detail keys into labels", () => {
    expect(detailRows(row({ detail: { connected_by: "a@x.test" } }))).toEqual([
      { label: "Connected by", value: "a@x.test" },
    ]);
  });
});

describe("the panel", () => {
  it("links to the owning app, and offers Connect again only when needed", () => {
    const ok = panelPlan(row(), true);
    expect(ok.openLabel).toBe("Open in CRM");
    expect(ok.href).toBe("/crm?tab=settings");
    expect(ok.reconnect).toBe(false);
    expect(panelPlan(row({ status: "needs_reconnect" }), true).reconnect).toBe(true);
    expect(panelPlan(row({ setup_href: null }), true).openLabel).toBeNull();
  });

  it("offers Disconnect only to a manager, and only when the row allows it", () => {
    expect(panelPlan(row(), true).disconnect).toBe(true);
    expect(panelPlan(row(), false).disconnect).toBe(false);
    expect(panelPlan(row({ can_disconnect: false }), true).disconnect).toBe(false);
  });

  it("offers Test on an MCP row for a manager", () => {
    const mcp = row({ kind: "mcp", id: "mcp:brave", owning_app: "integrations" });
    expect(panelPlan(mcp, true).test).toBe(true);
    expect(panelPlan(mcp, false).test).toBe(false);
    expect(panelPlan(row(), true).test).toBe(false);
  });

  it("offers Test on a local connector row for a manager only", () => {
    const link = row({ kind: "mcp", id: "mcp:tally-office", owning_app: "integrations", detail: { transport: "link" } });
    expect(panelPlan(link, true).test).toBe(true);
    expect(panelPlan(link, false).test).toBe(false);
  });

  it("shows plain text for each code of a local connector row", () => {
    for (const code of ["link_source_down", "link_no_poll", "link_revoked"]) {
      expect(errorMessage(code)).not.toMatch(/link_/);
    }
    expect(errorMessage("link_source_down")).toMatch(/TallyPrime is closed/);
  });

  it("tells who manages a member row, and where", () => {
    expect(panelPlan(ROWS[1], true).memberNote).toBe("dana@x.test manages this connection in Email.");
    expect(panelPlan(row(), true).memberNote).toBeNull();
  });

  // QW-4 (D241.18): no page sends a member into the WhatsApp app. The gateway
  // sends the owner of a number the API keys address, and another member none.
  it("sends the owner of a WhatsApp number to API keys, never into the app", () => {
    const base = { ...ROWS[2], scope: "member" as const, owner: "dana@x.test", can_disconnect: false };
    // The words that the gateway sends (`_SETUP_HREF["whatsapp"]`). The page reads both keys.
    const sent = "/integrations?view=keys&service=whatsapp";
    const query = new URLSearchParams(sent.split("?")[1]);
    expect(parseView(query.get("view"))).toBe("keys");
    expect(query.get(SERVICE_PARAM)).toBe("whatsapp");
    const mine = panelPlan({ ...base, setup_href: sent }, true, "Dana@x.test");
    expect(mine.openLabel).toBe("Disconnect in API keys");
    expect(mine.href).toBe(sent);
    expect(mine.memberNote).toBe("You manage this connection.");
    expect(mine.disconnect).toBe(false);
    for (const status of ["error", "needs_reconnect"] as const) {
      expect(panelPlan({ ...base, status, setup_href: sent }, true).reconnect).toBe(false);
    }
    const other = panelPlan({ ...base, setup_href: null }, true, "amy@x.test");
    expect(other.openLabel).toBeNull();
    expect(other.href).toBeNull();
    expect(other.reconnect).toBe(false);
    expect(other.memberNote).toBe("dana@x.test manages this connection.");
  });

  it("explains a refused disconnect of a number with no WhatsApp words", () => {
    const row = { ...ROWS[2], owner: "dana@x.test", setup_href: null };
    expect(disconnectFailure({ code: "member_connection" }, row, "amy@x.test")).toEqual({
      title: "dana@x.test manages this connection.",
      href: null,
    });
    expect(disconnectFailure({ code: "member_connection" }, row, "dana@x.test").title).toBe(
      "You manage this connection.",
    );
    // A row with no owner and a viewer with no address never reads "You".
    expect(managesLine({ ...row, owner: null }, "")).toBe("The owner manages this connection.");
    expect(openAppLabel("whatsapp")).toBe("Disconnect in API keys");
    expect(openAppLabel("email")).toBe("Open in Email");
  });

  it("tests an MCP server by detail.name, then by the id, and never by the label", () => {
    expect(mcpName(ROWS[3])).toBe("brave-search");
    expect(mcpName(row({ id: "mcp:zed", label: "Zed Pro" }))).toBe("zed");
    expect(mcpName(row({ id: "x9", label: "Zed" }))).toBeNull();
  });

  it("hides Test when the row names no server", () => {
    expect(panelPlan(row({ kind: "mcp", id: "x9" }), true).test).toBe(false);
    expect(panelPlan(row({ kind: "mcp", id: "mcp:zed" }), true).test).toBe(true);
  });
});

describe("the confirm copy names what happens", () => {
  it("Zoho", () => {
    const c = disconnectCopy(row());
    expect(`${c.title} ${c.body}`).toBe("Disconnect Zoho? The synced records stay, read-only.");
  });
  it("an MCP server", () => {
    const c = disconnectCopy(row({ kind: "mcp" }));
    expect(c.title).toBe("Remove this MCP server?");
    expect(c.body).toBe("Agents stop using it.");
  });
  it("an API key names the settings that go", () => {
    const c = disconnectCopy(row({ kind: "api_key", detail: { key_names: "APOLLO_API_KEY, APOLLO_URL" } }));
    expect(`${c.title} ${c.body}`).toBe("Remove this key? These settings go: APOLLO_API_KEY, APOLLO_URL.");
    expect(disconnectCopy(row({ kind: "api_key" })).title).toBe("Remove this key?");
  });

  it("shows the key names nowhere else", () => {
    expect(detailRows(row({ kind: "api_key", detail: { key_names: "A_KEY", note: "x" } }))).toEqual([
      { label: "Note", value: "x" },
    ]);
  });

  it("explains a refused disconnect", () => {
    const k = disconnectFailure({ code: "key_locked", message: "The operator holds this key." }, row());
    expect(k).toEqual({ title: "The operator holds this key.", href: null });
    const m = disconnectFailure({ code: "member_connection", setupHref: "/email" }, ROWS[1]);
    expect(m).toEqual({ title: "dana@x.test manages this connection in Email.", href: "/email" });
  });
  it("anything else says where to connect again", () => {
    const c = disconnectCopy(ROWS[1]);
    expect(c.title).toBe("Disconnect dana@x.test?");
    expect(c.body).toContain("Email");
  });
});

describe("who may do what", () => {
  const as = (over: Partial<Access>): Access => ({ ...NO_ACCESS, ...over });
  it("reads on the admin test", () => {
    expect(consoleAccess(as({ is_admin: true })).canRead).toBe(true);
    expect(consoleAccess(as({ capabilities: ["admin:members:read"] })).canRead).toBe(true);
    expect(consoleAccess(as({})).canRead).toBe(false);
  });
  it("manages on integrations:manage only", () => {
    expect(consoleAccess(as({ is_admin: true })).canManage).toBe(false);
    expect(consoleAccess(as({ capabilities: ["integrations:manage"] })).canManage).toBe(true);
  });
});

describe("the MCP form", () => {
  it("builds the body for the existing route, with the header when both halves are set", () => {
    const body = mcpBody({
      ...EMPTY_MCP_FORM,
      name: " brave ",
      url: " https://mcp.example.com/sse ",
      headerName: "Authorization",
      headerValue: "Bearer s3cret",
      agentScope: "a, b",
    });
    expect(body).toMatchObject({
      name: "brave",
      label: "brave",
      transport: "http-sse",
      url: "https://mcp.example.com/sse",
      headers: { Authorization: "Bearer s3cret" },
      agent_scope: ["a", "b"],
      enabled: true,
    });
  });

  it("sends the optional description", () => {
    expect(mcpBody({ ...EMPTY_MCP_FORM, name: "n", url: "https://x", description: " Search " }).description).toBe("Search");
  });

  it("sends no header when one half is empty", () => {
    const body = mcpBody({ ...EMPTY_MCP_FORM, name: "n", url: "https://x", headerName: "X-Key" });
    expect(body.headers).toEqual({});
  });

  it("shows the server's own message on a refusal", () => {
    expect(refusalText({ detail: "URL must use https" }, 422)).toBe("URL must use https");
    expect(refusalText({ detail: { code: "private_address" } }, 422)).toBe("private address");
    expect(refusalText({ detail: [{ msg: "Field required" }] }, 422)).toBe("Field required");
    expect(refusalText({}, 500)).toBe("The request failed (500).");
  });
});

describe("the views", () => {
  it("opens Connections for a missing or unknown view", () => {
    expect(parseView(null)).toBe("connections");
    expect(parseView("email")).toBe("connections");
    expect(parseView("plugins")).toBe("connections");
  });
  it("builds the link of a view", () => {
    expect(viewHref("connections")).toBe("/integrations");
    expect(viewHref("keys")).toBe("/integrations?view=keys");
  });
});

describe("IN-2 visual fixes", () => {
  it("sends a mailbox to Email with its address as login_hint", () => {
    const m = row({ kind: "mailbox", owning_app: "email", label: "dana+x@x.test", status: "needs_reconnect" });
    expect(reconnectHref(m)).toBe("/email?connect=1&login_hint=dana%2Bx%40x.test");
    expect(panelPlan(m, true).reconnectHref).toBe(reconnectHref(m));
    expect(reconnectHref(row({ status: "needs_reconnect" }))).toBe("/crm?tab=settings");
  });

  it("hides Open in Integrations on a row the console owns", () => {
    expect(panelPlan(row({ owning_app: "integrations", setup_href: "/integrations?view=keys" }), true).openLabel).toBeNull();
  });

  it("maps every MCP test code to a sentence", () => {
    expect(testMessage({ ok: true, error: null })).toBe("The server answered.");
    expect(testMessage({ ok: false, error: "url_refused" })).toBe("Metorite cannot reach this address. Use a public https URL.");
    expect(testMessage({ ok: false, error: "timeout" })).toBe("The server did not answer in time.");
    expect(testMessage({ ok: false, error: "connect_failed" })).toBe("Metorite cannot connect to the server.");
    // Task 4625: the codes of the MCP handshake, and the tool count.
    expect(testMessage({ ok: false, error: "not_mcp" })).toMatch(/not as an MCP server/);
    expect(testMessage({ ok: false, error: "too_large" })).toMatch(/too large/);
    expect(testMessage({ ok: false, error: "redirect" })).toMatch(/final URL/);
    expect(testMessage({ ok: true, error: null, tools: 1 })).toBe("The server answered with 1 tool.");
    expect(testMessage({ ok: true, error: null, tools: 3 })).toBe("The server answered with 3 tools.");
    expect(testMessage({ ok: false, error: "unauthorized" })).toBe("The server refused the stored header or sign-in.");
    expect(testMessage({ ok: false, error: "server_error" })).toBe("The server returned an error.");
    expect(testMessage({ ok: false, error: "no_url" })).toBe("This server has no URL.");
    expect(testMessage({ ok: false, error: "stdio_unsupported" })).toBe("Metorite cannot test a stdio server.");
    expect(testMessage({ ok: false, error: "token_expired" })).toBe(
      "The sign-in to this server has expired. Connect it again.",
    );
    // LNK-4b part (d): each code of the Test of a local connector has its own line.
    for (const code of ["link_source_down", "link_no_poll", "link_revoked", "link_off"]) {
      const line = testMessage({ ok: false, error: code });
      expect(line).not.toBe("The test failed.");
      expect(line).not.toMatch(/link_/);
    }
    expect(testMessage({ ok: false, error: "link_source_down" })).toMatch(/TallyPrime is closed/);
    expect(testMessage({ ok: true, error: null })).toBe("The server answered.");
    expect(testMessage({ ok: false, error: "request_failed" })).toBe("The test failed.");
    expect(testMessage({ ok: false, error: "weird" })).toBe("The test failed.");
    expect(testMessage({ ok: false, error: null })).toBe("The test failed.");
  });

  it("labels the old Zoho key row so it is not a second Zoho CRM", () => {
    const k = row({ id: "key:zoho-crm", kind: "api_key", provider: "zoho-crm", label: "Zoho CRM" });
    expect(rowLabel(k)).toBe("Zoho CRM (old settings)");
    expect(rowLabel(row())).toBe("Zoho CRM");
  });

  it("reads a card status from the org key rows, and falls back only on null", () => {
    const rows = [row({ id: "key:apollo", kind: "api_key", provider: "apollo", status: "configured" })];
    expect(orgKeyConfigured(rows, "apollo", false)).toBe(true);
    expect(orgKeyConfigured(rows, "serpapi", true)).toBe(false);
    expect(orgKeyConfigured(null, "serpapi", true)).toBe(true);
    expect(orgKeyConfigured([], "apollo", true)).toBe(false);
  });
});

describe("an API row whose template gained ops (API-10a)", () => {
  const row: Connection = {
    id: "api:zoho_books:1", kind: "oauth", provider: "api:zoho_books", label: "Zoho Books",
    owning_app: "integrations", scope: "org", owner: null, status: "needs_reconnect",
    last_sync_at: null, last_error: "operations_changed", setup_href: "/integrations",
    can_disconnect: true, detail: {},
  };

  it("takes the one muted line, and a manager may connect again", () => {
    expect(approvalLine(row)).toBe("Zoho Books has new reads. Connect again to approve them.");
    expect(panelPlan(row, true).reconnect).toBe(true);
    expect(panelPlan(row, false).reconnect).toBe(false);
  });

  it("says nothing for another code, or a row that is not an API", () => {
    expect(approvalLine({ ...row, last_error: "invalid_grant" })).toBe("");
    expect(approvalLine({ ...row, provider: "zoho" })).toBe("");
  });
});

describe("the panel of an MCP server (INT-SHAPE)", () => {
  it("hides the scope that means every agent, and shows a narrow one", () => {
    const mcp = (scope: string) => row({ kind: "mcp", detail: { name: "x", transport: "http-sse", agent_scope: scope } });
    expect(detailRows(mcp("*")).map((f) => f.label)).toEqual(["Name"]);
    expect(detailRows(mcp("planner")).map((f) => f.label)).toEqual(["Name", "Agent scope"]);
  });
});
