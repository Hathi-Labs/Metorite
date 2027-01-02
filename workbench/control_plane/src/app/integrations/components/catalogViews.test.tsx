// INT-UX (task 4698): what the catalog console draws (§3.10). Rows C2, C4, C5
// and the rights of §3.10.2.

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: () => undefined, replace: () => undefined }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/integrations",
}));

import { mcpCatalog } from "@/lib/connectors";

import { NOT_CONNECTED_YET, SIGNIN_OFF, WAY_OFF_LINE, buildCards } from "../lib/catalog";
import type { Connection } from "../lib/connections";
import { ONLY_A_MANAGER_CONNECTS, ProviderCard, YourServers, type CardActions } from "./CatalogView";
import { DiscoverLimits } from "./ApiKeysView";
import { McpConnectForm, McpConnectResult } from "./McpConnectPanel";

const noop = () => undefined;
const cards = buildCards();
const card = (label: string) => cards.find((c) => c.label === label)!;
const entry = (id: string) => mcpCatalog().find((e) => e.id === id)!;

const actions = (over: Partial<CardActions> = {}): CardActions => ({
  canConnect: true,
  salesforce: "open",
  books: "open",
  onMcp: noop,
  onApi: noop,
  onGo: noop,
  ...over,
});

const drawCard = (label: string, rows: Connection[] | null, a = actions()) =>
  renderToStaticMarkup(createElement(ProviderCard, { card: card(label), rows, tested: new Set<string>(), actions: a }));

const drawForm = (id: string, over: Record<string, unknown> = {}) => {
  const e = entry(id);
  return renderToStaticMarkup(
    createElement(McpConnectForm, {
      entry: e,
      variantId: e.variants[0].id,
      name: e.id,
      token: "",
      alwaysConfirm: false,
      busy: false,
      off: false,
      error: null,
      existingNames: [],
      agreed: null,
      onVariant: noop,
      onName: noop,
      onToken: noop,
      onAlwaysConfirm: noop,
      onAgree: noop,
      onCancel: noop,
      onSubmit: noop,
      ...over,
    }),
  );
};

/** No screen names a flag, and none says that something needs a sign-in. */
function honest(html: string): void {
  expect(html).not.toMatch(/[A-Z]{3,}_[A-Z_]{3,}/);
  expect(html.toLowerCase()).not.toContain("needs sign-in");
}

const row = (name: string, over: Partial<Connection> = {}): Connection => ({
  id: `mcp:${name}`,
  kind: "mcp",
  provider: `mcp:${name}`,
  label: name,
  owning_app: "integrations",
  scope: "org",
  owner: null,
  status: "connected",
  last_sync_at: null,
  last_error: null,
  setup_href: "/integrations",
  can_disconnect: true,
  detail: { name },
  ...over,
});

describe("the Salesforce card (C2, task 4670)", () => {
  it("offers both ways, each with its line", () => {
    const html = drawCard("Salesforce", []);
    expect(html).toContain("Connect by MCP");
    expect(html).toContain("The chat can use it.");
    expect(html).toContain("Connect by API");
    honest(html);
  });

  it("says that a way is off, and names no flag", () => {
    const html = drawCard("Salesforce", [], actions({ salesforce: "off" }));
    expect(html).toContain(WAY_OFF_LINE);
    expect(html).not.toContain("Connect by API</");
    expect(html).toContain("Connect by MCP");
    honest(html);
  });
});

describe("the Zoho Books card", () => {
  it("no longer says that the chat cannot read Zoho Books", () => {
    expect(drawCard("Zoho Books", [])).not.toContain("cannot read Zoho Books");
  });
});

describe("the rights of a card (§3.10.2)", () => {
  it("draws no connect control for a member who cannot manage", () => {
    const html = drawCard("Salesforce", [], actions({ canConnect: false }));
    expect(html).not.toContain("<button");
    expect(html).toContain("Salesforce");
  });

  it("draws no state for a member who cannot read the rows", () => {
    expect(drawCard("Notion", null)).not.toContain("Connected");
  });

  it("offers Finish sign-in, and no Connected, for a row with no consent", () => {
    const html = drawCard("Notion", [row("notion", { can_connect: true })]);
    expect(html).toContain("Finish sign-in");
    expect(html).toContain("Added");
    expect(html).not.toContain(">Connected<");
    honest(html);
  });

  it("offers Manage for a connected server", () => {
    const html = drawCard("Notion", [row("notion", { can_connect: true, acts_as: "a@x.test" })]);
    expect(html).toContain(">Connected<");
    expect(html).toContain("Manage");
    expect(html).not.toContain("Finish sign-in");
  });
});

describe("your servers", () => {
  it("says Connected only for a server that somebody signed in to", () => {
    const html = renderToStaticMarkup(
      createElement(YourServers, {
        rows: [row("linear", { can_connect: true })],
        canManage: true,
        onGo: noop,
      }),
    );
    expect(html).toContain("Added");
    expect(html).toContain("Finish sign-in");
    expect(html).not.toContain(">Connected<");
  });

  it("lists the MCP rows only, and shows no sign-in notice", () => {
    const html = renderToStaticMarkup(
      createElement(YourServers, {
        rows: [
          row("notion", { status: "needs_reconnect", last_error: "token_expired", acts_as: "a@x.test" }),
          row("m", { kind: "mailbox" }),
        ],
        canManage: true,
        onGo: noop,
      }),
    );
    expect(html).toContain("Your servers");
    expect(html).toContain("Needs reconnect");
    expect(html).not.toContain("asks for a sign-in");
    expect(html.match(/<li/g)).toHaveLength(1);
    honest(html);
  });

  it("draws nothing with no server", () => {
    expect(renderToStaticMarkup(createElement(YourServers, { rows: [], canManage: true, onGo: noop }))).toBe("");
  });
});

describe("the connect panel (C4 and C5)", () => {
  it("opens filled in", () => {
    const html = drawForm("notion");
    expect(html).toContain('value="notion"');
    expect(html).toContain(">https://mcp.notion.com/mcp<");
    expect(html).toContain("https://developers.notion.com/guides/mcp/get-started-with-mcp");
    expect(html).toContain("Add and connect");
    expect(html).not.toContain('type="password"');
    honest(html);
  });

  it("offers the variants, and the token field of a key server", () => {
    expect(drawForm("salesforce")).toContain("Production, read only");
    const sandbox = drawForm("salesforce", { variantId: "sandbox-reads" });
    expect(sandbox).toContain("Sandbox, read only");
    expect(sandbox).toContain("/v1/sandbox/platform/sobject-reads");
    const gh = drawForm("intercom");
    expect(gh).toContain('type="password"');
    expect(gh).toContain("An access token of Intercom.");
    expect(gh).toContain("United States");
    // No token yet: the add stays off.
    expect(gh).toMatch(/<button type="submit"[^>]* disabled=""/);
    expect(drawForm("intercom", { token: "t0k" })).not.toMatch(/<button type="submit"[^>]* disabled=""/);
  });

  it("asks before it replaces a server of the same name", () => {
    const html = drawForm("notion", { existingNames: ["notion"] });
    expect(html).toContain("A server named notion exists.");
    expect(html).toMatch(/<button type="submit"[^>]* disabled=""/);
  });

  it("says that a way is off, and keeps the add off", () => {
    const html = drawForm("salesforce", { off: true });
    expect(html).toContain(SIGNIN_OFF("Salesforce"));
    expect(html).toMatch(/<button type="submit"[^>]* disabled=""/);
    honest(html);
  });

  it("keeps the add off while it still reads whether the sign-in is on", () => {
    expect(drawForm("salesforce", { checking: true })).toMatch(/<button type="submit"[^>]* disabled=""/);
  });

  it("holds the place of the buttons while the list loads", () => {
    const html = renderToStaticMarkup(
      createElement(ProviderCard, {
        card: card("Notion"),
        rows: null,
        tested: new Set<string>(),
        actions: actions({ canConnect: false }),
        waiting: true,
      }),
    );
    expect(html).toContain('data-waiting=""');
  });

  it("offers a new Test, and no removal of a server that it replaced", () => {
    const html = renderToStaticMarkup(
      createElement(McpConnectResult, {
        result: { ok: false, text: "The server did not answer in time. Try again in a minute.", rowId: null },
        busy: false,
        onDone: noop,
        onBack: noop,
        onRetest: noop,
        onRemove: noop,
      }),
    );
    expect(html).toContain("Test again");
    expect(html).not.toContain("Remove the server");
  });

  it("removes a server only after a confirm", () => {
    const panel = readFileSync(join(__dirname, "McpConnectPanel.tsx"), { encoding: "utf-8" });
    expect(panel).toContain("onRemove={() => setConfirmRemove(true)}");
    expect(panel).toContain("onConfirm={() => void remove()}");
    expect(panel).toContain("rowId: replaced ? null : (row?.id ?? null)");
    // An add ends an old pass before its own Test.
    // Task 5186: a "taken" answer returns before it, because nothing was added.
    expect(panel).toMatch(
      /await api\.addMcpServer\(mcpBody\(form\), \{ replacing \}\)\) === "taken"\) \{[\s\S]{0,200}return;\s*\}\s*\/\/[^\n]*\n\s*onTested\(form\.name, false\);/,
    );
    expect(panel).toContain("onTested(added, test.ok);");
  });

  it("shows the result and offers to remove a server that did not connect", () => {
    const html = renderToStaticMarkup(
      createElement(McpConnectResult, {
        result: { ok: false, text: NOT_CONNECTED_YET, rowId: "mcp:notion" },
        busy: false,
        onDone: noop,
        onBack: null,
        onRemove: noop,
      }),
    );
    expect(html).toContain("Remove the server");
    expect(html).not.toContain("Change the token");
    honest(html);
  });
});

describe("the wiring", () => {
  const read = (p: string) => readFileSync(join(__dirname, p), { encoding: "utf-8" });

  it("opens the empty form from the custom card", () => {
    expect(read("../page.tsx")).toContain("onAddCustom={() => setAddingMcp(true)}");
    expect(read("CatalogView.tsx")).toContain('label="Add a custom server"');
    expect(ONLY_A_MANAGER_CONNECTS).toContain("manages integrations");
  });

  it("draws the catalog only while the shell read says so", () => {
    const page = read("../page.tsx");
    expect(page).toContain("useIntegrationsCatalogOn()");
    // CONN-10c adds the On-prem gate as the last argument.
    expect(page).toContain("parseView(asked, accessLoading || hasFeature, catalog, onprem)");
    // INT-SHAPE: no rail before the shell read answers, so the rail never swaps.
    expect(page).toContain("shell.enabled && !shell.answered && !shell.failed");
  });

  it("waits for ?view=onprem only while the gate reads can run (task 6331)", () => {
    // Without canRead the reads have no key and never settle: the wait must not
    // hold the pane blank, so the member reaches the lock state.
    const page = read("../page.tsx");
    expect(page).toMatch(/const onpremReads =\s*canRead && canManage && !onprem/);
    expect(page).toContain('const onpremWaits = asked === "onprem" && onpremReads;');
    // INT-SHAPE: a slow gate read never holds the rail. On-prem is the last entry instead.
    expect(page).toMatch(/const railWaits = accessLoading \|\| \(shell\.enabled/);
  });

  it("opens the one consent dialog from a card, never a second one", () => {
    const view = read("ConnectionsView.tsx");
    expect(view).toContain('askConnect(name, searchParams.get("own") === "1")');
    for (const f of ["CatalogView.tsx", "McpConnectPanel.tsx"]) expect(read(f)).not.toContain("startMcpOAuth");
  });

  it("opens a sign-in that a card or a row asks for with no panel under it (INT-SHAPE)", () => {
    // A panel that mounts with the dialog makes the dialog aria-hidden.
    expect(read("ConnectionsView.tsx")).toContain("{open && !(signInOnly && askingConnect && connectCopy) && (");
  });

  it("never says that nothing is there while the on-prem reads run or fail (UX review)", () => {
    expect(read("CatalogView.tsx")).toContain('kind === "onprem" && guideReads === "waiting"');
    expect(read("../page.tsx")).toContain('guideReads={onpremReads ? "waiting" : onpremFailed ? "failed" : "done"}');
  });

  it("fills an open Views sheet again when the entries arrive (UX review)", () => {
    expect(read("../page.tsx")).toContain('if (sheetTab === "integrations-views" && drawnKey.current !== viewsKey) barRef.current.openViews();');
  });

  it("holds the sign-in of a link until the shell read says if the catalog is on (INT-SHAPE)", () => {
    expect(read("ConnectionsView.tsx")).toContain('if (shellWaits && searchParams.get("signin") === "1") return;');
    expect(read("../page.tsx")).toContain("shellWaits={railWaits}");
  });

  it("draws one logo component in both views", () => {
    for (const f of ["CatalogView.tsx", "ApiKeysView.tsx"]) expect(read(f)).toContain('from "./ServiceLogo"');
    expect(read("ApiKeysView.tsx")).not.toContain("logo.clearbit.com");
  });
});

describe("the panel of a server at the address of the customer (task 7128)", () => {
  const button = (html: string) => html.slice(html.lastIndexOf("<button"));

  it("asks for the address, and shows the version, the ending and the key steps", () => {
    const html = drawForm("odoo", { token: "k1" });
    for (const words of ["Address of your Odoo", "Odoo 19.4 or newer", "An older Odoo has no MCP server", "/mcp", "scope MCP"]) {
      expect(html, words).toContain(words);
    }
    expect(html).not.toContain("data-address");
    expect(button(html)).toMatch(/\sdisabled=""/);
    honest(html);
  });

  it("can add with an address and a key", () => {
    const html = drawForm("odoo", { token: "k1", address: "acme.odoo.com" });
    expect(html).toContain("https://acme.odoo.com/mcp");
    expect(button(html)).not.toMatch(/\sdisabled=""/);
    expect(button(drawForm("odoo", { address: "acme.odoo.com" }))).toMatch(/\sdisabled=""/);
  });
});

describe("the discovery window (task 7128)", () => {
  it("says that the chat does not use the API, and what it cannot save", () => {
    const html = renderToStaticMarkup(
      createElement(DiscoverLimits, { note: "The chat cannot use a custom API yet.", notSaved: ["Odoo address"], leftOut: ["Drive"] }),
    );
    expect(html).toContain("The chat cannot use a custom API yet.");
    expect(html).toContain("This form cannot save: Odoo address.");
    expect(html).toContain("because this form cannot save their values: Drive.");
    expect(renderToStaticMarkup(createElement(DiscoverLimits, { note: "" }))).toBe("");
  });
});
