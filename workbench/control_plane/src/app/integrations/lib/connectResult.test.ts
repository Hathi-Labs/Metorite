// IN-9b: the card after a connect, made from the connector list.
import { describe, expect, it } from "vitest";

import { connector, connectorRows, mcpCatalog } from "@/lib/connectors";

import { resultCardView } from "./apiConnect";
import { connectResultCard, mcpCardProvider, resultCardEnabled } from "./connectResult";

describe("the card after a connect", () => {
  it("shows no build offer after a mailbox connect", () => {
    const card = connectResultCard("mailbox")!;
    expect(card.build_offer).toBe(false);
    expect(resultCardView(card).next).toBeNull();
  });

  it("names the built-in app that shows the data as the user", () => {
    expect(connectResultCard("mailbox")!.works_now.apps).toEqual(["Email"]);
    expect(resultCardView(connectResultCard("mailbox")!).lines.join(" ")).toContain("These use it now: Email.");
  });

  it("shows no build offer for any row whose data a built-in app shows", () => {
    for (const row of connectorRows().filter((r) => r.built_in_app_shows_data)) {
      expect(connectResultCard(row.id)!.build_offer, row.id).toBe(false);
    }
  });

  it("offers a build for an MCP server that no app uses", () => {
    const card = connectResultCard("mcp:acme-crm")!;
    expect(card.build_offer).toBe(true);
    const next = resultCardView(card).next;
    expect(next?.label).toBe("Build an app on acme-crm");
    expect(next?.href).toBe("/studio");
  });

  it("offers no build for an MCP server that an app uses", () => {
    const card = connectResultCard("mcp:acme-crm", { apps: ["Projects"] })!;
    expect(card.build_offer).toBe(false);
    expect(resultCardView(card).lines.join(" ")).toContain("These use it now: Projects.");
  });

  it("reads its rows from the connector list", () => {
    const row = connector("github")!;
    const card = connectResultCard("github")!;
    expect(card.label).toBe(row.label);
    expect(card.works_now.unlocks).toBe(row.unlocks);
    expect(card.works_now.owning_app).toBe(row.owning_app);
    expect(card.build_offer).toBe(!row.built_in_app_shows_data);
  });

  it("puts a template before the build offer, at most three", () => {
    const card = connectResultCard("mcp:x1", { templates: ["a", "b", "c", "d"] })!;
    expect(card.templates).toEqual(["a", "b", "c"]);
    expect(resultCardView(card).next?.label).toBe("Start from the template a");
  });

  it("returns null for an id that is neither a row nor an MCP id", () => {
    expect(connectResultCard("nope")).toBeNull();
    expect(connectResultCard("mcp:Bad Name")).toBeNull();
  });

  it("picks the row of a catalog server, else mcp:<name>", () => {
    const withRow = mcpCatalog().find((e) => e.connector && connector(e.connector));
    if (withRow) expect(mcpCardProvider(withRow.connector, "srv")).toBe(withRow.connector);
    expect(mcpCardProvider("", "srv")).toBe("mcp:srv");
  });
});

describe("the flag", () => {
  it("is off by default and off for 0", () => {
    expect(resultCardEnabled({})).toBe(false);
    expect(resultCardEnabled({ NEXT_PUBLIC_INTEGRATIONS_RESULT_CARD: "0" })).toBe(false);
  });
  it("is on for 1", () => {
    expect(resultCardEnabled({ NEXT_PUBLIC_INTEGRATIONS_RESULT_CARD: "1" })).toBe(true);
  });
});
