/**
 * A quote with unsaved lines and a change of account (tasks 7249 and 7295). The real hook, the real
 * switch and the real dialog run on the small DOM. All the values here are invented.
 *
 * The small DOM has no focus trap, so `Modal` is a stand-in, as in `accountLeaveQuestion.live.test.tsx`.
 */
import { MiniEvent, miniDocument } from "@/lib/testing/miniDom";

import { act, createElement, useEffect, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

vi.mock("@/components/AccessProvider", () => ({ useAccess: () => ({ access: { email: "asha@example.com", capabilities: [] } }) }));
vi.mock("next-auth/react", () => ({ signOut: vi.fn(async () => undefined), useSession: () => ({ data: null }) }));
vi.mock("next/navigation", () => ({ usePathname: () => "/crm" }));
vi.mock("@/components/ui/Modal", () => ({
  default: ({ open, title, children }: { open: boolean; title?: string; children: ReactNode }) =>
    open ? createElement("div", { role: "dialog" }, title, children) : null,
}));

import AccountLeaveQuestion from "@/components/AccountLeaveQuestion";
import { useSwitchAccount } from "@/components/AccountSwitcher";
import { leaveAccount, resetAccountLeft } from "@/lib/accountLeave";
import { takeBackLeave } from "@/lib/accountQuestion";
import { resetLeaving } from "@/lib/accountSwitch";
import { invalidate } from "@/lib/dataCache";

import { mayLeaveQuote, releaseQuote } from "./quoteGuard";
import type { Quote } from "./quotes";
import { ACCOUNT_LEFT, MAKE_LEFT, type QuoteStore } from "./quoteStore";
import { useDealQuotes } from "./useDealQuotes";

vi.setConfig({ testTimeout: 20_000, hookTimeout: 20_000 });

const NONE = { name: "", address: "", state_code: "", pin: "", gstin: "" };
const QUOTE: Quote = {
  id: "q1", deal_id: "d1", number: null, version: 1, currency: "INR", quote_date: "2027-03-10", valid_until: "2027-04-09",
  issued_at: null, replaced_by: null, state: "empty",
  subtotal: null, item_count: 0, updated_by: "asha@example.com", updated_at: "T1", bill_to: NONE, ship_to: NONE,
  lines: [{ id: "n", kind: "note", text: "Installation is included." }],
};
const TARGET = { slot: 1, email: "b@two.test", name: null, organization: null };

let root: Root;
let store: QuoteStore;
let sent: string[];
/** The answers of the switch and of the save wait until the test gives them. */
let answerSwitch: (status: number) => void;
let answerSave: (quote: Quote) => void;
const confirm = vi.fn(() => false);
const assign = vi.fn();

function Page() {
  const quotes = useDealQuotes("d1", true)!;
  useEffect(() => {
    store = quotes.store;
  }, [quotes.store]);
  const { pick } = useSwitchAccount(() => {});
  return createElement("main", null,
    createElement("button", { onClick: () => void pick(TARGET) }, "Switch"),
    createElement(AccountLeaveQuestion));
}
const settle = () => act(async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0)); });
async function press(label: string) {
  const button = miniDocument.querySelectorAll("button").filter((b) => b.textContent.trim() === label).at(-1)!;
  await act(async () => button.press());
  await settle();
}
const write = (text: string) => act(async () => store.setLine(store.get().draft!.lines[0].key, { text }));
const dialog = () => miniDocument.querySelector('[role="dialog"]');
const writes = () => sent.filter((s) => !s.startsWith("GET"));
/** True when the browser asks before the page goes. */
const browserAsks = () => {
  const event = new MiniEvent("beforeunload");
  (window as unknown as { hear: (e: MiniEvent, capture: boolean) => void }).hear(event, false);
  return event.defaultPrevented;
};

beforeEach(async () => {
  sent = [];
  confirm.mockClear();
  assign.mockClear();
  Object.assign(window, { confirm, location: { assign, href: "https://crm.invalid/crm", origin: "https://crm.invalid" } });
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    sent.push(`${method} ${url}`);
    if (url === "/api/accounts/switch") {
      const status = await new Promise<number>((resolve) => (answerSwitch = resolve));
      return new Response("{}", { status });
    }
    if (method === "PUT") return Response.json(await new Promise<Quote>((resolve) => (answerSave = resolve)));
    return Response.json(url.endsWith("/deals/d1/quotes") ? { quotes: [QUOTE] } : QUOTE);
  });
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(async () => root.render(createElement(Page)));
  await act(async () => store.open("q1"));
  await settle();
  await write("Installation takes one day.");
  sent = [];
});
afterEach(async () => {
  await act(async () => root.unmount());
  takeBackLeave();
  resetAccountLeft();
  resetLeaving();
  releaseQuote();
  invalidate("crm:");
  Reflect.deleteProperty(window, "location");
  vi.unstubAllGlobals();
});

// Mutation: drop `if (accountHasLeft()) throw refuse("blocked", ACCOUNT_LEFT);` from `save` in `quoteStore.ts` -> red.
it("a quote form writes nothing after the account has left", async () => {
  await press("Switch");
  await press("Leave");
  await act(async () => answerSwitch(200));
  await settle();
  expect(assign).toHaveBeenCalledWith("/");
  expect(writes()).toEqual(["POST /api/accounts/switch"]);
  let words = "";
  await act(async () => {
    // A save that goes out never gets an answer here, so the test does not wait for it.
    void store.save().catch((e: Error) => { words = e.message; });
    void store.make("INR");
  });
  await settle();
  expect(writes()).toEqual(["POST /api/accounts/switch"]);
  expect(words).toBe(ACCOUNT_LEFT);
  expect(store.get().makingText).toBe(MAKE_LEFT);
});

// Mutations, each -> red: drop `|| leaveAgreed()` from the unload listener in `useLeaveGuard.ts`, drop
// `|| (leaveAgreed() && accountHasLeft())` from `mayLeaveQuote` in `quoteGuard.ts`, or drop only
// `&& accountHasLeft()` there.
it("a page with an unsaved quote asks once on one way out, and again after Stay or a failed act", async () => {
  await press("Switch");
  expect(dialog()).not.toBeNull();
  expect(sent).toEqual([]);
  await press("Stay");
  expect(sent).toEqual([]);
  expect(browserAsks()).toBe(true);
  expect(mayLeaveQuote("/crm")).toBe(false);
  expect(confirm).toHaveBeenCalledTimes(1);

  await press("Switch");
  await press("Leave");
  expect(dialog()).toBeNull();
  expect(sent).toEqual(["POST /api/accounts/switch"]);
  expect(browserAsks()).toBe(false);
  // The switch still waits, so the page can stay. A move that closes the deal asks.
  expect(mayLeaveQuote("/crm")).toBe(false);
  expect(confirm).toHaveBeenCalledTimes(2);

  await act(async () => answerSwitch(409));
  await settle();
  expect(browserAsks()).toBe(true);
  expect(mayLeaveQuote("/crm")).toBe(false);
  expect(confirm).toHaveBeenCalledTimes(3);
  await press("Switch");
  expect(dialog()).not.toBeNull();
  await press("Leave");
  await act(async () => answerSwitch(200));
  await settle();
  // The account has left after the one question, so nothing asks again.
  expect(assign).toHaveBeenCalledWith("/");
  expect(dialog()).toBeNull();
  expect(browserAsks()).toBe(false);
  expect(mayLeaveQuote("/crm")).toBe(true);
  expect(confirm).toHaveBeenCalledTimes(3);
});

// Mutation: drop `leaveAgreed() &&` from `mayLeaveQuote` in `quoteGuard.ts` -> red.
it("a move away from the deal still asks when another tab changed the account", () => {
  leaveAccount();
  expect(mayLeaveQuote("/crm")).toBe(false);
  expect(confirm).toHaveBeenCalledTimes(1);
});

// Mutation: drop `&& state.saved === was.saved` from `useDealQuotes.ts` -> red.
it("the answer of a save asks nothing more after Leave, and new text does", async () => {
  await act(async () => { void store.save(); });
  await write("Installation takes two days.");
  await press("Switch");
  await press("Leave");
  await act(async () => answerSave({ ...QUOTE, updated_at: "T2", lines: [{ id: "n", kind: "note", text: "Installation takes one day." }] }));
  await settle();
  expect(store.get().saved!.updated_at).toBe("T2");
  expect(browserAsks()).toBe(false);
  await write("Installation takes three days.");
  expect(browserAsks()).toBe(true);
  await act(async () => answerSwitch(409));
  await settle();
});
