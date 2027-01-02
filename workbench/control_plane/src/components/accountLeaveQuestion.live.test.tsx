/**
 * The question before the account changes, with a real form guard and the real switch hook
 * (task 7249). The small DOM has no focus trap, so `Modal` is a stand-in, and
 * `ConfirmDialog.test.ts` owns that part.
 */
import { MiniEvent, miniDocument } from "@/lib/testing/miniDom";

import { act, createElement, useRef, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { signOut } from "next-auth/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

vi.mock("next-auth/react", () => ({ signOut: vi.fn(async () => undefined), useSession: () => ({ data: null }) }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push() {} }), usePathname: () => "/" }));
vi.mock("@/components/ui/Modal", () => ({
  default: ({ open, title, children }: { open: boolean; title?: string; children: ReactNode }) =>
    open ? createElement("div", { role: "dialog" }, title, children) : null,
}));

import AccountLeaveQuestion from "@/components/AccountLeaveQuestion";
import { useSwitchAccount } from "@/components/AccountSwitcher";
import { COVER_SELECTOR } from "@/hooks/useDismiss";
import { accountHasLeft } from "@/lib/accountLeave";
import { leaveFirst, takeBackLeave } from "@/lib/accountQuestion";
import { signOutAll } from "@/lib/accountSwitch";
import { useLeaveGuard } from "@/lib/studio/useLeaveGuard";

const TARGET = { slot: 1, email: "b@two.test", name: null, organization: null };
const covers: unknown[] = [];
/** The menus let a sign-out that fails go to the console. The test catches it. */
let failed: unknown = null;

function Page({ dirty }: { dirty: boolean }) {
  const skip = useRef(false);
  useLeaveGuard(dirty, skip);
  const { error, pick } = useSwitchAccount(() => {}, (cover) => covers.push(cover));
  return createElement("main", null,
    createElement("button", { onClick: () => void pick(TARGET) }, "Switch"), error,
    createElement("button", { onClick: () => void leaveFirst(signOutAll).catch((e) => { failed = e; }) }, "Sign out of all"),
    createElement(AccountLeaveQuestion));
}

let root: Root;
let asked: string[];
const settle = () => act(async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0)); });
const dialog = () => miniDocument.querySelector('[role="dialog"]');
async function press(label: string) {
  const it = miniDocument.querySelectorAll("button").filter((b) => b.textContent.trim() === label).at(-1)!;
  await act(async () => it.press());
  await settle();
}
/** True when the browser asks before the page goes. */
const browserAsks = () => {
  const event = new MiniEvent("beforeunload");
  (window as unknown as { hear: (e: MiniEvent, capture: boolean) => void }).hear(event, false);
  return event.defaultPrevented;
};
async function open(dirty: boolean) {
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(async () => root.render(createElement(Page, { dirty })));
}

beforeEach(() => {
  asked = [];
  covers.length = 0;
  failed = null;
  vi.mocked(signOut).mockClear();
  vi.stubGlobal("fetch", async (url: string) => {
    asked.push(url);
    return new Response("{}", { status: 409 }); // the switch is refused, so the page stays
  });
});
afterEach(async () => {
  await act(async () => root.unmount());
  takeBackLeave();
  vi.unstubAllGlobals();
});

it("Stay sends no request, draws no cover, and the browser still asks before a reload", async () => {
  await open(true);
  await press("Switch");
  expect(dialog()!.textContent).toContain("you lose them");
  expect(miniDocument.querySelector("[data-leave-question]")).not.toBeNull();
  // Mutation: drop the question from COVER_SELECTOR -> red. An open account menu then closes under it.
  expect(COVER_SELECTOR.split(", ")).toContain("[data-leave-question]");
  expect([asked, covers]).toEqual([[], []]);
  await press("Stay");
  expect(dialog()).toBeNull();
  expect(miniDocument.querySelector("[data-leave-question]")).toBeNull();
  expect([asked, covers]).toEqual([[], []]);
  expect(browserAsks()).toBe(true);
});

it("Leave switches, and a switch that fails brings the question back", async () => {
  await open(true);
  await press("Switch");
  await press("Leave");
  expect(asked).toEqual(["/api/accounts/switch"]);
  expect(covers).toEqual([{ email: TARGET.email }, null]);
  expect(browserAsks()).toBe(true);
  await press("Switch");
  expect(dialog()).not.toBeNull();
  await press("Stay");
});

it("Sign out of all with an unsaved form: Stay sends nothing, and Leave signs out", async () => {
  await open(true);
  await press("Sign out of all");
  await press("Stay");
  expect(asked).toEqual([]);
  expect(signOut).not.toHaveBeenCalled();
  await press("Sign out of all");
  await press("Leave");
  expect(signOut).toHaveBeenCalledTimes(1);
  expect(browserAsks()).toBe(false);
});

// `accountHasLeft` is what the company details form reads before each request.
it("after a sign-out that fails, the form can save, and each question comes back", async () => {
  vi.mocked(signOut).mockRejectedValueOnce(new Error("offline"));
  await open(true);
  await press("Sign out of all");
  await press("Leave");
  expect(failed).toBeInstanceOf(Error);
  expect(accountHasLeft()).toBe(false);
  expect(browserAsks()).toBe(true);
  await press("Sign out of all");
  expect(dialog()).not.toBeNull();
  await press("Leave");
  expect(signOut).toHaveBeenCalledTimes(2);
});

// Mutation: drop the `pageshow` listener -> red.
it("the Back button that brings the page back ends the old Leave", async () => {
  await open(true);
  await press("Sign out of all");
  await press("Leave");
  expect(browserAsks()).toBe(false);
  const show = (persisted: boolean) =>
    (window as unknown as { hear: (e: MiniEvent, capture: boolean) => void }).hear(Object.assign(new MiniEvent("pageshow"), { persisted }), false);
  show(false);
  expect(browserAsks()).toBe(false);
  show(true);
  expect(browserAsks()).toBe(true);
});

it("a page with nothing unsaved switches at once", async () => {
  await open(false);
  await press("Switch");
  expect(dialog()).toBeNull();
  expect(asked).toEqual(["/api/accounts/switch"]);
});
