// LCJ-6 (task 5881): "Add another office" and "Change the companies" on a link row.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { Connection } from "../lib/connections";
import { SheetBody } from "./ConnectionSheet";

const noop = () => {};

function row(transport: string): Connection {
  return {
    id: "mcp:tally-office",
    kind: "mcp",
    provider: "mcp",
    label: "Office",
    owning_app: "integrations",
    scope: "org",
    owner: null,
    status: "connected",
    last_sync_at: null,
    last_error: null,
    setup_href: "/integrations",
    can_disconnect: true,
    detail: { name: "tally-office", transport, machine: "OFFICE-PC" },
  } as Connection;
}

const sheet = (r: Connection, over: Record<string, unknown> = {}) =>
  renderToStaticMarkup(
    createElement(SheetBody, { row: r, canManage: true, onNavigate: noop, onDisconnect: noop, onTest: noop, onAddOffice: noop, ...over }),
  );

describe("the two items of a link row", () => {
  it("shows both on a link row for an admin, and no note until the click", () => {
    const html = sheet(row("link"));
    expect(html).toContain("Add another office");
    expect(html).toContain("Change the companies");
    expect(html).not.toContain("data-companies-note");
  });
  it("shows neither on a URL row", () => {
    const html = sheet(row("http-sse"));
    expect(html).not.toContain("Add another office");
    expect(html).not.toContain("Change the companies");
  });
  it("shows neither while the link flag is off (no callback)", () => {
    const html = sheet(row("link"), { onAddOffice: undefined });
    expect(html).not.toContain("Add another office");
    expect(html).not.toContain("Change the companies");
  });
  it("shows neither to a member", () => {
    expect(sheet(row("link"), { canManage: false })).not.toContain("Add another office");
  });
});

describe("the wiring", () => {
  const src = (f: string) => readFileSync(join(__dirname, f), "utf-8");
  it("opens the same pairing dialog with the name of the row, behind the link flag", () => {
    const page = src("../page.tsx");
    expect(page).toContain("onAddOffice={linkOn ? setAnotherOf : undefined}");
    expect(page).toContain("anotherOf={anotherOf}");
    expect(page).toContain('title: "Add another office"');
  });
  it("gives the dialog a free suggested name", () => {
    expect(src("./ConnectorPairModal.tsx")).toContain("freeName(first.name, rows)");
  });
});
