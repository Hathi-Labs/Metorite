// INT-SHAPE rung 2 (task 6591): Keys folds into Browse and Connected. No
// service goes missing, each state has one word, and the address opens a panel.
import { keyPanelService as rowPanelService } from "./connections";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { buildCards, cardState, keyLink, serviceLink, serviceOf, withKeyServices } from "./catalog";
import { ApiSidePanel, fieldsKey } from "../components/ApiKeysView";
import { STATUS_LABEL, accountNeedsReconnect, keyPanelService, orgKeyConfigured } from "./connections";
import { NO_KEY_NEEDED, keyRowState, keysGate } from "./honest";
import { getKeyServices, groupLabel, operatorOnly, type KeyService } from "./keyServices";
import { row } from "./testRows";
import { serviceHref } from "./views";

const service = (id: string, over: Partial<KeyService> = {}): KeyService =>
  ({
    service: id, label: id, configured: false, description: "", category: "email", storage: "none",
    env_vars: [{ key: `${id}_KEY`, label: "API key", sensitive: true }], ...over,
  }) as KeyService;

/** The services of `_SETUP_GUIDES` in the gateway, read from its source. */
const GUIDES = (() => {
  const src = readFileSync(
    join(__dirname, "../../../../../../apps/services/gateway/gateway/routes/integrations.py"),
    { encoding: "utf-8" },
  ).replace(/\r\n/g, "\n");
  const start = src.indexOf("_SETUP_GUIDES");
  return [...src.slice(start, src.indexOf("\n}\n", start)).matchAll(/^ {4}"([a-z-]+)": \{/gm)].map((m) => m[1]);
})();

afterEach(() => vi.unstubAllGlobals());

describe("Browse holds each service that Keys held", () => {
  it("has exactly one card for each service of the gateway", () => {
    expect(GUIDES).toContain("smtp");
    expect(GUIDES.length).toBeGreaterThan(8);
    const cards = withKeyServices(buildCards(), GUIDES.map((id) => service(id)));
    for (const id of GUIDES) {
      const mine = cards.filter(
        (c) => c.service?.service === id || [c.app, c.key_row].some((r) => r !== null && serviceOf(r) === id),
      );
      expect(mine, id).toHaveLength(1);
    }
  });

  it("offers no key form for a service that only the operator sets", () => {
    const op = service("google-sheets", { env_vars: [], operator_env_vars: [{ key: "P", label: "Path" }] });
    expect(operatorOnly(op)).toBe(true);
    expect(operatorOnly(service("smtp", { operator_env_vars: [{ key: "H", label: "Host" }] }))).toBe(false);
    expect(operatorOnly({ ...op, is_custom: true })).toBe(false);
    const sheets = buildCards().find((c) => c.key_row && serviceOf(c.key_row) === "google-sheets")!;
    expect(keyLink(sheets.key_row!, false, op).label).toBe("Details");
    expect(withKeyServices([], [{ ...op, service: "microsoft-oauth" }])).toEqual([]);
  });

  it("gives an API that the company added its own card, with the word of its state", () => {
    const own = service("acme", { label: "Acme", configured: true, is_custom: true, chat_use: { usable: false, note: "n" } });
    const card = withKeyServices(buildCards(), [own]).find((c) => c.label === "Acme")!;
    expect(card.kinds).toEqual(["apis"]);
    expect(cardState(card, [])).toBe("saved");
    expect(cardState(card, null)).toBeNull();
    expect(serviceLink(own).label).toBe("Manage key");
    expect(serviceLink({ ...own, env_vars: [] }).label).toBe("Open");
  });
});

describe("one word for each state", () => {
  it("reads the row of the GitHub App, and its lost sign-in", () => {
    const gh = (status: "connected" | "needs_reconnect") => [row({ kind: "oauth", provider: "github", status })];
    expect(orgKeyConfigured(gh("connected"), "github", false)).toBe(true);
    expect(orgKeyConfigured(gh("needs_reconnect"), "github", true)).toBe(false);
    expect(accountNeedsReconnect(gh("needs_reconnect"), "github")).toBe(true);
    expect(accountNeedsReconnect(gh("connected"), "github")).toBe(false);
    // Another service never reads an oauth row as its key.
    expect(orgKeyConfigured([row({ kind: "oauth", provider: "apollo", status: "connected" })], "apollo", false)).toBe(false);
    expect(keyRowState({ service: "github", configured: false, reconnect: true }).word).toBe(STATUS_LABEL.needs_reconnect);
  });

  it("never says that a public API has a saved key", () => {
    const open = service("open", { label: "Open", is_custom: true, configured: true, env_vars: [] });
    expect(keyRowState(open).word).toBe(NO_KEY_NEEDED);
    const card = withKeyServices(buildCards(), [open]).find((c) => c.label === "Open")!;
    expect(cardState(card, [])).toBe("no_key");
  });

  it("shows no Update and no form for a service with no field", () => {
    const open = service("open", { is_custom: true, configured: true, env_vars: [] });
    const html = renderToStaticMarkup(
      createElement(ApiSidePanel, { api: open, gate: keysGate(true, true), onClose: () => {}, onRefresh: () => {} }),
    );
    expect(html).not.toContain("Update");
    expect(html).not.toContain("Save credentials");
  });
});

describe("a half-typed key", () => {
  it("stays when the same service is read again", () => {
    const first = service("smtp").env_vars;
    expect(fieldsKey(structuredClone(first))).toBe(fieldsKey(first));
    expect(fieldsKey(service("apollo").env_vars)).not.toBe(fieldsKey(first));
    // The form holds no effect that empties the fields on a new list.
    const src = readFileSync(join(__dirname, "../components/ApiKeysView.tsx"), { encoding: "utf-8" });
    expect(src).toContain("key={fieldsKey(api.env_vars)}");
    expect(src).not.toContain("[api.env_vars]");
  });
});

describe("the read of the services", () => {
  const stub = (status: unknown, connections: unknown[], numbers: unknown[] = []) =>
    vi.stubGlobal("fetch", async (url: string) => {
      if (url === "/api/integrations/status") return Response.json(status);
      if (url === "/api/whatsapp/accounts") return Response.json(numbers);
      return Response.json({ connections, unavailable: [] });
    });

  it("reads the company's own rows, and never a key of the deployment", async () => {
    stub(
      [
        service("apollo", { configured: true, storage: "env-file" }),
        service("smtp"),
        service("mine", { is_custom: true, configured: true, storage: "encrypted-db" }),
        service("theirs", { is_custom: true, configured: true, storage: "env-file" }),
        service("whatsapp"),
      ],
      [row({ id: "key:smtp", kind: "api_key", provider: "smtp", status: "configured" })],
    );
    const got = Object.fromEntries((await getKeyServices()).map((s) => [s.service, s.configured]));
    // WhatsApp has no number, so it has no panel (D241.14).
    expect(got).toEqual({ apollo: false, smtp: true, mine: true, theirs: false });
  });

  it("keeps WhatsApp when its read fails, and drops it when the answer is none", async () => {
    const answer = (status: number) =>
      vi.stubGlobal("fetch", async (url: string) => {
        if (url === "/api/integrations/status") return Response.json([service("whatsapp")]);
        if (url === "/api/whatsapp/accounts") return Response.json({}, { status });
        return Response.json({ connections: [], unavailable: [] });
      });
    answer(500);
    const [wa] = await getKeyServices();
    expect(keyRowState(wa).word).toBe("Could not check");
    for (const none of [403, 404]) {
      answer(none);
      expect(await getKeyServices()).toEqual([]);
    }
  });

  it("keeps a saved key as saved when the connections do not load", async () => {
    vi.stubGlobal("fetch", async (url: string) => {
      if (url === "/api/integrations/status") return Response.json([service("serpapi", { storage: "encrypted-db" }), service("smtp")]);
      return Response.json([], { status: url === "/api/whatsapp/accounts" ? 200 : 502 });
    });
    const got = Object.fromEntries((await getKeyServices()).map((s) => [s.service, s.configured]));
    expect(got).toEqual({ serpapi: true, smtp: false });
  });

  it("throws on a failed read, so no screen says that a service does not exist", async () => {
    vi.stubGlobal("fetch", async () => Response.json({ error: "x" }, { status: 502 }));
    await expect(getKeyServices()).rejects.toThrow("did not load");
  });
});

describe("the key panel", () => {
  it("opens from a key row of Connected, and not from the old Zoho row", () => {
    expect(keyPanelService(row({ id: "key:apollo", kind: "api_key", provider: "apollo" }))).toBe("apollo");
    expect(keyPanelService(row({ id: "key:zoho-crm", kind: "api_key", provider: "zoho-crm" }))).toBeNull();
    expect(keyPanelService(row({ id: "r1", kind: "api_key", provider: "api:salesforce" }))).toBeNull();
    expect(keyPanelService(row({ kind: "mcp", provider: "mcp:x" }))).toBeNull();
  });

  it("keeps the filter in the address when it opens and closes", () => {
    const at = new URLSearchParams("view=browse&kind=apis");
    expect(serviceHref(at, "browse", "smtp")).toBe("/integrations?view=browse&kind=apis&service=smtp");
    expect(serviceHref(new URLSearchParams("view=keys&service=smtp"), "browse", null)).toBe("/integrations?view=browse");
  });

  it("removes a key only after a confirm, and holds no stored value", () => {
    const src = readFileSync(join(__dirname, "../components/KeyDrawer.tsx"), { encoding: "utf-8" });
    expect(src).toContain("onClick={() => setConfirming(true)}");
    expect(src).toContain("onConfirm={remove}");
    expect(src).not.toContain("encrypted_value");
  });

  it("names the group CRM, and a stored key by one word", () => {
    expect(groupLabel("crm")).toBe("CRM");
    expect(groupLabel("prospecting")).toBe("Prospecting");
    expect(STATUS_LABEL.configured).toBe("Key saved");
  });
});

describe("the panel that a row of Connected opens", () => {
  it("is the key panel for a stored key, and never for a WhatsApp number", () => {
    expect(rowPanelService({ id: "key:apollo", kind: "api_key", provider: "apollo" })).toBe("apollo");
    // Its side sheet holds "Connect again" (WA-C4b), so the row must open the sheet.
    expect(rowPanelService({ id: "whatsapp:a-1", kind: "whatsapp", provider: "whatsapp" })).toBeNull();
  });
});
