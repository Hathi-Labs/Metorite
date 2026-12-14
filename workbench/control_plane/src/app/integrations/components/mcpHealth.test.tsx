// CSY-12 (task 5300): an MCP row says when the chat cannot reach the server.
//
// The gateway sends `health` on an MCP row only while MCP_SERVER_HEALTH_ORGS
// holds the org, and only for a server that a chat turn reached. A down server
// reads "Not answering since HH:MM (timed out)", with a red chip of the one
// status vocabulary. An up server reads "Answering. Last answer at HH:MM". With
// no `health`, the row is the row of main.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { statusAccent } from "@/lib/statusAccent";
import {
  clockLabel,
  filterConnections,
  healthLine,
  mcpDown,
  serverToOpen,
  statusPills,
  type Connection,
  type McpHealth,
} from "../lib/connections";
import ConnectionList from "./ConnectionList";
import { SheetBody } from "./ConnectionSheet";

const noop = () => {};
const html = (el: Parameters<typeof renderToStaticMarkup>[0]) => renderToStaticMarkup(el);

/** 2026-12-05 09:30 UTC, and "now" 2 hours later on the same day. */
const SINCE = Date.UTC(2026, 11, 5, 9, 30) / 1000;
const NOW = Date.UTC(2026, 11, 5, 11, 30);

function mcpRow(health: McpHealth | null | undefined, extra: Partial<Connection> = {}): Connection {
  return {
    id: "mcp:shop",
    kind: "mcp",
    provider: "mcp",
    label: "Shop App",
    owning_app: "integrations",
    scope: "org",
    owner: null,
    status: "connected",
    last_sync_at: null,
    last_error: null,
    setup_href: "/integrations",
    can_disconnect: true,
    detail: { name: "shop", transport: "http-sse" },
    health,
    ...extra,
  };
}

const DOWN: McpHealth = {
  state: "down", since: SINCE, reason: "timeout", last_ok_at: SINCE - 600, fails_in_row: 3,
  breaker_open: true,
};
const UP: McpHealth = {
  state: "up", since: null, reason: null, last_ok_at: SINCE, fails_in_row: 0, breaker_open: false,
};

const list = (row: Connection) =>
  html(createElement(ConnectionList, { rows: [row], total: 1, loading: false, onOpen: noop, now: NOW }));
const sheet = (row: Connection) =>
  html(createElement(SheetBody, {
    row, canManage: true, onNavigate: noop, onDisconnect: noop, onTest: noop, now: NOW,
  }));

describe("the health line of an MCP row", () => {
  it("says since when the server does not answer, and why, in the member's time", () => {
    expect(healthLine(mcpRow(DOWN), NOW, "UTC")).toEqual({
      down: true, text: "Not answering since 09:30 (timed out)" });
    expect(healthLine(mcpRow(DOWN), NOW, "Asia/Kolkata")).toEqual({
      down: true, text: "Not answering since 15:00 (timed out)" });
    expect(healthLine(mcpRow({ ...DOWN, reason: "connect_failed" }), NOW, "UTC")?.text).toBe(
      "Not answering since 09:30 (connection failed)");
    expect(healthLine(mcpRow({ ...DOWN, reason: "odd" }), NOW, "UTC")?.text).toBe(
      "Not answering since 09:30 (no answer)");
  });

  it("names the day of a time that is not today", () => {
    expect(clockLabel(SINCE, NOW + 24 * 3600 * 1000, "UTC")).toBe("5 Dec, 09:30");
  });

  it("says Answering with the last good time", () => {
    expect(healthLine(mcpRow(UP), NOW, "UTC")).toEqual({
      down: false, text: "Answering. Last answer at 09:30" });
  });

  it("draws nothing with no health, and nothing for a row that is not connected", () => {
    expect(healthLine(mcpRow(undefined), NOW)).toBeNull();
    expect(healthLine(mcpRow(null), NOW)).toBeNull();
    expect(healthLine(mcpRow(DOWN, { status: "needs_reconnect" }), NOW)).toBeNull();
    expect(healthLine(mcpRow(DOWN, { kind: "oauth" }), NOW)).toBeNull();
    expect(mcpDown(mcpRow(DOWN, { status: "disconnected" }))).toBe(false);
  });
});

describe("the row and the panel", () => {
  it("say Not answering, in the red of the one vocabulary, in place of Connected", () => {
    const red = statusAccent({ color: "red" }).chip;
    for (const out of [list(mcpRow(DOWN)), sheet(mcpRow(DOWN))]) {
      expect(out).toContain('data-health="down"');
      expect(out).toContain(">Not answering<");
      expect(out).not.toContain(">Connected<");
      expect(out).toContain(red);
      expect(out).toContain('data-health-line="down"');
      expect(out).toMatch(/Not answering since \d\d:\d\d \(timed out\)/);
    }
  });

  it("keep Connected, and add the last answer, for a server that answers", () => {
    for (const out of [list(mcpRow(UP)), sheet(mcpRow(UP))]) {
      expect(out).toContain(">Connected<");
      expect(out).not.toContain('data-health="down"');
      expect(out).toMatch(/Answering\. Last answer at \d\d:\d\d/);
    }
  });

  it("are the rows of main with no health (the flag off)", () => {
    for (const out of [list(mcpRow(undefined)), sheet(mcpRow(undefined))]) {
      expect(out).toContain(">Connected<");
      expect(out).not.toContain("data-health");
      expect(out).not.toContain("Answering");
    }
  });
});

describe("the status pills count what the chips say", () => {
  const ok = mcpRow(UP, { id: "mcp:books", label: "Books" });
  const down = mcpRow(DOWN);
  const plain = mcpRow(undefined, { id: "mcp:crm", label: "CRM" });

  it("move a row that does not answer from Connected to Not answering", () => {
    const rows = [ok, down, plain];
    expect(statusPills(rows, "all")).toEqual([
      { id: "all", label: "Any status", count: 3 },
      { id: "connected", label: "Connected", count: 2 },
      { id: "not_answering", label: "Not answering", count: 1 },
    ]);
    expect(filterConnections(rows, "all", "connected").map((r) => r.id)).toEqual(["mcp:books", "mcp:crm"]);
    expect(filterConnections(rows, "all", "not_answering").map((r) => r.id)).toEqual(["mcp:shop"]);
  });

  it("give the pills of main with no health (the flag off)", () => {
    const rows = [mcpRow(undefined), plain, mcpRow(null, { id: "mcp:x", status: "error" })];
    expect(statusPills(rows, "all")).toEqual([
      { id: "all", label: "Any status", count: 3 },
      { id: "connected", label: "Connected", count: 2 },
      { id: "error", label: "Error", count: 1 },
    ]);
  });
});

describe("the bell link opens the panel of the server", () => {
  const rows = [mcpRow(DOWN), mcpRow(undefined, { id: "mcp:crm", detail: { name: "crm", transport: "http-sse" } })];
  const at = (q: string) => new URLSearchParams(q);

  it("opens the row of ?server= with the catalog off, and asks no sign-in", () => {
    expect(serverToOpen(at("view=connections&server=shop"), rows, false, true)).toEqual({
      rowId: "mcp:shop",
      name: "shop",
      signIn: false,
    });
    expect(serverToOpen(at("server=shop&signin=1"), rows, false, true)?.signIn).toBe(false);
  });

  it("opens it with the catalog on too, and nothing for a name the list does not hold", () => {
    expect(serverToOpen(at("server=crm"), rows, true, true)?.rowId).toBe("mcp:crm");
    expect(serverToOpen(at("server=gone"), rows, false, true)).toBeNull();
    expect(serverToOpen(at("server=shop"), undefined, false, true)).toBeNull();
    expect(serverToOpen(at("view=connections"), rows, false, true)).toBeNull();
  });

  it("is what the view runs, with no catalog gate in front of it", () => {
    const view = readFileSync(join(__dirname, "ConnectionsView.tsx"), "utf8");
    const effect = view.slice(view.indexOf("const target = serverToOpen("), view.indexOf("setOpenId(rowId)"));
    expect(effect).toContain("serverToOpen(searchParams, loadedRows, catalog, canManage)");
    expect(effect).not.toMatch(/!catalog/);
  });
});
