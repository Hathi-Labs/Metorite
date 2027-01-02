/**
 * MT-1k: the page keeps the account of its first access answer.
 *
 * The real `AccessProvider` runs on the small DOM, with a scripted `/api/auth/me`.
 * Mutations. Each one turns this file red: `fixPageAccount` drops
 * `if (fixed) return`, or `AccessProvider` drops its call of `fixPageAccount`.
 */
import { miniDocument } from "@/lib/testing/miniDom";

import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import AccessProvider, { useAccess } from "@/components/AccessProvider";
import { pageAccountHeaders, resetPageAccountForTest } from "@/lib/pageAccount";

const A = { user_id: "22222222-2222-4222-8222-222222222222", organization: { id: "11111111-1111-4111-8111-111111111111" } };
const B = { user_id: "44444444-4444-4444-8444-444444444444", organization: { id: "33333333-3333-4333-8333-333333333333" } };
const NAMES_A = { "X-Expected-Organization": A.organization.id, "X-Expected-Member": A.user_id };

let root: Root;
let me: () => Response;
let reads: number;
let seen: ReturnType<typeof useAccess>;
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
function Probe() {
  seen = useAccess();
  return null;
}
const settle = () => act(async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0)); });
async function open(first: () => Response) {
  me = first;
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(async () => root.render(createElement(AccessProvider, null, createElement(Probe))));
  await settle();
}
/** The timer of 120 seconds fires one time. */
async function tick() {
  await act(async () => void vi.advanceTimersByTime(120_000));
  await settle();
}

beforeEach(() => {
  // The interval only. React and `settle` keep the real clock.
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  resetPageAccountForTest();
  reads = 0;
  vi.stubGlobal("fetch", async () => {
    reads += 1;
    return me();
  });
});
afterEach(() => {
  act(() => root.unmount());
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("keeps the first account after the timer read and after refresh()", async () => {
  await open(() => json(A));
  expect(pageAccountHeaders()).toEqual(NAMES_A);
  me = () => json(B);
  await tick();
  expect(reads).toBe(2);
  // The access on screen follows the answer. The account of the page does not.
  expect(seen.access.organization.id).toBe(B.organization.id);
  expect(pageAccountHeaders()).toEqual(NAMES_A);
  await act(async () => seen.refresh());
  expect(reads).toBe(3);
  expect(pageAccountHeaders()).toEqual(NAMES_A);
});

it.each([
  ["a server that does not answer", () => json({}, 502)],
  ["a refusal", () => json({}, 401)],
  ["an answer with no organization", () => json({ user_id: A.user_id, organization: {} })],
])("fixes nothing from %s, and takes the next complete answer", async (_name, first) => {
  await open(first);
  expect(pageAccountHeaders()).toEqual({});
  me = () => json(A);
  await tick();
  expect(pageAccountHeaders()).toEqual(NAMES_A);
});
