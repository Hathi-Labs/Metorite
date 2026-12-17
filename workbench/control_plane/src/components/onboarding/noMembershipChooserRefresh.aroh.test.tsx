/**
 * The "no company" screen in the design refresh (AROH-8, task 6025). The
 * Aroh build turns the flag on, so it gets the same screen in its frame.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/designRefresh", () => ({ DESIGN_REFRESH: true, onboardingFrameOn: () => true, refreshForcesLight: () => false }));

import { NoMembership } from "./NoMembership";

// Task 6341: the chooser is Aroh only. The default brand keeps its screen
// (`noMembershipRefresh.test.tsx`).
beforeEach(() => vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh"));
afterEach(() => vi.unstubAllEnvs());

const text = (html: string) => html.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();

describe("the no-company screen with the refresh on", () => {
  it("shows the chooser once, in the wide glass frame, with no picture panel", () => {
    const html = renderToStaticMarkup(
      createElement(NoMembership, { email: "someone@example.com", name: "Dana Rao", onCheckAgain: async () => {} }),
    );
    expect(html).toContain('data-design-refresh=""');
    expect(html.match(/<h1/g)).toHaveLength(1);
    expect(html).toMatch(/<h1[^>]*>Welcome, Dana<\/h1>/);
    // Two option cards, each a heading of the second level.
    expect([...html.matchAll(/<h2[^>]*>([\s\S]*?)<\/h2>/g)].map((m) => text(m[1]))).toEqual([
      "Start my company on Aroh",
      "Join my company",
    ]);
    // The wide frame drops the picture panel, so the two cards stand side by side.
    expect(html).not.toContain("rf-panel");
    expect(new Set(html.match(/[\w.+-]+@[\w-]+\.[\w.]+/g))).toEqual(new Set(["someone@example.com"]));
    const buttons = [...html.matchAll(/<button[^>]*>([\s\S]*?)<\/button>/g)].map((m) => text(m[1]));
    // Before the signup answer comes, Start is an invisible placeholder of the
    // same size: a disabled button with no link (review, task 6341).
    expect(buttons).toEqual(["Not you?", "Create my company", "Copy invite request", "I was invited — check again", "Sign out"]);
    expect(html).toContain('data-signup-start="pending"');
    expect(html).toContain('aria-busy="true"');
    expect(html).not.toContain('href="/signup"');
  });
});
