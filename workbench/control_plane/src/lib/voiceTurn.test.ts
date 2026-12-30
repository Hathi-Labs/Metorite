// FILES-5b (`whatsapp_assistant_channel.md` §20.3, task 6804).
//
// R7 fence: a member's turn with the custom event `voice` draws "Voice note"
// in small text above the words that the server heard.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

import MessageBubble from "@/components/MessageBubble";
import type { ChatMessage } from "@/hooks/useAgentChat";
import { VOICE_EVENT, VOICE_LABEL, voiceTurnOf } from "@/lib/voiceTurn";

const EVENTS = [{ name: VOICE_EVENT, value: {} }];

function bubble(extra: Partial<ChatMessage>, viewerEmail?: string): string {
  const message = {
    id: "wa-in-1", role: "user", content: "Move the review to Friday",
    timestamp: new Date("2026-12-29T10:00:00Z").getTime(), ...extra,
  } as unknown as ChatMessage;
  return renderToStaticMarkup(createElement(MessageBubble, { message, sessionId: "s1", viewerEmail }));
}

const times = (html: string, words: string) => html.split(words).length - 1;

describe("voiceTurnOf", () => {
  it("is true for a member's turn with the event, and for no other turn", () => {
    expect(voiceTurnOf({ role: "user", customEvents: EVENTS })).toBe(true);
    expect(voiceTurnOf({ role: "user", customEvents: [{ name: "forwarded", value: {} }, ...EVENTS] })).toBe(true);
    expect(voiceTurnOf({ role: "user", customEvents: [{ name: "forwarded", value: {} }] })).toBe(false);
    expect(voiceTurnOf({ role: "user" })).toBe(false);
    expect(voiceTurnOf({ role: "assistant", customEvents: EVENTS })).toBe(false);
  });

  it("keeps the event name equal to the server's", () => {
    const py = readFileSync(join(
      __dirname, "../../../../apps/services/gateway/gateway/routes/chat.py"), "utf-8");
    expect(py).toContain(`VOICE_EVENT = "${VOICE_EVENT}"`);
  });
});

describe("the bubble of a voice note", () => {
  it("draws the label above the words, in the member's own bubble", () => {
    const html = bubble({ customEvents: EVENTS });
    expect(html.indexOf(VOICE_LABEL)).toBeGreaterThan(-1);
    expect(html.indexOf(VOICE_LABEL)).toBeLessThan(html.indexOf("Move the review to Friday"));
  });

  it("draws the label in the bubble of another person too", () => {
    const html = bubble(
      { customEvents: EVENTS, authorKind: "human", authorEmail: "asha@example.com" }, "ravi@example.com");
    expect(times(html, VOICE_LABEL)).toBe(1);
  });

  it("draws no label for a typed turn, and one text before the words come", () => {
    expect(bubble({})).not.toContain(VOICE_LABEL);
    expect(times(bubble({ content: "Voice note" }), "<p")).toBe(1);
  });
});
