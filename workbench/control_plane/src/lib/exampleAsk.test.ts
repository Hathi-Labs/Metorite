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

import { exampleAskField, exampleAskMarker, HOLD_EXAMPLE, sendMark } from "@/lib/exampleAsk";
import { composerMark, edited, EMPTY_BOX, filled } from "@/lib/typedMark";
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

describe("the one mark of a send", () => {
  it("a tap keeps its mark in the hold and in the send, and typed wins", () => {
    expect(sendMark(HOLD_EXAMPLE)).toEqual({ example: true });
    expect(HOLD_EXAMPLE.hold).toEqual({});
    expect(sendMark({ typed: true, example: true })).toEqual({ typed: true });
    expect(sendMark({ typed: false })).toBeUndefined();
    expect(sendMark(undefined)).toBeUndefined();
  });

  it("the gray example that the member sends from the box carries it, also after an edit", () => {
    const box = filled(EMPTY_BOX, false, true);
    expect(composerMark(box)).toEqual({ example: true });
    expect(composerMark(edited(box, "Plan my week"))).toEqual({ example: true });
    // An empty box starts clean, so the next words are typed.
    expect(composerMark(edited(box, ""))).toEqual({ typed: true });
  });

  it("another untyped part takes the mark from the box", () => {
    expect(composerMark(filled(EMPTY_BOX, false))).toBeUndefined();
    expect(composerMark(filled(filled(EMPTY_BOX, false, true), false))).toBeUndefined();
    expect(composerMark(filled(filled(EMPTY_BOX, false), false, true))).toBeUndefined();
    expect(composerMark(filled(filled(EMPTY_BOX, false, true), true))).toEqual({ example: true });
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

  it("the chat holds, sends, steers and gives back with the mark", () => {
    expect(chat).toContain("submitText(question, HOLD_EXAMPLE);");
    expect(chat).toContain("opts: { typed: opts.typed, example: opts.example, onKept: opts.onKept },");
    expect(chat).toContain("const withRun = { ...h.opts, assumeRun:");
    expect(chat).toContain("void (mark ? sendMessage(trimmed, mark) : sendMessage(trimmed));");
    expect(chat).toContain("void (mark ? steerMessage(trimmed, mark) : steerMessage(trimmed)).then");
    expect(chat).toContain("filled(boxMarkRef.current, h.opts.typed === true, h.opts.example === true);");
    expect(chat).toContain("filled(boxMarkRef.current, askTyped, autoSend.example === true);");
    // The words that a refused steer or the run cap gives back keep it too.
    expect(chat.match(/boxMarkRef\.current = filled\(boxMarkRef\.current, typed, example\);/g)).toHaveLength(2);
    expect(chat).toContain("const ghostIsExample = messages.length === 0 || (briefOnly && starterFeedWanted);");
  });

  it("the send reads the mark from the bubble, and the route passes only true", () => {
    expect(read("hooks/useAgentChat.ts")).toContain("...exampleAskField(userMsg),");
    expect(read("app/api/agent/chat/route.ts"))
      .toContain("...(exampleAsk === true ? { example_ask: true } : {}),");
  });
});
