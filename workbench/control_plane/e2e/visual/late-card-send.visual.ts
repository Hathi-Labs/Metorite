import { expect, test, type Page } from "@playwright/test";

import { captureContexts } from "./harness";

/**
 * Task 5642: the line of an email card after Send, in each state.
 *
 * The real `/chat`. No gateway runs: the page's fetch is stubbed, as in
 * `e2e/email-chat-reply.spec.ts`. The stream draws ONE new-mail card and
 * then waits. The stub of `respond-input` answers as the gateway does for a
 * card that waits (`ok`) or for a parked card (`late_card.py`): the mail went,
 * the card expired, or an earlier press sent it. A hold keeps the answer back,
 * so the "Sending…" line shows.
 *
 * A rig, not a fence: `cardSend.test.ts` holds the words. Delete this file
 * after the review, or keep it for the verifier.
 */

const RID = "5b1d0c2e8f6a4e0f9a3b7c1d2e4f6a8c";
const AT = "2026-12-08T09:41:00+00:00";
const OUT = "ux-shots/late-card-send";

const FORM = {
  kind: "new", message_id: "", mailbox: "Work · jane@acme.test", subject: "Rates for May",
  original: { from: "", subject: "", received: "", excerpt: "" },
  recipients: { reply: { to: ["kim@contoso.test"], cc: [] }, reply_all: { to: ["kim@contoso.test"], cc: [] } },
  reply_all: true, body: "Hi Kim,\n\nThe rates for May are attached.\n\nJane", max_body: 20000,
  draft_id: "", note: "", notices: [], files: [],
};

type Answer = { status: number; body: unknown } | "hold";

const ANSWERS: Record<string, Answer> = {
  // A live card: the run took the answer. The reply says if the mail went.
  live: { status: 200, body: { ok: true } },
  sending: "hold",
  sent: { status: 200, body: { ok: true, card: { action: "send", at: AT } } },
  refused: { status: 409, body: { detail: {
    error: "card_act", outcome: "expired",
    message: "This card expired, so nothing was sent. Ask the assistant to draft it again." } } },
  already: { status: 409, body: { detail: {
    error: "card_act", outcome: "already_sent", at: AT,
    message: "This email already went at 09:41 UTC. It was not sent again." } } },
};

async function install(page: Page, answer: Answer) {
  await page.addInitScript(
    ({ rid, form, answer }) => {
      window.localStorage.clear();
      const enc = new TextEncoder();
      const frame = (e: unknown) => enc.encode(`data: ${JSON.stringify(e)}\n\n`);
      const json = (body: unknown, status = 200) =>
        new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
      const orig = window.fetch.bind(window);
      window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
        const method = (init?.method ?? "GET").toUpperCase();
        if (url.includes("/api/agent/respond-input")) {
          if (answer === "hold") return new Promise<Response>(() => {});
          return json(answer.body, answer.status);
        }
        if (url.includes("/api/email/")) return json({});
        if (url.includes("/api/chat/active-sessions")) return json([]);
        if (url.includes("/api/chat/pending-asks")) return json([]);
        if (url.includes("/api/auth/me")) {
          return json({
            email: "jane@acme.test", user_id: "jane", authenticated: true, is_active: true,
            organization: { id: "00000000-0000-0000-0000-0000000000e2", slug: "e2e" },
            roles: ["owner"], legacy_role: "executive", features: ["chat", "email"],
            features_denied: [], agents: ["orchestrator", "email-assistant"], permissions: ["*"],
            capabilities: [], denied: [], is_admin: true,
          });
        }
        if (url.includes("/api/health")) return json({ gateway: "up", build: "e2e" });
        if (url.includes("/api/chat/sessions")) {
          if (url.includes("/room")) return json({ detail: "not a room" }, 404);
          return method === "GET" ? json([]) : json({ ok: true, saved: 1, unchanged: [] });
        }
        if (url.includes("/api/agent/chat")) {
          const body = JSON.parse(String(init?.body ?? "{}"));
          if (body.reconnect) return json({}, 404);
          const stream = new ReadableStream<Uint8Array>({
            start(c) {
              c.enqueue(frame({ type: "message_start", messageId: "m-1" }));
              c.enqueue(frame({ type: "delta", messageId: "m-1", content: "Here is the email to Kim. Check it, then press Send.\n\n" }));
              c.enqueue(frame({
                type: "custom", name: "confirmation_requested",
                value: { title: "Send this email to kim@contoso.test?",
                         detail: "New email to kim@contoso.test", context: "", request_id: rid, reply: form },
              }));
            },
          });
          return new Response(stream, { status: 200, headers: { "content-type": "text/event-stream" } });
        }
        return orig(input, init);
      };
    },
    { rid: RID, form: FORM, answer },
  );
  await page.route("**/api/agent/list", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/models/all", (r) => r.fulfill({ json: { models: [], source: "mock" } }));
  await page.route(/.*\/api\/integrations\/status.*/, (r) => r.fulfill({ json: [] }));
  await page.route("**/api/memory/**", (r) => r.fulfill({ json: [] }));
}

async function drawCard(page: Page) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/chat");
  const picker = page.getByText("New session", { exact: true });
  const box = page.getByRole("textbox", { name: /^Message / });
  await expect(picker.or(box)).toBeVisible({ timeout: 90_000 });
  if (await picker.isVisible()) {
    await page.getByRole("button", { name: /General-purpose AI company brain/i }).click();
  }
  await expect(box).toBeEnabled({ timeout: 30_000 });
  await box.fill("Email Kim the rates for May.");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.locator("[data-new-mail-card]")).toBeVisible({ timeout: 30_000 });
}

const ONLY = ["dark-1440", "light-1440", "compact-1440", "accent-violet-1440", "mobile-390"];

test.describe("the line of an email card after Send", () => {
  test.describe.configure({ timeout: 240_000 });

  test("the card that waits", async ({ page }) => {
    await install(page, ANSWERS.live);
    await drawCard(page);
    await captureContexts(page, "card-waits", { out: OUT, only: ONLY });
  });

  for (const [state, words] of [
    ["live", /You pressed Send · .*The reply below says if it went\./],
    ["sending", /Sending… /],
    ["sent", /Sent \d\d:\d\d · /],
    ["refused", /Not sent · .*This card expired\. Ask the assistant to draft it again\./],
    ["already", /Already sent at \d\d:\d\d · /],
  ] as const) {
    test(`after Send: ${state}`, async ({ page }) => {
      await install(page, ANSWERS[state]);
      await drawCard(page);
      await page.locator("[data-new-mail-card]").getByRole("button", { name: "Send", exact: true }).click();
      await expect(page.getByText(words).first()).toBeVisible({ timeout: 15_000 });
      await expect(page.getByText(/Approved · /)).toHaveCount(0);
      await captureContexts(page, `after-send-${state}`, { out: OUT, only: ONLY });
    });
  }
});
