/**
 * IN-9d: the result card on the CRM return (`/crm?connected=zoho`).
 *
 * Mutations caught, by test:
 * - the card draws with the flag off;
 * - the card draws on an error return;
 * - the card offers a build step for the CRM, or loses "What works now".
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ConnectResultCardView } from "../../integrations/components/ApiConnect";
import { resultCardEnabled } from "../../integrations/lib/connectResult";
import { returnNotice, zohoResultCard } from "./connect";

const ON = { NEXT_PUBLIC_INTEGRATIONS_RESULT_CARD: "1" };

function draw(search: string, env: Record<string, string | undefined>): string {
  const card = zohoResultCard(returnNotice(search), env);
  return card
    ? renderToStaticMarkup(createElement(ConnectResultCardView, { card, onNext: () => undefined }))
    : "";
}

describe("the CRM return result card", () => {
  it("shows the card with the unlocks line and no build offer when the flag is on", () => {
    const out = draw("connected=zoho", ON);
    expect(out).toContain('data-result-card="zoho"');
    expect(out).toContain("Sync deals, contacts and accounts with Zoho CRM.");
    expect(out).not.toContain("Build an app");
    expect(out).not.toContain("Start from the template");
    expect(out).not.toContain("/integrations");
  });

  it("draws no card for an error return", () => {
    expect(draw("connect_error=access_denied", ON)).toBe("");
  });

  it("draws no card with no return", () => {
    expect(draw("", ON)).toBe("");
  });

  it("draws no card with the flag off", () => {
    expect(draw("connected=zoho", {})).toBe("");
    expect(resultCardEnabled({})).toBe(false);
  });
});
