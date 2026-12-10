/**
 * Task 5843 fix round 3: what the bubble DRAWS and COPIES for a turn with
 * step lines (`projects_ai_chat.md` §24.13).
 *
 * The verifier saw "[step] Found 4 orders…" and a half mark "[st" draw as
 * answer text, with the caret, while a labelled turn streamed with no card.
 * The body blanked the marked line, and `MarkdownMessage` then fell back to
 * the raw `content`. Copy also took the raw `content` at the end of the turn.
 * These tests render the real `MessageBubble` (node, no DOM, as
 * `chatTaskPills.test.ts` does) and read the text that it draws, and the
 * text that it hands to the action bar.
 *
 * R7 fences named here:
 *   * `step-draw-live`: a live labelled turn draws no "[step]" and no half
 *     mark as text, and it draws the step line in the live list.
 *   * `step-draw-copy`: Copy takes the answer of E4 (only marked lines, so the
 *     last one) and of E9 (a marked line and the answer in one segment).
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { RenderedLink } from "@/lib/nextLinkMock.fixture";

const links = vi.hoisted(() => [] as unknown[]) as RenderedLink[];
const copied = vi.hoisted(() => [] as string[]);

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("next/link", async () => (await import("@/lib/nextLinkMock.fixture")).nextLinkModule(links));
// The action bar: keep the text that Copy would take, and draw nothing.
vi.mock("@/components/MessageActionBar", () => ({
  default: (p: { content: string }) => {
    copied.push(p.content);
    return null;
  },
}));

import MessageBubble from "@/components/MessageBubble";
import type { ChatMessage } from "@/lib/chatStore";
import { STEP_NARRATION_EVENT } from "@/lib/stepNarration";

const LINE = "Found 4 orders from Lutz for S14446. Now opening the newest one.";
const ANSWER = "The price on PO-1182 is 4,250 for each unit.";
const LABEL = { name: STEP_NARRATION_EVENT, value: { on: true }, segmentCutoff: 0 };
const READ = { id: "t-1", name: "find_tasks", args: {}, status: "done" as const, result: "4 orders" };

/** A labelled orchestrator turn. `text` is the last segment and the raw
 *  `content`, as the live reducer holds them since the last tool start. */
function turn(segments: string[], extra: Partial<ChatMessage> = {}): ChatMessage {
  const last = segments[segments.length - 1] ?? "";
  return {
    id: "a1",
    role: "assistant",
    content: last,
    timestamp: new Date("2026-12-10T10:00:00Z").getTime(),
    segments: segments.map((text, i) => ({ id: `m-${i + 1}`, text })),
    toolEvents: [READ],
    progressLines: [`↳ ${last.slice(0, 80)}`],
    customEvents: [LABEL],
    authorEmail: "orchestrator",
    authorKind: "agent",
    ...extra,
  } as ChatMessage;
}

/** The text a member sees: the markup with the tags taken out. */
function seen(message: ChatMessage): string {
  const html = renderToStaticMarkup(createElement(MessageBubble, { message, sessionId: "s-1" }));
  return html.replace(/<[^>]+>/g, " ").replace(/&quot;/g, "\"").replace(/&#x27;/g, "'").replace(/\s+/g, " ");
}

const LIVE = { streaming: true, isThinkingActive: true };

beforeEach(() => {
  copied.length = 0;
});

describe("step-draw-live", () => {
  it("draws no raw mark while a marked line streams with no card", () => {
    const text = seen(turn([`[step] ${LINE}`], LIVE));
    expect(text).not.toContain("[step]");
    // The line itself shows once, in the live list, and not as answer text.
    expect(text.split(LINE).length - 1).toBe(1);
  });

  it("draws no half mark while the mark still streams", () => {
    for (const half of ["[", "[st", "[step"]) {
      const text = seen(turn([`[step] ${LINE}`, half], LIVE));
      expect(text, half).not.toContain(` ${half} `);
      expect(text, half).not.toContain("[st");
    }
  });

  it("draws the answer text that comes after a marked line", () => {
    const text = seen(turn([`[step] ${LINE}`, ANSWER], LIVE));
    expect(text).toContain(ANSWER);
    expect(text).not.toContain("[step]");
  });

  it("draws a turn with no label as before, mark and all", () => {
    const text = seen(turn([`[step] ${LINE}`], { ...LIVE, customEvents: [] }));
    expect(text).toContain(`[step] ${LINE}`);
  });
});

describe("step-draw-copy", () => {
  it("E4: every line marked, so Copy takes the last line with no mark", () => {
    const text = seen(turn([`[step] ${LINE}`, `[step] ${ANSWER}`]));
    expect(copied).toEqual([ANSWER]);
    expect(text).toContain(ANSWER);
    expect(text).not.toContain("[step]");
  });

  it("E9: a marked line and the answer in one segment, so Copy takes the answer only", () => {
    const text = seen(turn([`[step] ${LINE}\n${ANSWER}`]));
    expect(copied).toEqual([ANSWER]);
    expect(text).not.toContain("[step]");
  });

  it("a turn with no label copies its content as before", () => {
    seen(turn([`[step] ${LINE}`], { customEvents: [] }));
    expect(copied).toEqual([`[step] ${LINE}`]);
  });
});
