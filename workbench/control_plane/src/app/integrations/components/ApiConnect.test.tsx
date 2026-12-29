// API-5: the parts of the API connections flow, drawn as functions.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { connector } from "@/lib/connectors";

import {
  BOOKS_PROVIDER,
  EMPTY_SALESFORCE_FORM,
  SALESFORCE_PROVIDER,
  SALESFORCE_STEPS,
  parseBooksStatus,
  parseSalesforceStatus,
  pickCopy,
  pickErrorText,
  pickIsOver,
  startErrorText,
  type ResultCard,
} from "../lib/apiConnect";
import { connectionAct, type Attention } from "../lib/connectionActs";
import {
  ApiConnectorRow,
  BooksPickBody,
  CONNECT_API_NOTE,
  ConnectApiBody,
  ConnectResultCardView,
  SalesforceConnectForm,
  UsedBySection,
} from "./ApiConnect";

const noop = () => {};
const act = (attention: Attention, exists = true) => connectionAct({ attention }, "Zoho Books", exists)!;
const books = connector(BOOKS_PROVIDER)!;
const html = (el: Parameters<typeof renderToStaticMarkup>[0]) => renderToStaticMarkup(el);

const CARD: ResultCard = {
  provider: BOOKS_PROVIDER,
  label: "Zoho Books",
  works_now: {
    unlocks: books.unlocks,
    owning_app: "integrations",
    apps: [],
    mira: "The chat cannot read Zoho Books yet. That comes in a later release.",
  },
  templates: [],
  build_offer: false,
  chat_reads: false,
};

describe("the row of a T1 API", () => {
  it("shows Connect and no state chip before a connect", () => {
    const out = html(createElement(ApiConnectorRow, { connector: books, act: act("none", false), onConnect: noop }));
    expect(out).toContain("Zoho Books");
    expect(out).toContain(books.unlocks);
    expect(out).toContain('data-api-connect="connect"');
    expect(out).toContain(">Connect<");
    expect(out).not.toContain("Connected");
  });

  it("says no later-release line for Zoho Books, which the chat reads since 2026-12-05 (task 5230)", () => {
    const out = html(createElement(ApiConnectorRow, { connector: books, act: act("none", false), onConnect: noop }));
    expect(out).not.toContain("data-chat-later");
    expect(out).not.toContain("cannot read Zoho Books");
  });

  it("shows Connected only for the connected row, with Manage", () => {
    const out = html(createElement(ApiConnectorRow, { connector: books, act: act("none"), onConnect: noop }));
    expect(out).toContain("Connected");
    expect(out).toContain(">Manage<");
  });

  it("shows the error of a refused start next to the row", () => {
    const out = html(
      createElement(ApiConnectorRow, { connector: books, act: act("none", false), error: "Zoho Books is not on.", onConnect: noop }),
    );
    expect(out).toContain('role="alert"');
    expect(out).toContain("Zoho Books is not on.");
  });
});

describe("Connect an API", () => {
  it("lists the T1 API first, then the old custom path", () => {
    const out = html(
      createElement(ConnectApiBody, {
        apis: [books],
        status: parseBooksStatus({ connected: true, status: "connected", attention: "none" }),
        busyId: null,
        error: null,
        onConnect: noop,
        onManage: noop,
        onCustom: noop,
      }),
    );
    expect(out).toContain(CONNECT_API_NOTE);
    expect(out.indexOf("Zoho Books")).toBeLessThan(out.indexOf("Add another API"));
    expect(out).toContain("Connected");
  });

  it("draws a status of null (no flag, or no right) as not connected", () => {
    const out = html(
      createElement(ConnectApiBody, { apis: [books], status: null, busyId: null, error: null, onConnect: noop, onManage: noop, onCustom: noop }),
    );
    expect(out).toContain('data-api-connect="connect"');
    expect(out).not.toContain("Connected");
  });
});

describe("the pick sheet", () => {
  const choices = [
    { id: "60001", name: "Acme India" },
    { id: "60002", name: "Acme Global" },
  ];
  const copy = pickCopy({ choices, previous_organization_id: null, attention: "none" });

  it("marks the organization that the connection holds, and no other one (FLOW-4)", () => {
    const sheet = (attention: Attention, previous: string | null, over = false) =>
      html(
        createElement(BooksPickBody, {
          choices, copy: pickCopy({ choices, previous_organization_id: previous, attention }),
          pickingId: null, error: null, over, onPick: noop, onStartAgain: noop,
        }),
      );
    const rowOf = (out: string, id: string) => out.split("data-books-choice=").find((p) => p.startsWith(`"${id}"`))!;
    const live = sheet("none", "60002");
    expect(rowOf(live, "60002")).toContain("In use now");
    expect(rowOf(live, "60001")).not.toContain("In use now");
    expect(live).not.toContain("data-books-previous");
    expect(sheet("reconnect", "60002")).toContain("Used before");
    // The old one is not in this account: no mark, and a note with its id.
    const gone = sheet("reconnect", "70009");
    expect(gone).toContain("data-books-previous");
    expect(gone).toContain("ID 70009");
    expect(gone).not.toContain("Used before");
    // A refused pick ends the pick, so the note with the old step goes.
    expect(sheet("reconnect", "70009", true)).not.toContain("data-books-previous");
    // The flag is off: the sheet of today.
    expect(sheet("none", null)).not.toMatch(/In use now|Used before|data-books-previous/);
  });

  it("lists each organization with one button, and saves nothing by itself", () => {
    const out = html(
      createElement(BooksPickBody, { choices, copy, pickingId: null, error: null, over: false, onPick: noop, onStartAgain: noop }),
    );
    expect(out).toContain("2 Zoho Books organizations");
    expect(out).toContain("Acme India");
    expect(out).toContain("Organization ID 60002");
    expect(out.match(/Use this one/g)).toHaveLength(2);
    expect(out).not.toContain("Connect Zoho Books again");
  });

  it("after a failed test read, disables every pick and offers a new connect (P1-A)", () => {
    const out = html(
      createElement(BooksPickBody, {
        choices,
        copy,
        pickingId: null,
        error: pickErrorText("test_read_failed"),
        over: pickIsOver("test_read_failed"),
        onPick: noop,
        onStartAgain: noop,
      }),
    );
    expect(out).toContain("Connect Zoho Books again with an account that can read invoices");
    expect(out).not.toContain("pick another");
    // Both "Use this one" buttons are off, and the new connect is on.
    const uses = out.split("Use this one").slice(0, -1);
    expect(uses).toHaveLength(2);
    for (const before of uses) expect(before.slice(before.lastIndexOf("<button"))).toContain('disabled=""');
    const again = out.slice(out.lastIndexOf("<button"));
    expect(again).toContain("data-books-start-again");
    expect(again).not.toContain('disabled=""');
  });

  it("holds the new connect against a second click while it starts", () => {
    const out = html(
      createElement(BooksPickBody, {
        choices,
        copy,
        pickingId: null,
        error: pickErrorText("invalid_pick"),
        over: true,
        restarting: true,
        onPick: noop,
        onStartAgain: noop,
      }),
    );
    const again = out.slice(out.lastIndexOf("<button"));
    expect(again).toContain("data-books-start-again");
    expect(again).toContain('disabled=""');
  });

  it("offers a new connect when the pick is over, and shows why", () => {
    const out = html(
      createElement(BooksPickBody, {
        choices,
        copy,
        pickingId: null,
        error: "This choice expired or belongs to another session. Connect Zoho Books again.",
        over: true,
        onPick: noop,
        onStartAgain: noop,
      }),
    );
    expect(out).toContain('role="alert"');
    expect(out).toContain("Connect Zoho Books again");
    expect(out.match(/disabled=""/g)?.length).toBeGreaterThanOrEqual(2);
  });
});

describe("the result card", () => {
  it("says what is true now and offers no step", () => {
    const out = html(createElement(ConnectResultCardView, { card: CARD, onNext: noop, onDismiss: noop }));
    expect(out).toContain('role="status"');
    expect(out).toContain("Zoho Books is connected.");
    // P1-B: no Mira line and no build offer while the chat cannot read it.
    expect(out).toContain("The chat cannot read Zoho Books yet. That comes in a later release.");
    expect(out).not.toContain("Mira can now");
    expect(out).not.toContain("Build an app");
    expect(out).toContain('aria-label="Close the result"');
    expect(out).not.toContain('role="dialog"');
  });
});

describe("used by", () => {
  it("says plainly that nothing uses the connection", () => {
    const out = html(
      createElement(UsedBySection, { usedBy: { names: [], line: "No app, workflow or chat tool uses this connection yet." } }),
    );
    expect(out).toContain("Used by");
    expect(out).toContain("No app, workflow or chat tool uses this connection yet.");
  });

  it("lists each name when something uses it", () => {
    const out = html(createElement(UsedBySection, { usedBy: { names: ["Revenue board"], line: "" } }));
    expect(out).toContain("<li");
    expect(out).toContain("Revenue board");
  });
});

// ── API-11: Salesforce (api_connections.md §2.13, SF8) ────────────────────

describe("Salesforce in Connect an API", () => {
  const apis = [books, connector(SALESFORCE_PROVIDER)!];
  const body = (salesforce: ReturnType<typeof parseSalesforceStatus> | null) =>
    html(
      createElement(ConnectApiBody, {
        apis,
        status: null,
        salesforce,
        busyId: null,
        error: null,
        onConnect: noop,
        onManage: noop,
        onCustom: noop,
      }),
    );

  it("shows no Salesforce row while its status route does not answer", () => {
    const out = body(null);
    expect(out).not.toContain(`data-api-connector="${SALESFORCE_PROVIDER}"`);
    expect(out).toContain(`data-api-connector="${BOOKS_PROVIDER}"`);
  });

  it("shows the Salesforce row when the status route answers", () => {
    const out = body(parseSalesforceStatus({ connected: false }));
    expect(out).toContain(`data-api-connector="${SALESFORCE_PROVIDER}"`);
    expect(out).toContain(">Connect<");
  });

  it("marks a connected Salesforce row", () => {
    const out = body(parseSalesforceStatus({ connected: true, status: "connected", attention: "none" }));
    expect(out).toContain(">Manage<");
  });

  const form = (over: Partial<Parameters<typeof SalesforceConnectForm>[0]> = {}) =>
    html(
      createElement(SalesforceConnectForm, {
        form: EMPTY_SALESFORCE_FORM,
        busy: false,
        fieldError: null,
        error: null,
        onChange: noop,
        onBack: noop,
        onSubmit: noop,
        ...over,
      }),
    );

  it("asks for the My Domain, the key and the secret, with the steps first", () => {
    const out = form();
    for (const step of SALESFORCE_STEPS) expect(out).toContain(step.replace(/'/g, "&#x27;"));
    expect(out).toContain("My Domain");
    expect(out).toContain("Consumer key");
    expect(out).toContain("Consumer secret");
    expect(out).toMatch(/type="password"/);
    expect(out).toContain("Connect Salesforce");
  });

  it("puts a field error under its field and marks the field", () => {
    const out = form({ fieldError: { field: "domain", text: "Type your My Domain." } });
    expect(out).toContain("Type your My Domain.");
    expect(out).toContain('aria-invalid="true"');
  });

  it("shows the refusal under the form, and waits while it connects", () => {
    expect(form({ error: "Salesforce refused the key." })).toContain("Salesforce refused the key.");
    const busy = form({ busy: true });
    expect(busy).toContain("Connecting…");
    expect(busy).toContain("disabled");
  });
});

describe("the intro of Connect an API (API-11 review)", () => {
  const intro = (salesforce: ReturnType<typeof parseSalesforceStatus> | null) =>
    html(
      createElement(ConnectApiBody, {
        apis: [books, connector(SALESFORCE_PROVIDER)!],
        status: null,
        salesforce,
        busyId: null,
        error: null,
        onConnect: noop,
        onManage: noop,
        onCustom: noop,
      }),
    );

  it("says that Zoho Books signs in as the admin, and names Salesforce only when it is listed", () => {
    const without = intro(null);
    expect(without).toContain("Zoho Books:");
    expect(without).not.toContain("Run As user");
    const withSf = intro(parseSalesforceStatus({}));
    expect(withSf).toContain("Zoho Books:");
    expect(withSf).toContain("Salesforce:");
    expect(withSf).toContain("Run As user");
    expect(withSf).not.toMatch(/signs in to Zoho as you\. The connection reads what your Zoho account can read\. When/);
  });
});

// ── AROH-API-CONNECT (task 6361): each card shows only its own start error ──

describe("the start error of Connect an API", () => {
  const apis = [books, connector(SALESFORCE_PROVIDER)!];
  const zohoError = startErrorText("zoho_not_configured");
  const body = (errorFor?: string) =>
    html(
      createElement(ConnectApiBody, {
        apis,
        status: null,
        salesforce: parseSalesforceStatus({ connected: false }),
        busyId: null,
        error: zohoError,
        ...(errorFor ? { errorFor } : {}),
        onConnect: noop,
        onManage: noop,
        onCustom: noop,
      }),
    );
  const rowOf = (out: string, provider: string) => {
    const start = out.indexOf(`data-api-connector="${provider}"`);
    const next = out.indexOf("data-api-connector=", start + 1);
    return out.slice(start, next === -1 ? undefined : next);
  };

  it("shows the Zoho error under the Zoho Books card only", () => {
    const out = body();
    expect(rowOf(out, BOOKS_PROVIDER)).toContain("Zoho sign-in");
    expect(rowOf(out, SALESFORCE_PROVIDER)).not.toContain("Zoho");
    expect(rowOf(out, SALESFORCE_PROVIDER)).not.toContain('role="alert"');
  });

  it("shows an error that names Salesforce under the Salesforce card only", () => {
    const out = body(SALESFORCE_PROVIDER);
    expect(rowOf(out, SALESFORCE_PROVIDER)).toContain("Zoho sign-in");
    expect(rowOf(out, BOOKS_PROVIDER)).not.toContain('role="alert"');
  });
});
