// FLOW-3 (task 5242): one state and one act for an API connection, on each
// surface (`integrations_console.md` §3.11.2). One case for each state.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: () => undefined, replace: () => undefined }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/integrations",
}));

import { connector } from "@/lib/connectors";

import { BOOKS_PROVIDER, SALESFORCE_PROVIDER, parseBooksStatus } from "../lib/apiConnect";
import { buildCards } from "../lib/catalog";
import { actOffer, connectionAct, parseAttention, plainLabel, rowAct, sourceName, type AttentionKeys } from "../lib/connectionActs";
import { rowLabel, statusPills, type Connection } from "../lib/connections";
import { ConnectApiBody } from "./ApiConnect";
import { ProviderCard, type CardActions } from "./CatalogView";
import ConnectionList from "./ConnectionList";
import { SheetBody } from "./ConnectionSheet";

const noop = () => undefined;
const missing = { scopes: [{ id: "s1", title: "Items" }, { id: "s2", title: "Contacts" }], operations: [] };

interface Case {
  name: string;
  keys: AttentionKeys;
  /** The `status` of the list row. It never decides what a surface draws. */
  status: Connection["status"];
  chip: string;
  line: string;
  button: string;
}

const CASES: Case[] = [
  { name: "reconnect, token_refused", keys: { attention: "reconnect", reasons: ["token_refused"] }, status: "needs_reconnect",
    chip: "Needs reconnect", line: "Zoho Books needs a new sign-in.", button: "Connect again" },
  { name: "reconnect, operations_changed", keys: { attention: "reconnect", reasons: ["operations_changed", "missing_scope"] }, status: "needs_reconnect",
    chip: "Needs reconnect", line: "The actions of Zoho Books changed and need a new approval.", button: "Connect again" },
  { name: "reconnect, template_unavailable", keys: { attention: "reconnect", reasons: ["template_unavailable"] }, status: "error",
    chip: "Needs reconnect", line: "cannot load the setup of Zoho Books.", button: "Connect again" },
  { name: "reconnect, connection_error", keys: { attention: "reconnect", reasons: ["connection_error"] }, status: "error",
    chip: "Needs reconnect", line: "Zoho Books does not work now.", button: "Connect again" },
  { name: "more_access", keys: { attention: "more_access", reasons: ["missing_scope"], missing }, status: "needs_reconnect",
    chip: "Needs more access", line: "Zoho Books needs new access for Items and Contacts. The rest keeps working.", button: "Give more access" },
  { name: "disconnected", keys: { attention: "disconnected", reasons: ["disconnected"] }, status: "disconnected",
    chip: "Disconnected", line: "", button: "Connect again" },
];
const LIVE: AttentionKeys = { attention: "none", reasons: [] };

const row = (keys: AttentionKeys, status: Connection["status"], over: Partial<Connection> = {}): Connection => ({
  id: "api:zoho_books:1", kind: "oauth", provider: BOOKS_PROVIDER, label: "Zoho Books", owning_app: "integrations",
  scope: "org", owner: null, status, last_sync_at: null, last_error: null, setup_href: "/integrations",
  can_disconnect: true, detail: {}, ...keys, ...over,
});

const list = (r: Connection, canManage: boolean) =>
  renderToStaticMarkup(createElement(ConnectionList, { rows: [r], total: 1, loading: false, canManage, onOpen: noop }));
const sheet = (r: Connection, canManage: boolean) =>
  renderToStaticMarkup(createElement(SheetBody, { row: r, canManage, onNavigate: noop, onDisconnect: noop, onTest: noop }));
const status = (keys: AttentionKeys, s: string | null) => parseBooksStatus({ connected: s === "connected", status: s, ...keys });
const books = buildCards().find((c) => c.label === "Zoho Books")!;
const card = (r: Connection | null, canConnect: boolean, st: ReturnType<typeof status> | null = null) => {
  const actions: CardActions = {
    canConnect, salesforce: "open", books: "open", apiStatus: { zoho_books: st }, onMcp: noop, onApi: noop, onGo: noop,
  };
  return renderToStaticMarkup(createElement(ProviderCard, { card: books, rows: r ? [r] : [], tested: new Set<string>(), actions }));
};
const dialog = (st: ReturnType<typeof status> | null) =>
  renderToStaticMarkup(
    createElement(ConnectApiBody, {
      apis: [connector(BOOKS_PROVIDER)!], status: st, busyId: null, error: null, onConnect: noop, onManage: noop, onCustom: noop,
    }),
  );

describe.each(CASES)("$name", ({ keys, status: s, chip, line, button }) => {
  const r = row(keys, s);
  const surfaces = {
    row: list(r, true),
    "side panel": sheet(r, true),
    card: card(r, true),
    "card with its status": card(null, true, status(keys, s)),
    dialog: dialog(status(keys, s)),
  };

  it.each(Object.entries(surfaces))("the %s shows the chip, the line and the one act", (_name, out) => {
    expect(out).toContain(chip);
    if (line) expect(out).toContain(line);
    else expect(out).not.toContain("data-act-line");
    expect(out.split(`>${button}<`)).toHaveLength(2);
    expect(out).not.toContain("Ask an admin");
    expect(out).not.toContain(">Manage");
    expect(out).not.toContain("The last sync failed");
  });

  it("tells a member who cannot connect to ask, with no button", () => {
    for (const out of [list(r, false), sheet(r, false), card(r, false)]) {
      expect(out).toContain(chip);
      expect(out).toContain("Ask an admin to connect it again.");
      expect(out).not.toContain(button + "<");
    }
  });
});

describe("a live connection", () => {
  it("asks for nothing on each surface, and the list row and panel show no act", () => {
    const r = row(LIVE, "connected");
    for (const out of [list(r, true), sheet(r, true), card(r, true), dialog(status(LIVE, "connected"))]) {
      expect(out).toContain("Connected");
      expect(out).not.toContain("Connect again");
      expect(out).not.toContain("data-act-line");
    }
    for (const out of [list(r, true), sheet(r, true)]) expect(out).not.toContain("data-api-reconnect");
    expect(card(r, true)).toContain("Manage API");
    expect(dialog(status(LIVE, "connected"))).toContain("Manage");
  });
});

describe("a new sign-in of a live connection", () => {
  const panel = (r: Connection, canManage: boolean) =>
    renderToStaticMarkup(createElement(SheetBody, { row: r, canManage, onNavigate: noop, onDisconnect: noop, onTest: noop, onApiReconnect: noop }));
  it("is a quiet button of the panel, for a manager and an API with a sign-in here", () => {
    const live = row(LIVE, "connected");
    expect(panel(live, true)).toContain("Sign in again");
    expect(panel(live, false)).not.toContain("Sign in again");
    expect(panel(row(LIVE, "connected", { provider: "api:acme_erp" }), true)).not.toContain("Sign in again");
    expect(panel(row({ attention: "reconnect" }, "needs_reconnect"), true)).not.toContain("Sign in again");
  });
  it("says that the chat reads the connection only while it works", () => {
    const line = "The chat can read this connection.";
    expect(sheet(row(LIVE, "connected"), true)).toContain(line);
    expect(sheet(row({ attention: "more_access", missing }, "needs_reconnect"), true)).toContain(line);
    for (const attention of ["reconnect", "disconnected"] as const) expect(sheet(row({ attention }, "connected"), true)).not.toContain(line);
  });
});

describe("the names on the Integrations screens", () => {
  it("drop the mark of an API connection", () => {
    expect(["api:zoho_books", "api:salesforce", "api:acme_erp", "github"].map(sourceName)).toEqual(["Zoho Books", "Salesforce", "Acme erp", "GitHub"]);
    expect(plainLabel({ provider: "api:acme_erp", label: "Api:Acme Erp" })).toBe("Acme Erp");
    expect(rowLabel(row(LIVE, "connected", { provider: "api:erp", label: "Api:Erp" }))).toBe("Erp");
  });
});

describe("no connection yet", () => {
  it("offers Connect with no chip", () => {
    expect(card(null, true, status(LIVE, null))).toContain("Connect by API");
    expect(card(null, true, status(LIVE, null))).not.toContain(">Connected<");
    for (const out of [dialog(null), dialog(status(LIVE, null))]) {
      expect(out).toContain('data-api-connect="connect"');
      expect(out).not.toContain("Connected");
    }
  });
});

describe("a sign-in with no organization picked", () => {
  const waiting = status({ attention: "finishing", reasons: ["pick_organization"] }, null);
  it("shows Finish setup on the card and in the dialog", () => {
    for (const out of [card(null, true, waiting), dialog(waiting)]) {
      expect(out).toContain("Finish setup");
      expect(out).toContain("Not finished");
      expect(out).toContain("no Zoho Books organization is picked yet");
    }
  });
});

describe("the status answer wins on the card", () => {
  it("over a list row that says another state", () => {
    const out = card(row({ attention: "disconnected" }, "disconnected"), true, status({ attention: "finishing" }, "disconnected"));
    expect(out).toContain("Finish setup");
    expect(out).not.toContain("Disconnected");
  });
});

describe("the table", () => {
  it("guesses nothing for a gateway that names no state, or an unknown one", () => {
    for (const keys of [{}, { attention: null }, { attention: "soon" as never }]) {
      expect(rowAct(row(keys, "needs_reconnect"))).toBeNull();
      expect(actOffer(row(keys, "needs_reconnect"), true)).toBeNull();
    }
  });

  it("reads the keys safely", () => {
    expect(parseAttention({ attention: "__proto__", reasons: ["a", 1], missing: { scopes: [{ id: "x" }, 3], operations: "no" } })).toEqual({
      attention: null, reasons: ["a"], missing: { scopes: [{ id: "x", title: "x" }], operations: [] },
    });
    expect(connectionAct({ attention: "more_access" }, "Zoho Books")!.line).toBe("Zoho Books needs new access. The rest keeps working.");
  });

  it("gives no button to an API with no sign-in here, and no act to another kind of row", () => {
    // The label is the one that the gateway sends (`_registry_label`).
    const own = row({ attention: "reconnect", reasons: ["operations_changed"] }, "needs_reconnect", { provider: "api:acme_erp", label: "Api:Acme Erp" });
    for (const manager of [true, false]) {
      expect(actOffer(own, manager)).toBeNull();
      for (const out of [list(own, manager), sheet(own, manager)]) {
        expect(out).toContain("The actions of Acme Erp changed and need a new approval.");
        expect(out).not.toContain("Api:");
        expect(out).not.toContain("Connect again<");
        expect(out).not.toContain("Ask an admin");
      }
    }
    expect(actOffer(row({ attention: "reconnect" }, "needs_reconnect", { provider: SALESFORCE_PROVIDER }), true)).toBe("button");
    expect(rowAct(row({ attention: "reconnect" }, "needs_reconnect", { provider: "zoho" }))).toBeNull();
  });

  it("counts a row in the filter that its chip says", () => {
    const rows = [row({ attention: "reconnect" }, "error"), row({ attention: "disconnected" }, "disconnected"), row(LIVE, "connected")];
    expect(statusPills(rows, "all").map((p) => [p.id, p.count])).toEqual([
      ["all", 3], ["connected", 1], ["needs_reconnect", 1], ["disconnected", 1],
    ]);
  });
});
