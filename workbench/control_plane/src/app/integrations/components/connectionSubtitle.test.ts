// LCJ-2c (task 5869): the line under a row of Connections. A computer that the
// program links never reads "MCP". A real MCP server still does.
import { describe, expect, it } from "vitest";

import { linkStateLine } from "../lib/connectorLink";
import { programName } from "../lib/connectorPairing";
import { disconnectCopy, errorMessage, testMessage } from "../lib/connections";
import { row } from "../lib/testRows";
import { subtitleProvider } from "./ConnectionList";

const link = row({ kind: "mcp", provider: "mcp", detail: { name: "tally-x", transport: "link", machine: "OFFICE-PC" } });
const url = row({ kind: "mcp", provider: "mcp", detail: { name: "crm-agent", transport: "url" } });

describe("the first word of a row subtitle (LCJ-2c)", () => {
  it("says the program for a linked computer, never MCP", () => {
    expect(subtitleProvider(link)).toBe(programName());
    expect(subtitleProvider(link)).not.toMatch(/\bMCP\b/);
  });
  it("keeps MCP for an MCP server and the provider name for the rest", () => {
    expect(subtitleProvider(url)).toBe("MCP");
    expect(subtitleProvider(row({ provider: "google" }))).toBe("Google");
  });
  it("keeps the soft words out of each state line of a linked computer", () => {
    const states = [
      row({ ...link, status: "needs_reconnect" }),
      row({ ...link, status: "needs_reconnect", detail: { ...link.detail, machine: "" } }),
      row({ ...link, status: "error", last_error: "link_no_poll" }),
      row({ ...link, status: "error", last_error: "link_source_down" }),
      row({ ...link, status: "connected", last_sync_at: "2026-12-10T00:00:00Z" }),
    ];
    for (const r of states) expect(linkStateLine(r, Date.parse("2026-12-10T01:00:00Z")) ?? "").not.toMatch(/\bprogram\b|\bconnector\b|\bmachine\b/);
  });
});

describe("the error and disconnect words of a linked computer (LCJ-2c)", () => {
  const SOFT = /\b[Pp]rogram\b|\bconnector\b|\b[Mm]achine\b|\bcustomer\b/;
  const link = row({ kind: "mcp", provider: "mcp", label: "t", detail: { name: "t", transport: "link", machine: "OFFICE-PC" } });
  it("keeps the soft words out of the link error texts", () => {
    for (const code of ["link_source_down", "link_no_poll", "link_revoked"]) {
      expect(errorMessage(code)).not.toMatch(SOFT);
      expect(testMessage({ ok: false, error: code })).not.toMatch(SOFT);
      expect(errorMessage(code)).toMatch(/TallyPrime|Connector/);
    }
  });
  it("keeps the soft words out of the disconnect dialog", () => {
    const c = disconnectCopy(link);
    expect(`${c.title} ${c.body}`).not.toMatch(SOFT);
    expect(c.body).toContain(programName());
  });
});
