/**
 * STU-CHAT (task 5842): outside a Studio build thread, the trail draws as on origin/main.
 *
 * The coding trail (open steps, terminal blocks, libraries, diffs, the Now line) shows only in a
 * build thread with the code-first fact on. Every other chat keeps main's trail, byte for byte.
 * `__fixtures__/mainTrailMarkup.json` holds the server markup of each case below, rendered from
 * `ThinkingContainer.tsx` and `MarkdownMessage.tsx` of origin/main at e917218197, before any
 * STU-CHAT change. The markup of today must be the same text.
 *
 * To write the file again after a change to main's trail that the owner wants, run this file with
 * `TRAIL_MAIN_WRITE=1`, and say why in the commit.
 *
 * Mutation: give a step row of main a new class, or open the trail by default. A case turns red.
 *
 * 2026-12-10: the file was written again from the components of origin/main at 851161116d (no change
 * of MessageBubble or its imports since e917218197). The only change is the time under a finished
 * turn, which is now a mark: CI runs in UTC, and the first copy held "05:30 am" (IST).
 *
 * 2027-01-01 (task 6982): the file was written again. Only the words of a failed step changed: "failed"
 * is now "didn't work", the header says "1 step didn't work", and a screen reader hears it once.
 */
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";

import MarkdownMessage from "@/components/MarkdownMessage";
import MessageBubble from "@/components/MessageBubble";
import type { ChatMessage } from "@/lib/chatStore";
import ThinkingContainer, { ToolStepRow, TrailStartsOpen } from "@/components/ThinkingContainer";
import {
  CHECK_RUNNING,
  FINISHED_TURN,
  NOW,
  RESULT_CARD,
  RUNNING_SEGMENTS,
  RUNNING_TURN,
  SAVE_APPROVED,
  TURN_SEGMENTS,
} from "@/components/__fixtures__/trailEvents";

/** A finished build turn with a result card, and an approval line, in a chat that is no build thread. */
const cardTurn = (cardAt: number): ChatMessage => ({
  id: "a1", role: "assistant", timestamp: 0,
  content: TURN_SEGMENTS[TURN_SEGMENTS.length - 1].text,
  segments: TURN_SEGMENTS,
  toolEvents: FINISHED_TURN,
  customEvents: [{ ...RESULT_CARD, segmentCutoff: cardAt }],
} as unknown as ChatMessage);

const FILE = new URL("./__fixtures__/mainTrailMarkup.json", import.meta.url);
const WRITE = process.env.TRAIL_MAIN_WRITE === "1";

/**
 * The time under a finished turn (`toLocaleTimeString`) follows the time zone and the locale of the
 * machine: "05:30 am" here, "12:00 AM" on CI. The markup keeps a mark in its place, so the case
 * tests the layout and not the clock of the runner.
 */
const TIME = /(<div class="text-\[10px\] text-muted-foreground">)[^<]*\d{1,2}[:.]\d{2}[^<]*(<\/div>)/g;
const draw = (el: ReactElement): string => renderToStaticMarkup(el).replace(TIME, "$1«time»$2");

function cases(): Record<string, ReactElement> {
  const out: Record<string, ReactElement> = {
    "trail:closed:done": createElement(ThinkingContainer, { toolEvents: FINISHED_TURN, progressLines: [], isActive: false }),
    "trail:closed:active": createElement(ThinkingContainer, { toolEvents: RUNNING_TURN, progressLines: [], isActive: true }),
    "trail:open:done": createElement(
      TrailStartsOpen.Provider,
      { value: true },
      createElement(ThinkingContainer, {
        toolEvents: FINISHED_TURN, progressLines: [], reasoningBlocks: ["Plan the chart first."], isActive: false,
      }),
    ),
    "trail:open:active": createElement(
      TrailStartsOpen.Provider,
      { value: true },
      createElement(ThinkingContainer, { toolEvents: RUNNING_TURN, progressLines: [], isActive: true }),
    ),
    "message:done": createElement(MarkdownMessage, {
      content: TURN_SEGMENTS[TURN_SEGMENTS.length - 1].text,
      segments: TURN_SEGMENTS,
      toolEvents: FINISHED_TURN,
      isThinkingActive: false,
    }),
    "message:active": createElement(MarkdownMessage, {
      content: "",
      segments: RUNNING_SEGMENTS,
      toolEvents: RUNNING_TURN,
      isThinkingActive: true,
      streaming: true,
    }),
  };
  // STU-CHAT follow-up: a turn with cards. MessageBubble lays out its words and cards (`genUiFlow`).
  for (const at of [2, 4]) {
    out[`bubble:card-at-${at}`] = createElement(MessageBubble, {
      message: cardTurn(at), sessionId: "s1", receipts: [SAVE_APPROVED],
    } as never);
  }
  out["bubble:running"] = createElement(MessageBubble, {
    message: {
      id: "a2", role: "assistant", timestamp: 0, content: "", streaming: true, isThinkingActive: true,
      segments: RUNNING_SEGMENTS, toolEvents: RUNNING_TURN, customEvents: [RESULT_CARD],
    } as unknown as ChatMessage,
    sessionId: "s1",
  } as never);
  for (const event of [...FINISHED_TURN, CHECK_RUNNING]) {
    out[`row:${event.id}:open`] = createElement(ToolStepRow, { event, open: true });
    out[`row:${event.id}:closed`] = createElement(ToolStepRow, { event, open: false });
  }
  return out;
}

describe("outside a build thread, the trail draws as on origin/main", () => {
  beforeAll(() => {
    vi.useFakeTimers({ now: NOW, toFake: ["Date"] });
  });
  afterAll(() => {
    vi.useRealTimers();
  });

  const all = cases();
  const drawn = () => Object.fromEntries(Object.entries(all).map(([k, el]) => [k, draw(el)]));

  if (WRITE) {
    it("writes the markup of main", () => {
      writeFileSync(FILE, `${JSON.stringify({ base: "e917218197", markup: drawn() }, null, 2)}\n`, "utf8");
    });
    return;
  }

  const main = existsSync(FILE)
    ? (JSON.parse(readFileSync(FILE, "utf8")) as { markup: Record<string, string> }).markup
    : {};

  it("holds a markup of main for every case", () => {
    expect(Object.keys(main).sort()).toEqual(Object.keys(all).sort());
  });

  it.each(Object.keys(all))("%s", (key) => {
    expect(draw(all[key])).toBe(main[key]);
  });
});
