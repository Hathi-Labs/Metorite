// LNK-4 (task 3661): the state line of a link row (spec §3.8.6 table).
import { describe, expect, it } from "vitest";

import { disconnectCopy } from "./connections";
import { isLinkRow, linkStateLine } from "./connectorLink";
import { row } from "./testRows";

const NOW = Date.parse("2026-12-02T12:00:00Z");
const link = (over = {}) =>
  row({
    kind: "mcp",
    id: "mcp:tally-office",
    provider: "mcp",
    owning_app: "integrations",
    detail: { name: "tally-office", transport: "link" },
    ...over,
  });

describe("a link row", () => {
  it("is known by its transport", () => {
    expect(isLinkRow(link())).toBe(true);
    expect(isLinkRow(row({ kind: "mcp", detail: { transport: "http-sse" } }))).toBe(false);
    expect(isLinkRow(row())).toBe(false);
  });
  it("waits for the customer when it needs reconnect", () => {
    const line = linkStateLine(link({ status: "needs_reconnect" }), NOW);
    expect(line).toBe("Waiting for this machine. The customer confirms there.");
  });
  it("names the machine when the row carries it", () => {
    const r = link({ status: "needs_reconnect", detail: { name: "t", transport: "link", machine: "OFFICE-PC" } });
    expect(linkStateLine(r, NOW)).toBe("Waiting for OFFICE-PC. The customer confirms there.");
  });
  it("asks to pair again after 10 minutes with no call", () => {
    const r = link({
      status: "needs_reconnect",
      last_sync_at: "2026-12-02T11:40:00Z",
      detail: { name: "t", transport: "link", machine: "OFFICE-PC" },
    });
    expect(linkStateLine(r, NOW)).toBe("Pair this machine again.");
  });
  it("says Connected with the time of the last call", () => {
    const r = link({ status: "connected", last_sync_at: "2026-12-02T11:58:00Z" });
    expect(linkStateLine(r, NOW)).toBe("Connected. Last call 2m ago.");
  });
  it("says Connected with no time when the API sends none", () => {
    expect(linkStateLine(link({ status: "connected" }), NOW)).toBe("Connected.");
  });
  it("names a closed Tally", () => {
    const r = link({ status: "error", last_error: "link_source_down", detail: { name: "t", transport: "link", machine: "OFFICE-PC" } });
    expect(linkStateLine(r, NOW)).toBe("TallyPrime is closed on OFFICE-PC.");
  });
  it("names a program that stopped calling", () => {
    const r = link({
      status: "error",
      last_error: "link_no_poll",
      last_sync_at: "2026-12-02T11:48:00Z",
      detail: { name: "t", transport: "link", machine: "OFFICE-PC" },
    });
    expect(linkStateLine(r, NOW)).toBe("The program on OFFICE-PC has not called for 12 minutes.");
  });
  it("draws nothing for a row that is not a link row", () => {
    expect(linkStateLine(row(), NOW)).toBeNull();
  });
});

describe("Disconnect", () => {
  it("asks first, and says the machine must pair again", () => {
    const c = disconnectCopy(link());
    expect(c.title).toBe("Disconnect this connector?");
    expect(c.body).toMatch(/pair the machine again/i);
    expect(c.confirmLabel).toBe("Disconnect");
  });
  it("keeps the old copy for a URL server", () => {
    expect(disconnectCopy(row({ kind: "mcp", detail: { transport: "http-sse" } })).title).toBe(
      "Remove this MCP server?",
    );
  });
});
