// INT-UX (task 4698): the rules of the catalog console, §3.10 of
// integrations_console.md. Rows C1, C2, C7 and C8, and the rules of the card.

import { describe, expect, it } from "vitest";

import { mcpCatalog } from "@/lib/connectors";

import {
  ADDED_LABEL,
  apiWay,
  appLink,
  buildCards,
  cardForm,
  ownAddressLine,
  ownServerUrl,
  cardState,
  entryRows,
  filterKind,
  freeVariant,
  narrowCard,
  serverState,
  usesOwnApp,
  waitsForSignin,
  withTest,
  keyLink,
  kindPills,
  searchCards,
  serverHref,
  serverName,
  serverNames,
  testOutcome,
} from "./catalog";
import { mcpBody, type Connection } from "./connections";
import { CATALOG_VIEWS, INTEGRATION_VIEWS, homeView, isReturnAddress, kindHref, parseKind, parseView, viewEntry, viewHref, visibleViews } from "./views";

const cards = buildCards();
const card = (label: string) => {
  const found = cards.filter((c) => c.label === label);
  expect(found, label).toHaveLength(1);
  return found[0];
};
const entry = (id: string) => mcpCatalog().find((e) => e.id === id)!;

function mcp(name: string, over: Partial<Connection> = {}): Connection {
  return {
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
  };
}

describe("one card for one provider (C2)", () => {
  it("shows Salesforce once, with the MCP way and the API way", () => {
    for (const q of ["Salesforce", "sfdc", "sales force", "SALES FORCE", "  salesforce  "]) {
      const found = searchCards(cards, q);
      expect(found.map((c) => c.label), q).toEqual(["Salesforce"]);
      expect(found[0].mcp?.id).toBe("salesforce");
      expect(found[0].api?.id).toBe("api:salesforce");
      expect(found[0].kinds).toEqual(["mcp", "apis"]);
    }
  });

  it("finds Notion and Linear", () => {
    expect(searchCards(cards, "Notion")[0].label).toBe("Notion");
    expect(searchCards(cards, "Linear")[0].label).toBe("Linear");
  });

  it("keeps the GitHub row with its Keys way, and never draws the generic MCP row", () => {
    // The GitHub MCP address is not in the catalog: the AI vendor fence (D90) refuses its host.
    const github = card("GitHub");
    expect(github.mcp).toBeNull();
    expect(github.app?.id).toBe("github");
    expect(cards.some((c) => c.label === "Another system")).toBe(false);
  });

  it("holds each catalog entry and each row but the generic one", () => {
    for (const e of mcpCatalog()) expect(cards.some((c) => c.mcp?.id === e.id), e.id).toBe(true);
    for (const label of ["Email account", "Zoho CRM", "Apollo.io", "Zoho Books"]) card(label);
    expect(new Set(cards.map((c) => c.key)).size).toBe(cards.length);
  });

  it("filters by kind, and each pill counts what it shows", () => {
    for (const pill of kindPills(cards)) expect(filterKind(cards, pill.id)).toHaveLength(pill.count);
    expect(kindPills(cards).map((p) => p.id)).toEqual(["all", "apps", "mcp", "apis"]);
    // A search that empties the active filter keeps its pill.
    expect(kindPills(searchCards(cards, "zzz"), "mcp").map((p) => p.id)).toEqual(["all", "mcp"]);
  });

  it("ranks a name match over a line match", () => {
    const found = searchCards(cards, "zoho");
    expect(found[0].label.startsWith("Zoho")).toBe(true);
  });
});

describe("the state of a card (C7)", () => {
  const notion = card("Notion");

  it("never reads Connected from the status alone", () => {
    expect(cardState(notion, [mcp("notion")])).toBe("added");
    expect(cardState(notion, [mcp("notion", { acts_as: "a@x.test" })])).toBe("connected");
    expect(cardState(notion, [mcp("notion", { status: "needs_reconnect", acts_as: "a@x.test" })])).toBe(
      "needs_reconnect",
    );
    expect(cardState(notion, [mcp("notion", { status: "disconnected", acts_as: "a@x.test" })])).toBe("added");
    expect(ADDED_LABEL).toBe("Added");
  });

  it("reads a server that never signed in as added, not as a reconnect", () => {
    const never = mcp("salesforce", { status: "needs_reconnect", last_error: "needs_signin", can_connect: true });
    expect(cardState(card("Salesforce"), [never])).toBe("added");
    // INT-SHAPE: a key card reads its key row, and then offers "Manage key".
    const key = { ...never, id: "key:google-maps", kind: "api_key" as const, provider: "google-maps", status: "configured" as const };
    expect(cardState(card("Google Maps"), [key])).toBe("configured");
    expect(cardState(card("Google Maps"), [{ ...key, provider: "apify" }])).toBeNull();
    expect(keyLink(card("Google Maps").key_row!, true).label).toBe("Manage key");
    expect(serverState(never)).toBe("added");
    expect(waitsForSignin(never)).toBe(true);
    const expired = mcp("notion", { status: "needs_reconnect", acts_as: "a@x.test", can_connect: true });
    expect(serverState(expired)).toBe("needs_reconnect");
    expect(serverState(mcp("x", { status: "disconnected" }))).toBe("disconnected");
    expect(serverState(mcp("x"))).toBe("added");
    expect(waitsForSignin(mcp("notion", { can_connect: true, acts_as: "a@x.test" }))).toBe(false);
    expect(waitsForSignin(mcp("x"))).toBe(false);
  });

  it("drops an old pass after a new add or a failed Test", () => {
    const monday = card("monday.com");
    const rows = [mcp("monday")];
    const passed = withTest(new Set(), "monday", true);
    expect(cardState(monday, rows, passed)).toBe("connected");
    const failed = withTest(passed, "monday", false);
    expect(cardState(monday, rows, failed)).toBe("added");
    expect(serverState(rows[0], failed)).toBe("added");
    expect([...passed]).toEqual(["monday"]);
  });

  it("asks for a sign-in only where something says that one is needed", () => {
    const custom = mcp("my-server", { can_connect: true });
    expect(waitsForSignin(custom)).toBe(false);
    expect(serverState(custom)).toBe("added");
    expect(waitsForSignin(mcp("my-server", { can_connect: true, last_error: "needs_signin" }))).toBe(true);
    expect(waitsForSignin(mcp("notion", { can_connect: true }))).toBe(true);
    expect(waitsForSignin(mcp("monday", { can_connect: true }))).toBe(false);
  });

  it("reads a tested key server as Connected in Your servers too", () => {
    expect(serverState(mcp("monday"), new Set(["monday"]))).toBe("connected");
    expect(serverState(mcp("monday"))).toBe("added");
    expect(usesOwnApp("salesforce-sandbox-reads")).toBe(true);
    expect(usesOwnApp("notion")).toBe(false);
  });

  it("opens Add another on a name that the org does not use", () => {
    const sf = entry("salesforce");
    expect(freeVariant(sf, []).id).toBe("reads");
    expect(freeVariant(sf, ["salesforce"]).id).toBe("all");
    expect(freeVariant(sf, serverNames(sf)).id).toBe("reads");
  });

  it("shows one way on its own page, and each way in Browse", () => {
    const sf = card("Salesforce");
    expect(narrowCard(sf, "all")).toBe(sf);
    expect(narrowCard(sf, "mcp")).toMatchObject({ api: null, app: null });
    const api = narrowCard(sf, "apis");
    expect(api.mcp).toBeNull();
    expect(api.line).toBe(sf.api!.unlocks);
    expect(narrowCard(card("Salesforce"), "mcp").app).toBeNull();
    // INT-SHAPE: a service that takes a key keeps its one way under "APIs".
    expect(narrowCard(card("Apollo.io"), "apis").key_row).not.toBeNull();
  });

  it("reads a key server as Connected only after a Test that passed here", () => {
    const monday = card("monday.com");
    const rows = [mcp("monday")];
    expect(cardState(monday, rows)).toBe("added");
    expect(cardState(monday, rows, new Set(["monday"]))).toBe("connected");
  });

  it("matches the server name of each variant, and no other server", () => {
    const linear = entry("linear");
    expect(serverNames(linear)).toEqual(["linear", "linear-readonly"]);
    const rows = [mcp("linear-readonly"), mcp("linear-other"), mcp("linearx")];
    expect(entryRows(linear, rows).map((r) => r.provider)).toEqual(["mcp:linear-readonly"]);
  });

  it("reads an API row and an app row", () => {
    const sf = card("Salesforce");
    const api = mcp("x", { id: "r1", kind: "api_key", provider: "api:salesforce", detail: {}, attention: "none" });
    expect(cardState(sf, [api])).toBe("connected");
    const mail = mcp("m", { id: "r2", kind: "mailbox", provider: "gmail", detail: {} });
    expect(cardState(card("Email account"), [mail])).toBe("connected");
  });

  it("shows no state to a member who cannot read the rows, and none with no row", () => {
    expect(cardState(notion, null)).toBeNull();
    expect(cardState(notion, [])).toBeNull();
  });
});

describe("the views with the catalog (C1 and C8)", () => {
  it("keeps today's rail with the flag off", () => {
    expect(visibleViews(true).map((v) => v.id)).toEqual(["connections", "keys", "agents"]);
    expect(visibleViews(true)).toEqual(INTEGRATION_VIEWS);
    expect(parseView(null)).toBe("connections");
    expect(parseView("browse")).toBe("connections");
    expect(parseView("mcp")).toBe("connections");
    expect(viewHref("connections")).toBe("/integrations");
  });

  it("opens Browse with the flag on, and keeps the old addresses", () => {
    expect(visibleViews(true, true).map((v) => v.id)).toEqual([
      "browse", "connections", "agents",
    ]);
    expect(CATALOG_VIEWS).toHaveLength(3);
    expect(homeView(true, true)).toBe("browse");
    expect(parseView(null, true, true)).toBe("browse");
    // Rung 2: Keys is no view. Its address opens Browse, with the panel of a named service.
    expect(parseView("keys", true, true)).toBe("browse");
    expect(visibleViews(false, true).map((v) => v.id)).toEqual(["agents"]);
    expect(parseView("mcp", false, true)).toBe("agents");
  });

  it("opens each address of before INT-SHAPE on the place that holds it now", () => {
    const q = (s: string) => new URLSearchParams(s);
    for (const [old, kind] of [["mcp", "mcp"], ["apis", "apis"], ["plugins", "all"], ["keys", "apis"], ["keys&service=smtp", "all"]]) {
      expect(parseView(old.split("&")[0], true, true), old).toBe("browse");
      expect(parseKind(q(`view=${old}`)), old).toBe(kind);
    }
    expect(parseKind(q("view=browse&kind=onprem"))).toBe("onprem");
    expect(parseKind(q("view=browse&kind=nope"))).toBe("all");
    expect(kindHref("mcp")).toBe("/integrations?kind=mcp&view=browse");
    expect(kindHref("all")).toBe("/integrations?view=browse");
    // The assistant page has an address and no rail entry.
    expect(parseView("skills", true, true)).toBe("skills");
    expect(parseView("skills", false, true)).toBe("skills");
    expect(visibleViews(true, true, true).map((v) => v.id)).not.toContain("skills");
    expect(viewEntry("skills", true).label).toBe("What the assistant can do");
  });

  it("writes Connected into the address with the flag on", () => {
    expect(viewHref("connections", {}, true)).toBe("/integrations?view=connections");
    expect(serverHref("salesforce", true, true)).toBe(
      "/integrations?server=salesforce&signin=1&own=1&view=connections",
    );
    expect(serverHref("notion", false)).toBe("/integrations?server=notion&view=connections");
  });

  it("sends each ask and each provider return to Connected", () => {
    for (const q of [
      "mcp_connected=x", "mcp_connect_error=x", "api_pick=x", "api_connected=salesforce",
      "api_connect_error=x", "add=mcp&name=tally", "do=add-mcp",
    ]) {
      expect(isReturnAddress(new URLSearchParams(q)), q).toBe(true);
    }
    for (const q of ["", "view=keys&service=whatsapp", "do=other", "server=notion"]) {
      expect(isReturnAddress(new URLSearchParams(q)), q).toBe(false);
    }
  });
});

describe("the form that a card fills in (C4)", () => {
  it("fills the name, the label, the address and the description", () => {
    const notion = entry("notion");
    const form = cardForm(notion, notion.variants[0], "");
    expect(form).toMatchObject({
      name: "notion",
      label: "Notion",
      url: "https://mcp.notion.com/mcp",
      description: notion.line,
      headerName: "",
      headerValue: "",
      agentScope: "*",
    });
    expect(mcpBody(form)).toMatchObject({ headers: {}, enabled: true });
  });

  it("names each variant apart", () => {
    const sf = entry("salesforce");
    const sandbox = sf.variants.find((v) => v.id === "sandbox-reads")!;
    expect(serverName(sf, sf.variants[0])).toBe("salesforce");
    const form = cardForm(sf, sandbox, "");
    expect(form.name).toBe("salesforce-sandbox-reads");
    expect(form.url).toContain("/sandbox/");
    expect(form.label).toContain("Sandbox");
  });

  it("puts the token in the header once, with the prefix once", () => {
    const monday = entry("monday");
    for (const pasted of ["abc123", "  abc123  ", "Bearer abc123", "bearer abc123"]) {
      const body = mcpBody(cardForm(monday, monday.variants[0], pasted)) as { headers: Record<string, string> };
      expect(body.headers.Authorization.toLowerCase(), pasted).toBe("bearer abc123");
    }
    expect((mcpBody(cardForm(monday, monday.variants[0], "")) as { headers: object }).headers).toEqual({});
  });

  it("sends no token for an OAuth card", () => {
    const notion = entry("notion");
    expect(cardForm(notion, notion.variants[0], "stray").headerValue).toBe("");
    expect(mcpBody(cardForm(notion, notion.variants[0], "stray"))).toMatchObject({ headers: {} });
  });
});

describe("a server at the address of the customer (task 7128)", () => {
  const odoo = entry("odoo");

  it("finds Odoo by its name", () => {
    expect(searchCards(cards, "Odoo")[0].label).toBe("Odoo");
  });

  it("makes the server address from what a member pastes", () => {
    for (const typed of [
      "https://acme.odoo.com", "https://acme.odoo.com/", "acme.odoo.com", " https://acme.odoo.com/mcp ",
      "https://acme.odoo.com/odoo/discuss?debug=1#x",
    ]) {
      expect(ownServerUrl(odoo, typed), typed).toBe("https://acme.odoo.com/mcp");
    }
    expect(ownServerUrl(odoo, "https://erp.acme.test:443/web")).toBe("https://erp.acme.test/mcp");
  });

  it("refuses an address that is no https host, and says what to type", () => {
    for (const typed of ["", "  ", "acme", "http://acme.odoo.com", "ftp://acme.odoo.com", "https://a:b@acme.odoo.com", "my odoo.com", "https://", "https://erp.acme.test:8443", "19.4", "10.0.0.5", "acme.odoo.com."]) {
      expect(ownServerUrl(odoo, typed), typed).toBeNull();
    }
    expect(ownAddressLine(odoo, "")).toContain("/mcp");
    expect(ownAddressLine(odoo, "https://erp.acme.test:8443")).toContain("no port");
    expect(ownAddressLine(odoo, "http://acme.odoo.com")).toContain("https://yourcompany.odoo.com");
    expect(ownAddressLine(odoo, "acme.odoo.com")).toBe("The server address is https://acme.odoo.com/mcp.");
    expect(ownServerUrl(entry("notion"), "acme.odoo.com")).toBeNull();
  });

  it("sends the made address with the key", () => {
    const body = mcpBody(cardForm(odoo, odoo.variants[0], "k1", "acme.odoo.com"));
    expect(body).toMatchObject({ name: "odoo", url: "https://acme.odoo.com/mcp", headers: { Authorization: "Bearer k1" } });
  });

  it("names the version when no server answers, and only then", () => {
    for (const error of ["not_mcp", "redirect", "connect_failed"]) {
      expect(testOutcome({ ok: false, error }, odoo), error).toContain("19.4");
    }
    expect(testOutcome({ ok: false, error: "unauthorized" }, odoo)).not.toContain("19.4");
    expect(testOutcome({ ok: false, error: "not_mcp" }, entry("notion"))).not.toContain("19.4");
  });
});

describe("the words (C5)", () => {
  const codes = [
    "unauthorized", "token_expired", "url_refused", "connect_failed", "timeout",
    "server_error", "not_mcp", "redirect", "too_large", "no_url", "stdio_unsupported", "zzz", null,
  ];

  it("says what happened and what to do next, and never says needs sign-in", () => {
    for (const code of codes) {
      const text = testOutcome({ ok: false, error: code, tools: null });
      expect(text.split(". ").length, String(code)).toBeGreaterThan(1);
      expect(text.toLowerCase(), String(code)).not.toContain("needs sign-in");
    }
    expect(testOutcome({ ok: true, error: null, tools: 1 })).toBe("Connected. The server answered with 1 tool.");
    expect(testOutcome({ ok: true, error: null })).toBe("Connected. The server answered.");
  });

  it("reads an API way as off only when the status route answered null", () => {
    expect(apiWay(undefined)).toBe("waiting");
    expect(apiWay(null)).toBe("off");
    expect(apiWay({ connected: false })).toBe("open");
    // A failed read is not "off": the card says it cannot check.
    expect(apiWay(undefined, true)).toBe("unknown");
    expect(apiWay({ connected: true }, true)).toBe("open");
  });

  it("sends each app way to its own place, never into the WhatsApp app", () => {
    const row = (label: string) => card(label).app!;
    expect(appLink(row("Email account")).href).toBe("/email?connect=1");
    // INT-SHAPE: a connected row never asks to connect again.
    expect(appLink(row("Email account"), true)).toEqual({ label: "Open Email", href: "/email" });
    expect(appLink(row("WhatsApp Business"), true).label).toBe("Manage numbers");
    expect(appLink(row("Zoho CRM")).href).toBe("/crm?tab=settings&section=setup");
    expect(appLink(row("WhatsApp Business")).href).toBe("/integrations?service=whatsapp&view=browse");
    expect(keyLink(card("Google Maps").key_row!).href).toBe("/integrations?service=google-maps&view=browse");
    for (const c of cards) {
      if (c.app) expect(appLink(c.app).href.startsWith("/whatsapp")).toBe(false);
    }
  });
});
