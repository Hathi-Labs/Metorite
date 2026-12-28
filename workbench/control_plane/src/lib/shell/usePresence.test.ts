/**
 * USG-2 (task 7035, `operator_usage_analytics.md` §5.1): a slow, a failed or a
 * hanging capture changes no page, and the hook sends only for a person who is
 * there. The real hook runs under React on the small DOM.
 */
import { MiniEvent, miniDocument } from "@/lib/testing/miniDom";

import { act, createElement, StrictMode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { newPageLoad, usePresence } from "./usePresence";

const APP = "8b0f7f1e-5a0e-4a53-9d5b-0d7a1f6c2e11";
const seen = { visibilityState: "visible" };
let sent: { url: string; init: RequestInit }[] = [];
let answer: () => Promise<Response>;
let root: Root | null = null;
let box: ReturnType<typeof miniDocument.createElement>;
let noise: unknown[] = [];
const onRejection = (reason: unknown) => void noise.push(reason);

function Page({ path, email }: { path: string; email: string | null }) {
  usePresence(path, email);
  return createElement("p", null, `the page ${path}`);
}

async function show(path: string, search = "", email: string | null = "ana@example.com") {
  Object.assign(window, { location: { search } });
  await act(async () => root!.render(createElement(Page, { path, email })));
}
/** One act of a person. The window hears each one, in the capture phase. */
function press(type = "pointerdown", capture = true) {
  (window as unknown as { hear: (e: MiniEvent, capture: boolean) => void }).hear(
    new MiniEvent(type, { key: "zz-key", target: "zz-target" }), capture);
}
const wait = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const bodies = () => sent.map((s) => JSON.parse(String(s.init.body)) as unknown);

beforeEach(() => {
  vi.useFakeTimers();
  newPageLoad();
  sent = [];
  noise = [];
  seen.visibilityState = "visible";
  Object.defineProperty(miniDocument, "visibilityState", { get: () => seen.visibilityState, configurable: true });
  answer = async () => new Response('{"on":true}');
  vi.stubGlobal("fetch", (url: string, init: RequestInit) => {
    sent.push({ url, init });
    return answer();
  });
  for (const word of ["error", "warn", "log"] as const) {
    vi.spyOn(console, word).mockImplementation((...args) => void noise.push(args));
  }
  process.on("unhandledRejection", onRejection);
  box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
});

afterEach(() => {
  act(() => root?.unmount());
  process.off("unhandledRejection", onRejection);
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("sends at a module change, and then once a minute", async () => {
  await show("/crm");
  press();
  expect(bodies()).toEqual([{ module: "crm" }]);
  expect(sent[0].url).toBe("/api/usage/presence");
  await show("/crm/deals/42");
  expect(sent).toHaveLength(1);
  await wait(30_000);
  await show("/tasks");
  expect(bodies()).toEqual([{ module: "crm" }, { module: "tasks" }]);
  for (let minute = 0; minute < 3; minute++) {
    await wait(50_000);
    press("keydown");
    await wait(10_000);
  }
  expect(sent).toHaveLength(5);
});

it("one act gives one send, on each run", async () => {
  await show("/crm");
  press();
  await wait(300_000);
  expect(sent).toHaveLength(1);
  press("keydown");
  await wait(1_000);
  press("keydown"); // An act after the send counts for the next minute.
  await wait(300_000);
  expect(sent).toHaveLength(3);
});

it("sends the module and the app id only, and nothing of the act", async () => {
  await show("/studio/package-preview", `?pkg=${APP}&q=zz-search`);
  press("keydown");
  await show("/build/apps/zz-slug");
  expect(bodies()).toEqual([{ module: "custom-app", app_id: APP }, { module: "custom-app" }]);
  expect(JSON.stringify(sent)).not.toContain("zz-");
});

it("sends nothing before the first act, while hidden, or after 60 s with no act", async () => {
  await show("/crm");
  await wait(180_000);
  expect(sent).toHaveLength(0);
  press();
  expect(sent).toHaveLength(1);
  await wait(50_000);
  press();
  seen.visibilityState = "hidden";
  await wait(10_000);
  expect(sent).toHaveLength(1);
  seen.visibilityState = "visible";
  await wait(60_000);
  expect(sent).toHaveLength(1);
});

it.each(["idle", "hidden"])("a person who comes back after %s is seen at once, and then once a minute", async (why) => {
  await show("/crm");
  press();
  await wait(50_000);
  if (why === "hidden") {
    press();
    seen.visibilityState = "hidden";
  }
  await wait(95_000);
  expect(sent).toHaveLength(1);
  const before = sent.length;
  seen.visibilityState = "visible";
  press("wheel");
  expect(sent).toHaveLength(before + 1);
  press("wheel");
  await wait(59_000);
  expect(sent).toHaveLength(before + 1);
  press();
  await wait(1_000);
  expect(sent).toHaveLength(before + 2);
});

it("the move of the focus into a frame is one act, and an open app gives no more", async () => {
  await show("/studio/package-preview", `?pkg=${APP}`);
  const focus = { tagName: "BODY" };
  Object.defineProperty(miniDocument, "activeElement", { get: () => focus, configurable: true });
  press("blur", false);
  await wait(0);
  expect(sent).toHaveLength(0); // The person went to another window.
  press("blur", false);
  focus.tagName = "IFRAME"; // Some browsers set it after the event.
  await wait(0);
  expect(bodies()).toEqual([{ module: "custom-app", app_id: APP }]);
  await wait(300_000);
  // One act gives one send, and the focus alone gives no more minutes.
  expect(sent.length).toBe(1);
  press("blur", false);
  await act(async () => root!.unmount());
  root = null;
  expect(vi.getTimerCount()).toBe(0);
});

it("a scroll of the page itself is not an act", async () => {
  await show("/chat");
  press("scroll");
  expect(sent).toHaveLength(0);
});

it("sends nothing for a chromeless route, a path with no key or no account", async () => {
  await show("/signin");
  press();
  await show("/connect/authorize");
  press();
  await show("/centers/sales");
  press();
  await show("/crm", "", null);
  press();
  await wait(120_000);
  expect(sent).toHaveLength(0);
});

it("stops at the answer off, until the next page load", async () => {
  answer = async () => new Response('{"on":false}');
  await show("/crm");
  press();
  await wait(0);
  expect(vi.getTimerCount()).toBe(0);
  await show("/tasks");
  press();
  expect(vi.getTimerCount()).toBe(0);
  await wait(60_000);
  expect(sent).toHaveLength(1);
  // A second mount in the same page load stays off too.
  await act(async () => root!.unmount());
  root = createRoot(box as unknown as Element);
  await show("/notes");
  press();
  expect(sent).toHaveLength(1);
});

it("holds one timer, and an unmount clears it and each listener", async () => {
  const add = vi.spyOn(window, "addEventListener");
  const remove = vi.spyOn(window, "removeEventListener");
  await act(async () => root!.render(
    createElement(StrictMode, null, createElement(Page, { path: "/crm", email: "ana@example.com" }))));
  await show("/tasks");
  await show("/notes");
  expect(vi.getTimerCount()).toBe(1);
  press();
  await act(async () => root!.unmount());
  root = null;
  expect(vi.getTimerCount()).toBe(0);
  const acts = (calls: unknown[][]) => calls.map((c) => c[0]).filter((t) => String(t) !== "error").sort();
  expect(add.mock.calls.length).toBeGreaterThan(0);
  expect(acts(remove.mock.calls)).toEqual(acts(add.mock.calls));
  const before = sent.length;
  press();
  await wait(120_000);
  expect(sent).toHaveLength(before);
});

it.each<[string, () => Promise<Response>]>([
  ["slow", () => new Promise((done) => setTimeout(() => done(new Response('{"on":true}')), 20_000))],
  ["failed", () => Promise.reject(new TypeError("network"))],
  ["hanging", () => new Promise(() => undefined)],
  ["refused", async () => new Response("no", { status: 500 })],
  ["broken", async () => new Response("<html>")],
  ["empty", async () => new Response("null")],
])("a %s capture changes no page and shows no error", async (_name, how) => {
  answer = how;
  await show("/crm");
  press();
  expect(box.textContent).toBe("the page /crm");
  await show("/tasks");
  expect(box.textContent).toBe("the page /tasks");
  expect(sent).toHaveLength(2);
  await wait(30_000);
  press();
  await wait(30_000);
  // It goes on, with no retry in between.
  expect(sent).toHaveLength(3);
  expect(box.textContent).toBe("the page /tasks");
  expect(noise).toEqual([]);
});

it("a fetch that throws at once, and a browser with no AbortSignal.timeout, change no page", async () => {
  vi.stubGlobal("fetch", () => { throw new Error("blocked"); });
  await show("/crm");
  press();
  vi.stubGlobal("AbortSignal", {});
  await show("/tasks");
  await wait(0);
  expect(box.textContent).toBe("the page /tasks");
  expect(noise).toEqual([]);
});

it("each send has a limit of 3 s", async () => {
  const limit = vi.spyOn(AbortSignal, "timeout");
  await show("/crm");
  press();
  expect(limit.mock.calls).toEqual([[3000]]);
  expect(sent[0].init.signal).toBeInstanceOf(AbortSignal);
});
