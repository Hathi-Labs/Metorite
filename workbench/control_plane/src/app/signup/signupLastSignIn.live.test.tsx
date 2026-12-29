/**
 * SGN-7 (task 6620): a provider press on `/signup` is the last sign-in of the
 * tab, as on `/signin`. Without it, an email address that an older sign-in left
 * in the tab came back on the waiting card, for another person.
 */
import { MiniEvent, miniDocument } from "@/lib/testing/miniDom";

import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { ConfiguredProvider } from "@/authPosture";

const h = vi.hoisted(() => ({ signIn: vi.fn() }));
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ push() {}, replace() {}, refresh() {} }),
  usePathname: () => "/signup",
}));
// Both ask the browser for more than the small DOM holds.
vi.mock("next/link", () => ({ default: ({ children }: { children: React.ReactNode }) => children }));
vi.mock("next/image", () => ({ default: () => null }));
// The small DOM has no `<select>` options, and this test sets no state.
vi.mock("@/components/ui/Input", async (real) => ({
  ...(await real<typeof import("@/components/ui/Input")>()),
  Select: () => null,
}));
vi.mock("next-auth/react", () => ({
  signIn: h.signIn,
  signOut: () => undefined,
  useSession: () => ({ data: null, status: "unauthenticated" }),
}));

import { OTP_EMAIL_STORAGE_KEY } from "@/lib/emailOtp";

import { ASK_ACCOUNT_KEY, LAST_PROVIDER_KEY, lastSignIn } from "../signin/seatWaiting";
import SignUpForm from "./SignUpForm";

const ALL: ConfiguredProvider[] = [
  { id: "google", label: "Continue with Google" },
  { id: "microsoft-entra-id", label: "Continue with Microsoft" },
  { id: "resend", label: "Email me a sign-in code", kind: "email" },
];
const store = new Map<string, string>();
let root: Root;

beforeEach(() => {
  store.clear();
  (window as unknown as { sessionStorage: unknown }).sessionStorage = {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
    removeItem: (k: string) => void store.delete(k),
  };
  // The hop answers 401, so the form offers the providers.
  vi.stubGlobal("fetch", async () => new Response("{}", { status: 401 }));
});
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

async function signedOutStep(brand: string) {
  vi.stubEnv("NEXT_PUBLIC_BRAND", brand);
  vi.stubEnv("NEXT_PUBLIC_SIGNUP_ONE_FIELD", "1");
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(async () => root.render(createElement(SignUpForm, { providers: ALL })));
  const name = miniDocument.querySelectorAll("input")[0];
  // A browser gives an input with no type the type "text", and React asks for it.
  name.type = "text";
  act(() => name.enter("Acme Labs"));
  await act(async () => void miniDocument.querySelector("form")!.dispatchEvent(new MiniEvent("submit")));
  await act(async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0)); });
}
const press = (label: string) =>
  act(() => miniDocument.querySelectorAll("button").find((b) => b.textContent.endsWith(label))!.press());

it.each([
  ["", "google", "Continue with Google"],
  ["", "microsoft-entra-id", "Continue with Microsoft"],
  ["aroh", "google", "Continue with Google"],
  ["aroh", "microsoft-entra-id", "Continue with Microsoft"],
])("in the brand %j, a press of %s leaves no older address for the card", async (brand, id, label) => {
  store.set(LAST_PROVIDER_KEY, "resend");
  store.set(OTP_EMAIL_STORAGE_KEY, "older@example.com");
  expect(lastSignIn(ALL)).toEqual({ id: "resend", email: "older@example.com" });
  await signedOutStep(brand);
  press(label);
  expect(h.signIn.mock.calls).toEqual([[id, { callbackUrl: "/signup" }, undefined]]);
  expect(lastSignIn(ALL)).toEqual({ id });
});

it("asks which account after Sign out on the waiting card", async () => {
  store.set(ASK_ACCOUNT_KEY, "1");
  await signedOutStep("aroh");
  press("Continue with Google");
  expect(h.signIn.mock.calls).toEqual([["google", { callbackUrl: "/signup" }, { prompt: "select_account" }]]);
});
