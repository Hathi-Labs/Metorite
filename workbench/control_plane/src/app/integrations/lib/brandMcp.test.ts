/**
 * AROH-3b (task 4244) and AROH-3e (task 4808): the MCP address, the server
 * name and the kit words follow the brand. With `BRAND=aroh`, no export of
 * `agents.ts` or `agentKit.ts` names Metorite. With no `BRAND`, every value
 * is the value from before.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

async function load(raw: string) {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_BRAND", raw);
  const agents = await import("./agents");
  const kit = await import("./agentKit");
  const box = await import("./box");
  const tab = kit.CLIENT_TABS[0];
  const made = [kit.kitFileName("claude", 3), kit.installText(tab, 3)];
  return { agents, kit, box, text: JSON.stringify([agents, kit, box.buildBoxCommand(), box.boxMcpUrl(), made]) };
}

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("the MCP connect surfaces", () => {
  it("with no BRAND, keep the Metorite values exactly", async () => {
    const { agents, kit, box } = await load("");
    expect(box.buildBoxCommand()).toBe("bash <(curl -fsSL https://app.metorite.com/connect-box.sh)");
    expect(box.boxMcpUrl()).toBe("https://mcp.metorite.com/mcp");
    expect(agents.MCP_URL).toBe("https://mcp.metorite.com/mcp");
    expect(agents.CLAUDE_CODE_COMMAND).toBe(
      "claude mcp add --transport http metorite https://mcp.metorite.com/mcp",
    );
    expect(agents.AGENT_CLIENTS[0].steps[1].text).toBe(
      "In Claude Code, run /mcp, choose metorite, then Authenticate.",
    );
    const steps = Object.fromEntries(kit.CLIENT_TABS.map((t) => [t.id, t.steps]));
    expect(steps.claude[1]).toBe("Run: claude mcp add --transport http metorite https://mcp.metorite.com/mcp");
    expect(steps.codex[2]).toBe("Run: codex mcp login metorite");
    expect(steps.gemini[2]).toBe("Run: /mcp auth metorite");
    expect(kit.kitFileName("claude", 3)).toBe("metorite-agent-kit-claude-v3.zip");
  });

  it("with BRAND=aroh, name the Aroh server and never Metorite", async () => {
    const { agents, kit, box, text } = await load("aroh");
    // BOX-ON-0 (task 4779) serves a box script for the default brand only, so
    // an Aroh build shows no box command, and never the Metorite server.
    expect(box.buildBoxCommand()).toBeNull();
    expect(box.boxMcpUrl()).toBeNull();
    expect(agents.MCP_URL).toBe("https://mcp.aroh.si/mcp");
    expect(agents.CLAUDE_CODE_COMMAND).toBe("claude mcp add --transport http aroh https://mcp.aroh.si/mcp");
    const steps = Object.fromEntries(kit.CLIENT_TABS.map((t) => [t.id, t.steps]));
    expect(steps.codex[2]).toBe("Run: codex mcp login aroh");
    expect(steps.gemini[2]).toBe("Run: /mcp auth aroh");
    expect(kit.kitFileName("claude", 3)).toBe("aroh-agent-kit-claude-v3.zip");
    expect(text).toContain("https://mcp.aroh.si/mcp");
    expect(text).not.toMatch(/metorite/i);
  });
});
