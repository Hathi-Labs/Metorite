/**
 * SGN-2 (task 6615): a paused, removed or invited person reads a true screen,
 * in both brands. These tests render the REAL `AppShell`, as
 * `noMembership.test.tsx` does. Each case fails on the code before the slice,
 * where the person read "Create my company" and "I was invited".
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { NO_ACCESS, closedState, isOrgless, shouldPollWorkspace, type Access } from "@/lib/access";

const h = vi.hoisted(() => ({ access: {} as Record<string, unknown>, isMobile: false }));

vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({ access: h.access, loading: false, stale: false, refresh: async () => {} }),
}));
vi.mock("@/components/ViewModeProvider", () => ({
  useViewMode: () => ({ isMobile: h.isMobile, isNarrow: h.isMobile, forceDesktop: false, toggleView: () => {} }),
}));
vi.mock("next/navigation", () => ({
  usePathname: () => "/",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock("next-auth/react", () => ({
  useSession: () => ({ data: { user: { email: "someone@example.com" } }, status: "authenticated" }),
  signOut: vi.fn(async () => undefined),
}));
vi.mock("@/components/Sidebar", () => ({ default: () => "SIDEBAR", NeedsCount: () => null }));
vi.mock("@/lib/shell/ShellBar", () => ({ ShellFrame: ({ children }: { children?: unknown }) => ["COMMAND-BAR", children] }));
vi.mock("@/lib/shell/ChatBar", () => ({ AssistantWorkArea: ({ children }: { children?: unknown }) => ["ASSISTANT", children] }));
vi.mock("@/lib/shell/chatFlag", async (real) => ({ ...(await real<Record<string, unknown>>()), shellChatOn: () => true }));

import AppShell from "@/components/AppShell";
import { stateWords } from "./MembershipStateScreen";

const text = (html: string) => html.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
const shell = () => renderToStaticMarkup(createElement(AppShell, null, "THE-PAGE"));
const buttons = (html: string) => [...html.matchAll(/<button[^>]*>([\s\S]*?)<\/button>/g)].map((m) => text(m[1]));

function person(over: Partial<Access>): Access {
  const access = { ...NO_ACCESS, email: "someone@example.com", authenticated: true, ...over };
  h.access = access;
  return access;
}

beforeEach(() => {
  h.isMobile = false;
});
afterEach(() => vi.unstubAllEnvs());

const TWO_ACTS = ["Use another address", "Sign out"];
const STATES = [
  ["suspended", "Your access to Acme Labs is paused", "Ask an admin of Acme Labs.", TWO_ACTS],
  ["removed", "You are no longer a member of Acme Labs", "", TWO_ACTS],
  ["invited", "You are invited to Acme Labs", "Sign in again to open it.", ["Sign in again", "Use another address"]],
] as const;

describe.each([
  ["the default brand", "", ""],
  ["the default brand, refreshed", "", "1"],
  ["Aroh", "aroh", ""],
  ["Aroh, refreshed", "aroh", "1"],
])("in %s", (_name, brand, refresh) => {
  beforeEach(() => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", brand);
    vi.stubEnv("NEXT_PUBLIC_DESIGN_REFRESH", refresh);
  });

  it.each(STATES)("a person whose row is %s reads that, and the acts that work", (state, title, next, acts) => {
    for (const isMobile of [false, true]) {
      h.isMobile = isMobile;
      person({ no_membership: true, membership_state: state, membership_company: "Acme Labs" });
      const html = shell();
      const words = text(html);
      expect(words).toContain(title);
      expect(words).toContain(`${next} You signed in as someone@example.com`.trim());
      expect(buttons(html)).toEqual(acts);
      expect(words).not.toMatch(/I was invited|Create my company|Create a new organization|Start my company|Ask an admin to invite/i);
      expect(html).not.toContain('href="/signup"');
      // No app around it, and one heading.
      expect(html).not.toMatch(/THE-PAGE|SIDEBAR|COMMAND-BAR|ASSISTANT/);
      expect(html.match(/<h1/g)).toHaveLength(1);
    }
  });

  // The state `none` asks for the companies to join first: `joinCompany.test.tsx`.
  it.each([[null], [undefined]])("the state %s keeps the screen of a person with no company", (state) => {
    person({ no_membership: true, membership_state: state });
    expect(text(shell())).toMatch(/I was invited/);
  });
});

describe("the state", () => {
  // With IDENTITY_CUTOVER off the gateway names the company of a paused person,
  // and the home page has no feature gate. Mutation: drop `closedState` from
  // `isOrgless`, and the app stays.
  it("closes the app when the gateway still names the company", () => {
    const access = person({
      no_membership: false,
      membership_state: "suspended",
      membership_company: "Acme Labs",
      organization: { id: "a", slug: "acme", display_name: "Acme Labs" },
    });
    expect(isOrgless(access)).toBe(true);
    expect(shouldPollWorkspace(access, false)).toBe(false);
    expect(shell()).not.toMatch(/THE-PAGE|SIDEBAR/);
  });

  it("is null for a member, for a signed-out viewer and for a word that this build does not know", () => {
    expect(closedState(person({ is_active: true, membership_state: null }))).toBeNull();
    expect(closedState({ ...NO_ACCESS, membership_state: "removed" })).toBeNull();
    expect(closedState(person({ membership_state: "seat-waiting" as never }))).toBeNull();
  });

  it("says your company when the name is not known", () => {
    expect(stateWords("suspended", null)).toEqual({ title: "Your access to your company is paused", next: "Ask an admin of your company." });
    expect(stateWords("removed", "  ").title).toBe("You are no longer a member of your company");
  });
});
