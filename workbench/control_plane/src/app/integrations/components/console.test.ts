// The Integrations console, drawn (IN-2). The runner has no DOM, so each
// component is rendered to a string. The stale-text and shared-control rules
// are source scans.
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { row } from "../lib/testRows";
import { EMPTY_MCP_FORM } from "../lib/connections";
import { McpFormFields } from "./AddMcpModal";
import ConnectionList from "./ConnectionList";
import { SheetBody } from "./ConnectionSheet";
import IntegrationsRail from "./IntegrationsRail";

const noop = () => undefined;
const NOW = Date.parse("2026-10-11T12:00:00Z");

const list = (over: Partial<Parameters<typeof ConnectionList>[0]> = {}) =>
  renderToStaticMarkup(
    createElement(ConnectionList, { rows: [], total: 0, loading: false, onOpen: noop, now: NOW, ...over }),
  );

describe("the list states", () => {
  it("shows a skeleton while it loads", () => {
    const html = list({ loading: true });
    expect(html).toContain("Loading connections");
    expect(html).toContain("animate-pulse");
  });

  it("shows an empty state when there are none", () => {
    expect(list()).toContain("No connections yet.");
  });

  it("shows a filter empty state, with the way out", () => {
    const html = list({ total: 3, onClearFilters: noop });
    expect(html).toContain("No connections match these filters.");
    expect(html).toContain("Clear filters");
  });

  it("shows a row with label, provider, app, scope, status, last sync and error", () => {
    const html = list({
      total: 1,
      rows: [
        row({
          status: "error",
          last_error: "token_expired",
          last_sync_at: "2026-10-11T11:56:00Z",
          scope: "member",
          owner: "dana@x.test",
        }),
      ],
    });
    for (const part of [
      "Zoho CRM", "Zoho · CRM", "CRM", "dana@x.test", "Error", "4m ago",
      "The sign-in expired. Connect again.",
    ]) {
      expect(html).toContain(part);
    }
    // The colour comes from the shared vocabulary, never a raw palette class.
    expect(html).not.toMatch(/(bg|text)-(red|green|amber|blue|sky)-\d/);
  });
});

const apiRow = {
  id: "api:zoho_books:1", provider: "api:zoho_books", label: "Zoho Books", kind: "oauth" as const,
  owning_app: "integrations" as const, scope: "org" as const, status: "needs_reconnect" as const,
  last_error: "operations_changed", setup_href: "/integrations",
};

const sheet = (r = row(), over: Partial<Parameters<typeof SheetBody>[0]> = {}) =>
  renderToStaticMarkup(
    createElement(SheetBody, {
      row: r,
      canManage: true,
      onNavigate: noop,
      onDisconnect: noop,
      onTest: noop,
      now: NOW,
      ...over,
    }),
  );

describe("the panel actions per kind", () => {
  it("lists every detail field and links to the app", () => {
    const html = sheet(row({ detail: { connected_by: "a@x.test", region: "in" } }));
    expect(html).toContain("Connected by");
    expect(html).toContain("a@x.test");
    expect(html).toContain("Region");
    expect(html).toContain("Open in CRM");
    expect(html).toContain("Disconnect");
    expect(html).not.toContain("Connect again");
  });

  it("offers Connect again on a row that needs it", () => {
    expect(sheet(row({ status: "needs_reconnect" }))).toContain("Connect again");
  });

  it("offers Test on an MCP row, and not elsewhere", () => {
    const mcp = row({ kind: "mcp", id: "mcp:brave", owning_app: "integrations", setup_href: null });
    expect(sheet(mcp)).toMatch(/>Test</);
    expect(sheet(row())).not.toMatch(/>Test</);
  });

  it("hides Disconnect and Test without integrations:manage", () => {
    const mcp = row({ kind: "mcp", id: "mcp:brave", owning_app: "integrations" });
    const html = sheet(mcp, { canManage: false });
    expect(html).not.toContain("Disconnect");
    expect(html).not.toMatch(/>Test</);
    // The console owns an Integrations row, so it offers no link to itself.
    expect(html).not.toContain("Open in Integrations");
  });

  it("hides Disconnect when the row cannot disconnect", () => {
    expect(sheet(row({ can_disconnect: false }))).not.toContain("Disconnect");
  });

  it("shows the member note on a member row", () => {
    const html = sheet(
      row({ kind: "mailbox", owning_app: "email", scope: "member", owner: "dana@x.test", can_disconnect: false }),
    );
    expect(html).toContain("dana@x.test manages this connection in Email.");
  });
});

describe("the MCP form", () => {
  it("draws the header value as a write-only password field that is never filled", () => {
    const html = renderToStaticMarkup(
      createElement(McpFormFields, { form: { ...EMPTY_MCP_FORM, headerValue: "" }, onChange: noop }),
    );
    expect(html).toContain("Write-only. It is never shown again.");
    expect(html).toMatch(/type="password"/);
    expect(html).toMatch(/autoComplete="off"|autocomplete="off"/);
  });

  it("does not echo a typed header value into the markup of the console", () => {
    // The console draws rows from the server, which holds no header value.
    const html = sheet(row({ kind: "mcp", detail: { name: "x", header_names: "Authorization" } }));
    expect(html).not.toContain("Bearer");
    expect(html).toContain("Authorization");
  });
});

describe("the rail", () => {
  it("has Connections, API keys and AI agents, and no retired view", () => {
    const html = renderToStaticMarkup(createElement(IntegrationsRail, { view: "connections", onSelect: noop }));
    for (const label of ["Connections", "API keys", "AI agents"]) expect(html).toContain(label);
    for (const gone of ["Email", "Plugins", "skills", "MCP"]) expect(html).not.toContain(gone);
    expect(html).toContain('aria-current="page"');
  });
});

// ── Source scans ──────────────────────────────────────────────────────────

const DIR = join(__dirname, "..");
function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? sources(join(dir, e.name)) : /\.tsx?$/.test(e.name) && !/\.test\./.test(e.name) ? [join(dir, e.name)] : [],
  );
}
const read = (f: string) => readFileSync(f, { encoding: "utf-8" });

describe("the stale text is gone (IN-D16)", () => {
  it("claims no encryption the page cannot back", () => {
    for (const f of sources(DIR)) {
      expect(read(f), f).not.toMatch(/credentials encrypted at rest/i);
    }
  });

  it("has no Email tab or EmailTab component", () => {
    for (const f of sources(DIR)) {
      expect(read(f), f).not.toMatch(/function EmailTab|McpsTab|id:\s*"email",\s*label:\s*"[^"]*",\s*icon/);
    }
  });
});

describe("the page uses the shared shell", () => {
  const page = read(join(DIR, "page.tsx"));
  it("opens with AppTopBar and the rail, and not the old Tabs", () => {
    expect(page).toContain("<AppTopBar");
    expect(page).toContain("IntegrationsRail");
    expect(page).not.toContain("@/components/Tabs");
  });
  it("gates the read on Connections only, and the writes on the access", () => {
    expect(page).toContain("consoleAccess");
    expect(page).toMatch(/view === "connections" \? \(\s*canRead \?/);
    expect(page).not.toMatch(/!canRead \? \(\s*<EmptyState/);
  });
  it("hides the MCP entry points when the list route is not built", () => {
    expect(page).toContain("list.data !== null");
    expect(page).toMatch(/mcpOpen && \(\s*<ShellJob/);
  });
  it("uses ConfirmDialog for Disconnect, and no window.confirm", () => {
    const view = read(join(DIR, "components/ConnectionsView.tsx"));
    expect(view).toContain("ConfirmDialog");
    expect(view).not.toMatch(/window\.confirm|confirm\(/);
  });
  it("offers Undo on the Disconnect toast, which starts the same sign-in (INT-RECON)", () => {
    // The runner has no DOM, so this reads the source of the success toast.
    const view = read(join(DIR, "components/ConnectionsView.tsx"));
    const body = view.slice(view.indexOf("async function disconnect()"), view.indexOf("async function test()"));
    expect(body).toContain('{ label: "Undo", onClick: () => void reconnectApi(provider) }');
    expect(body).toContain("hasConsent(provider)");
  });
  it("keeps the READ_DENIED words", async () => {
    const { READ_DENIED } = await import("../lib/connections");
    expect(READ_DENIED).toBe("Only admins can see your company's connections.");
  });
});

describe("the API keys view", () => {
  const keys = readFileSync(join(DIR, "components/ApiKeysView.tsx"), { encoding: "utf-8" });
  it("gives Zoho a line and a CRM settings button, not a key form", () => {
    // appOwnedTile.test.ts renders the panel and checks its words.
    expect(keys).toContain("<ZohoInCrm");
    expect(keys).toMatch(/api\.service === ZOHO_SERVICE \? \(/);
  });
  it("has no toolbar Add API button, and lets a card name wrap", () => {
    expect(keys).not.toMatch(/>\s*Add API\s*<\/Button>/);
    expect(keys).not.toMatch(/line-clamp-1">\{api\.label\}/);
  });
  it("uses the muted-foreground token for section labels", () => {
    for (const f of ["ApiKeysView", "AssistantView"]) {
      const src = readFileSync(join(DIR, `components/${f}.tsx`), { encoding: "utf-8" });
      expect(src, f).not.toMatch(/text-muted(?![-\w])/);
    }
  });
  it("adds Mailbox to the Add menu", () => {
    expect(readFileSync(join(DIR, "page.tsx"), { encoding: "utf-8" })).toContain('label: "Mailbox"');
  });
});

describe("an API row whose template gained ops (API-10a)", () => {
  const line = "Zoho Books has new reads. Connect again to approve them.";

  it("draws the one muted line in the list and the sheet, and no error", () => {
    for (const out of [list({ rows: [row(apiRow)], total: 1 }), sheet(row(apiRow))]) {
      expect(out).toContain("data-approve-again");
      expect(out).toContain(line);
      expect(out).toContain("Needs reconnect");
      expect(out).not.toContain("The last sync failed");
      expect(out).not.toContain("text-destructive\">The");
    }
    expect(sheet(row(apiRow))).toContain("Connect again</");
  });
});

describe("Connect again on a T1 API row (INT-RECON, task 5232)", () => {
  const states = ["disconnected", "needs_reconnect"] as const;
  const dead = (status: (typeof states)[number], provider = "api:zoho_books") =>
    row({ ...apiRow, provider, status, last_error: null });

  it("gives a manager the button on the row and in the sheet", () => {
    for (const provider of ["api:zoho_books", "api:salesforce"]) {
      for (const status of states) {
        const r = dead(status, provider);
        for (const out of [list({ rows: [r], total: 1, canManage: true }), sheet(r)]) {
          expect(out).toContain('data-api-reconnect="button"');
          expect(out.match(/Connect again<\//g)).toHaveLength(1);
          expect(out).not.toContain("Ask an admin");
        }
      }
    }
  });

  it("tells each other member to ask, with no button", () => {
    for (const status of states) {
      const r = dead(status);
      for (const out of [list({ rows: [r], total: 1 }), sheet(r, { canManage: false })]) {
        expect(out).toContain("Ask an admin to connect it again.");
        expect(out).not.toContain("Connect again</");
      }
    }
  });

  it("offers nothing on a connected row, or on another provider", () => {
    for (const r of [row({ ...apiRow, status: "connected", last_error: null }), row({ status: "disconnected" })]) {
      expect(list({ rows: [r], total: 1, canManage: true })).not.toContain("data-api-reconnect");
      expect(sheet(r)).not.toContain("data-api-reconnect");
    }
  });
});
