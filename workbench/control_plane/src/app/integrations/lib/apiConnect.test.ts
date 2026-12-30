// API-5: the pure rules of the API connections in the console.
import { describe, expect, it } from "vitest";

import { connector } from "@/lib/connectors";

import {
  API_RETURN_KEYS,
  BOOKS_PROVIDER,
  addApiLabel,
  apiDisconnectCopy,
  chatLaterLine,
  connectAsk,
  connectStep,
  withoutConnect,
  apiReturn,
  connectErrorText,
  parseBooksStatus,
  pickErrorText,
  pickIsOver,
  listedApis,
  parseSalesforceStatus,
  resultCardView,
  pickCopy,
  returnDecision,
  salesforceErrorText,
  salesforceFormError,
  SALESFORCE_CONNECTED_HREF,
  SALESFORCE_PROVIDER,
  SALESFORCE_STEPS,
  startErrorText,
  t1Apis,
  usedBy,
  withoutApiReturn,
  type ResultCard,
  type SalesforceStatus,
} from "./apiConnect";
import { disconnectCopy, type Connection } from "./connections";

/** The card of Zoho Books today, as the gateway sends it: no chat reader yet (API-4). */
const CARD: ResultCard = {
  provider: BOOKS_PROVIDER,
  label: "Zoho Books",
  works_now: {
    unlocks: "Connects the invoices and totals of your Zoho Books organization to Metorite.",
    owning_app: "integrations",
    apps: [],
    mira: "The chat cannot read Zoho Books yet. That comes in a later release.",
  },
  templates: [],
  build_offer: false,
  chat_reads: false,
};

/** A card of a connection that the chat reads, for the next-step rules. */
const READ_CARD: ResultCard = {
  ...CARD,
  provider: "github",
  label: "GitHub",
  works_now: { ...CARD.works_now, mira: "Mira can now use GitHub when you ask." },
  build_offer: true,
  chat_reads: true,
};

const params = (q: string) => new URLSearchParams(q);

describe("the T1 list", () => {
  it("is the api: rows of the one connector list: Zoho Books, then Salesforce (API-11)", () => {
    const ids = t1Apis().map((r) => r.id);
    expect(ids).toEqual([BOOKS_PROVIDER, SALESFORCE_PROVIDER]);
    expect(connector(BOOKS_PROVIDER)?.scope).toBe("org");
  });

  it("names the tile by the switch: no flag keeps Add API", () => {
    expect(addApiLabel(false)).toBe("Add API");
    expect(addApiLabel(true)).toBe("Connect an API");
  });
});

describe("the status", () => {
  it("keeps the card of a connected row only, and drops a bad choice", () => {
    const s = parseBooksStatus({
      connected: false,
      card: CARD,
      choices: [{ id: "60001", name: "Acme" }, { id: "1/../2", name: "x" }, { id: 3 }, "x", { id: "60002" }],
    });
    expect(s.card).toBeNull();
    expect(s.choices).toEqual([
      { id: "60001", name: "Acme" },
      { id: "60002", name: "60002" },
    ]);
    expect(parseBooksStatus({ connected: true, card: CARD }).card).toEqual(CARD);
    expect(parseBooksStatus(null).connected).toBe(false);
  });
});

describe("the return from Zoho", () => {
  it("reads the three shapes of the BFF callback, and nothing else", () => {
    expect(apiReturn(params("api_connected=zoho_books"))).toEqual({ kind: "connected", provider: BOOKS_PROVIDER });
    expect(apiReturn(params("api_connected=other"))).toBeNull();
    expect(apiReturn(params("api_pick=AbCdEfGhIjKlMnOpQrStUv"))).toEqual({
      kind: "pick",
      pick: "AbCdEfGhIjKlMnOpQrStUv",
    });
    expect(apiReturn(params("api_pick=short"))).toBeNull();
    expect(apiReturn(params("api_connect_error=test_read_failed"))).toEqual({ kind: "error", code: "test_read_failed" });
    expect(apiReturn(params("api_connect_error=<b>"))).toEqual({ kind: "error", code: "failed" });
    expect(apiReturn(params("view=keys"))).toBeNull();
  });

  it("clears only the keys of the return", () => {
    const q = params("view=keys&api_pick=AbCdEfGhIjKlMnOpQrStUv&api_connected=zoho_books&api_connect_error=x");
    expect(withoutApiReturn("/integrations", q)).toBe("/integrations?view=keys");
    expect(withoutApiReturn("/integrations", params("api_pick=x"))).toBe("/integrations");
    expect(API_RETURN_KEYS).toHaveLength(3);
  });

  it("says what is wrong and what to do, and never reads the prototype", () => {
    expect(connectErrorText("test_read_failed")).toContain("connect again");
    expect(connectErrorText("access_denied")).toContain("cancelled");
    for (const code of ["__proto__", "constructor", "toString", "nope", null]) {
      expect(typeof connectErrorText(code)).toBe("string");
      expect(connectErrorText(code)).toContain("Nothing was saved");
      expect(typeof pickErrorText(code)).toBe("string");
      expect(typeof startErrorText(code)).toBe("string");
    }
    expect(startErrorText("not_available")).toBe("Zoho Books is not on for your organization.");
    expect(pickErrorText("invalid_pick")).toContain("Connect Zoho Books again");
  });

  it("ends the pick for each refusal after the gateway took the entry", () => {
    // P1-A of the review: a failed test read took the entry and revoked the
    // token, so a second pick can only answer invalid_pick.
    expect(pickIsOver("invalid_pick")).toBe(true);
    expect(pickIsOver("unknown_organization")).toBe(true);
    expect(pickIsOver("test_read_failed")).toBe(true);
    expect(pickErrorText("test_read_failed")).toContain(
      "Connect Zoho Books again with an account that can read invoices",
    );
    expect(pickErrorText("test_read_failed")).not.toContain("pick another");
    expect(pickIsOver("pending_unavailable")).toBe(false);
    expect(pickIsOver(undefined)).toBe(false);
  });
});

describe("the result card (IN-9)", () => {
  it("says what is true now for Zoho Books: the chat cannot read it yet, and no build", () => {
    const view = resultCardView(CARD);
    expect(view.title).toBe("Zoho Books is connected.");
    expect(view.lines).toEqual([
      "Connects the invoices and totals of your Zoho Books organization to Metorite.",
      "The chat cannot read Zoho Books yet. That comes in a later release.",
    ]);
    expect(view.lines.join(" ")).not.toContain("Mira can now");
    expect(view.next).toBeNull();
    // A template does not open a step either, while the chat cannot read it.
    expect(resultCardView({ ...CARD, templates: ["Monthly revenue"], build_offer: true }).next).toBeNull();
  });

  it("for a connection that the chat reads: names the apps, and a template wins over a build", () => {
    expect(resultCardView(READ_CARD).next).toEqual({ label: "Build an app on GitHub", href: "/studio" });
    const view = resultCardView({
      ...READ_CARD,
      works_now: { ...READ_CARD.works_now, apps: ["Revenue board"] },
      templates: ["Monthly revenue"],
    });
    expect(view.lines[1]).toBe("These use it now: Revenue board.");
    expect(view.next?.label).toBe("Start from the template Monthly revenue");
    expect(resultCardView({ ...READ_CARD, build_offer: false }).next).toBeNull();
  });

  it("reads chat_reads as false unless the gateway says true", () => {
    expect(parseBooksStatus({ connected: true, card: { ...CARD, chat_reads: "true" } }).card?.chat_reads).toBe(false);
    expect(parseBooksStatus({ connected: true, card: READ_CARD }).card?.chat_reads).toBe(true);
  });
});

describe("the one switch, chat_reads (API-5 review, P1-B)", () => {
  it("says the later-release line only for a row that the chat does not read", () => {
    // Task 5230: the chat reads Zoho Books since API_CHAT_ORGS=* (2026-12-05).
    const books = connector(BOOKS_PROVIDER)!;
    expect(books.chat_reads).toBe(true);
    expect(chatLaterLine(books)).toBe("");
    const salesforce = connector("api:salesforce")!;
    expect(salesforce.chat_reads).toBe(false);
    expect(chatLaterLine(salesforce)).toBe("The chat cannot read Salesforce yet. That comes in a later release.");
    expect(chatLaterLine({ label: "GitHub" })).toBe("");
  });
});

describe("the decision of a return (P3)", () => {
  const ok = parseBooksStatus({ connected: true, status: "connected", card: CARD });
  it("does nothing for a null status: the route is dark or the member has no right", () => {
    for (const ret of [{ kind: "connected" as const, provider: BOOKS_PROVIDER as typeof BOOKS_PROVIDER }, { kind: "pick" as const, pick: "x".repeat(20) }, null]) {
      expect(returnDecision(ret, null)).toEqual({ kind: "nothing" });
    }
  });

  it("shows the card only when the status says connected and carries a card", () => {
    expect(returnDecision({ kind: "connected", provider: BOOKS_PROVIDER }, ok)).toEqual({ kind: "card", card: CARD });
    const not = parseBooksStatus({ connected: false, status: "disconnected", card: CARD });
    expect(returnDecision({ kind: "connected", provider: BOOKS_PROVIDER }, not).kind).toBe("toast");
    const noCard = parseBooksStatus({ connected: true, status: "connected" });
    expect(returnDecision({ kind: "connected", provider: BOOKS_PROVIDER }, noCard).kind).toBe("toast");
  });

  it("opens the pick with the gateway's choices, else says the pick expired", () => {
    const pending = parseBooksStatus({ choices: [{ id: "60001", name: "A" }] });
    expect(returnDecision({ kind: "pick", pick: "x".repeat(20) }, pending)).toEqual({
      kind: "pick",
      choices: [{ id: "60001", name: "A" }],
      copy: pickCopy(pending),
    });
    expect(returnDecision({ kind: "pick", pick: "x".repeat(20) }, parseBooksStatus({}))).toEqual({
      kind: "toast",
      text: pickErrorText("invalid_pick"),
    });
  });

  it("says what became of the organization that the connection holds (FLOW-4)", () => {
    const two = [{ id: "60001", name: "A" }, { id: "60002", name: "B" }];
    const copy = (attention: string, previous: unknown, choices = two) =>
      pickCopy(parseBooksStatus({ choices, attention, reasons: [], previous_organization_id: previous }));
    // It works: the sheet only marks the one in use.
    expect(copy("none", "60002")).toMatchObject({ note: null, marked: "60002", markLabel: "In use now" });
    // It needs attention and is in the account: the automatic test read failed.
    const failed = copy("reconnect", "60002");
    expect(failed).toMatchObject({ marked: "60002", markLabel: "Used before" });
    expect(failed.note).toContain('could not read invoices in the organization marked "Used before". Try it again');
    // More access is a request, and the connection still runs.
    expect(copy("more_access", "60002")).toMatchObject({ marked: "60002", markLabel: "In use now" });
    expect(copy("more_access", "60002").note).toContain('marked "In use now". Try it again');
    // No known state: a mark, and no claim about a read.
    expect(copy("odd", "60002")).toMatchObject({ note: null, marked: "60002" });
    // It is not in this account. The gateway keeps no name, so the id shows.
    expect(copy("disconnected", "70009").note).toContain("used the organization with ID 70009");
    expect(copy("disconnected", "70009").note).toContain("sign in with the Zoho account that has it");
    // It still runs, so closing is enough to keep it.
    for (const running of ["none", "more_access"]) {
      expect(copy(running, "70009").note).toContain("uses the organization with ID 70009");
      expect(copy(running, "70009").note).toMatch(/To keep that one, close this\. Nothing changes\.$/);
    }
    expect(copy("disconnected", "70009").marked).toBeNull();
    // One organization reads as one.
    expect(copy("disconnected", "70009", two.slice(0, 1)).line).toContain("1 Zoho Books organization.");
    // No stored one, the flag off, or a value that is no id.
    for (const none of [undefined, null, 5, "<b>", ""]) {
      expect(copy("reconnect", none)).toMatchObject({ note: null, marked: null });
    }
  });

  it("gives the words of an error code", () => {
    expect(returnDecision({ kind: "error", code: "test_read_failed" }, ok)).toEqual({
      kind: "toast",
      text: connectErrorText("test_read_failed"),
    });
  });
});

describe("used by, and the disconnect preview (IN-10)", () => {
  const row = (over: Partial<Connection> = {}): Connection => ({
    id: "api:zoho_books:0b0e8c1e-0000-4000-8000-00000000a2a2",
    kind: "oauth",
    provider: BOOKS_PROVIDER,
    label: "Zoho Books",
    owning_app: "integrations",
    scope: "org",
    owner: "admin@acme.test",
    status: "connected",
    last_sync_at: null,
    last_error: null,
    setup_href: "/integrations",
    can_disconnect: true,
    detail: {},
    ...over,
  });

  it("says that the chat reads an API only when it does", () => {
    expect(usedBy(row({ attention: "none" }))).toEqual({ names: [], line: "The chat can read this connection." });
    expect(usedBy(row({ attention: "disconnected" }))).toBeNull();
    expect(usedBy(row({ provider: SALESFORCE_PROVIDER }))).toEqual({ names: [], line: "No app, workflow or chat tool uses this connection yet." });
    expect(usedBy(row({ provider: "zoho" }))).toBeNull();
    expect(usedBy(row({ provider: "github" }))).toBeNull();
  });

  it("asks once, and says what stops and what the disconnect does", () => {
    const copy = disconnectCopy(row());
    expect(copy).toEqual(apiDisconnectCopy(row()));
    expect(copy.title).toBe("Disconnect Zoho Books?");
    expect(copy.body).toContain("revokes the sign-in at Zoho");
    expect(copy.body).toContain("The chat then cannot read Zoho Books.");
    expect(disconnectCopy(row({ provider: SALESFORCE_PROVIDER, label: "Salesforce" })).body).toContain("so nothing stops.");
    expect(copy.confirmLabel).toBe("Disconnect");
    expect(disconnectCopy(row({ provider: "zoho" })).title).toBe("Disconnect Zoho?");
  });
});

// ── API-11: Salesforce (api_connections.md §2.13) ─────────────────────────

describe("Salesforce: the switch, the status and the form", () => {
  it("lists Salesforce only when its status route answered (SF8)", () => {
    const ids = (s: SalesforceStatus | null) => listedApis(t1Apis(), s).map((c) => c.id);
    expect(t1Apis().map((c) => c.id)).toContain(SALESFORCE_PROVIDER);
    expect(ids(null)).not.toContain(SALESFORCE_PROVIDER);
    expect(ids(null)).toContain(BOOKS_PROVIDER);
    expect(ids(parseSalesforceStatus({}))).toContain(SALESFORCE_PROVIDER);
  });

  it("reads the status safely, with no token and no choices", () => {
    const s = parseSalesforceStatus({
      connected: true,
      status: "connected",
      domain: "acme.my.salesforce.com",
      access_token: "never-read",
      choices: [{ id: "1", name: "x" }],
    });
    expect(s).toMatchObject({ connected: true, domain: "acme.my.salesforce.com", choices: [] });
    expect(JSON.stringify(s)).not.toContain("never-read");
  });

  it("reads the Salesforce return, and only its own shape", () => {
    const params = (q: string) => new URLSearchParams(q);
    expect(apiReturn(params("api_connected=salesforce"))).toEqual({
      kind: "connected",
      provider: SALESFORCE_PROVIDER,
    });
    expect(apiReturn(params("api_connected=Salesforce"))).toBeNull();
    expect(SALESFORCE_CONNECTED_HREF).toBe("/integrations?api_connected=salesforce");
  });

  it("names the field of the first problem of the form", () => {
    const good = { domain: " acme.my.salesforce.com ", clientId: "3MVG9-CLIENT-ID", clientSecret: "secret-0123" };
    expect(salesforceFormError(good)).toBeNull();
    expect(salesforceFormError({ ...good, domain: "" })?.field).toBe("domain");
    expect(salesforceFormError({ ...good, domain: "acme.salesforce.com" })?.field).toBe("domain");
    expect(salesforceFormError({ ...good, clientId: "short" })?.field).toBe("clientId");
    expect(salesforceFormError({ ...good, clientSecret: "has a space" })?.field).toBe("clientSecret");
  });

  it("says what to do for each refusal, and never reads the prototype", () => {
    for (const code of ["bad_domain", "sign_in_refused", "untrusted_host", "test_read_failed", "token_failed"]) {
      expect(salesforceErrorText(code)).not.toBe(salesforceErrorText("nope"));
    }
    expect(salesforceErrorText("__proto__")).toBe(salesforceErrorText(null));
    expect(SALESFORCE_STEPS.length).toBeGreaterThan(2);
  });

  it("names Salesforce in the disconnect", () => {
    expect(apiDisconnectCopy({ provider: SALESFORCE_PROVIDER, label: "Salesforce" }).body).toContain(
      "at Salesforce",
    );
  });
});

describe("the deep link (FLOW-5)", () => {
  const ask = (q: string) => connectAsk(new URLSearchParams(q));

  it("names an API that the console can sign in to, and nothing else", () => {
    expect(ask("view=apis&connect=zoho_books")).toBe(BOOKS_PROVIDER);
    expect(ask("view=apis&connect=salesforce")).toBe(SALESFORCE_PROVIDER);
    for (const q of ["", "view=apis", "connect=", "connect=acme_erp", "connect=api:zoho_books", "connect=__proto__"]) {
      expect(ask(q), q).toBeNull();
    }
  });

  it("drops only its own key from the address", () => {
    expect(withoutConnect("/integrations", new URLSearchParams("view=apis&connect=zoho_books&kind=apps"))).toBe(
      "/integrations?view=apis&kind=apps",
    );
    expect(withoutConnect("/integrations", new URLSearchParams("connect=zoho_books"))).toBe("/integrations");
  });

  it("opens for a manager, asks an admin for each other member, and stays dark for a company with no API connections", () => {
    const base = { accessLoading: false, canManage: true, status: {}, failed: false };
    expect(connectStep(base)).toBe("open");
    expect(connectStep({ ...base, accessLoading: true })).toBe("wait");
    expect(connectStep({ ...base, status: undefined })).toBe("wait");
    expect(connectStep({ ...base, status: undefined, failed: true })).toBe("failed");
    expect(connectStep({ ...base, status: null })).toBe("nothing");
    expect(connectStep({ ...base, canManage: false, status: undefined })).toBe("ask_admin");
  });
});
