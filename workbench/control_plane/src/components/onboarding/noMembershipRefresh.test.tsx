/**
 * The "no company" screen in the design refresh (AROH-8, task 6025). The
 * Aroh build turns the flag on, so it gets the same screen in its frame.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/designRefresh", () => ({ DESIGN_REFRESH: true, onboardingFrameOn: () => true, refreshForcesLight: () => false }));

import { NO_MEMBERSHIP_TITLE, NoMembership } from "./NoMembership";

const text = (html: string) => html.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();

describe("the no-company screen with the refresh on", () => {
  it("shows the same words and acts, once, in the onboarding frame", () => {
    const html = renderToStaticMarkup(
      createElement(NoMembership, { email: "someone@example.com", onCheckAgain: async () => {} }),
    );
    expect(html).toContain('data-design-refresh=""');
    expect(html.match(/<h1/g)).toHaveLength(1);
    expect(text(html)).toContain(NO_MEMBERSHIP_TITLE);
    expect(html.match(/[\w.+-]+@[\w-]+\.[\w.]+/g)).toEqual(["someone@example.com"]);
    const buttons = [...html.matchAll(/<button[^>]*>([\s\S]*?)<\/button>/g)].map((m) => text(m[1]));
    expect(buttons).toEqual([
      "Sign in with another address",
      "Ask an admin",
      "Sign out",
      "I was invited. Check again",
    ]);
    // The signup link waits for the answer of the server (task 6232).
    // `noMembershipSignup.test.tsx` proves the open case.
    expect(html).not.toContain('href="/signup"');
  });
});
