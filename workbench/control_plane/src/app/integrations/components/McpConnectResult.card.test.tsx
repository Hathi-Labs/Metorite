// IN-9b: the MCP connect result shows the card only when given one (flag on).
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { connectResultCard } from "../lib/connectResult";
import { McpConnectResult } from "./McpConnectPanel";

const noop = () => {};
const base = { result: { ok: true, text: "Connected.", rowId: null }, busy: false, onDone: noop, onBack: null, onRemove: noop };
const html = (card: ReturnType<typeof connectResultCard>) =>
  renderToStaticMarkup(createElement(McpConnectResult, { ...base, card }));

describe("McpConnectResult card", () => {
  it("flag off: nothing new draws", () => {
    const out = html(null);
    expect(out).not.toContain("data-result-card");
  });
  it("an MCP server that no app uses shows the build offer, in no modal", () => {
    const out = html(connectResultCard("mcp:acme-crm"));
    expect(out).toContain('data-result-card="mcp:acme-crm"');
    expect(out).toContain("Build an app on acme-crm");
    expect(out).not.toContain('role="dialog"');
  });
  it("a mailbox card shows no build offer", () => {
    const out = html(connectResultCard("mailbox"));
    expect(out).toContain('data-result-card="mailbox"');
    expect(out).not.toContain("Build an app");
  });
});
