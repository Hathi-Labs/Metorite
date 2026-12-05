// WS-54 IN-10a: what uses a connection, in the sheet and in the disconnect dialog.
// The runner has no DOM, so the sheet is rendered to a string.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { SheetBody } from "../components/ConnectionSheet";
import { apiDisconnectCopy } from "./apiConnect";
import { RULE_GOES_TOO, RULE_MAY_GO, disconnectCopy } from "./connections";
import { row } from "./testRows";
import {
  NO_USERS_LINE,
  disconnectUsersText,
  hasUsersList,
  parseConnectionUsers,
  stopLine,
  usersKey,
  usersStatus,
  type ConnectionUsers,
} from "./usedBy";

const noop = () => undefined;

/** Two apps and one workflow, all of which the member may open. */
const THREE = {
  available: true,
  listable: true,
  items: [
    { kind: "app", id: "a1", name: "Board" },
    { kind: "app", id: "a2", name: "Ledger" },
    { kind: "workflow", id: "w1", name: "Nightly sync" },
  ],
  total: { app: 2, workflow: 1, skill: 0 },
  hidden: { app: 0, workflow: 0, skill: 0 },
};

const NONE = {
  available: true,
  listable: true,
  items: [],
  total: { app: 0, workflow: 0, skill: 0 },
  hidden: { app: 0, workflow: 0, skill: 0 },
};

const users = (raw: unknown) => parseConnectionUsers(raw) as ConnectionUsers;

const sheet = (r = row(), u: ConnectionUsers | null = null) =>
  renderToStaticMarkup(
    createElement(SheetBody, {
      row: r,
      canManage: true,
      onNavigate: noop,
      onDisconnect: noop,
      onTest: noop,
      users: u,
    }),
  );

describe("the answer of the route", () => {
  it("reads the items and the counts, and only its own shape", () => {
    const u = users(THREE);
    expect(u.items.map((i) => i.name)).toEqual(["Board", "Ledger", "Nightly sync"]);
    expect(u.total).toEqual({ app: 2, workflow: 1, skill: 0 });
    const odd = users({
      ...THREE,
      items: [{ kind: "secret", id: "x", name: "No" }, { kind: "app", id: 4, name: "No" }, null],
      total: { app: -1, workflow: "2", skill: 1.5 },
    });
    expect(odd.items).toEqual([]);
    expect(odd.total).toEqual({ app: 0, workflow: 0, skill: 0 });
  });

  it("is null with the flag off, for a row with no list, and for a bad shape", () => {
    expect(parseConnectionUsers({ available: false })).toBeNull();
    expect(parseConnectionUsers({ ...NONE, listable: false })).toBeNull();
    expect(parseConnectionUsers(null)).toBeNull();
    expect(parseConnectionUsers("x")).toBeNull();
  });

  it("reads only a registry or an MCP row, under the integrations cache prefix", () => {
    expect(hasUsersList(row())).toBe(true);
    expect(hasUsersList(row({ kind: "mcp", id: "mcp:tally" }))).toBe(true);
    for (const kind of ["mailbox", "whatsapp", "api_key"] as const) {
      expect(hasUsersList(row({ kind }))).toBe(false);
    }
    expect(usersKey("zoho:1").startsWith("integrations:")).toBe(true);
  });
});

describe("the count sentence", () => {
  it("says the exact words, and pluralises each kind", () => {
    expect(stopLine(users(THREE))).toBe("2 apps and 1 workflow stop working.");
    const many = { ...NONE, total: { app: 2, workflow: 3, skill: 0 } };
    expect(stopLine(users(many))).toBe("2 apps and 3 workflows stop working.");
    const skills = { ...NONE, total: { app: 1, workflow: 2, skill: 4 } };
    expect(stopLine(users(skills))).toBe("1 app, 2 workflows and 4 skills stop working.");
    const one = { ...NONE, total: { app: 0, workflow: 0, skill: 1 } };
    expect(stopLine(users(one))).toBe("1 skill stops working.");
    expect(stopLine(users(NONE))).toBeNull();
  });
});

describe("the sheet lists what uses the connection", () => {
  it("lists two apps and one workflow of the connection", () => {
    const html = sheet(row(), users(THREE));
    expect(html).toContain("data-used-by");
    expect(html).toContain("2 apps and 1 workflow stop working.");
    for (const part of ["Board (App)", "Ledger (App)", "Nightly sync (Workflow)"]) {
      expect(html).toContain(part);
    }
  });

  it("shows an item that the member cannot open as a count, never a name", () => {
    const hidden = users({
      ...THREE,
      items: THREE.items.slice(0, 1),
      total: { app: 2, workflow: 1, skill: 1 },
      hidden: { app: 1, workflow: 1, skill: 1 },
    });
    const html = sheet(row(), hidden);
    expect(html).toContain("Board (App)");
    expect(html).toContain("3 more that you cannot open.");
    expect(html).not.toContain("Ledger");
  });

  it("says that nothing uses a connection with no users", () => {
    expect(sheet(row(), users(NONE))).toContain(NO_USERS_LINE);
  });

  it("draws nothing new while the route is dark, and nothing for a mailbox or a key", () => {
    expect(sheet(row(), null)).not.toContain("data-used-by");
    expect(sheet(row({ kind: "mailbox", provider: "gmail" }), users(THREE))).not.toContain(
      "data-used-by",
    );
    expect(sheet(row({ kind: "api_key", provider: "apollo" }), users(THREE))).not.toContain(
      "data-used-by",
    );
    // An API connection keeps its line of API-5 while the route is dark.
    const api = row({ provider: "api:zoho_books", label: "Zoho Books" });
    expect(sheet(api, null)).toContain("No app, workflow or chat tool uses this connection yet.");
  });
});

describe("the disconnect dialog names the users, and asks once", () => {
  it("names two apps and one workflow in the one dialog", () => {
    const copy = disconnectCopy(row(), users(THREE));
    expect(copy.title).toBe("Disconnect Zoho?");
    expect(copy.body).toBe(
      "The synced records stay, read-only. 2 apps and 1 workflow stop working. " +
        "These stop: Board, Ledger and Nightly sync.",
    );
    const mcp = disconnectCopy(row({ kind: "mcp", id: "mcp:tally", provider: "mcp" }), users(THREE));
    expect(mcp.body).toContain("Agents stop using it. 2 apps and 1 workflow stop working.");
  });

  it("one MCP confirm says the rule goes and names the users (task 5189 + IN-10a)", () => {
    const mcpRow = row({ kind: "mcp", id: "mcp:tally", provider: "mcp" });
    const copy = disconnectCopy(mcpRow, users(THREE), "ready", { rule: "ruled" });
    expect(copy.title).toBe("Remove this MCP server?");
    expect(copy.body).toBe(
      `Agents stop using it. ${RULE_GOES_TOO} 2 apps and 1 workflow stop working. ` +
        "These stop: Board, Ledger and Nightly sync.",
    );
    const unknown = disconnectCopy(mcpRow, users(THREE), "ready", { rule: "unknown" }).body;
    expect(unknown).toContain(RULE_MAY_GO);
    expect(unknown).toContain("These stop: Board, Ledger and Nightly sync.");
  });

  it("counts what the member cannot open, and names none of it", () => {
    const text = disconnectUsersText(
      users({ ...NONE, total: { app: 2, workflow: 0, skill: 0 }, hidden: { app: 2, workflow: 0, skill: 0 } }),
    );
    expect(text).toBe("2 apps stop working. 2 more that you cannot open.");
  });

  it("asks with no list when nothing uses it, or while the route is dark", () => {
    expect(disconnectCopy(row(), users(NONE))).toEqual(disconnectCopy(row()));
    expect(disconnectCopy(row(), null)).toEqual(disconnectCopy(row()));
    expect(disconnectCopy(row()).body).toBe("The synced records stay, read-only.");
  });

  it("gives a mailbox or a key row no list, whatever the answer", () => {
    const key = row({ kind: "api_key", provider: "apollo", detail: { key_names: "apollo:api_key" } });
    expect(disconnectCopy(key, users(THREE))).toEqual(disconnectCopy(key));
  });

  it("puts the users in the words of an API connection", () => {
    const api = row({ provider: "api:zoho_books", label: "Zoho Books" });
    const copy = disconnectCopy(api, users(THREE));
    expect(copy.body).toContain("2 apps and 1 workflow stop working. These stop: Board");
    expect(copy.body).not.toContain("Nothing uses this connection now");
    expect(disconnectCopy(api, null)).toEqual(apiDisconnectCopy(api));
  });

  it("says the list did not load, never that nothing stops, on an error only", () => {
    const api = row({ provider: "api:zoho_books", label: "Zoho Books" });
    const said = "The list of what uses this connection did not load.";
    expect(disconnectCopy(api, null, "error").body).toContain(said);
    expect(disconnectCopy(api, null, "error").body).not.toContain("Nothing uses this connection now");
  });

  it("shows main's words while the first read is in flight", () => {
    const api = row({ provider: "api:zoho_books", label: "Zoho Books" });
    expect(disconnectCopy(api, null, "loading")).toEqual(disconnectCopy(api, null, "off"));
    expect(disconnectCopy(api, null, "loading").body).not.toContain("did not load");
    expect(disconnectCopy(api, null, "loading").title).toBe("Disconnect Zoho Books?");
    const html = renderToStaticMarkup(
      createElement(SheetBody, { row: api, canManage: true, onNavigate: noop, onDisconnect: noop, onTest: noop, users: null, usersStatus: "loading" }),
    );
    expect(html).not.toContain("did not load");
  });

  it("keeps the old words with the flag off, and the list when it is ready", () => {
    const api = row({ provider: "api:zoho_books", label: "Zoho Books" });
    expect(disconnectCopy(api, null, "off")).toEqual(apiDisconnectCopy(api));
    expect(disconnectCopy(api, null, "off").body).toContain("Nothing uses this connection now, so nothing stops.");
    const ready = disconnectCopy(api, users(THREE), "ready");
    expect(ready.body).toContain("2 apps and 1 workflow stop working. These stop: Board");
  });

  it("shows the did-not-load line in the sheet of an API row on an error", () => {
    const api = row({ provider: "api:zoho_books", label: "Zoho Books" });
    const html = renderToStaticMarkup(
      createElement(SheetBody, {
        row: api,
        canManage: true,
        onNavigate: noop,
        onDisconnect: noop,
        onTest: noop,
        users: null,
        usersStatus: "error",
      }),
    );
    expect(html).toContain("The list of what uses this connection did not load.");
    expect(html).not.toContain("No app, workflow or chat tool uses this connection yet.");
  });

  it("reads the state of the cached resource", () => {
    expect(usersStatus({ data: undefined, error: null })).toBe("loading");
    expect(usersStatus({ data: undefined, error: "x" })).toBe("error");
    expect(usersStatus({ data: null, error: null })).toBe("off");
    expect(usersStatus({ data: users(THREE), error: null })).toBe("ready");
  });
});
