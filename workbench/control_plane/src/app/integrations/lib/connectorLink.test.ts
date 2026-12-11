// LNK-4 (task 3661): the state line of a link row (spec §3.8.6 table).
import { describe, expect, it } from "vitest";

import { detailRows, disconnectCopy, panelPlan } from "./connections";
import { isLinkRow, linkStateLine } from "./connectorLink";
import { programName } from "./connectorPairing";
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
    expect(line).toBe("Waiting for this computer. Confirm the connection on that computer.");
  });
  it("still waits inside the 10 minutes", () => {
    const r = link({
      status: "needs_reconnect",
      detail: { name: "t", transport: "link", machine: "OFFICE-PC", notice_accepted_at: "2026-12-02T11:55:00+00:00" },
    });
    expect(linkStateLine(r, NOW)).toBe("Waiting for OFFICE-PC. Confirm the connection on that computer.");
  });
  it("does not use last_sync_at for the pair-again rule", () => {
    const r = link({ status: "needs_reconnect", last_sync_at: "2026-12-02T11:00:00Z" });
    expect(linkStateLine(r, NOW)).toBe("Waiting for this computer. Confirm the connection on that computer.");
  });
  it("names the machine when the row carries it", () => {
    const r = link({ status: "needs_reconnect", detail: { name: "t", transport: "link", machine: "OFFICE-PC" } });
    expect(linkStateLine(r, NOW)).toBe("Waiting for OFFICE-PC. Confirm the connection on that computer.");
  });
  it("asks to pair again after 10 minutes with no call", () => {
    const r = link({
      status: "needs_reconnect",
      detail: { name: "t", transport: "link", machine: "OFFICE-PC", notice_accepted_at: "2026-12-02T11:40:00+00:00" },
    });
    expect(linkStateLine(r, NOW)).toBe("Connect this computer again.");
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
  it("names the copy that reads use, in the viewer's clock", () => {
    const copy = new Date(NOW - 3 * 3_600_000);
    const clock = copy.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false });
    const r = link({
      status: "error",
      last_error: "link_source_down",
      detail: { name: "t", transport: "link", machine: "OFFICE-PC", copy_at: copy.toISOString() },
    });
    expect(linkStateLine(r, NOW)).toBe(`TallyPrime is closed on OFFICE-PC. Reads use the copy of ${clock}.`);
  });
  it("adds the date when the copy is not from today", () => {
    const r = link({
      status: "error",
      last_error: "link_source_down",
      detail: { name: "t", transport: "link", machine: "OFFICE-PC", copy_at: "2026-11-20T09:00:00Z" },
    });
    expect(linkStateLine(r, NOW)).toMatch(/^TallyPrime is closed on OFFICE-PC\. Reads use the copy of 2\d Nov, \d\d:\d\d\.$/);
  });
  it("says nothing of a copy when there is none or it is not a time", () => {
    const base = { name: "t", transport: "link", machine: "OFFICE-PC" };
    const line = "TallyPrime is closed on OFFICE-PC.";
    expect(linkStateLine(link({ status: "error", last_error: "link_source_down", detail: base }), NOW)).toBe(line);
    const bad = { ...base, copy_at: "nonsense" };
    expect(linkStateLine(link({ status: "error", last_error: "link_source_down", detail: bad }), NOW)).toBe(line);
  });
  it("names a program that stopped calling", () => {
    const r = link({
      status: "error",
      last_error: "link_no_poll",
      last_sync_at: "2026-12-02T11:48:00Z",
      detail: { name: "t", transport: "link", machine: "OFFICE-PC" },
    });
    expect(linkStateLine(r, NOW)).toBe(`The ${programName()} on OFFICE-PC has not called for 12 minutes.`);
  });
  it("draws nothing for a row that is not a link row", () => {
    expect(linkStateLine(row(), NOW)).toBeNull();
  });
});

describe("Disconnect", () => {
  it("asks first, and says the computer must connect again", () => {
    const c = disconnectCopy(link());
    expect(c.title).toBe("Disconnect this connection?");
    expect(c.body).toMatch(/connect the computer again/i);
    expect(c.confirmLabel).toBe("Disconnect");
  });
  it("keeps the old copy for a URL server", () => {
    expect(disconnectCopy(row({ kind: "mcp", detail: { transport: "http-sse" } })).title).toBe(
      "Remove this MCP server?",
    );
  });
});

describe("the connection sheet of a link row", () => {
  const plan = (r = link({ status: "needs_reconnect", setup_href: "/integrations" })) => panelPlan(r, true);
  it("offers no Connect again, and offers Test (LNK-4b part d)", () => {
    const p = plan();
    expect(p.reconnect).toBe(false);
    expect(p.test).toBe(true);
  });
  it("shows the switches as fixed, not editable", () => {
    const p = plan();
    expect(p.readOnlyKey).toBe("view");
    expect(p.alwaysConfirm).toBe("view");
    expect(p.link).toBe(true);
  });
  it("still lets an admin disconnect", () => {
    expect(plan().disconnect).toBe(true);
  });
  it("leaves a URL server as it was", () => {
    const p = panelPlan(row({ kind: "mcp", detail: { name: "brave", transport: "http-sse" } }), true);
    expect(p.test).toBe(true);
    expect(p.readOnlyKey).toBe("edit");
    expect(p.link).toBe(false);
  });
});

describe("a link row of the Business Central kind (BC-OP-4a)", () => {
  const bc = { name: "bc-office", transport: "link", machine: "BC-PC", connector_kind: "business-central" };
  it("says Business Central does not answer, not that TallyPrime is closed", () => {
    const r = link({ status: "error", last_error: "link_source_down", detail: bc });
    expect(linkStateLine(r, NOW)).toBe("Business Central does not answer from BC-PC.");
  });
  it("keeps the Tally line for the Tally kind", () => {
    const r = link({
      status: "error",
      last_error: "link_source_down",
      detail: { ...bc, machine: "OFFICE-PC", connector_kind: "tally" },
    });
    expect(linkStateLine(r, NOW)).toBe("TallyPrime is closed on OFFICE-PC.");
  });
  it("shows the kind in words in the facts of the sheet", () => {
    const facts = detailRows(link({ detail: bc }));
    expect(facts).toContainEqual({ label: "Connects to", value: "Business Central (on-premises)" });
    expect(facts.map((f) => f.label)).not.toContain("Connector kind");
    expect(facts.map((f) => f.label)).not.toContain("Kind");
  });
  it("shows TallyPrime, never the raw id, for a Tally row", () => {
    const facts = detailRows(link({ detail: { ...bc, connector_kind: "tally" } }));
    expect(facts).toContainEqual({ label: "Connects to", value: "TallyPrime" });
  });
});
