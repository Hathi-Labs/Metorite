import { execFileSync } from "node:child_process";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

const SRC = join(__dirname, "..");

// Kept on purpose (task 4945). Each file holds only a dev-only sign-in
// fallback, a dev mock, a test-runner stub, or the GitHub org of the agent
// repos. None is a screen word that an Aroh member reads.
const KEPT = new Set([
  "lib/brandText.ts",
  "lib/gateway.ts",
  "app/build/apps/lib/testRunner.ts",
  "app/build/apps/[slug]/page.tsx",
  "app/chat/page.tsx",
  "app/email/components/EmailAssistantChat.tsx",
  "app/memory/page.tsx",
  "app/projects/components/AssistantRail.tsx",
  "app/tasks/components/AssistantRail.tsx",
  "app/tasks/lib/mockData.ts",
  "app/agents/page.tsx",
]);

function files(): string[] {
  const out = execFileSync("git", ["grep", "-in", "fracktal", "--", "."], {
    cwd: SRC,
    encoding: "utf-8",
  });
  const hit = out.split("\n").filter((l) => {
    const m = /^(.*?):\d+:(.*)$/.exec(l);
    if (!m) return false;
    // A comment is not user-visible.
    return (
      !/^\s*(\/\/|\*|\/\*)/.test(m[2]) &&
      !/\.(test|spec)\./.test(m[1]) &&
      !m[1].includes("__tests__")
    );
  });
  return [...new Set(hit.map((l) => l.split(":")[0].replace(/^\.\//, "")))];
}

afterEach(() => vi.unstubAllEnvs());

describe("the word Fracktal in user-visible code", () => {
  it("lives only in brandText.ts and the kept files", () => {
    expect(files().filter((f) => !KEPT.has(f))).toEqual([]);
  });

  it("is Metorite's value by default and never shows with BRAND=aroh", async () => {
    vi.resetModules();
    let m = await import("./brandText");
    expect(m.companyName()).toBe("Fracktal Works");
    expect(m.teamName()).toBe("Fracktal");
    expect(m.emailPlaceholder()).toBe("person@fracktal.in");
    vi.resetModules();
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    m = await import("./brandText");
    const all = [m.companyName(), m.teamName(), m.emailPlaceholder()].join(" ");
    expect(all).not.toMatch(/fracktal/i);
  });
});
