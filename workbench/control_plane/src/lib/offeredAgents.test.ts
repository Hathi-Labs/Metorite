import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { offeredAgents } from "@/lib/offeredAgents";

const read = (path: string) => readFileSync(resolve(__dirname, "..", path), "utf-8");

describe("offeredAgents (RSA-3 row M)", () => {
  it("leaves out only an entry that the gateway marked retired", () => {
    const list = [
      { name: "a" }, { name: "b", retired: true }, { name: "c", retired: false },
    ];
    expect(offeredAgents(list).map((a) => a.name)).toEqual(["a", "c"]);
    expect(list).toHaveLength(3);
  });

  it("returns each entry when no entry has the mark, so the flag off changes nothing", () => {
    const list: { name: string; retired?: boolean }[] = [{ name: "a" }, { name: "b" }];
    expect(offeredAgents(list)).toEqual(list);
  });
});

describe("each place that offers an agent reads it", () => {
  // Mutation: draw the whole list in one of these places -> its case is red.
  it("the picker of /chat draws the offered list, and a repair draws each agent", () => {
    const page = read("app/chat/page.tsx");
    expect(page).toContain("const shown = repairing ? agents : offeredAgents(agents);");
    expect(page).toContain("repairing={repairingAgent}");
    expect(page.match(/\{shown\.filter\(/g)).toHaveLength(3);
    expect(page).not.toMatch(/[^.\w]agents\.(map|filter)\(/);
  });

  it("the agent switch and the room panel of the composer draw the offered list", () => {
    const chat = read("components/AgentChat.tsx");
    expect(chat).toContain("const offered = useMemo(() => offeredAgents(agents), [agents]);");
    expect(chat).toContain("offered.map((a) => (");
    expect(chat.match(/availableAgents=\{offered\.map\(\(a\) => a\.name\)\}/g)).toHaveLength(2);
    expect(chat).not.toMatch(/[^.\w]agents\.map\(/);
  });

  it("the page /agents shows no Chat link for a retired agent", () => {
    expect(read("app/agents/page.tsx")).toMatch(
      /\{!agent\.retired && \(\s*<Link\s+href=\{`\/chat\?agent=/);
  });

  it("the list for a gateway that is down offers the one assistant only", () => {
    const route = read("app/api/agent/list/route.ts");
    const block = route.split("const STATIC_FALLBACK")[1].split("];")[0];
    expect([...block.matchAll(/name: "([^"]+)"/g)].map((m) => m[1])).toEqual(["orchestrator"]);
  });
});
