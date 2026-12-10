// INT-WALK-2 (task 5187): an MCP row says "Connected" only after a Test passed.
//
// The Test writes its result on the row (`last_test`). The gateway sends the
// flag MCP_TEST_STATE_ORGS on each MCP row (`test_state`), in the same read.
// With it on, the console says "Not tested yet" with no result, "Test failed"
// with the reason after a failed Test, and "Connected" after a pass. With the
// flag off, the row says what it said before.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import * as api from "../lib/api";
import { TEST_HINT, mcpTestState, testStateLine, type Connection } from "../lib/connections";
import ConnectionList, { ConnectionState } from "./ConnectionList";
import { SheetBody } from "./ConnectionSheet";

const noop = () => {};
const html = (el: Parameters<typeof renderToStaticMarkup>[0]) => renderToStaticMarkup(el);

function mcpRow(last_test: Connection["last_test"], extra: Partial<Connection> = {}): Connection {
  return {
    id: "mcp:brave-search",
    kind: "mcp",
    provider: "mcp",
    label: "Brave Search",
    owning_app: "integrations",
    scope: "org",
    owner: null,
    status: "connected",
    last_sync_at: null,
    last_error: null,
    setup_href: "/integrations",
    can_disconnect: true,
    detail: { name: "brave-search", transport: "http-sse" },
    last_test,
    ...extra,
  };
}

const UNTESTED = mcpRow(null);
const FAILED = mcpRow({ ok: false, code: "unauthorized", at: "2026-12-05T09:00:00+00:00" });
const PASSED = mcpRow({ ok: true, code: null, at: "2026-12-05T09:00:00+00:00" });

const flagged = (row: Connection, on: boolean): Connection => ({ ...row, test_state: on });

const list = (row: Connection, on: boolean) =>
  html(createElement(ConnectionList, { rows: [flagged(row, on)], total: 1, loading: false, onOpen: noop }));

const sheet = (row: Connection, on: boolean, canManage = true) =>
  html(
    createElement(SheetBody, {
      row: flagged(row, on),
      canManage,
      onNavigate: noop,
      onDisconnect: noop,
      onTest: noop,
    }),
  );

describe("the state of an MCP row with the flag on", () => {
  it("says Not tested yet when no Test ran", () => {
    for (const out of [list(UNTESTED, true), sheet(UNTESTED, true)]) {
      expect(out).toContain("Not tested yet");
      expect(out).toContain('data-test-state="untested"');
      expect(out).not.toContain(">Connected<");
    }
  });

  it("gives the next step in the panel, only to a member who can run the Test", () => {
    expect(sheet(UNTESTED, true)).toContain(TEST_HINT);
    expect(sheet(UNTESTED, true, false)).not.toContain(TEST_HINT);
    expect(sheet(PASSED, true)).not.toContain(TEST_HINT);
    expect(sheet(UNTESTED, false)).not.toContain(TEST_HINT);
  });

  it("says Test failed, with the reason of the code", () => {
    for (const out of [list(FAILED, true), sheet(FAILED, true)]) {
      expect(out).toContain("Test failed");
      expect(out).toContain("The server refused the stored header or sign-in.");
      expect(out).not.toContain(">Connected<");
    }
  });

  it("says Connected only after a Test that passed", () => {
    for (const out of [list(PASSED, true), sheet(PASSED, true)]) {
      expect(out).toContain("Connected");
      expect(out).not.toContain("data-test-state");
    }
  });

  it("leaves a row that is not connected, a link row and another kind as they were", () => {
    expect(mcpTestState(flagged(mcpRow(null, { status: "needs_reconnect" }), true))).toBeNull();
    expect(mcpTestState(flagged(mcpRow(null, { detail: { transport: "link" } }), true))).toBeNull();
    expect(mcpTestState(flagged(mcpRow(null, { kind: "oauth" }), true))).toBeNull();
  });

  it("gives a sentence for an unknown code, and never the code", () => {
    const odd = mcpRow({ ok: false, code: "<b>x</b>", at: "t" });
    expect(testStateLine(flagged(odd, true))).toBe("The test failed.");
  });
});

describe("the state of an MCP row with the flag off", () => {
  it("says Connected from the status, as before", () => {
    for (const row of [UNTESTED, FAILED, PASSED]) {
      for (const out of [list(row, false), sheet(row, false)]) {
        expect(out).toContain("Connected");
        expect(out).not.toContain("Not tested yet");
        expect(out).not.toContain("Test failed");
        expect(out).not.toContain("data-test-state");
      }
    }
  });

  it("is the reading of a row with no test_state, as an old gateway sends it", () => {
    expect(html(createElement(ConnectionState, { status: "connected" }))).toContain("Connected");
    const out = html(createElement(ConnectionList, { rows: [FAILED], total: 1, loading: false, onOpen: noop }));
    expect(out).not.toContain("Test failed");
    expect(mcpTestState(FAILED)).toBeNull();
  });
});

describe("the flag", () => {
  it("is on only for a real true on the row", () => {
    expect(mcpTestState({ ...UNTESTED, test_state: true })).toBe("untested");
    expect(mcpTestState({ ...UNTESTED, test_state: "true" as unknown as boolean })).toBeNull();
    expect(mcpTestState({ ...UNTESTED, test_state: false })).toBeNull();
  });

  it("comes in the one connections read, with no second fetch", () => {
    expect((api as unknown as Record<string, unknown>).getMcpTestStateFlag).toBeUndefined();
    const src = readFileSync(join(__dirname, "ConnectionsView.tsx"), "utf-8");
    expect(src).not.toMatch(/mcp-test-state-flag/);
    expect(src).toMatch(/r\.error === "token_expired" \|\| open\.test_state === true\) invalidateConnections\(\)/);
  });
});
