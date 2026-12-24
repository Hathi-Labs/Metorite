// WS-STU I8a, Connect in place: the pure model of the lines of the IDE, and the one guard of the
// return path (`ai_studio.md` §8.1 and §14 I8a).
//
// R7: M1, return "connect" for a row with `canConnect: false`. "a member who may not connect sees
// one sentence and no button" goes red. M2, drop the `/studio/` check of `safeStudioReturn`. "the
// guard of return" goes red. M3, build the link from a map of app paths. "the link is the server's
// setup_href" goes red.
import { describe, expect, it, vi } from "vitest";

import {
  CONNECTIONS_NOT_CHECKED,
  CONNECTIONS_READ_FAILED,
  connectHref,
  connectLines,
  connectPanel,
  getConnections,
  missingLine,
  parseConnections,
  phoneProblemsCount,
  safeStudioReturn,
  sheetCopy,
  unmetCount,
  type ConnectionRow,
} from "./connect";

const PKG = "0f8e2a4c-1b3d-4e5f-8a9b-0c1d2e3f4a5b";
const BACK = encodeURIComponent(`/studio/build?pkg=${PKG}`);

const row = (over: Partial<ConnectionRow> = {}): ConnectionRow => ({
  name: "zoho",
  label: "Zoho CRM",
  met: false,
  checkable: true,
  setupHref: "/crm",
  canConnect: true,
  ...over,
});

describe("the lines of the draft", () => {
  it("keeps the order of the draft, one line for each name", () => {
    const lines = connectLines([row(), row({ name: "mcp:tally", label: "tally" }), row({ name: "github" })], PKG);
    expect(lines.map((l) => l.row.name)).toEqual(["zoho", "mcp:tally", "github"]);
  });

  it("a met connection reads connected, with no button", () => {
    const [line] = connectLines([row({ met: true })], PKG);
    expect(line).toMatchObject({ kind: "met", text: "Zoho CRM is connected." });
  });

  it("an unmet connection has Connect, and the link is the server's setup_href with the way back", () => {
    const [line] = connectLines([row()], PKG);
    expect(line.kind).toBe("connect");
    expect(line).toMatchObject({ text: "This app needs Zoho CRM.", href: `/crm?return=${BACK}` });
  });

  it("a member who may not connect sees one sentence and Ask an admin, never Connect", () => {
    const [line] = connectLines([row({ canConnect: false })], PKG);
    expect(line).toEqual({
      kind: "ask",
      row: row({ canConnect: false }),
      text: "An admin must connect Zoho CRM. Ask one, then come back.",
      pkg: PKG,
      asked: false,
    });
    expect("href" in line).toBe(false);
  });

  it("an MCP server reads as the MCP server <name>", () => {
    const tally = row({ name: "mcp:tally", label: "tally", setupHref: "/integrations?add=mcp&name=tally" });
    expect(connectLines([tally], PKG)[0].text).toBe("This app needs the MCP server tally.");
    expect(connectLines([{ ...tally, met: true }], PKG)[0].text).toBe("The MCP server tally is connected.");
    expect(connectLines([{ ...tally, canConnect: false }], PKG)[0].text).toBe(
      "An admin must connect the MCP server tally. Ask one, then come back.",
    );
  });

  it("an admin and a member differ only by can_connect, which the gateway decides", () => {
    const admin = connectLines([row({ canConnect: true })], PKG)[0];
    const member = connectLines([row({ canConnect: false })], PKG)[0];
    expect([admin.kind, member.kind]).toEqual(["connect", "ask"]);
  });

  it("a name the gateway cannot check blocks the app: it says so, offers no button, and counts (round 2 P1 #2)", () => {
    const apollo = row({ name: "apollo", label: "Apollo.io", checkable: false, setupHref: "/integrations", canConnect: false });
    const [line] = connectLines([apollo], PKG);
    expect(line).toEqual({
      kind: "blocked",
      row: apollo,
      text:
        "Apollo.io cannot be connected from Studio yet. This app will not run while the draft names it. " +
        "Remove the name until Metorite can check it.",
    });
    expect("href" in line).toBe(false);
    // Even with can_connect from an older gateway, a blocked name offers no Connect.
    expect(connectLines([{ ...apollo, canConnect: true }], PKG)[0].kind).toBe("blocked");
    const mailbox = row({ name: "mailbox", label: "Email account", checkable: false, canConnect: false });
    expect(connectLines([mailbox], PKG)[0].text.startsWith("Email account cannot be connected from Studio yet.")).toBe(true);
    // Round 3: the bare id `mcp` and an id off the list are blocked too, with the next step that fits.
    const bare = row({ name: "mcp", label: "Another system", checkable: false, canConnect: false });
    expect(connectLines([bare], PKG)[0]).toMatchObject({
      kind: "blocked",
      text:
        "Another system cannot be connected from Studio yet. This app will not run while the draft names it. " +
        "Name the server, as mcp:<server>.",
    });
    const slack = row({ name: "slack", label: "slack", checkable: false, canConnect: false });
    expect(connectLines([slack], PKG)[0].text).toBe(
      "Slack cannot be connected from Studio yet. This app will not run while the draft names it. " +
        "Remove the name until Metorite can check it.",
    );
    expect(missingLine([bare, slack])).toBe("2 connections need attention");
    // The door refuses each action while the draft names it, so the header counts it.
    expect(unmetCount([apollo, row()])).toBe(2);
    expect(missingLine([apollo])).toBe("1 connection needs attention");
  });

  it("counts the names that are not met for the header", () => {
    expect(unmetCount([row(), row({ met: true })])).toBe(1);
    expect(missingLine([row({ met: true })])).toBeNull();
    expect(missingLine([row()])).toBe("1 connection needs attention");
    expect(missingLine([row(), row({ name: "github" })])).toBe("2 connections need attention");
    expect(missingLine([])).toBeNull();
  });
});

describe("the link is the server's setup_href", () => {
  it("keeps the query of the owning app and adds the return", () => {
    expect(connectHref({ setupHref: "/calendar?settings=1" }, PKG)).toBe(
      `/calendar?settings=1&return=${BACK}`,
    );
    expect(connectHref({ setupHref: "/integrations?add=mcp&name=tally" }, PKG)).toBe(
      `/integrations?add=mcp&name=tally&return=${BACK}`,
    );
  });

  it("gives no link for a value that is not a path of this site", () => {
    for (const bad of [null, "", "crm", "//evil.example/crm", "/\\evil.example", "https://evil.example/crm",
      "javascript:alert(1)", "/\t/evil.example",
      // Review P2: the parse turns these into `//host`, or a proxy can decode the slash.
      "/.//evil.example", "/.//x", "/%2f/x", "/%2F%2Fevil.example", "/%5c/x", "/crm/..//evil.example"]) {
      expect(connectHref({ setupHref: bad }, PKG), String(bad)).toBeNull();
    }
  });

  it("an unmet line with no safe link still says what it needs, and the sheet holds no link", () => {
    const [line] = connectLines([row({ setupHref: null })], PKG);
    expect(line).toMatchObject({ kind: "connect", href: null });
  });
});

describe("the guard of return", () => {
  it("passes a path of this site under /studio/", () => {
    expect(safeStudioReturn(`/studio/build?pkg=${PKG}`)).toBe(`/studio/build?pkg=${PKG}`);
    expect(safeStudioReturn("/studio/build?pkg=x#data")).toBe("/studio/build?pkg=x#data");
    expect(safeStudioReturn("/studio/package-preview?pkg=x")).toBe("/studio/package-preview?pkg=x");
  });

  it("drops each other value", () => {
    for (const bad of [
      null, undefined, 42, "", "/", "/studio", "/studiox/build", "/admin", "/integrations",
      "studio/build", "//evil.example/studio/build", "/\\evil.example/studio/build",
      "https://evil.example/studio/build", "http://localhost/studio/build", "javascript:alert(1)",
      "/studio/../admin", "/studio/%2e%2e/admin", "/studio/%2E%2E/settings", "/\t/evil.example",
      "/studio/\nbuild",
    ]) {
      expect(safeStudioReturn(bad), String(bad)).toBeNull();
    }
  });
});

describe("a read that failed (review P1 #1)", () => {
  it("names the cause and the next step, and the header never claims nothing is missing", () => {
    const failed = connectPanel(undefined, "HTTP 503", PKG);
    expect(failed).toEqual({ lines: [], missing: CONNECTIONS_NOT_CHECKED, failure: CONNECTIONS_READ_FAILED });
    expect(CONNECTIONS_READ_FAILED).toBe("Metorite could not check the connections of this app. Try again in a moment.");
  });

  it("keeps the rows that the cache holds, beside the failure line", () => {
    const stale = connectPanel([row(), row({ name: "github", met: true })], "fetch failed", PKG);
    expect(stale.lines.map((l) => l.kind)).toEqual(["connect", "met"]);
    expect(stale.missing).toBe("1 connection needs attention");
    expect(stale.failure).toBe(CONNECTIONS_READ_FAILED);
    // Each name met, and the read failed: the header still says the check did not run.
    expect(connectPanel([row({ met: true })], "x", PKG).missing).toBe(CONNECTIONS_NOT_CHECKED);
  });

  it("a read that worked shows no failure", () => {
    expect(connectPanel([row({ met: true })], null, PKG)).toMatchObject({ missing: null, failure: null });
    expect(connectPanel(undefined, null, PKG)).toEqual({ lines: [], missing: null, failure: null });
  });

  it("the phone Problems tab counts each problem and each missing connection", () => {
    expect(phoneProblemsCount(0, undefined)).toBeUndefined();
    expect(phoneProblemsCount(0, [row({ met: true })])).toBeUndefined();
    expect(phoneProblemsCount(0, [row(), row({ name: "mailbox", checkable: false })])).toBe(2);
    expect(phoneProblemsCount(2, [row()])).toBe(3);
  });
});

describe("the words of the sheet", () => {
  it("an MCP server opens Integrations with its name, and comes back", () => {
    const copy = sheetCopy(row({ name: "mcp:tally", label: "tally" }));
    expect(copy.title).toBe("Connect tally");
    expect(copy.action).toBe("Open Integrations");
    expect(copy.body).toContain("server name tally");
    expect(copy.body).toContain("brings you back to this app");
  });

  it("a provider opens the connect page of its app", () => {
    const copy = sheetCopy(row());
    expect(copy).toEqual({
      title: "Connect Zoho CRM",
      body: "Metorite opens the page where Zoho CRM connects. When you finish there, come back to this app.",
      action: "Open the connect page",
    });
  });
});

describe("the reasons of an unmet row (I9b-1)", () => {
  it("a reconnect row of an org need says ask an admin and offers no Connect", () => {
    const [ask] = connectLines([row({ reason: "reconnect", as: "org", canConnect: true })], PKG);
    expect(ask).toMatchObject({
      kind: "ask",
      text: "Ask an admin to reconnect Zoho CRM with the scopes this app needs.",
    });
    expect(ask).not.toHaveProperty("href");
    const [mem] = connectLines([row({ reason: "reconnect", as: "member" })], PKG);
    expect(mem).toMatchObject({
      kind: "connect",
      text: "Reconnect Zoho CRM: your connection does not grant what this app needs.",
    });
  });

  it("parseConnections reads the account of a row", () => {
    const rows = parseConnections({ connections: [{ name: "a", as: "org" }, { name: "b" }] });
    expect(rows.map((r) => r.as)).toEqual(["org", "member"]);
  });

  it("a reconnect row says Reconnect, and an org_approval row says an admin must approve", () => {
    const [re] = connectLines([row({ reason: "reconnect" })], PKG);
    expect(re).toMatchObject({
      kind: "connect",
      text: "Reconnect Zoho CRM: your connection does not grant what this app needs.",
    });
    const [ask] = connectLines([row({ reason: "reconnect", canConnect: false })], PKG);
    expect(ask.kind).toBe("ask");
    const [org] = connectLines([row({ reason: "org_approval" })], PKG);
    expect(org).toMatchObject({
      kind: "ask",
      text: "An admin must approve this app before it can use the org account.",
    });
  });

  it("parses the reason, and an older answer reads from met", () => {
    const rows = parseConnections({
      connections: [
        { name: "a", reason: "reconnect" },
        { name: "b", reason: "org_approval" },
        { name: "c", reason: "nonsense" },
        { name: "d", met: true },
      ],
    });
    expect(rows.map((r) => r.reason)).toEqual(["reconnect", "org_approval", "missing", "ok"]);
  });
});

describe("the read", () => {
  it("parses the answer and trusts none of it", () => {
    const rows = parseConnections({
      connections: [
        { name: "zoho", label: "Zoho CRM", met: true, setup_href: "/crm", can_connect: false },
        { name: "mcp:tally", label: "", met: "yes", setup_href: "https://evil.example", can_connect: 1 },
        { label: "no name" },
        "zoho",
      ],
    });
    expect(rows).toEqual([
      { name: "zoho", label: "Zoho CRM", met: true, checkable: true, setupHref: "/crm", canConnect: false, as: "member", reason: "ok", asked: false },
      { name: "mcp:tally", label: "mcp:tally", met: false, checkable: true, setupHref: null, canConnect: false, as: "member", reason: "missing", asked: false },
    ]);
    expect(parseConnections({ connections: [{ name: "mailbox", checkable: false }] })[0].checkable).toBe(false);
    expect(parseConnections(null)).toEqual([]);
    expect(parseConnections({ connections: "x" })).toEqual([]);
  });

  it("reads the one route, and a 404 (the gate off) gives no line", async () => {
    const ok = vi.fn(async () => new Response(JSON.stringify({ connections: [
      { name: "github", label: "GitHub", met: false, setup_href: "/integrations", can_connect: true },
    ] }), { status: 200 }));
    expect(await getConnections(PKG, ok as unknown as typeof fetch)).toHaveLength(1);
    expect(ok).toHaveBeenCalledWith(`/api/studio/packages/${PKG}/connections`);
    const off = vi.fn(async () => new Response("{}", { status: 404 }));
    expect(await getConnections(PKG, off as unknown as typeof fetch)).toEqual([]);
    const down = vi.fn(async () => new Response("{}", { status: 503 }));
    await expect(getConnections(PKG, down as unknown as typeof fetch)).rejects.toThrow(CONNECTIONS_READ_FAILED);
  });
});

describe("the broken reason of an own connection (I10a-3)", () => {
  const cal = (over: Partial<ConnectionRow> = {}): ConnectionRow =>
    row({ name: "google_calendar", label: "Google Calendar", setupHref: "/calendar?settings=1",
      as: "member", reason: "broken", ...over });

  it("parses broken, and an older gateway with no broken reads as today", () => {
    const rows = parseConnections({
      connections: [
        { name: "a", reason: "broken" },
        { name: "b" },
        { name: "c", met: true },
      ],
    });
    expect(rows.map((r) => r.reason)).toEqual(["broken", "missing", "ok"]);
  });

  it("a member who may connect gets a Connect line that says Reconnect", () => {
    const [line] = connectLines([cal()], PKG);
    expect(line).toMatchObject({
      kind: "connect",
      text: "Reconnect Google Calendar: your connection stopped working.",
    });
    expect(line.kind === "connect" ? line.href : null)
      .toBe(`/calendar?settings=1&return=${BACK}`);
  });

  it("a member who may not connect gets an ask line with the same words", () => {
    const [line] = connectLines([cal({ canConnect: false })], PKG);
    expect(line).toMatchObject({
      kind: "ask",
      text: "Reconnect Google Calendar: your connection stopped working.",
    });
  });

  it("a met row and a blocked row ignore the reason", () => {
    expect(connectLines([cal({ met: true })], PKG)[0].kind).toBe("met");
    expect(connectLines([cal({ checkable: false })], PKG)[0].kind).toBe("blocked");
  });

  it("the sheet says Reconnect <label>, and every other reason keeps Connect", () => {
    expect(sheetCopy(cal()).title).toBe("Reconnect Google Calendar");
    expect(sheetCopy(cal()).action).toBe("Open the connect page");
    expect(sheetCopy(cal({ reason: "reconnect" })).title).toBe("Connect Google Calendar");
    expect(sheetCopy(cal({ reason: "missing" })).title).toBe("Connect Google Calendar");
  });
});
