/**
 * The founder's welcome of an Aroh build without the onboarding frame (task
 * 6341; layout from WS-OB GD-5a repair, item 10). The default brand keeps
 * main's body (`WelcomeInviteBody.test.ts`), and the frame has its own file
 * (`WelcomeInviteBody.aroh.test.ts`).
 *
 * The first win is the email. "Connect my email" is the main act, "Invite my
 * team" the second, and "Look around first" the quiet way out. The buttons
 * stand in ONE column, each the full width, so nothing wraps and nothing
 * stands alone on a row.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CONNECT_EMAIL_HREF, InviteBody, NEW_COMPANY_TITLE, newCompanyLead } from "./WelcomeDialog";

const html = (onTour?: () => void, canConnect?: boolean) => {
  vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
  return renderToStaticMarkup(createElement(InviteBody, { onDone: () => {}, onTour, canConnect }));
};

const text = (s: string) => s.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
/** The label of each button, in order. */
const labels = (h: string) => [...h.matchAll(/<button[^>]*>([\s\S]*?)<\/button>/g)].map((m) => text(m[1]));
/** The labels of the primary buttons. */
const mains = (h: string) => [...h.matchAll(/<button[^>]*data-variant="primary"[^>]*>([\s\S]*?)<\/button>/g)].map((m) => text(m[1]));

afterEach(() => vi.unstubAllEnvs());

describe("the founder's welcome", () => {
  it("says the company is ready, and leads to the email, by the brand", () => {
    expect(NEW_COMPANY_TITLE).toBe("Your company is ready");
    vi.stubEnv("NEXT_PUBLIC_BRAND", "");
    expect(newCompanyLead()).toBe(
      "Start by connecting your email. Metorite brings all your inboxes into one place and sorts them for you.",
    );
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    expect(newCompanyLead()).toContain("Aroh brings all your inboxes");
  });

  it("offers Connect my email first, as the one main act, and links it to the connect choices", () => {
    const h = html();
    expect(labels(h)).toEqual(["Connect my email", "Invite my team", "Look around first"]);
    expect(mains(h)).toEqual(["Connect my email"]);
    expect(CONNECT_EMAIL_HREF).toBe("/email?connect=1");
    expect(h).toContain(`href="${CONNECT_EMAIL_HREF.replace("&", "&amp;")}"`);
    expect(h).toContain('href="/settings/organization"');
  });

  it("with no Email app, Invite my team is the main act, and no link leads to a refusal", () => {
    const h = html(undefined, false);
    expect(labels(h)).toEqual(["Invite my team", "Look around first"]);
    expect(mains(h)).toEqual(["Invite my team"]);
    expect(h).not.toContain("/email");
  });

  it("with the tour button, every button stands in one column, the full width", () => {
    const h = html(() => {});
    expect(labels(h)).toEqual(["Connect my email", "Invite my team", "Show me around", "Look around first"]);
    const column = h.match(/<div class="([^"]*)"><a /)?.[1] ?? "";
    expect(column).toContain("flex-col");
    expect(column).not.toMatch(/flex-row|flex-wrap/);
    const buttons = h.match(/<button[^>]*class="[^"]*"/g) ?? [];
    expect(buttons).toHaveLength(4);
    for (const b of buttons) expect(b).toContain("w-full");
    // Each link around a button fills the column too.
    expect(h.match(/<a [^>]*class="block"/g)).toHaveLength(2);
  });
});
