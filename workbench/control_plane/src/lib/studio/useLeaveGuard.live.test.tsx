/** `useLeaveGuard` and the question before the account changes (task 7249). */
import { MiniEvent, miniDocument } from "@/lib/testing/miniDom";

import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, expect, it } from "vitest";

import { answerLeave, askToLeave, hasUnsaved, mountQuestion, takeBackLeave } from "@/lib/accountQuestion";
import { useLeaveGuard } from "./useLeaveGuard";

const skip = { current: false };
function Form({ dirty }: { dirty: boolean }) {
  useLeaveGuard(dirty, skip);
  return null;
}
const browserAsks = () => {
  const event = new MiniEvent("beforeunload");
  (window as unknown as { hear: (e: MiniEvent, capture: boolean) => void }).hear(event, false);
  return event.defaultPrevented;
};

let root: Root;
const draw = (dirty: boolean) => act(async () => root.render(createElement(Form, { dirty })));
afterEach(async () => {
  await act(async () => root.unmount());
  skip.current = false;
  takeBackLeave();
});

it("a form counts as unsaved only while it is dirty, on the page and not skipped", async () => {
  root = createRoot(miniDocument.createElement("div") as unknown as Element);
  await draw(false);
  expect(hasUnsaved()).toBe(false);
  await draw(true);
  expect(hasUnsaved()).toBe(true);
  skip.current = true;
  expect(hasUnsaved()).toBe(false);
  skip.current = false;
  await draw(false);
  expect(hasUnsaved()).toBe(false);
});

// Mutation: drop `leaveAgreed()` from the unload listener -> red.
it("after Leave, the browser does not ask a second time", async () => {
  root = createRoot(miniDocument.createElement("div") as unknown as Element);
  const unmount = mountQuestion();
  await draw(true);
  expect(browserAsks()).toBe(true);
  const asked = askToLeave();
  answerLeave(true);
  expect(await asked).toBe(true);
  expect(browserAsks()).toBe(false);
  takeBackLeave();
  expect(browserAsks()).toBe(true);
  unmount();
});
