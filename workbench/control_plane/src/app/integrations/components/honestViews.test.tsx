// Task 4624: the screens show only what the member may do.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { keyRowState, keysGate, needsNoKey } from "../lib/honest";
import { ReplaceServerNotice } from "./AddMcpModal";
import { ApiSidePanel, ApiTile } from "./ApiKeysView";
import PluginsView from "./PluginsView";

const noop = () => {};
const html = (el: Parameters<typeof renderToStaticMarkup>[0]) => renderToStaticMarkup(el);

const API = {
  service: "apollo",
  label: "Apollo",
  category: "prospecting",
  description: "",
  setup_url: "",
  docs_url: "",
  instructions: "",
  configured: false,
  storage: "encrypted-db",
  env_vars: [{ key: "APOLLO_API_KEY", label: "API key", sensitive: true }],
} as unknown as Parameters<typeof ApiSidePanel>[0]["api"];

const panel = (canRead: boolean, canManage: boolean) =>
  html(createElement(ApiSidePanel, { api: API, agents: [], gate: keysGate(canRead, canManage), onClose: noop, onRefresh: noop }));

describe("the API key panel", () => {
  it("shows the form to a member who can manage", () => {
    const out = panel(true, true);
    expect(out).toContain("Save credentials");
    expect(out).not.toContain("data-manager-only");
  });

  it("shows no form and no state to a member who cannot write or read", () => {
    const out = panel(false, false);
    expect(out).not.toContain("Save credentials");
    expect(out).not.toContain("<input");
    expect(out).not.toContain("Not configured");
    expect(out).not.toContain("Encrypted");
    expect(out).toContain("data-manager-only");
  });

  it("keeps the state for a reader, with no form", () => {
    const out = panel(true, false);
    expect(out).toContain("Not configured");
    expect(out).not.toContain("Save credentials");
  });

  it("shows no Zoho state or link to a member who cannot write", () => {
    const zoho = { ...API, service: "zoho-crm", label: "Zoho CRM", configured: true } as typeof API;
    const out = html(createElement(ApiSidePanel, { api: zoho, agents: [], gate: keysGate(false, false), onClose: noop, onRefresh: noop }));
    expect(out).not.toContain("Connected");
    expect(out).not.toContain("CRM settings");
    expect(out).toContain("data-manager-only");
  });

  it("names its close button", () => {
    expect(panel(true, true)).toContain('aria-label="Close"');
  });
});

describe("a custom API that the chat cannot use (task 4772)", () => {
  const custom = {
    ...API,
    service: "weather",
    label: "Weather",
    configured: true,
    chat_use: { usable: false, note: "The chat cannot use this API yet." },
  } as typeof API;
  const tile = (api: typeof API) =>
    html(createElement(ApiTile, { api, selected: false, showStatus: true, onClick: noop }));

  it("never reads Connected on its tile or in its panel", () => {
    const panelHtml = html(
      createElement(ApiSidePanel, { api: custom, agents: [], gate: keysGate(true, true), onClose: noop, onRefresh: noop }),
    );
    for (const out of [tile(custom), panelHtml]) {
      expect(out).toContain("Saved, not in chat");
      expect(out).not.toContain(">Connected<");
      expect(out).not.toContain("● Connected");
      expect(out).not.toContain("bg-success");
    }
    expect(panelHtml).toContain("The chat cannot use this API yet.");
    expect(keyRowState(custom).connected).toBe(false);
  });

  it("keeps the server's word for a custom API that needs no key", () => {
    expect(needsNoKey({ is_custom: true, env_vars: [] })).toBe(true);
    expect(needsNoKey({ is_custom: true, env_vars: [{}] })).toBe(false);
    expect(needsNoKey({ env_vars: [] })).toBe(false);
    const view = readFileSync(join(__dirname, "ApiKeysView.tsx"), { encoding: "utf-8" });
    expect(view).toContain("needsNoKey(a) ? a.configured : orgKeyConfigured(rows, a.service, a.configured)");
  });

  it("keeps the words of every other row", () => {
    expect(keyRowState({ configured: true }).tile).toBe("Connected");
    expect(keyRowState({ configured: true, chat_use: { usable: true } }).connected).toBe(true);
    expect(keyRowState({ configured: false, chat_use: { usable: false } }).tile).toBe("Not set up");
    expect(tile({ ...API, configured: true } as typeof API)).toContain("Connected");
  });
});

describe("the plugins view", () => {
  it("offers no install to a member who cannot manage", () => {
    const out = html(createElement(PluginsView, { canManage: false }));
    expect(out).not.toContain("Install Plugin");
    expect(out).toContain("data-manager-only");
  });

  it("offers install to a manager, and does not claim that agents use plugins", () => {
    const out = html(createElement(PluginsView, { canManage: true }));
    expect(out).toContain("Install Plugin");
    expect(out).not.toContain("auto-discover");
  });
});

describe("the replace notice", () => {
  it("says that the address and the saved header are replaced", () => {
    const out = html(createElement(ReplaceServerNotice, { name: "brave", agreed: false, onAgree: noop }));
    expect(out).toContain("A server named brave exists.");
    expect(out).toContain("saved header");
    expect(out).toContain("Replace the server");
  });
});
