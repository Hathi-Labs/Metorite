/**
 * SGN-7 (task 6620, `signin_and_joining.md` §3.2): the card of a person with no
 * free seat, on the sign-in page of both brands.
 *
 * There is no DOM in vitest here. A test draws the real page to text, and it
 * reads the handler of an act from the element tree (`membershipStateActs.test.tsx`).
 */
import { createElement, isValidElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ConfiguredProvider } from "@/authPosture";

const h = vi.hoisted(() => ({
  query: "error=seat-waiting",
  signIn: vi.fn(async () => undefined as unknown),
  signOut: vi.fn(),
  last: undefined as unknown,
  /** Answers `useState` in place of React, for a component called as a function. */
  useState: null as null | ((init: unknown) => unknown),
  /** Answers the first `useState` of `useLastSignIn` in a drawn page. */
  drawn: false,
}));

vi.mock("react", async (real) => {
  const actual = await real<typeof import("react")>();
  const useState = (init: unknown) => {
    if (h.useState) return h.useState(init);
    // The server has no effect, so the drawn page gets the read here.
    if (h.drawn && init === undefined) return [h.last, () => {}];
    return (actual.useState as (i: unknown) => unknown)(init);
  };
  return { ...actual, useState };
});
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(h.query),
  useRouter: () => ({ push() {}, replace() {}, refresh() {} }),
  usePathname: () => "/signin",
}));
vi.mock("next-auth/react", () => ({
  signIn: h.signIn,
  signOut: h.signOut,
  useSession: () => ({ data: null, status: "unauthenticated" }),
}));

import { OTP_EMAIL_STORAGE_KEY } from "@/lib/emailOtp";

import SignInForm from "./SignInForm";
import { CHECK_FAILED, ONLY_ADMIN_LINE, SEAT_WAITING_TITLE, SeatWaitingActs } from "./SeatWaitingCard";
import { SEAT_WAITING_CODE, SEAT_WAITING_LINE, signInErrorMessage } from "./errorCopy";
import {
  ASK_ACCOUNT_KEY,
  LAST_PROVIDER_KEY,
  forgetSignIn,
  lastSignIn,
  pressProvider,
  type LastSignIn,
} from "./seatWaiting";

const GOOGLE: ConfiguredProvider = { id: "google", label: "Continue with Google" };
const MICROSOFT: ConfiguredProvider = { id: "microsoft-entra-id", label: "Continue with Microsoft" };
const EMAIL: ConfiguredProvider = { id: "resend", label: "Email me a sign-in code", kind: "email" };
const ALL = [GOOGLE, MICROSOFT, EMAIL];
const ME = "dana@example.com";

const text = (html: string) => html.replace(/<[^>]*>/g, " ").replace(/&#x27;/g, "'").replace(/\s+/g, " ").trim();
const buttons = (html: string) => [...html.matchAll(/<button[^>]*>([\s\S]*?)<\/button>/g)].map((m) => text(m[1]));

function draw(query: string, last: LastSignIn | null | undefined): string {
  h.query = query;
  h.last = last;
  h.drawn = true;
  try {
    return renderToStaticMarkup(createElement(SignInForm, { providers: ALL }));
  } finally {
    h.drawn = false;
  }
}

/** A tab with its own storage, and the page address that a load sets. */
let store: Map<string, string>;
let went: string[];
function browser(over: Partial<Storage> = {}) {
  store = new Map();
  went = [];
  vi.stubGlobal("window", {
    sessionStorage: {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, v),
      removeItem: (k: string) => void store.delete(k),
      ...over,
    },
    location: { assign: (u: string) => void went.push(u) },
  });
}

beforeEach(() => browser());
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

// ── The card ────────────────────────────────────────────────────────────────

describe.each([
  ["Metorite", "", "", "Metorite"],
  ["Metorite, refreshed", "", "1", "Metorite"],
  ["Aroh", "aroh", "", "Aroh"],
  ["Aroh, refreshed", "aroh", "1", "Aroh"],
])("the card in %s", (_name, brand, refresh, product) => {
  beforeEach(() => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", brand);
    vi.stubEnv("NEXT_PUBLIC_DESIGN_REFRESH", refresh);
  });

  it("says that no seat is free and that the admin knows, with two acts", () => {
    const html = draw("error=seat-waiting", { id: "google" });
    const words = text(html);
    expect(words).toContain(SEAT_WAITING_TITLE);
    expect(words).toContain("Your company has no free seat for you yet. Your admins can see that you wait.");
    expect(buttons(html)).toEqual(["Check again", "Sign out"]);
    expect(html.match(/<h1/g)).toHaveLength(1);
    // The only admin of a company has nobody to ask.
    expect(words).toContain(ONLY_ADMIN_LINE);
    // Nothing of the plain page, and no word of an older error.
    expect(words).not.toMatch(/Continue with|New here|New to|isn't authorized|Sign-in failed|paid|suspend/i);
    // No other product name (decision 10).
    expect(words).not.toContain(product === "Aroh" ? "Metorite" : "Aroh");
  });

  it("says that a new code comes by mail, for the email code", () => {
    const html = draw("error=seat-waiting", { id: "resend", email: ME });
    expect(buttons(html)).toEqual(["Check again by email code", "Sign out"]);
    expect(text(html)).toContain(`We send a new code to ${ME}.`);
    // The gateway sends no more than this, so the card says it before the press.
    expect(text(html)).toContain("We can send 3 codes in an hour.");
    expect(text(draw("error=seat-waiting", { id: "google" }))).not.toContain("in an hour");
  });

  it("holds Check again until the page read the tab", () => {
    const html = draw("error=seat-waiting", undefined);
    expect(buttons(html)).toEqual(["Check again", "Sign out"]);
    expect(html.match(/<button[^>]*disabled=""/g)).toHaveLength(1);
  });

  it("shows the sign-in buttons when the tab knows no last sign-in", () => {
    const html = draw("error=seat-waiting", null);
    const words = text(html);
    expect(words).toContain(SEAT_WAITING_LINE);
    expect(words).toContain("Sign in again to check.");
    expect(words).toContain(ONLY_ADMIN_LINE);
    expect(buttons(html)).toEqual(ALL.map((p) => p.label));
  });

  // A suspended or an unpaid company, a deleted one, an outage, and a stranger.
  it.each(["AccessDenied", "ConsoleUnavailable", "SeatWaiting", "seat-waiting ", "suspended", ""])(
    "never draws for the code %j",
    (code) => {
      const html = draw(new URLSearchParams({ error: code }).toString(), { id: "google" });
      expect(text(html)).not.toMatch(/waiting for a seat|free seat|Check again/i);
      expect(buttons(html)).toEqual(ALL.map((p) => p.label));
    },
  );

  // Decision c of the audit: the address is public, so it can carry no words.
  it("a forged address changes no word, and writes nothing", () => {
    const plain = draw("error=seat-waiting", { id: "google" });
    const forged = draw(
      "error=seat-waiting&company=Evil%20Corp&email=victim%40example.com&name=Victim&message=Pay%20now",
      { id: "google" },
    );
    expect(forged).toBe(plain);
    expect(store.size).toBe(0);
    expect(h.signIn).not.toHaveBeenCalled();
  });
});

it("gives the other sign-in pages the same line for the code", () => {
  expect(signInErrorMessage(SEAT_WAITING_CODE)).toBe(SEAT_WAITING_LINE);
  for (const code of ["AccessDenied", "ConsoleUnavailable", "WorkspaceChooserRequired"]) {
    expect(signInErrorMessage(code)).not.toMatch(/free seat/);
  }
});

// ── The two acts ────────────────────────────────────────────────────────────

function button(node: ReactNode, label: string): ReactElement<{ onClick: () => void }> | null {
  if (Array.isArray(node)) return node.reduce((hit, child) => hit ?? button(child, label), null);
  if (!isValidElement(node)) return null;
  const props = node.props as { children?: ReactNode; onClick?: () => void };
  if (props.onClick && props.children === label) return node as ReactElement<{ onClick: () => void }>;
  return button(props.children, label);
}

/** Press an act of the card. It gives what each `useState` was set to. */
async function press(last: LastSignIn, label: string): Promise<unknown[][]> {
  const sets: unknown[][] = [];
  h.useState = (init) => {
    const at = sets.push([]) - 1;
    return [init, (v: unknown) => sets[at].push(v)];
  };
  let tree: ReactNode;
  try {
    tree = SeatWaitingActs({ last, callbackUrl: "/tasks" });
  } finally {
    h.useState = null;
  }
  const b = button(tree, label);
  expect(b, label).not.toBeNull();
  b!.props.onClick();
  for (let i = 0; i < 5; i++) await new Promise((r) => setImmediate(r));
  return sets;
}

describe("Check again", () => {
  it.each(["google", "microsoft-entra-id"] as const)("starts a new sign-in with %s and no account picker", async (id) => {
    await press({ id }, "Check again");
    expect(h.signIn.mock.calls).toEqual([[id, { callbackUrl: "/tasks" }]]);
  });

  it("asks for a new code at the address of the last one", async () => {
    await press({ id: "resend", email: ME }, "Check again by email code");
    expect(h.signIn.mock.calls).toEqual([["resend", { email: ME, callbackUrl: "/tasks" }]]);
  });

  it("says so when signIn throws, and gives the acts back", async () => {
    h.signIn.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    const [busy, error] = await press({ id: "google" }, "Check again");
    expect(busy).toEqual(["check", null]);
    expect(error).toEqual([null, CHECK_FAILED]);
  });
});

describe("Sign out", () => {
  it("forgets the person, opens a plain sign-in page, and signs nobody out", async () => {
    store.set(LAST_PROVIDER_KEY, "google");
    store.set(OTP_EMAIL_STORAGE_KEY, ME);
    await press({ id: "google" }, "Sign out");
    expect(went).toEqual(["/signin"]);
    expect([...store]).toEqual([[ASK_ACCOUNT_KEY, "1"]]);
    // Another account can still be live in this browser.
    expect(h.signOut).not.toHaveBeenCalled();
    expect(h.signIn).not.toHaveBeenCalled();
  });

  it("makes the next provider ask which account, one time", () => {
    forgetSignIn();
    expect(pressProvider("google")).toEqual({ prompt: "select_account" });
    expect(pressProvider("google")).toBeUndefined();
  });
});

// ── The memory of the tab ───────────────────────────────────────────────────

describe("the last sign-in", () => {
  it("is the provider of the last press", () => {
    expect(lastSignIn(ALL)).toBeNull();
    expect(pressProvider("google")).toBeUndefined();
    expect(lastSignIn(ALL)).toEqual({ id: "google" });
    expect(pressProvider("microsoft-entra-id", true)).toEqual({ prompt: "select_account" });
    expect(lastSignIn(ALL)).toEqual({ id: "microsoft-entra-id" });
  });

  it("holds the address for the email code only, in the form of the code page", () => {
    store.set(OTP_EMAIL_STORAGE_KEY, "Dana@Example.com");
    pressProvider("resend");
    expect(lastSignIn(ALL)).toEqual({ id: "resend", email: ME });
    pressProvider("google");
    expect(lastSignIn(ALL)).toEqual({ id: "google" });
  });

  it.each([
    ["a provider that this deployment does not offer", "google", ME, [EMAIL]],
    ["a value that is no provider", "javascript:alert(1)", ME, ALL],
    ["the email code with no address", "resend", "", ALL],
    ["the email code with a value that is no address", "resend", "dana", ALL],
  ])("is unknown for %s", (_name, id, email, providers) => {
    store.set(LAST_PROVIDER_KEY, id);
    if (email) store.set(OTP_EMAIL_STORAGE_KEY, email);
    expect(lastSignIn(providers)).toBeNull();
  });

  it("is unknown when the browser refuses storage, and nothing throws", () => {
    const no = () => {
      throw new DOMException("denied", "SecurityError");
    };
    browser({ getItem: no, setItem: no, removeItem: no });
    expect(pressProvider("google")).toBeUndefined();
    expect(() => forgetSignIn()).not.toThrow();
    expect(lastSignIn(ALL)).toBeNull();
  });
});
