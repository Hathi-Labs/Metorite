// LCJ-7b (task 5882): "Having trouble?" on a down link row.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { troubleItems } from "../lib/connectGuide";
import type { Connection } from "../lib/connections";
import { SheetBody } from "./ConnectionSheet";
import LinkTroublePanel, { DIAGNOSTICS_LINE } from "./LinkTroublePanel";

const noop = () => {};

function row(over: Partial<Connection> = {}, detail: Record<string, unknown> = {}): Connection {
  return {
    id: "mcp:office",
    kind: "mcp",
    provider: "mcp",
    label: "Office",
    owning_app: "integrations",
    scope: "org",
    owner: null,
    status: "error",
    last_sync_at: null,
    last_error: "link_source_down",
    setup_href: "/integrations",
    can_disconnect: true,
    detail: { name: "office", transport: "link", machine: "OFFICE-PC", ...detail },
    ...over,
  } as Connection;
}

const panel = (r: Connection, canManage = true, linkOn = true) =>
  renderToStaticMarkup(createElement(LinkTroublePanel, { row: r, canManage, linkOn }));

describe("the Having trouble? panel of a link row", () => {
  it("shows the rows of the setup dialog and the diagnostics line on a down Tally row", () => {
    const html = panel(row());
    expect(html).toContain("Having trouble?");
    for (const t of troubleItems("tally")) expect(html).toContain(t.problem);
    expect(html).toContain(DIAGNOSTICS_LINE);
    for (const cause of ["The computer is off", "TallyPrime is closed, or its server setting is off", "A proxy blocks the connection", "The clock is wrong"]) {
      expect(html).toContain(cause);
    }
  });
  it("picks the Business Central rows for a BC row", () => {
    const html = panel(row({}, { connector_kind: "business-central" }));
    expect(html).toContain("Test connection fails");
    expect(html).not.toContain("TallyPrime is not found");
  });
  it("shows on a row that must pair again, and on a row with no poll", () => {
    expect(panel(row({ status: "needs_reconnect", last_error: null }))).toContain("data-link-trouble");
    expect(panel(row({ last_error: "link_no_poll" }))).toContain("data-link-trouble");
  });
  it("hides for a healthy row, a URL row, a member and the flag off", () => {
    expect(panel(row({ status: "connected", last_error: null }))).toBe("");
    expect(panel(row({}, { transport: "http-sse" }))).toBe("");
    expect(panel(row(), false)).toBe("");
    expect(panel(row(), true, false)).toBe("");
  });
  it("draws inside the side panel only with the callback of the flag", () => {
    const props = { row: row(), canManage: true, onNavigate: noop, onDisconnect: noop, onTest: noop };
    expect(renderToStaticMarkup(createElement(SheetBody, { ...props, onAddOffice: noop }))).toContain("data-link-trouble");
    expect(renderToStaticMarkup(createElement(SheetBody, props))).not.toContain("data-link-trouble");
  });
  it("keeps no second list", () => {
    const src = readFileSync(join(__dirname, "LinkTroublePanel.tsx"), "utf-8");
    expect(src).toMatch(/troubleItems\(/);
    expect(src).not.toMatch(/problem:/);
  });
});
