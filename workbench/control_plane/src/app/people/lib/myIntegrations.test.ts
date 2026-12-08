import { describe, expect, it } from "vitest";

import { REASON_WORDS, integrationsView } from "./myIntegrations";

const ok = (services: unknown) => ({
  status: 200,
  body: { services, source: "integration-rule" },
});

describe("integrationsView", () => {
  it("draws nothing for a dark org or a caller with no member row", () => {
    expect(integrationsView({ status: 404, body: { detail: "Not Found" } }).kind).toBe("hidden");
    expect(integrationsView({ status: 403, body: {} }).kind).toBe("hidden");
  });

  it("is one error for a failure, a network fault or a bad body", () => {
    expect(integrationsView(null).kind).toBe("error");
    expect(integrationsView({ status: 503, body: {} }).kind).toBe("error");
    expect(integrationsView({ status: 502, body: null }).kind).toBe("error");
    expect(integrationsView({ status: 200, body: null }).kind).toBe("error");
    expect(integrationsView({ status: 200, body: { services: "x" } }).kind).toBe("error");
    expect(integrationsView(ok([{ service: "mcp-x", kind: "mcp" }])).kind).toBe("error");
  });

  it("is empty for a guest, and keeps no name", () => {
    const v = integrationsView({
      status: 200,
      body: { services: [], source: "integration-rule", blocked: "no-role" },
    });
    expect(v).toEqual({ kind: "empty" });
  });

  it("gives each row its name, its answer and the reason in member words", () => {
    const v = integrationsView(
      ok([
        { service: "api-zoho_books", kind: "api", name: "zoho_books", allowed: false, reason: "admin-only" },
        { service: "mcp-tally", kind: "mcp", name: "tally", allowed: true, reason: "role" },
      ]),
    );
    expect(v).toEqual({
      kind: "ready",
      rows: [
        {
          service: "api-zoho_books",
          kind: "api",
          name: "zoho_books",
          allowed: false,
          reason: REASON_WORDS["admin-only"],
        },
        { service: "mcp-tally", kind: "mcp", name: "tally", allowed: true, reason: REASON_WORDS.role },
      ],
    });
  });

  it("has words for each reason of the gateway, and none for an unknown one", () => {
    // my_integrations.REASONS, in its order.
    for (const reason of [
      "admin", "on-rule", "role", "allowed-for-you", "inactive", "rule",
      "rules-unreadable", "denied-for-you", "no-role", "admin-only", "updating",
      "operations-changed",
    ]) {
      expect(REASON_WORDS[reason], reason).toMatch(/\.$/);
    }
    const v = integrationsView(
      ok([{ service: "mcp-x", kind: "mcp", name: "x", allowed: true, reason: "new-code" }]),
    );
    expect(v.kind === "ready" && v.rows[0].reason).toBe("");
  });
});
