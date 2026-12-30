/**
 * SGN-4d-2 (task 6947): who sees the join screen, and what each state of it
 * says, in both brands. These tests render the REAL `AppShell` and `AccessGate`,
 * as `membershipState.test.tsx` does. A static render runs no effect, so a test
 * sets the first state. The browser is in `e2e/join-company.spec.ts`.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { NO_ACCESS, type Access } from "@/lib/access";
import type { JoinState, JoinView, PressWord } from "@/lib/joinCompany";

const h = vi.hoisted(() => ({ access: {} as Record<string, unknown>, first: null as unknown, signup: null as boolean | null }));

vi.mock("@/lib/joinCompany", async (real) => {
  const actual = await real<typeof import("@/lib/joinCompany")>();
  return { ...actual, get FIRST_STATE() { return h.first ?? actual.FIRST_STATE; } };
});
vi.mock("@/lib/signupStatus", async (real) => ({
  ...(await real<Record<string, unknown>>()),
  useSignupOpen: () => h.signup,
}));
vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({ access: h.access, loading: false, stale: false, refresh: async () => {} }),
}));
vi.mock("@/components/ViewModeProvider", () => ({
  useViewMode: () => ({ isMobile: false, isNarrow: false, forceDesktop: false, toggleView: () => {} }),
}));
vi.mock("next/navigation", () => ({
  usePathname: () => "/",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock("next-auth/react", () => ({
  useSession: () => ({ data: { user: { email: "arjun@acmelabs.com", name: "Arjun Rao" } }, status: "authenticated" }),
  signOut: vi.fn(async () => undefined),
}));
vi.mock("@/components/Sidebar", () => ({ default: () => "SIDEBAR", NeedsCount: () => null }));
vi.mock("@/lib/shell/ShellBar", () => ({ ShellFrame: ({ children }: { children?: unknown }) => ["COMMAND-BAR", children] }));
vi.mock("@/lib/shell/ChatBar", () => ({ AssistantWorkArea: ({ children }: { children?: unknown }) => ["ASSISTANT", children] }));

import AppShell from "@/components/AppShell";
import { NoMembership } from "./NoMembership";

const EMAIL = "arjun@acmelabs.com";
const ACME = { id: "a", name: "Acme Labs", owner: "priya@acmelabs.com", members: 12 };
const BETA = { id: "b", name: "<b>Beta & Sons</b> Fabrication and Heavy Engineering Works", owner: "<img src=x>@acmelabs.com", members: 1 };
/** `<bdi>` and `<wbr>` stand inside a word, so they are no space. */
const text = (html: string) => html.replace(/<\/?(?:bdi|wbr)\/?>/g, "").replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
const acts = (html: string) => [...html.matchAll(/<(?:button|a)[^>]*>([\s\S]*?)<\/(?:button|a)>/g)].map((m) => text(m[1]));
const NO_COMPANY = /I was invited|Ask an admin$|Copy invite request|not a member of any company|Welcome, Arjun/;

function person(over: Partial<Access> = {}) {
  h.access = { ...NO_ACCESS, email: EMAIL, authenticated: true, no_membership: true, membership_state: "none", ...over };
}
/** The screen of before. React moves the preload of a picture out of the shell. */
const bare = (html: string) => html.replace(/<link rel="preload"[^>]*>/g, "");
const before = () =>
  bare(renderToStaticMarkup(createElement(NoMembership, { email: EMAIL, name: "Arjun Rao", onCheckAgain: async () => {} })));
function draw(view?: JoinView, over: Partial<JoinState> = {}): string {
  h.first = view ? { view, companies: [ACME], busy: null, pressed: false, ...over } : null;
  return renderToStaticMarkup(createElement(AppShell, null, "THE-PAGE"));
}

beforeEach(() => {
  h.first = null;
  h.signup = null;
  person();
});
afterEach(() => vi.unstubAllEnvs());

describe.each([
  ["the default brand", "", ""],
  ["the default brand, refreshed", "", "1"],
  ["Aroh", "aroh", ""],
  ["Aroh, refreshed", "aroh", "1"],
])("in %s", (_name, brand, refresh) => {
  let refreshed = false;
  beforeEach(async () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", brand);
    refreshed = refresh === "1";
    const flag = await import("@/lib/designRefresh");
    vi.spyOn(flag, "onboardingFrameOn").mockReturnValue(refreshed);
  });
  afterEach(() => vi.restoreAllMocks());

  // Mutation: draw the no-company screen while the answer waits.
  it("the first draw waits, and never shows the no-company screen", () => {
    const html = draw();
    expect(html).toContain('data-join-wait=""');
    expect(text(html)).toBe("");
    expect(html).not.toMatch(/<h1|<button|THE-PAGE|SIDEBAR/);
  });

  // Mutation: ask for each org-less person. The landing off then gains a wait.
  it.each([[null], [undefined]])("with the landing off (%s), the screen of before draws at once", (membership_state) => {
    person({ membership_state });
    const html = draw();
    expect(html).not.toContain("data-join");
    expect(text(html)).toMatch(/I was invited/);
    expect(bare(html)).toContain(`>${before()}</main>`);
  });

  it("none and off give the screen of before, byte for byte", () => {
    expect(bare(draw({ at: "none", note: null }))).toContain(`>${before()}</main>`);
  });

  it("a session with no proof keeps that screen, and gets one line with one act", () => {
    const plain = acts(draw({ at: "none", note: null }));
    const html = draw({ at: "none", note: "sign-in" });
    expect(acts(html).filter((a) => a !== "Sign in again")).toEqual(plain);
    expect(acts(html).filter((a) => a === "Sign in again")).toHaveLength(1);
    expect(text(html)).toContain("To check that, sign in again.");
    expect(html.match(/<h1/g)).toHaveLength(1);
  });

  // Mutation: drop the note of `skip`.
  it("after a skip, the no-company screen says that the company may be here", () => {
    const html = draw({ at: "none", note: "unchecked" });
    expect(acts(html)).toEqual(acts(draw({ at: "none", note: null })));
    expect(text(html)).toContain("We could not check for your company. It may be here already.");
  });

  it("one company: its name, its owner, its members and one Join act", () => {
    const html = draw({ at: "list" });
    const words = text(html);
    for (const w of ["You have an @acmelabs.com address", "Acme Labs", "Owner: priya@acmelabs.com", "12 members", `You signed in as ${EMAIL}`]) {
      expect(words).toContain(w);
    }
    expect(acts(html)).toEqual(["Join Acme Labs", "Use another address", "Sign out"]);
    expect(words).not.toMatch(NO_COMPANY);
    expect(html).not.toMatch(/THE-PAGE|SIDEBAR|COMMAND-BAR|ASSISTANT/);
    expect(html.match(/<h1/g)).toHaveLength(1);
  });

  it("more companies: one act for each, and the strange text stays text", () => {
    const html = draw({ at: "list" }, { companies: [ACME, BETA] });
    expect(acts(html).slice(0, 2)).toEqual(["Join Acme Labs", "Join"]);
    expect(html).toContain('aria-label="Join &lt;b&gt;Beta &amp; Sons&lt;/b&gt; Fabrication and Heavy Engineering Works"');
    expect(html).toContain("<bdi>&lt;img src=x&gt;<wbr/>@acmelabs.com</bdi>");
    expect(html.match(/<bdi>&lt;b&gt;Beta/g)).toHaveLength(1);
    expect(html).not.toMatch(/<b>|<img src=x|mailto:/);
    expect(text(html)).toContain("1 member");
  });

  it("offers a new company only below the list, and only with signup open", () => {
    for (const [signup, shown] of [[true, 1], [false, 0], [null, 0]] as const) {
      h.signup = signup;
      const html = draw({ at: "list" });
      expect(html.match(/href="\/signup"/g) ?? [], String(signup)).toHaveLength(shown);
      if (shown) expect(html.indexOf('href="/signup"')).toBeGreaterThan(html.indexOf("Join Acme Labs"));
    }
  });

  // Mutation: read a fault as "none".
  it("a fault says so, offers Try again, and offers no new company", () => {
    h.signup = true;
    for (const again of [false, true]) {
      const html = draw({ at: "fault", again });
      expect(text(html)).toContain("We could not check for your company It may be here already.");
      expect(acts(html)).toEqual(["Try again", ...(again ? ["Continue without this check"] : []), "Use another address", "Sign out"]);
      expect(html).not.toContain('href="/signup"');
      expect(text(html)).not.toMatch(NO_COMPANY);
    }
  });

  it.each<[PressWord, string, string[]]>([
    ["open", "You are a member now", ["Open my company"]],
    ["seat-waiting", "There is no free seat for you yet", ["Check again"]],
    ["requested", "Acme Labs has your request", ["Check again", "Back to the list"]],
    ["ask-admin", "Only an admin can let you in", ["Back to the list"]],
    ["try-again", "We could not finish this now", ["Try again"]],
    ["not-ready", "Acme Labs cannot take new members yet", ["Try again"]],
    ["not-open", "You cannot join Acme Labs by your address now", ["See the new list"]],
    ["off", "Nobody can join by mail address now", ["Continue"]],
    ["sign-in-again", "Sign in again to join Acme Labs", ["Sign in again"]],
    ["could-not-check", "We did not get an answer", ["Try again"]],
  ])("the word %s has its own screen", (word, title, own) => {
    h.signup = true;
    const html = draw({ at: "word", company: ACME, word });
    expect(text(html)).toContain(title);
    expect(acts(html)).toEqual([...own, "Use another address", "Sign out"]);
    expect(html).not.toContain('href="/signup"');
    expect(html.match(/<h1/g)).toHaveLength(1);
  });

  // A name of Hebrew or Arabic must not turn our own words around.
  it("each name and each owner in our words has its own bdi", () => {
    const view = (word: PressWord): JoinView => ({ at: "word", company: ACME, word });
    expect(draw(view("requested"))).toContain("<bdi>Acme Labs</bdi> has your request");
    expect(draw(view("ask-admin"))).toContain("Write to <bdi>priya<wbr/>@acmelabs.com</bdi>, the owner of <bdi>Acme Labs</bdi>, and");
    // A name that looks like our own marker stays a name.
    expect(draw({ at: "word", company: { ...ACME, name: "{owner}" }, word: "requested" })).toContain("<bdi>{owner}</bdi> has");
    const list = draw({ at: "list" });
    expect(list.replace(/<bdi>[^<]*<\/bdi>/g, "").replace(/aria-label="[^"]*"/g, "")).not.toContain("Acme Labs");
  });

  it("each act is off while a press runs", () => {
    const html = draw({ at: "list" }, { companies: [ACME, BETA], busy: "a" });
    expect(html.match(/<button[^>]* disabled=""/g)).toHaveLength(4);
    expect(html).toContain('aria-busy="true"');
  });
});
