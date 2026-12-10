// IN-9b: the card after a connect, made from the connector list.
import { describe, expect, it } from "vitest";

import { connector, connectorRows } from "@/lib/connectors";

import { resultCardView } from "./apiConnect";
import { cardWithApps, connectResultCard, mcpCardProvider, resultCardEnabled } from "./connectResult";

describe("the card after a connect", () => {
  it("shows no build offer after a mailbox connect", () => {
    const card = connectResultCard("mailbox")!;
    expect(card.build_offer).toBe(false);
    expect(resultCardView(card).next).toBeNull();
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

  it("an MCP connect is always the MCP card, also for a vendor that has an API row", () => {
    expect(mcpCardProvider("salesforce")).toBe("mcp:salesforce");
    for (const name of ["salesforce", "salesforce-sandbox"]) {
      const card = connectResultCard(mcpCardProvider(name), { label: "Salesforce" })!;
      expect(card.label).toBe("Salesforce");
      expect(card.chat_reads).toBe(true);
      expect(card.works_now.mira).toBe("Mira can now call the tools of this server when you ask.");
      expect(card.build_offer).toBe(true);
      expect(resultCardView(card).lines.join(" ")).not.toContain("cannot read");
    }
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

describe("cardWithApps (IN-10c)", () => {
  it("adds the names and hides the build offer", () => {
    const card = connectResultCard("mcp:acme-crm")!;
    expect(card.build_offer).toBe(true);
    const out = cardWithApps(card, ["Deal board", "Quote desk"]);
    expect(out.works_now.apps).toEqual(["Deal board", "Quote desk"]);
    expect(out.build_offer).toBe(false);
  });
  it("a listed row keeps its own offer rule", () => {
    const row = connectorRows().find(
      (r) => connectResultCard(r.id)?.build_offer === true,
    );
    expect(row).toBeDefined();
    const card = connectResultCard(row!.id)!;
    expect(cardWithApps(card, ["Deal board"]).build_offer).toBe(true);
  });
  it("no name returns the same card", () => {
    const card = connectResultCard("mcp:acme-crm")!;
    expect(cardWithApps(card, [])).toBe(card);
    expect(cardWithApps(card, ["  "])).toBe(card);
  });
});
