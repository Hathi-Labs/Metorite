/**
 * Task 6228 — a stopped reply never stays an empty bubble, and the cancel
 * names its source.
 *
 * R7 fences named here:
 *   * `chat-stop-line`: `stoppedLine` gives the words of the server's
 *     `orchestrator/run_end_line.stopped_line` for the same steps. The cases
 *     are the cases of `tests/unit/test_chat_stopped_line.py`.
 *   * `chat-stop-line-fill`: after a confirmed Stop, an empty last reply gets
 *     the line, and a reply with text stays as it is.
 *   * `chat-cancel-source`: the cancel body carries `source`, and the cancel
 *     route passes only a value of the closed list to the gateway.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { cancelRun, cancelSourceOf, stoppedLine, withStoppedLine } from "./chatStop";

const steps = (...names: string[]) => names.map((name, i) => ({ id: `c${i}`, name, status: "done" }));

describe("chat-stop-line", () => {
  it("counts the steps of run 275f221a by kind", () => {
    expect(stoppedLine(steps("search_mail", "read_email", "web_search", "fetch_page"))).toBe(
      "Stopped. So far: read 2 emails, searched the web, opened a page.",
    );
  });

  it("says only Stopped. with no step", () => {
    expect(stoppedLine([])).toBe("Stopped.");
    expect(stoppedLine(undefined)).toBe("Stopped.");
  });

  it.each([
    [["web_search", "web_search"], "Stopped. So far: searched the web 2 times."],
    [["fetch_page", "fetch_page", "fetch_page"], "Stopped. So far: opened 3 pages."],
    [["create_task"], "Stopped. So far: ran 1 step."],
    [["read_email", "create_task", "list_projects"], "Stopped. So far: read 1 email, ran 2 other steps."],
    [["send_email"], "Stopped. So far: ran 1 step."],
  ])("names %j as the server does", (names, line) => {
    expect(stoppedLine(steps(...names))).toBe(line);
  });

  it("counts a step once by its id, and never a step that still runs", () => {
    const one = { id: "c1", name: "web_search", status: "done" };
    expect(stoppedLine([one, one])).toBe("Stopped. So far: searched the web.");
    expect(stoppedLine([{ id: "c2", name: "fetch_page", status: "running" }])).toBe("Stopped.");
  });
});

describe("chat-stop-line-fill", () => {
  const user = { id: "u", role: "user", content: "Check my mail" };

  it("fills an empty last reply", () => {
    const reply = { id: "a", role: "assistant", content: "", toolEvents: steps("web_search") };
    const out = withStoppedLine([user, reply]);
    expect(out[1].content).toBe("Stopped. So far: searched the web.");
    expect(out[0]).toBe(user);
  });

  it("keeps a reply with text, or with segment text, and a chat that ends on a user turn", () => {
    const withText = [user, { id: "a", role: "assistant", content: "Half an answer" }];
    expect(withStoppedLine(withText)).toBe(withText);
    const withSeg = [user, { id: "a", role: "assistant", content: "", segments: [{ text: "Hi" }] }];
    expect(withStoppedLine(withSeg)).toBe(withSeg);
    const onUser = [user];
    expect(withStoppedLine(onUser)).toBe(onUser);
  });

  it("the hook fills the reply after stopConfirmed", () => {
    const hook = readFileSync(fileURLToPath(new URL("../hooks/useAgentChat.ts", import.meta.url)), "utf-8");
    const body = hook.slice(hook.indexOf("const stopGeneration = useCallback"));
    expect(body.indexOf("withStoppedLine(prev.messages)")).toBeGreaterThan(body.indexOf("stopConfirmed"));
  });
});

describe("chat-cancel-source", () => {
  it("sends the source in the cancel body", async () => {
    const bodies: unknown[] = [];
    const fetchFn = (async (_url: string, init?: RequestInit) => {
      bodies.push(JSON.parse(String(init?.body)));
      return new Response("{}", { status: 200 });
    }) as unknown as typeof fetch;
    await cancelRun("t1", fetchFn, "esc");
    await cancelRun("t1", fetchFn);
    expect(bodies).toEqual([{ threadId: "t1", source: "esc" }, { threadId: "t1" }]);
  });

  it("knows only the closed list", () => {
    expect(cancelSourceOf("stop_button")).toBe("stop_button");
    expect(cancelSourceOf("edit")).toBe("edit");
    expect(cancelSourceOf("other")).toBeNull();
    expect(cancelSourceOf({ source: "esc" })).toBeNull();
  });

  it("each caller names its source, and the route passes only a listed one", () => {
    const read = (rel: string) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf-8");
    const chat = read("../components/AgentChat.tsx");
    expect(chat).toContain('stopGeneration(cancelSourceOf(source) ?? "stop_button")');
    expect(chat).toContain('handleStop("esc")');
    expect(chat).toContain('stop: () => stopGeneration("edit")');
    const route = read("../app/api/agent/cancel/route.ts");
    expect(route).toContain("source = cancelSourceOf(body.source)");
    expect(route).toMatch(/\/cancel\$\{source \? `\?source=\$\{source\}` : ""\}/);
  });
});
