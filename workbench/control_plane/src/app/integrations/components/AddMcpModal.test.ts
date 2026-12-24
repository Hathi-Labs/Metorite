// CSY-7 (chat_connected_systems.md §3.7): the chat reads the description of an
// MCP server to know when to use it. The Add form says so in its hint, and the
// side panel lets an admin edit the text in place.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SheetBody } from "./ConnectionSheet";
import { McpFormFields, ReplaceServerNotice } from "./AddMcpModal";
import * as api from "../lib/api";
import {
  DESCRIPTION_HINT,
  detailRows,
  EMPTY_MCP_FORM,
  mcpBody,
  mcpDescription,
} from "../lib/connections";
import { addServerBlocked, replacedServer, replaceWarning, withTakenName } from "../lib/honest";
import { row } from "../lib/testRows";

vi.mock("@/lib/gateway", () => ({
  GATEWAY_URL: "http://gw.test",
  gatewayHeaders: async (extra: Record<string, string> = {}) => ({
    "X-User-Email": "dana@example.com",
    ...extra,
  }),
  requireIdentity: async () => ({ email: "dana@example.com" }),
  gatewayFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
}));

const noop = () => undefined;
const mcp = (description?: string) =>
  row({
    kind: "mcp",
    id: "mcp:shaurrya",
    provider: "mcp",
    owning_app: "integrations",
    setup_href: null,
    detail: {
      name: "shaurrya",
      always_confirm: "true",
      read_only_key: "false",
      ...(description === undefined ? {} : { description }),
    },
  });

const sheet = (r = mcp("Orders and invoices."), canManage = true, onDescription = noop) =>
  renderToStaticMarkup(
    createElement(SheetBody, {
      row: r,
      canManage,
      onNavigate: noop,
      onDisconnect: noop,
      onTest: noop,
      onSwitches: noop,
      onDescription,
    }),
  );

afterEach(() => vi.unstubAllGlobals());

describe("the Description hint of the Add form", () => {
  it("tells the admin that the chat reads it", () => {
    expect(DESCRIPTION_HINT).toBe(
      "The chat reads this to know when to use the server. Say what data it holds.",
    );
    const html = renderToStaticMarkup(
      createElement(McpFormFields, { form: EMPTY_MCP_FORM, onChange: noop }),
    );
    expect(html).toContain(DESCRIPTION_HINT);
    expect(html).not.toContain("What the server offers</span>");
  });
});

describe("the description in place, in the side panel", () => {
  it("reads the description from the row, and the list does not draw it as a line", () => {
    expect(mcpDescription(mcp("Orders and invoices."))).toBe("Orders and invoices.");
    expect(mcpDescription(mcp())).toBe("");
    expect(detailRows(mcp("Orders and invoices.")).map((r) => r.label)).not.toContain("Description");
  });

  it("draws a text field with the saved text and a Save button for an admin", () => {
    const html = sheet();
    expect(html).toContain("<textarea");
    expect(html).toContain("Orders and invoices.");
    expect(html).toContain("Save description");
    expect(html).toContain(DESCRIPTION_HINT);
    expect(html).toMatch(/maxLength="400"/i);
  });

  it("draws the text and no field for a member without integrations:manage", () => {
    const html = sheet(mcp("Orders and invoices."), false);
    expect(html).not.toContain("<textarea");
    expect(html).not.toContain("Save description");
    expect(html).toContain("Orders and invoices.");
  });

  it("draws nothing for a connection that is not an MCP server", () => {
    const html = sheet(row({ kind: "api_key", id: "key:apollo", provider: "apollo" }));
    expect(html).not.toContain("Save description");
  });
});

describe("the PATCH of the description", () => {
  const calls: { url: string; init?: RequestInit }[] = [];
  function stubGateway(answer: Record<string, unknown> = { ok: true, description: "Saved." }) {
    calls.length = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url: String(url), init });
        return new Response(JSON.stringify(answer), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      }),
    );
  }
  async function patch(body: string, name = "shaurrya") {
    const { PATCH } = await import("../../api/integrations/mcp/[name]/route");
    const req = new NextRequest(`http://localhost:3001/api/integrations/mcp/${name}`, {
      method: "PATCH",
      headers: { "content-type": "application/json" },
      body,
    });
    return PATCH(req, { params: Promise.resolve({ name }) });
  }

  it("the BFF forwards the description and nothing else of the body", async () => {
    stubGateway();
    const res = await patch(JSON.stringify({ description: "Data.", organization_id: "org-b" }));
    expect(res.status).toBe(200);
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({ description: "Data." });
  });

  it("the BFF refuses a description that is not text, and calls no gateway", async () => {
    stubGateway();
    expect((await patch('{"description": 5}')).status).toBe(422);
    expect(calls).toHaveLength(0);
  });

  it("the caller sends the description and answers the stored text", async () => {
    stubGateway({ ok: true, name: "shaurrya", description: "Trimmed." });
    await expect(api.setMcpDescription("shaurrya", "  Trimmed.  ")).resolves.toBe("Trimmed.");
    expect(calls[0].url).toBe("/api/integrations/mcp/shaurrya");
    expect(calls[0].init?.method).toBe("PATCH");
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({ description: "  Trimmed.  " });
  });
});

// Task 5186 (INT-WALK-1): the add of a server is create-only. The gateway
// answers 409 `name_taken` for a name that the org has, and the form then
// shows the replace ask of task 4624. A confirmed replace sends no flag.
describe("the create-only add of an MCP server", () => {
  const calls: { url: string; body: Record<string, unknown> }[] = [];
  function stubAnswers(...answers: { status: number; body: unknown }[]) {
    calls.length = 0;
    const queue = [...answers];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url: String(url), body: JSON.parse(String(init?.body ?? "{}")) });
        const next = queue.shift() ?? { status: 201, body: { ok: true } };
        return new Response(JSON.stringify(next.body), {
          status: next.status,
          headers: { "content-type": "application/json" },
        });
      }),
    );
  }
  const TAKEN = {
    status: 409,
    body: {
      detail: {
        code: "name_taken",
        message: "A server with this name is already connected. Choose another name, or replace it.",
      },
    },
  };
  const form = { ...EMPTY_MCP_FORM, name: "brave", url: "https://mcp.example.com/sse" };

  it("an Add sends create_only true", async () => {
    stubAnswers({ status: 201, body: { ok: true, name: "brave" } });
    await expect(api.addMcpServer(mcpBody(form), { replacing: false })).resolves.toBe("added");
    expect(calls[0].url).toBe("/api/integrations/mcp");
    expect(calls[0].body.create_only).toBe(true);
    expect(calls[0].body.name).toBe("brave");
  });

  it("a 409 name_taken shows the replace ask, and the confirm resends with no flag", async () => {
    stubAnswers(TAKEN, { status: 201, body: { ok: true, name: "brave" } });
    // The list of the page did not hold the name: a stale page or a second admin.
    const stale: string[] = ["other"];
    expect(replacedServer("brave", stale)).toBeNull();

    const first = await api.addMcpServer(mcpBody(form), { replacing: false });
    expect(first).toBe("taken");
    expect(calls[0].body.create_only).toBe(true);

    // The form adds the taken name, so the replace ask of task 4624 shows.
    const names = withTakenName(stale, "brave");
    expect(names).toEqual(["other", "brave"]);
    const replaces = replacedServer("brave", names ?? []);
    expect(replaces).toBe("brave");
    const html = renderToStaticMarkup(
      createElement(ReplaceServerNotice, { name: "brave", agreed: false, onAgree: noop }),
    );
    expect(html).toContain(replaceWarning("brave"));
    expect(html).toContain("Replace the server brave");
    const gate = { headerName: "", headerValue: "", name: "brave", existing: names };
    expect(addServerBlocked({ ...gate, agreed: null })).toBe(true);
    expect(addServerBlocked({ ...gate, agreed: "brave" })).toBe(false);

    // The member ticks and presses Replace: the resend carries no flag.
    const second = await api.addMcpServer(mcpBody(form), { replacing: true });
    expect(second).toBe("added");
    expect(calls).toHaveLength(2);
    expect(calls[1].body).not.toHaveProperty("create_only");
    expect({ ...calls[1].body, create_only: true }).toEqual(calls[0].body);
  });

  it("a confirmed replace that still gets 409 throws, and never loops", async () => {
    stubAnswers(TAKEN);
    await expect(api.addMcpServer(mcpBody(form), { replacing: true })).rejects.toMatchObject({
      status: 409,
      message: "A server with this name is already connected. Choose another name, or replace it.",
    });
    expect(calls).toHaveLength(1);
  });

  it("the 409 of a local connector stays an error, not a replace ask", async () => {
    const link = "A local connector uses this name, and a local connector has no URL. "
      + "Use a different name, or remove the connector first.";
    stubAnswers({ status: 409, body: { detail: link } });
    await expect(api.addMcpServer(mcpBody(form), { replacing: false })).rejects.toMatchObject({
      status: 409,
      message: link,
    });
  });

  it("a null list stays null, so no add goes out while the list is not read", () => {
    expect(withTakenName(null, "brave")).toBeNull();
    expect(withTakenName(["brave"], "brave")).toEqual(["brave"]);
    expect(withTakenName(["a"], null)).toEqual(["a"]);
  });

  it("both add forms send through addMcpServer, and only a confirmed replace replaces", () => {
    const modal = readFileSync(join(__dirname, "AddMcpModal.tsx"), { encoding: "utf-8" });
    expect(modal).toContain("const replacing = replaces !== null && replaceAgreed === replaces;");
    expect(modal).toContain("await api.addMcpServer(mcpBody(form), { replacing })");
    expect(modal).toContain("existing: names,");
    expect(modal).not.toContain("api.addMcp(");
    const panel = readFileSync(join(__dirname, "McpConnectPanel.tsx"), { encoding: "utf-8" });
    expect(panel).toContain(
      "const replacing = form.name === mine || ((names ?? []).includes(form.name) && agreed === form.name);",
    );
    expect(panel).not.toContain("api.addMcp(");
  });

  it("the BFF passes create_only to the gateway", async () => {
    stubAnswers({ status: 201, body: { ok: true, name: "brave" } });
    const { POST } = await import("../../api/integrations/mcp/route");
    const req = new NextRequest("http://localhost:3001/api/integrations/mcp", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ name: "brave", create_only: true }),
    });
    const res = await POST(req);
    expect(res.status).toBe(201);
    expect(calls[0].url).toBe("http://gw.test/integrations/mcp");
    expect(calls[0].body).toEqual({ name: "brave", create_only: true });
  });
});
