import { expect, test, type Page } from "@playwright/test";

import { install, startTurn, type Step } from "../chat-card-order-fixture";
import { captureContexts } from "./harness";

/**
 * The captures of the refusal lines of a late plain email card (task 6226).
 * It asserts the words of each line, and it captures the chat in dark mode
 * and in light mode at 1440 wide.
 *
 *     UX_OUT=/some/folder npx playwright test e2e/visual/late-plain-card.visual.ts --project=visual
 *
 * The stream asks one "Send this email?" card. The Approve gets the 409
 * `card_act` of the gateway, with the outcome of each test. The words are
 * the ones of `cardSend.cardActText` and of `late_card.TAKE_LOST`.
 */
const OUT = process.env.UX_OUT || "ux-shots/late-plain-card";
const RID = "d".repeat(32);
const DESKTOP = ["dark-1440", "light-1440"];
const TAKE_LOST =
  "Another card of this mail took the send first, so this card sent nothing. Check Sent in a few minutes.";

const STEPS: Step[] = [
  { ev: { type: "message_start", messageId: "m-1" } },
  { ev: { type: "delta", content: "Here is the mail to the plant team.", messageId: "m-1" } },
  { ev: { type: "message_end", messageId: "m-1" } },
  { ev: { type: "tool_start", id: "t-send", name: "send_email", args: {} } },
  { ev: { type: "custom", name: "confirmation_requested", value: {
    request_id: RID, title: "Send this email?",
    detail: "From Work · dev@e2e.test\nSubject: Plant visit on Friday",
    context: "To: p1@contoso.test, p2@contoso.test\n\nHello all,\n\nThe visit starts at 10:00.",
  } } },
  { wait: "never" },
];

/** The Approve gets a 409 `card_act` with *outcome* (and *message*). */
async function refuseWith(page: Page, outcome: string, message?: string) {
  await page.addInitScript(({ outcome, message }) => {
    const inner = window.fetch.bind(window);
    window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url.includes("/api/agent/respond-input")) {
        return new Response(JSON.stringify({ detail: {
          error: "card_act", outcome, ...(message ? { message } : {}),
        } }), { status: 409, headers: { "content-type": "application/json" } });
      }
      return inner(input, init);
    };
  }, { outcome, message });
}

const CASES: { name: string; outcome: string; message?: string; line: string }[] = [
  { name: "newer-sent", outcome: "newer_sent",
    line: "You already sent or scheduled this mail from another card or from Email. Check Sent." },
  { name: "newer-answered", outcome: "newer_answered",
    line: "You approved a newer card, so this card closed. Check Sent before you send again." },
  { name: "take-lost", outcome: "not_sent", message: TAKE_LOST, line: TAKE_LOST },
];

test.describe("the late plain card", () => {
  test.setTimeout(240_000);

  for (const c of CASES) {
    test(c.name, async ({ page }) => {
      await page.setViewportSize({ width: 1440, height: 900 });
      await install(page, { steps: STEPS }, { build: false });
      await refuseWith(page, c.outcome, c.message);
      await startTurn(page);
      const card = page.locator("[data-confirmation-card]");
      await expect(card).toContainText("Send this email?", { timeout: 60_000 });
      await card.getByRole("button", { name: "Approve", exact: true }).click();
      await expect(page.getByText(c.line, { exact: false })).toBeVisible({ timeout: 20_000 });
      await page.mouse.move(4, 4);
      await captureContexts(page, `late-plain-${c.name}`, { out: OUT, only: DESKTOP });
    });
  }
});
