/**
 * Task 7135: a tapped example question finishes the Get started step, and
 * each other tap does not (`lib/exampleAsk.ts`).
 *
 * Mutations this file catches: the interview or a choice in a reply sends the
 * mark, a pill or a first ask drops it, the store keeps it beside the typed
 * mark, and the request drops it for a held send.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, describe, expect, it } from "vitest";

import { exampleAskField, exampleAskMarker } from "@/lib/exampleAsk";
import { __resetAssistantForTests, assistantState, openAssistant } from "@/lib/shell/assistant";

const SRC = fileURLToPath(new URL("..", import.meta.url));
const read = (rel: string) => readFileSync(join(SRC, rel), "utf8");

afterEach(() => __resetAssistantForTests());

describe("the mark", () => {
  it("goes in the request only for a bubble that carries it", () => {
    expect(exampleAskMarker()).toEqual({ name: "example_ask", value: {} });
    expect(exampleAskField({ customEvents: [exampleAskMarker()] })).toEqual({ exampleAsk: true });
    expect(exampleAskField({ customEvents: [{ name: "edited", value: {} }] })).toEqual({});
    expect(exampleAskField({})).toEqual({});
  });

  it("stays on an ask of the store, and never beside the typed mark", () => {
    openAssistant({ text: "Plan my day", example: true });
    expect(assistantState().ask?.example).toBe(true);
    openAssistant({ text: "Plan my day", typed: true, example: true });
    expect(assistantState().ask).toMatchObject({ typed: true });
    expect(assistantState().ask?.example).toBeUndefined();
    openAssistant({ text: "Get to know me" });
    expect(assistantState().ask?.example).toBeUndefined();
  });
});

describe("who sends the mark", () => {
  const chat = read("components/AgentChat.tsx");

  it("the first asks, the start pills and the hello send it", () => {
    expect(read("lib/shell/FirstAsks.tsx")).toContain("openAssistant({ text, fresh: true, example: true })");
    expect(read("lib/shell/ChatBar.tsx")).toContain("openAssistant({ text: s, example: true })");
    expect(chat.match(/onPick=\{handleExample\}/g)).toHaveLength(2);
    expect(chat).toContain("onChoice={isHelloRow(msg.id) ? handleExample : handleChoice}");
  });

  it("a choice in a reply and the interview do not", () => {
    const choice = chat.match(/const handleChoice = useCallback\(([\s\S]*?)\[submitText\]/)?.[1] ?? "";
    expect(choice).toContain("submitText(choice, HOLD_WORDS)");
    expect(choice).not.toMatch(/example/i);
    expect(read("lib/shell/interviewMessage.ts")).not.toContain("example:");
  });

  it("the send reads the mark from the bubble, and the route passes only true", () => {
    expect(read("hooks/useAgentChat.ts")).toContain("...exampleAskField(userMsg),");
    expect(read("app/api/agent/chat/route.ts"))
      .toContain("...(exampleAsk === true ? { example_ask: true } : {}),");
  });
});
