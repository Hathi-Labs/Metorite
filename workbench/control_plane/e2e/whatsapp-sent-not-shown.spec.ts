import { expect, test, type Page } from "@playwright/test";

/**
 * Task 6754: a WhatsApp message that went out, and that the chat could not save, tells the member
 * so. Without the words the chat looks as if nothing was sent, and the member sends it again.
 *
 * Mutation: drop the `recorded === false` line of `doSendText` in `whatsapp/page.tsx`.
 *
 *     npx playwright test e2e/whatsapp-sent-not-shown.spec.ts --project=chromium
 */
const WORDS = "Your message was sent, but this chat could not save it. Do not send it again.";
const MEMBER = {
  authenticated: true, email: "asha@example.com", name: "Asha Rao", is_active: true, is_admin: true,
  features: ["whatsapp"], permissions: ["*"], capabilities: [], roles: ["admin"],
  organization: { id: "org1", slug: "acme", display_name: "Acme" },
};
const ACCOUNT = {
  id: "acc1", phone_number: "+91 98765 43210", phone_number_id: "1", waba_id: "2", display_name: "Front desk",
  avatar_color: "#2563eb", sync_status: "live", sync_error: null, history_import_phase: 0, quality_rating: null,
  last_synced_at: null, is_default: true, provider: "cloud_api",
};
const CHAT = {
  id: "chat1", account_id: "acc1", wa_chat_id: "919800000001", kind: "dm", name: "Kaveri Stores", category: null,
  status: "NEEDS_REPLY", last_message_at: "2026-12-24T06:00:00Z", last_snippet: "When does it ship?", window_open: true,
  window_expires_at: "2027-12-24T06:00:00Z", snoozed_until: null, labels: [], avatar_url: null,
};
const MESSAGE = {
  id: "m1", chat_id: "chat1", wa_message_id: "w1", direction: "in", kind: "text", sender_name: "Kaveri Stores",
  body_text: "When does it ship?", transcript_text: null, quoted_wa_message_id: null, categories: [], intent: null,
  send_regime: null, sent_at: "2026-12-24T06:00:00Z",
};

/** What the send answers. */
type Answer = { status?: number; json?: object; body?: string };
const went = (recorded: boolean): Answer =>
  ({ json: { wa_message_id: "w2", send_regime: "session", ...(recorded ? {} : { recorded: false }) } });

async function send(page: Page, answer: Answer) {
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/auth/me") return route.fulfill({ json: MEMBER });
    if (path === "/api/whatsapp/accounts") return route.fulfill({ json: [ACCOUNT] });
    if (path === "/api/whatsapp/chats") return route.fulfill({ json: [CHAT] });
    if (path === "/api/whatsapp/chats/chat1/messages") return route.fulfill({ json: [MESSAGE] });
    if (path === "/api/whatsapp/chats/chat1/send") {
      return route.fulfill(answer);
    }
    if (path === "/api/whatsapp/streams") {
      return route.fulfill({ json: { needs_reply: 1, waiting: 0, groups: 0, all: 1, snoozed: 0 } });
    }
    if (/^\/api\/whatsapp\/(templates|labels|saved-replies|categories)/.test(path)) return route.fulfill({ json: [] });
    if (path.startsWith("/api/whatsapp/")) return route.fulfill({ status: 404, json: { detail: "off" } });
    return route.fulfill({ json: {} });
  });
  await page.goto("/whatsapp");
  await page.getByText("Kaveri Stores").first().click();
  const box = page.getByPlaceholder(/reply|message/i).last();
  await box.fill("It ships on Friday.");
  const answered = page.waitForResponse("**/chats/chat1/send");
  await box.press("Control+Enter");
  await answered;
  await expect(box).toHaveValue(answer.status ? "It ships on Friday." : "");
}

test("a message that the chat could not save says that it went", async ({ page }) => {
  await send(page, went(false));
  await expect(page.getByText(WORDS)).toBeVisible();
});

test("a message that the chat saved says nothing more", async ({ page }) => {
  await send(page, went(true));
  await expect(page.getByText(WORDS)).toHaveCount(0);
});

/** Task 7466: the box showed "HTTP 500". Mutation: give `HTTP ${res.status}` in `lib/api.ts` again. */
const UNREADABLE = "We can't read the saved sign-in for this number, so this did not go through. " +
  "Contact support. Do not disconnect the number, because that deletes its chats.";
for (const [name, answer, words] of [
  ["a bare 500", { status: 500, body: "Internal Server Error" },
    "Something went wrong on our side. Check what was saved or sent before you try again."],
  ["a sign-in that does not decrypt", { status: 503, json: { detail: UNREADABLE } }, UNREADABLE],
] as const) {
  test(`a failed send has words and keeps the text: ${name}`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await send(page, answer);
    await expect(page.getByText(words)).toBeVisible();
    await expect(page.getByText(/HTTP/)).toHaveCount(0);
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/inbox-390-${answer.status}.png` });
  });
}
