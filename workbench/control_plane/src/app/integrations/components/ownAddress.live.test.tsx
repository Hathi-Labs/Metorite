/**
 * The wiring of an address that each customer types, RUN for real (task 7558).
 *
 * `catalog.test.ts` holds the address rule and `catalogViews.test.tsx` holds what the
 * form draws. Neither sees what the panel SENDS. Each test here goes red when one
 * argument is lost on the way: the address to the add, the entry to the result line,
 * and the list of values that the discovery window cannot save.
 */
import { MiniEvent, miniDocument, type MiniElement } from "@/lib/testing/miniDom";

import { act, createElement, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const server = vi.hoisted(() => ({ added: [] as { url?: string }[], answers: {} as Record<string, unknown> }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: () => undefined, replace: () => undefined }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/integrations",
}));
vi.mock("@/components/ui/Modal", () => ({ default: ({ children }: { children: ReactNode }) => children }));
vi.mock("../lib/api", async (load) => ({
  ...(await load<object>()),
  addMcpServer: async (body: { url?: string }) => void server.added.push(body),
  getConnections: async () => [],
  testMcp: async () => ({ ok: false, tools: null, error: "not_mcp" }),
}));

import { mcpCatalog } from "@/lib/connectors";

import { DiscoverModal } from "./ApiKeysView";
import McpConnectPanel from "./McpConnectPanel";

const noop = () => undefined;
const text = () => miniDocument.body.textContent;
const settle = () => act(async () => void (await new Promise((r) => setTimeout(r, 0))));
const inputs = () => miniDocument.querySelectorAll("input");
const button = (label: string): MiniElement => {
  const found = miniDocument.querySelectorAll("button").find((b) => b.textContent.includes(label));
  if (!found) throw new Error(`No button "${label}" in: ${text()}`);
  return found;
};
const press = async (el: MiniElement) => {
  await act(async () => void el.press());
  await settle();
};
const type = (el: MiniElement, words: string) =>
  act(async () => {
    el.focus();
    el.enter(words);
  });

let root: Root;
let box: MiniElement;
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", async (url: string) => {
    const hit = Object.keys(server.answers).find((k) => url.endsWith(k));
    return hit ? { ok: true, status: 200, json: async () => server.answers[hit] } : new Promise(() => {});
  });
  server.added = [];
  server.answers = {};
  box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
});
afterEach(async () => {
  await act(async () => root.unmount());
  miniDocument.body.removeChild(box);
  vi.unstubAllGlobals();
});

it("sends the typed address to the add, and the result names the version", async () => {
  const entry = mcpCatalog().find((e) => e.id === "odoo")!;
  await act(async () =>
    root.render(
      createElement(McpConnectPanel, {
        entry, existingNames: [], onClose: noop, onSignin: noop, onChanged: noop, onTested: noop,
      }),
    ),
  );
  const field = (at: (el: MiniElement) => boolean) => inputs().find(at)!;
  await type(field((el) => el.getAttribute("type") === "password"), "k1");
  expect(button("Add and connect").disabled).toBe(true);
  await type(field((el) => el.getAttribute("type") === "url"), "acme.odoo.com/web");
  expect(button("Add and connect").disabled).toBe(false);
  // A browser submits the form on the click. This small DOM does not.
  await act(async () => void miniDocument.querySelectorAll("form")[0].dispatchEvent(new MiniEvent("submit")));
  await settle();
  expect(server.added.map((b) => b.url)).toEqual(["https://acme.odoo.com/mcp"]);
  expect(text()).toContain("No MCP server answered at this address");
  expect(text()).toContain("19.4");
  expect(text()).toContain("Change the address or the token");
});

it("names what it cannot save before the add, and again beside the key", async () => {
  const line = "This form cannot save: Odoo address.";
  server.answers = {
    "/integrations/custom": { ok: true },
    "/integrations/discover": {
      ok: true,
      left_out: ["Drive"],
      chat_use: { usable: false, note: "The chat cannot use a custom API yet." },
      results: [{
        service_id: "odoo", label: "Odoo", category: "crm", description: "", domain: "", setup_url: "",
        docs_url: "", instructions: "", not_saved: ["Odoo address"],
        env_vars: [{ key: "ODOO_API_KEY", label: "API key", sensitive: true }],
      }],
    },
  };
  await act(async () => root.render(createElement(DiscoverModal, { onClose: noop, onSaved: noop })));
  await type(inputs()[0], "Odoo");
  await press(button("Discover"));
  expect(text()).toContain(line);
  expect(text()).toContain("because this form cannot save their values: Drive.");
  await press(button("Add 1 API"));
  expect(text()).toContain("Save & finish");
  expect(text()).toContain(line);
  expect(text()).toContain("The chat cannot use a custom API yet.");
});
