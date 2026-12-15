/**
 * The founder's welcome on Aroh (task 6341). With the onboarding frame, the
 * welcome takes the act system of the sign-in card: the main act is the pill
 * with the seed, each other act is the outlined pill, and "Look around first"
 * is a muted text act. The default brand keeps the stock dialog
 * (`WelcomeInviteBody.test.ts`).
 */
import { createElement } from "react";
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CONNECT_EMAIL_HREF, InviteBody, welcomeInFrame } from "./WelcomeDialog";

// The frame is on in this file. `lib/designRefresh.test.ts` holds the flag.
vi.mock("@/lib/designRefresh", async (original) => ({
  ...(await original<typeof import("@/lib/designRefresh")>()),
  DESIGN_REFRESH: true,
  onboardingFrameOn: () => true,
}));

const html = (onTour?: () => void, canConnect?: boolean) =>
  renderToStaticMarkup(createElement(InviteBody, { onDone: () => {}, onTour, canConnect }));
const text = (s: string) => s.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
/** Each act, in order: the tag, the variant and the label. */
const acts = (h: string) =>
  [...h.matchAll(/<(a|button)\b([^>]*)>([\s\S]*?)<\/\1>/g)].map((m) => ({
    tag: m[1],
    variant: m[2].match(/data-variant="(\w+)"/)?.[1],
    pill: /\bao-act\b/.test(m[2]),
    label: text(m[3]),
  }));

afterEach(() => vi.unstubAllEnvs());

describe("the founder's welcome on Aroh", () => {
  it("is in the frame only on Aroh", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "");
    expect(welcomeInFrame()).toBe(false);
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    expect(welcomeInFrame()).toBe(true);
  });

  it("draws the pills of the sign-in card: one main act, outlined second acts, a muted text act", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    const h = html(() => {});
    expect(acts(h)).toEqual([
      { tag: "a", variant: "primary", pill: true, label: "Connect my email" },
      { tag: "a", variant: "secondary", pill: true, label: "Invite my team" },
      { tag: "button", variant: "secondary", pill: true, label: "Show me around" },
      { tag: "button", variant: "text", pill: false, label: "Look around first" },
    ]);
    expect(h).toContain(`href="${CONNECT_EMAIL_HREF.replace("&", "&amp;")}"`);
    expect(h).toContain('href="/settings/organization"');
    // The main act carries the seed, so it is the 48 px pill of the frame.
    expect(h.match(/class="ao-seed"/g)).toHaveLength(1);
  });

  it("with no Email app, Invite my team is the main act", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    const h = html(undefined, false);
    expect(acts(h).map((a) => [a.label, a.variant])).toEqual([
      ["Invite my team", "primary"],
      ["Look around first", "text"],
    ]);
    expect(h).not.toContain("/email");
  });

  it("puts the popup in the frame, and gives the title and the lead the card's type", () => {
    const src = readFileSync(new URL("./WelcomeDialog.tsx", import.meta.url), "utf8");
    expect(src).toContain('className={inFrame ? "rf-frame" : undefined}');
    expect(src).toContain('<span className="rf-display">{NEW_COMPANY_TITLE}</span>');
    expect(src).toContain('<span className="rf-lead">{newCompanyLead()}</span>');
    const css = readFileSync(new URL("../app/globals.css", import.meta.url), "utf8");
    expect(css).toMatch(/\[role="dialog"\]\.rf-frame \.rf-display \{[^}]*font-size: 1\.5rem;/);
  });
});
