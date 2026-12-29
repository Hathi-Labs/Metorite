/**
 * Task 7135, live: the mark of a tapped example goes from the hook into the
 * request and onto the member's bubble, for a send, a steer and a send that
 * waits for an update. The real `useAgentChat` runs on the small DOM.
 */
import { miniDocument } from "@/lib/testing/miniDom";

import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { getSessionState, setSessionState } from "@/lib/chatStore";
import { EXAMPLE_ASK_EVENT } from "@/lib/exampleAsk";

import { useAgentChat } from "./useAgentChat";

type Chat = ReturnType<typeof useAgentChat>;
let chat: Chat;
let root: Root;
let bodies: Record<string, unknown>[];
let n = 0;
let thread = "";
/** The server folds the next request into a live run. */
let steering = false;

function Probe({ threadId, onChat }: { threadId: string; onChat: (c: Chat) => void }) {
  onChat(useAgentChat({ agentName: "orchestrator", threadId, mode: "copilot" } as Parameters<typeof useAgentChat>[0]));
  return null;
}

const mine = () => getSessionState(thread).messages.filter((m) => m.role === "user");
const marks = () => mine().map((m) => (m.customEvents ?? []).map((e) => e.name));

beforeEach(() => {
  bodies = [];
  thread = `t-example-${(n += 1)}`;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (String(url) === "/api/agent/chat" && init?.method === "POST") {
      const body = JSON.parse(String(init.body)) as Record<string, unknown>;
      bodies.push(body);
      if (steering) {
        return new Response(JSON.stringify({ steered: true }), { status: 202 });
      }
      return new Response('{"detail":"no"}', { status: 400 });
    }
    return new Response("{}", { status: 404 });
  }));
  steering = false;
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  act(() => root.render(createElement(Probe, { threadId: thread, onChat: (c) => { chat = c; } })));
});
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
});

it("a send carries the mark in the request and on the bubble", async () => {
  await act(async () => void (await chat.sendMessage("Plan my day", { example: true })));
  expect(bodies).toHaveLength(1);
  expect(bodies[0]).toMatchObject({ message: "Plan my day", exampleAsk: true });
  expect(bodies[0]).not.toHaveProperty("typed");
  expect(marks()[0]).toContain(EXAMPLE_ASK_EVENT);
});

it("a typed send carries no example mark", async () => {
  await act(async () => void (await chat.sendMessage("Plan my day", { typed: true })));
  expect(bodies[0]).toMatchObject({ typed: true });
  expect(bodies[0]).not.toHaveProperty("exampleAsk");
  expect(marks()[0]).toEqual([]);
});

it("a steer carries the mark in the request and beside the steered mark", async () => {
  // A live stream of this tab reads the thread, so the hook looks for no other run.
  act(() => setSessionState(thread, (prev) => ({ ...prev, isLoading: true, abortController: new AbortController() })));
  steering = true;
  await act(async () => void (await chat.steerMessage("What is late?", { example: true })));
  expect(bodies[0]).toMatchObject({ message: "What is late?", exampleAsk: true });
  expect(marks()[0]).toEqual(["steered", EXAMPLE_ASK_EVENT]);
});

it("a send that waits for an update keeps the mark, and the later send reads it", async () => {
  act(() => setSessionState(thread, (prev) => ({ ...prev, outage: true })));
  await act(async () => void (await chat.sendMessage("Plan my day", { example: true })));
  expect(bodies).toHaveLength(0);
  expect(marks()).toEqual([[EXAMPLE_ASK_EVENT]]);
  act(() => setSessionState(thread, (prev) => ({ ...prev, outage: false })));
  await act(async () => void (await chat.sendMessage("Plan my day", { heldId: mine()[0].id })));
  expect(bodies[0]).toMatchObject({ message: "Plan my day", exampleAsk: true });
});
