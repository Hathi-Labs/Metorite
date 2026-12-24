/**
 * IN-9c: the result card on the mailbox OAuth return page.
 *
 * Mutations caught, by test:
 * - the card draws with the flag off (the page must stay as it was);
 * - the card draws on a failed connect (the bounce query);
 * - the card offers a build step for a mailbox, or loses "What works now".
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

let query = "";
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(query),
}));
vi.mock("../../lib/api", () => ({
  getConnectProviders: () => Promise.resolve(null),
  getMailAppInfo: () => Promise.resolve(null),
}));

import { resultCardEnabled } from "../../../integrations/lib/connectResult";
import OAuthCallbackPage from "./page";

function render(q: string, flag: "1" | "0"): string {
  query = q;
  vi.stubEnv("NEXT_PUBLIC_INTEGRATIONS_RESULT_CARD", flag);
  return renderToStaticMarkup(createElement(OAuthCallbackPage));
}

afterEach(() => vi.unstubAllEnvs());

const OK = "account_id=a1&email=me%40example.com&provider=microsoft";

describe("the mailbox return page result card", () => {
  it("shows the card with the unlocks line and no build offer when the flag is on", () => {
    const out = render(OK, "1");
    expect(out).toContain('data-result-card="mailbox"');
    expect(out).toContain("Read and send email from your own mailbox.");
    expect(out).not.toContain("Build an app");
    expect(out).not.toContain("Start from the template");
  });

  it("draws no card for a failed connect", () => {
    expect(render("error=access_denied&provider=microsoft", "1")).not.toContain("data-result-card");
  });

  it("draws no card with the flag off, and the rest of the page stays", () => {
    const out = render(OK, "0");
    expect(out).not.toContain("data-result-card");
    expect(out).toContain("Connected as me@example.com");
    expect(out).toContain("Open Email");
  });

  it("reads the flag as off with an empty env", () => {
    expect(resultCardEnabled({})).toBe(false);
  });
});
