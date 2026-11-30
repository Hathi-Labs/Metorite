/** AROH-3b (task 4244): the MCP address follows the brand. */
import { afterEach, describe, expect, it, vi } from "vitest";

async function load(raw: string) {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_BRAND", raw);
  const agents = await import("./agents");
  const kit = await import("./agentKit");
  return { url: agents.MCP_URL, text: JSON.stringify([agents, kit]) };
}

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("the MCP address", () => {
  it("with no BRAND, is the Metorite server", async () => {
    expect((await load("")).url).toBe("https://mcp.metorite.com/mcp");
  });

  it("with BRAND=aroh, never names a metorite.com host", async () => {
    const { url, text } = await load("aroh");
    expect(url).toBe("https://<your-mcp-address>/mcp");
    expect(text).not.toMatch(/metorite\.com/);
  });
});
