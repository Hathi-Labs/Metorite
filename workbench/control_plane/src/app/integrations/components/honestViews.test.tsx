// Task 4624: the screens show only what the member may do.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { keysGate } from "../lib/honest";
import { ReplaceServerNotice } from "./AddMcpModal";
import { ApiSidePanel } from "./ApiKeysView";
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
