// WS-54 IN-8c (D98): Connect, Reconnect and the acts-as label of an OAuth MCP
// server. Row O10 of `integrations_console.md` §3.6.11, the console half.
//
// The runner has no DOM, so each component is rendered to a string, as in
// `console.test.ts`. The rules themselves are pure functions in
// `lib/connections.ts`.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  APP_LABEL,
  EMPTY_MCP_FORM,
  actsAsLine,
  addMcpAsk,
  connectDialogCopy,
  consentReturn,
  mcpConnect,
  OWN_APP_NEEDED,
  ownAppCopy,
  ownClientBody,
  panelPlan,
  parseMcpOAuthClient,
  prefilledMcpForm,
  startErrorMessage,
  withoutAddMcp,
  type Connection,
} from "../lib/connections";
import { row } from "../lib/testRows";
import { McpFormFields } from "./AddMcpModal";
import ConnectionList from "./ConnectionList";
import { McpOwnAppFields } from "./McpOwnApp";
import { SheetBody } from "./ConnectionSheet";

const noop = () => undefined;
const NOW = Date.parse("2026-10-14T12:00:00Z");
const ADMIN = "dana@fracktal.test";

/** An MCP row as the gateway sends it with the flag on. */
const mcp = (over: Partial<Connection> = {}): Connection =>
  row({
    id: "mcp:notion",
    kind: "mcp",
    provider: "mcp",
    label: "Notion",
    owning_app: "integrations",
    setup_href: "/integrations",
    detail: { name: "notion", host: "mcp.notion.com", always_confirm: "true" },
    acts_as: ADMIN,
    can_connect: true,
    ...over,
  });

/** The same row with the flag off: the gateway sends neither key. */
const dark = (over: Partial<Connection> = {}): Connection => {
  const r = mcp(over);
  delete r.acts_as;
  delete r.can_connect;
  return r;
};

const sheet = (r: Connection, over: Partial<Parameters<typeof SheetBody>[0]> = {}) =>
  renderToStaticMarkup(
    createElement(SheetBody, {
      row: r,
      canManage: true,
      onNavigate: noop,
      onDisconnect: noop,
      onTest: noop,
      onConnect: noop,
      now: NOW,
      ...over,
    }),
  );

const list = (rows: Connection[]) =>
  renderToStaticMarkup(
    createElement(ConnectionList, { rows, total: rows.length, loading: false, onOpen: noop, now: NOW }),
  );

describe("the acts-as label (O10)", () => {
  it("reads Acts as <admin> at <host>", () => {
    expect(actsAsLine(mcp())).toBe(`Acts as ${ADMIN} at mcp.notion.com`);
    // No host in the row: the label names the server.
    expect(actsAsLine(mcp({ detail: { name: "notion" } }))).toBe(`Acts as ${ADMIN} at Notion`);
  });

  it("is absent on a header server, on another kind, and with the flag off", () => {
    expect(actsAsLine(mcp({ acts_as: null }))).toBeNull();
    expect(actsAsLine(mcp({ acts_as: "  " }))).toBeNull();
    expect(actsAsLine(row({ acts_as: ADMIN }))).toBeNull();
    expect(actsAsLine(dark())).toBeNull();
  });

  it("shows on the console row and in its side panel", () => {
    expect(list([mcp()])).toContain(`Acts as ${ADMIN} at mcp.notion.com`);
    expect(sheet(mcp())).toContain(`Acts as ${ADMIN} at mcp.notion.com`);
  });

  it("draws the admin as text, so markup in it never runs", () => {
    const evil = '<img src=x onerror="alert(1)">@x.test';
    for (const html of [list([mcp({ acts_as: evil })]), sheet(mcp({ acts_as: evil }))]) {
      expect(html).not.toContain("<img");
      expect(html).toContain("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;@x.test");
    }
  });
});

describe("Connect and Reconnect", () => {
  it("offers Connect on a server with no consent yet", () => {
    const fresh = mcp({ acts_as: null });
    expect(mcpConnect(fresh, true)).toBe("connect");
    const html = sheet(fresh);
    expect(html).toContain('data-mcp-connect="connect"');
    expect(html).toMatch(/>Connect</);
  });

  it("offers Reconnect on a connected OAuth server, and on one that needs it", () => {
    expect(mcpConnect(mcp(), true)).toBe("reconnect");
    const needs = mcp({ status: "needs_reconnect", last_error: "invalid_grant" });
    expect(mcpConnect(needs, true)).toBe("reconnect");
    const html = sheet(needs);
    expect(html).toContain('data-mcp-connect="reconnect"');
    expect(html).toMatch(/>Reconnect</);
    expect(html).toContain("The sign-in was revoked. Connect again.");
    // The old link would only open this page again, so it is gone.
    expect(html).not.toContain("Connect again</");
    expect(panelPlan(needs, true).reconnect).toBe(false);
  });

  it("shows the sign-in state and Connect on a URL row that the server asked to sign in (task 3866)", () => {
    const asked = mcp({ acts_as: null, status: "needs_reconnect", last_error: "needs_signin" });
    expect(mcpConnect(asked, true)).toBe("connect");
    const html = sheet(asked);
    expect(html).toContain("This server asks for a sign-in. Connect it to start.");
    expect(html).toContain('data-mcp-connect="connect"');
    expect(html).toMatch(/>Connect</);
    expect(html).toContain("Needs reconnect");
    expect(mcpConnect(asked, false)).toBeNull();
  });

  it("shows the consent as loading while it starts", () => {
    const html = sheet(mcp(), { connecting: true });
    expect(html).toMatch(/data-mcp-connect="reconnect"[^>]*disabled|disabled[^>]*data-mcp-connect="reconnect"/);
  });

  it("shows nothing new to a member without integrations:manage", () => {
    expect(mcpConnect(mcp(), false)).toBeNull();
    const html = sheet(mcp(), { canManage: false });
    expect(html).not.toContain("data-mcp-connect");
    // The label is a fact about the connection, and the reader still sees it.
    expect(html).toContain(`Acts as ${ADMIN}`);
  });

  it("shows nothing new when the gateway offers no consent (the flag is off)", () => {
    for (const r of [dark(), mcp({ can_connect: false, acts_as: null })]) {
      expect(mcpConnect(r, true)).toBeNull();
      const html = sheet(r);
      expect(html).not.toContain("data-mcp-connect");
      expect(html).not.toContain("data-acts-as");
    }
    expect(list([dark()])).not.toContain("data-acts-as");
    // The flag off keeps the plan of IN-4: a needs-reconnect row keeps its link.
    expect(panelPlan(dark({ status: "needs_reconnect" }), true).reconnect).toBe(true);
  });

  it("never offers a consent on a row that is not an MCP server", () => {
    expect(mcpConnect(row({ can_connect: true }), true)).toBeNull();
    expect(mcpConnect(mcp({ id: "x", detail: {} }), true)).toBeNull();
  });
});

describe("the Connect dialog (§3.6.9)", () => {
  it("says, before the consent, that every member's agents use it as the admin", () => {
    const c = connectDialogCopy(mcp({ acts_as: null }), ADMIN, "connect");
    expect(c.title).toBe("Connect Notion?");
    expect(c.body).toContain(`acts as ${ADMIN} at mcp.notion.com`);
    expect(c.body).toContain(`The assistant uses it as ${ADMIN} for every member in your organization.`);
    expect(c.confirmLabel).toBe("Open the sign-in");
  });

  it("says that each tool runs with no card, unless the server always confirms (MCP-NC1)", () => {
    const loose = connectDialogCopy(
      mcp({ acts_as: null, detail: { name: "notion", host: "mcp.notion.com", always_confirm: "false" } }),
      ADMIN,
      "connect",
    );
    expect(loose.note).toContain("Each tool runs with no approval.");
    expect(loose.note).toContain(`what ${ADMIN} can read and change at mcp.notion.com`);
    expect(loose.note).not.toContain("read-only");
    const strict = connectDialogCopy(mcp({ acts_as: null }), ADMIN, "connect");
    expect(strict.note).toContain("set to always confirm");
    expect(strict.note).toContain("If you turn that switch off, each tool runs with no approval.");
  });

  it("names the admin it acts as now, when another admin reconnects", () => {
    const other = connectDialogCopy(mcp(), "sam@fracktal.test", "reconnect");
    expect(other.title).toBe("Reconnect Notion?");
    expect(other.body).toContain(`It acts as ${ADMIN} now. After your sign-in, it acts as you.`);
    const same = connectDialogCopy(mcp(), ADMIN.toUpperCase(), "reconnect");
    expect(same.body).not.toContain("acts as you");
  });

  it("is a ConfirmDialog of the view, with the error inside it", () => {
    const view = readFileSync(join(__dirname, "ConnectionsView.tsx"), { encoding: "utf-8" });
    expect(view).toMatch(/connectCopy && \(\s*<ConfirmDialog/);
    expect(view).toContain("note={connectCopy.note}");
    expect(view).toContain("window.location.assign(url)");
    // The URL comes from the BFF only. The view builds none.
    expect(view).not.toMatch(/authorize\?|redirect_uri|code_challenge/);
  });
});

describe("the words around the consent", () => {
  it("names a refused start, and any other code still gets a sentence", () => {
    // IN-8e (§3.6.12): a refusal of registration says that the server needs
    // the company's own app.
    expect(startErrorMessage("no_registration")).toBe(
      "This server does not let Metorite register as a client. It needs your company's own app.",
    );
    expect(startErrorMessage("registration_failed")).toContain("It needs your company's own app.");
    for (const code of ["bad_client", "client_changed", "client_secret_required"]) {
      expect(startErrorMessage(code), code).not.toBe("Metorite cannot start the sign-in.");
    }
    expect(startErrorMessage("not_available")).toBe("MCP sign-in is not on for your organization.");
    expect(startErrorMessage("<b>x</b>")).toBe("Metorite cannot start the sign-in.");
    expect(startErrorMessage(undefined)).toBe("Metorite cannot start the sign-in.");
  });

  it("reads the two return shapes of the callback, and names a listed server", () => {
    const p = (q: string) => new URLSearchParams(q);
    const rows = [mcp(), row()];
    expect(consentReturn(p("mcp_connected=notion"), rows)).toEqual({
      ok: true,
      title: "Notion is connected.",
    });
    expect(consentReturn(p("mcp_connect_error=access_denied"), rows)).toEqual({
      ok: false,
      title: "The sign-in was cancelled at the provider.",
    });
    expect(consentReturn(p("mcp_connect_error=x"), rows)?.ok).toBe(false);
    // A name that breaks the name rule is never echoed back.
    const odd = consentReturn(p("mcp_connected=%3Cscript%3E"), rows);
    expect(odd?.ok).toBe(false);
    expect(odd?.title).not.toContain("script");
    expect(consentReturn(p("view=keys"), rows)).toBeNull();
  });

  // Review of #1023: anybody can send a link with these params.
  const PROTO_KEYS = ["__proto__", "constructor", "toString", "hasOwnProperty", "valueOf"];
  const START_FALLBACK = "Metorite cannot start the sign-in.";
  const RETURN_FALLBACK = "The sign-in did not finish. Nothing was saved.";

  it("gives the generic text for a prototype key, never an object or a function", () => {
    for (const key of PROTO_KEYS) {
      expect(startErrorMessage(key), key).toBe(START_FALLBACK);
      const out = consentReturn(new URLSearchParams({ mcp_connect_error: key }), [mcp()]);
      expect(out, key).toEqual({ ok: false, title: RETURN_FALLBACK });
      expect(typeof out?.title, key).toBe("string");
    }
  });

  it("shows no connected toast for a name the list does not hold", () => {
    const out = consentReturn(new URLSearchParams("mcp_connected=evil-server"), [mcp()]);
    expect(out).toEqual({ ok: false, title: RETURN_FALLBACK });
    expect(out?.title).not.toContain("evil");
    // A row of another kind with a matching id is not a server.
    expect(consentReturn(new URLSearchParams("mcp_connected=c1"), [mcp(), row()])?.ok).toBe(false);
  });

  it("shows nothing at all while the gateway serves no MCP OAuth (the flag is off)", () => {
    for (const q of ["mcp_connected=notion", "mcp_connect_error=access_denied", "mcp_connect_error=__proto__"]) {
      const params = new URLSearchParams(q);
      expect(consentReturn(params, [dark()]), q).toBeNull();
      expect(consentReturn(params, [row()]), q).toBeNull();
      expect(consentReturn(params, []), q).toBeNull();
      expect(consentReturn(params, null), q).toBeNull();
    }
  });

  it("waits for the list before it reads the return", () => {
    const view = readFileSync(join(__dirname, "ConnectionsView.tsx"), { encoding: "utf-8" });
    expect(view).toMatch(/loadedRows === undefined\) return;/);
    expect(view).toContain("consentReturn(searchParams, loadedRows)");
  });
});

describe("the client call", () => {
  it("posts to the BFF start with a body only for the own client, and takes only an https URL", () => {
    const api = readFileSync(join(__dirname, "../lib/api.ts"), { encoding: "utf-8" });
    const fn = api.slice(api.indexOf("export async function startMcpOAuth"));
    // CRLF-safe: a Windows checkout has `\r\n` line ends.
    const body = fn.split(/\r?\n\}\r?\n/)[0];
    expect(body).toContain("/oauth/start`");
    expect(body).toContain('method: "POST"');
    // IN-8e: the one body is the own client, and only when there is one.
    expect(body.match(/body:/g)).toHaveLength(1);
    expect(body).toContain("own ? {");
    expect(body).toContain("body: JSON.stringify(own)");
    expect(body).toContain('startsWith("https://")');
  });
});

// ── IN-8e: the company's own client (§3.6.12) ─────────────────────────────

describe("use your own app", () => {
  const FORM = {
    redirectUri: "https://app.metorite.test/api/integrations/mcp/oauth/callback",
    clientId: "",
    hasSecret: false,
    tokenHost: "login.salesforce.com",
    error: "",
  };

  it("reads only an answer with an https redirect URI, and never a secret", () => {
    expect(
      parseMcpOAuthClient({
        redirect_uri: FORM.redirectUri,
        client_id: "3MVG9key",
        has_secret: true,
        token_host: "login.salesforce.com",
        error: "",
        client_secret: "SENTINEL",
      }),
    ).toEqual({ ...FORM, clientId: "3MVG9key", hasSecret: true });
    expect(parseMcpOAuthClient({ redirect_uri: "http://x.test/cb" })).toBeNull();
    expect(parseMcpOAuthClient(null)).toBeNull();
    expect(JSON.stringify(parseMcpOAuthClient({ redirect_uri: FORM.redirectUri, client_secret: "S" }))).not.toContain(
      '"S"',
    );
  });

  it("sends a body only with a client ID, and names the host the form showed", () => {
    expect(ownClientBody(FORM, { clientId: " ", secret: "s" })).toBeNull();
    expect(ownClientBody(null, { clientId: "k", secret: "s" })).toBeNull();
    // Review of #3216: a failed discovery sends no body, so no false client_changed.
    expect(ownClientBody({ ...FORM, tokenHost: "", error: "discovery_failed" }, { clientId: "k", secret: "s" })).toBeNull();
    expect(ownClientBody(FORM, { clientId: " 3MVG9key ", secret: " s " })).toEqual({
      client_id: "3MVG9key",
      client_secret: "s",
      token_host: "login.salesforce.com",
    });
  });

  it("names the host that gets the secret, and a stored secret", () => {
    const copy = ownAppCopy(FORM);
    expect(copy.label).toBe("Use your own app");
    expect(copy.goesTo).toBe("The secret goes only to login.salesforce.com.");
    expect(copy.secretPlaceholder).toBe("Client secret");
    expect(ownAppCopy({ ...FORM, hasSecret: true }).secretPlaceholder).toBe("Stored. Leave empty to keep it.");
    expect(ownAppCopy({ ...FORM, tokenHost: "", error: "discovery_failed" }).goesTo).toContain("does not send your app");
  });

  it("opens the section after a refusal of registration", () => {
    expect([...OWN_APP_NEEDED].sort()).toEqual(["no_registration", "registration_failed"]);
    const view = readFileSync(join(__dirname, "ConnectionsView.tsx"), { encoding: "utf-8" });
    expect(view).toContain("OWN_APP_NEEDED.has(code)) setOwnOpen(true)");
    expect(view).toContain("api.startMcpOAuth(name, ownClientBody(ownForm, ownInput))");
  });

  it("draws the redirect URI, the client ID and the secret field, with shared controls only", () => {
    const html = renderToStaticMarkup(
      createElement(McpOwnAppFields, {
        form: { ...FORM, clientId: "3MVG9key", hasSecret: true },
        value: { clientId: "3MVG9key", secret: "" },
        onChange: noop,
        open: true,
        onOpenChange: noop,
      }),
    );
    expect(html).toContain("Use your own app");
    expect(html).toContain(FORM.redirectUri);
    // INT-WALK-3: the URI wraps in full and is not a one-line field that cuts it.
    expect(html).toMatch(/data-testid="mcp-redirect-uri"[^>]*class="[^"]*break-all/);
    expect(html).toContain('value="3MVG9key"');
    expect(html).toContain('type="password"');
    expect(html).toContain("Stored. Leave empty to keep it.");
    expect(html).toContain("The secret goes only to login.salesforce.com.");
  });
});

// ── WS-STU I8a: Connect in place, the console half ───────────────────────
//
// Studio sends the browser to `/integrations?add=mcp&name=<server>&return=<path>`. The Add form
// opens with the name, and after the add the browser returns only to a path of this site under
// `/studio/` (`safeStudioReturn`). R7: M1, read `return` with no guard in `addMcpAsk`. "returns only
// under /studio/" goes red. M2, drop `initialName` from the form state. "fills the name in" goes red.

const ask = (over: Record<string, string> = {}) =>
  addMcpAsk(new URLSearchParams({ add: "mcp", name: "tally", return: "/studio/build?pkg=p1", ...over }));

describe("Connect in place (I8a)", () => {
  it("reads the name and the way back of Studio's ask", () => {
    expect(ask()).toEqual({ name: "tally", returnTo: "/studio/build?pkg=p1" });
    expect(ask({ name: "my-erp-2" })?.name).toBe("my-erp-2");
  });

  it("is no ask without add=mcp", () => {
    expect(addMcpAsk(new URLSearchParams("name=tally&return=/studio/build"))).toBeNull();
    expect(addMcpAsk(new URLSearchParams("add=key&name=tally"))).toBeNull();
    expect(addMcpAsk(new URLSearchParams(""))).toBeNull();
  });

  it("drops a name off the gateway's rule", () => {
    for (const bad of ["Tally", "bad_name", "a", "-x", "x-", "a/b", "<b>x</b>", "x".repeat(51)]) {
      expect(ask({ name: bad })?.name, bad).toBe("");
    }
  });

  it("returns only under /studio/, on this site", () => {
    for (const bad of [
      "/admin", "/integrations", "/studio", "//evil.example/studio/build", "/\\evil.example/studio/build",
      "https://evil.example/studio/build", "javascript:alert(1)", "/studio/../settings",
      "/studio/%2e%2e/admin", "",
    ]) {
      expect(ask({ return: bad })?.returnTo, bad).toBeNull();
    }
    expect(addMcpAsk(new URLSearchParams("add=mcp&name=tally"))?.returnTo).toBeNull();
  });

  it("fills the name in and leaves every other field empty", () => {
    const form = prefilledMcpForm("tally");
    expect(form).toEqual({ ...EMPTY_MCP_FORM, name: "tally" });
    expect(form.headerValue).toBe("");
    expect(prefilledMcpForm("Bad Name")).toEqual(EMPTY_MCP_FORM);
    const html = renderToStaticMarkup(createElement(McpFormFields, { form, onChange: noop }));
    expect(html).toContain('value="tally"');
  });

  it("the address drops the ask and keeps the view", () => {
    const params = new URLSearchParams({ view: "connections", add: "mcp", name: "tally", return: "/studio/build" });
    expect(withoutAddMcp("/integrations", params)).toBe("/integrations?view=connections");
    expect(withoutAddMcp("/integrations", new URLSearchParams("add=mcp"))).toBe("/integrations");
  });

  it("the page opens the form with the name and returns through the one guard", () => {
    const page = readFileSync(join(__dirname, "../page.tsx"), { encoding: "utf-8" });
    const modal = readFileSync(join(__dirname, "AddMcpModal.tsx"), { encoding: "utf-8" });
    expect(page).toContain("addMcpAsk(searchParams)");
    expect(page).toContain("initialName={prefill?.name}");
    // The one exit to Studio, after the guard.
    expect(page).toMatch(/const back = safeStudioReturn\(prefill\?\.returnTo\);[\s\S]{0,80}if \(back\) \{\s+window\.location\.assign\(back\);/);
    expect(page.match(/window\.location\.assign\(/g)).toHaveLength(2);
    expect(modal).toContain('useState<McpForm>(() => prefilledMcpForm(initialName ?? ""))');
    // Only a member who may add a server gets the form.
    expect(page).toMatch(/const askKey = ask && mcpOpen \?/);
  });

  it("a calendar row and a Drive row name their own app", () => {
    expect(APP_LABEL.calendar).toBe("Calendar");
    expect(APP_LABEL.knowledge).toBe("Knowledge");
    const cal = row({ id: "google_calendar:1", provider: "google_calendar", owning_app: "calendar",
      scope: "member", setup_href: "/calendar?settings=1" });
    expect(panelPlan(cal, true)).toMatchObject({ openLabel: "Open in Calendar", href: "/calendar?settings=1" });
  });
});

