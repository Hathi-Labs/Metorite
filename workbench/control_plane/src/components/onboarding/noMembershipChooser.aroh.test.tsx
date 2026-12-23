/**
 * The Aroh chooser (task 6341) on the one screen of a signed-in person who is
 * a member of no company here (task 6025). The default brand keeps its
 * screen, and `noMembership.test.tsx` holds it.
 *
 * Production, 2026-12-10. `AccessGate` drew its card, and the shell around it
 * stayed: the command bar, the assistant, the phone's Ask tab and the polls.
 * So the person could chat, and each run was refused. These tests render the
 * REAL `AppShell`, on a desktop and on a phone. Each fails on the code before
 * the fix.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { NO_ACCESS, type Access } from "@/lib/access";

const h = vi.hoisted(() => ({
  access: {} as Record<string, unknown>,
  isMobile: false,
  pathname: "/",
}));

vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({ access: h.access, loading: false, stale: false, refresh: async () => {} }),
}));
vi.mock("@/components/ViewModeProvider", () => ({
  useViewMode: () => ({ isMobile: h.isMobile, isNarrow: h.isMobile, forceDesktop: false, toggleView: () => {} }),
}));
vi.mock("next/navigation", () => ({
  usePathname: () => h.pathname,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock("next-auth/react", () => ({
  useSession: () => ({ data: { user: { email: "someone@example.com" } }, status: "authenticated" }),
  signOut: vi.fn(async () => undefined),
}));
// The rest of the shell draws its name, so a test can see that it is absent.
vi.mock("@/components/Sidebar", () => ({ default: () => "SIDEBAR", NeedsCount: () => null }));
vi.mock("@/lib/shell/ShellBar", () => ({ ShellFrame: ({ children }: { children?: unknown }) => ["COMMAND-BAR", children] }));
vi.mock("@/lib/shell/ChatBar", () => ({ AssistantWorkArea: ({ children }: { children?: unknown }) => ["ASSISTANT", children] }));
vi.mock("@/lib/shell/chatFlag", async (real) => ({ ...(await real<Record<string, unknown>>()), shellChatOn: () => true }));

import AppShell from "@/components/AppShell";
import { adminMessage, firstName, otherAddressHint, welcomeHeading } from "./NoMembership";

/** The mark of the chooser (task 6341). The heading greets, so it is no detector. */
const CHOOSER = "data-no-membership-acts";

const text = (html: string) => html.replace(/<[^>]*>/g, " ").replace(/&amp;/g, "&").replace(/&#x27;/g, "'").replace(/\s+/g, " ").trim();

function member(over: Partial<Access>): void {
  h.access = { ...NO_ACCESS, email: "someone@example.com", authenticated: true, ...over };
}

const shell = () => renderToStaticMarkup(createElement(AppShell, null, "THE-PAGE"));

// Task 6341: the chooser is Aroh only. The default brand keeps its screen
// (`noMembership.test.tsx`).
afterEach(() => vi.unstubAllEnvs());

beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
  h.isMobile = false;
  h.pathname = "/";
  member({ no_membership: true, organization: {} });
});

describe("a person who is a member of no company", () => {
  // Task 4546: a member who signs in with a second address of their own.
  it("says how to add this inbox to the account they have", () => {
    expect(text(shell())).toContain(otherAddressHint());
  });

  // Mutation: drop the `isOrgless` branch of `AppShell`, and each case fails.
  it.each([
    ["a desktop", false, "/"],
    ["a desktop on the chat", false, "/chat"],
    ["a phone", true, "/"],
    ["a phone on the chat", true, "/chat"],
  ])("gets one screen and no app around it, on %s", (_name, isMobile, pathname) => {
    h.isMobile = isMobile;
    h.pathname = pathname;
    const html = shell();
    expect(html).toContain(CHOOSER);
    expect(html).not.toMatch(/THE-PAGE|SIDEBAR|COMMAND-BAR|ASSISTANT/);
    expect(html).not.toMatch(/data-app-shell|data-phone-nav-bar/);
    // One heading: the app bar, which holds the first one, is not there.
    expect(html.match(/<h1/g)).toHaveLength(1);
  });

  it("greets the person, and offers to start or join, with no other address or company", () => {
    const html = shell();
    // The heading greets. It never says what the person is not (task 6341).
    // Ishaan, 2026-12-15: with no first name the heading names the product.
    expect(html).toMatch(/<h1[^>]*>Welcome to Aroh<\/h1>/);
    expect(text(html)).not.toMatch(/not a member/i);
    expect(text(html)).toContain("You signed in as someone@example.com · Not you?");
    // Start first, then Join, then the quiet links.
    const t = text(html);
    expect(t.indexOf("Start my company on Aroh")).toBeGreaterThan(-1);
    expect(t.indexOf("Start my company on Aroh")).toBeLessThan(t.indexOf("Join my company"));
    expect(t).toContain("You'll be the owner. Takes about a minute.");
    expect(t).toContain("Your company already uses Aroh? Ask your admin to invite someone@example.com .");
    // Before the signup answer comes, Start keeps its place as an invisible
    // placeholder with no link, so the layout does not move when the answer
    // comes (review, task 6341). `noMembershipSignup.test.tsx` covers the rest.
    expect(html).toContain('data-signup-start="pending"');
    expect(html).not.toContain('href="/signup"');
    const buttons = [...html.matchAll(/<button[^>]*>([\s\S]*?)<\/button>/g)].map((m) => text(m[1]));
    expect(buttons).toEqual(["Not you?", "Create my company", "Copy invite request", "I was invited — check again", "Sign out"]);
    // The one address on the screen is the person's own.
    expect(new Set(html.match(/[\w.+-]+@[\w-]+\.[\w.]+/g))).toEqual(new Set(["someone@example.com"]));
  });

  it("greets by the first name of the session, and never by an address", () => {
    expect(welcomeHeading("Dana Rao")).toBe("Welcome, Dana");
    expect(welcomeHeading("  Dana  ")).toBe("Welcome, Dana");
    expect(welcomeHeading("")).toBe("Welcome to Aroh");
    expect(welcomeHeading(null)).toBe("Welcome to Aroh");
    expect(welcomeHeading(undefined)).toBe("Welcome to Aroh");
    expect(firstName("dana@example.com")).toBe("");
  });

  it("copies a message that names only the person's own address", () => {
    const words = adminMessage("someone@example.com");
    expect(words).toContain("someone@example.com");
    expect(words).toContain("Please invite it");
    expect(words.match(/[\w.+-]+@[\w-]+\.[\w.]+/g)).toEqual(["someone@example.com"]);
  });
});

describe("a member", () => {
  it("gets the app", () => {
    member({ no_membership: false, organization: { id: "org-a", slug: "a", display_name: "A" }, features: ["chat"] });
    const html = shell();
    expect(html).not.toContain(CHOOSER);
    expect(html).toContain("THE-PAGE");
  });

  // The read of the organization failed, and the directory named one. The
  // screen replaces the whole app, so it must not show.
  // Mutation: let `isOrgless` read the slug alone, and this fails.
  it("keeps the app when only the read of the organization failed", () => {
    member({ no_membership: false, organization: {}, features: ["chat"] });
    expect(shell()).not.toContain(CHOOSER);
  });
});
