import { expect, test, type Locator, type Page } from "@playwright/test";

import { RICH, RICH_LINE, richEditor, typeInWord, wordCentre } from "./email-rich-fixture";

/**
 * EM-CR (`email_app_master_plan.md` §18): one email reply, done in the MAIN
 * chat. Owner request of 2026-10-20: the assistant describes the email, the
 * reply card shows every person with a tick box, and a Reply or Reply all
 * switch that only changes the ticks (owner, 2026-10-24). The member edits
 * the text and presses Send, and the reply completes with no Email app opened.
 *
 * The page is the real `/chat` with the orchestrator. No gateway runs. The
 * stream is a `fetch` override in the page, as in `email-chat-cards.spec.ts`.
 * The email assistant runs as a delegated sub-agent, so its card arrives on
 * the parent's stream as `confirmation_requested` with a `reply` form, the
 * shape `request_confirmation(..., reply=form)` emits. The stream waits on
 * the card, as the run does, and goes on only when the page answers through
 * `POST /api/agent/respond-input`.
 *
 * What this holds: the description shows before the card; the card shows
 * the server's one list, the switch changes only the ticks, and the page
 * derives no recipient; the answer carries
 * the edited body and the shown lists; the run goes on and its result shows;
 * the page stays on `/chat` and calls no `/api/email/*` route.
 */


/**
 * The text box of the card (task 5909). A text with no mark is the box
 * itself. A text with marks opens the box on a click on its formatted view.
 */
/** The email routes that the page called, less the card's preview (task 5536):
 *  a read of the send converter that reads no mailbox and acts on nothing. */
async function actingEmailCalls(page: Page): Promise<string[]> {
  return (await emailCalls(page)).filter((c) => c !== "POST /api/email/markdown/preview");
}

async function cardText(scope: Page | Locator, name: string): Promise<Locator> {
  const body = scope.locator("[data-mail-body]").first();
  await body.waitFor();
  const view = body.locator('[role="textbox"]');
  if (await view.isVisible()) await view.click();
  return scope.getByRole("textbox", { name });
}

const RID = "5b1d0c2e8f6a4e0f9a3b7c1d2e4f6a8b";
const DESCRIPTION =
  "Kim Lee wrote about the quote for June. She asks you to confirm the price by Friday.";

const MAIL_ID = "0b0b0b0b-0000-4000-8000-00000000000b";

const REPLY_FORM = {
  message_id: MAIL_ID,
  notices: ["Outlook adds the email you answer below your reply."],
  mailbox: "Work · jane@acme.test",
  subject: "Re: Quote for June",
  original: {
    from: "Kim Lee <kim@contoso.test>",
    subject: "Quote for June",
    received: "2026-10-19T09:30:00Z",
    excerpt: "Hi Jane, can you confirm the June price by Friday? Lee and Ops are copied.",
  },
  recipients: {
    reply: { to: ["kim@contoso.test"], cc: [] },
    reply_all: { to: ["kim@contoso.test", "lee@contoso.test"], cc: ["ops@contoso.test"] },
  },
  // The server opens a mail with other people on it on Reply all (21.12).
  reply_all: true,
  body: "Hi Kim,\n\nThe June price stands. I confirm it.\n\nJane",
  note: "",
};

const RESULTS: Record<string, string> = {
  send: "Sent to kim@contoso.test, lee@contoso.test, with a copy to ops@contoso.test, from Work · jane@acme.test.",
  save: "Saved in Drafts of Work · jane@acme.test, to kim@contoso.test. Nothing was sent.",
  REJECT: "Reply discarded and cancelled. Nothing was sent.",
};

async function install(page: Page, form: Record<string, unknown> = REPLY_FORM) {
  await page.addInitScript(
    ({ rid, form, description, results }) => {
      window.localStorage.clear();
      const w = window as unknown as Record<string, unknown>;
      const answers: unknown[] = [];
      const emailCalls: string[] = [];
      w.__answers = answers;
      w.__emailCalls = emailCalls;
      const enc = new TextEncoder();
      const frame = (e: unknown) => enc.encode(`data: ${JSON.stringify(e)}\n\n`);
      const json = (body: unknown, status = 200) =>
        new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
      let answer: (a: string) => void = () => {};
      const answered = new Promise<string>((r) => { answer = r; });
      const orig = window.fetch.bind(window);
      window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
        const method = (init?.method ?? "GET").toUpperCase();
        const path = new URL(url, window.location.href).pathname;
        if (path.startsWith("/api/email/")) {
          emailCalls.push(`${method} ${path}`);
          if (path === "/api/email/reply-card/bcc") {
            // §21.15: the server takes the member's Bcc for this card.
            const body = JSON.parse(String(init?.body ?? "{}"));
            return json({ address: body.address, class: "org", mark: "added to this reply" });
          }
          return json({});
        }
        if (url.includes("/api/agent/respond-input")) {
          const body = JSON.parse(String(init?.body ?? "{}"));
          answers.push(body);
          answer(String(body.answer));
          return json({ ok: true });
        }
        if (url.includes("/api/chat/active-sessions")) return json([]);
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
            async start(c) {
              const send = (e: unknown) => {
                try { c.enqueue(frame(e)); } catch { /* closed */ }
              };
              send({ type: "message_start", messageId: "m-1" });
              send({ type: "delta", messageId: "m-1", content: `${description}\n\n` });
              send({ type: "tool_start", id: "t-1", name: "email_assistant", args: {} });
              send({ type: "tool_args", id: "t-1", args: { task: "Reply to the mail from Kim" } });
              send({
                type: "custom",
                name: "confirmation_requested",
                value: {
                  title: "Reply to Kim Lee <kim@contoso.test>?",
                  detail: "From Work · jane@acme.test · Re: Quote for June",
                  context: "",
                  request_id: rid,
                  reply: form,
                },
              });
              const said = await answered;
              let key = "REJECT";
              if (said.startsWith("APPROVE ")) key = JSON.parse(said.slice(8)).reply.action;
              send({
                type: "custom",
                name: "confirmation_resolved",
                value: { request_id: rid, answer: key === "REJECT" ? "REJECT" : "APPROVE" },
              });
              send({ type: "tool_end", id: "t-1", name: "email_assistant", success: true, result: results[key] });
              send({ type: "delta", messageId: "m-1", content: results[key] });
              send({ type: "message_end", messageId: "m-1" });
              send({ type: "done" });
              try { c.close(); } catch { /* closed */ }
            },
          });
          return new Response(stream, { status: 200, headers: { "content-type": "text/event-stream" } });
        }
        return orig(input, init);
      };
    },
    { rid: RID, form, description: DESCRIPTION, results: RESULTS },
  );
  await page.route("**/api/agent/list", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/models/all", (r) => r.fulfill({ json: { models: [], source: "mock" } }));
  await page.route(/.*\/api\/integrations\/status.*/, (r) => r.fulfill({ json: [] }));
  await page.route("**/api/memory/**", (r) => r.fulfill({ json: [] }));
}

async function ask(page: Page, form: Record<string, unknown> = REPLY_FORM) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await install(page, form);
  await page.goto("/chat");
  const picker = page.getByText("New session", { exact: true });
  const box = page.getByRole("textbox", { name: /^Message / });
  await expect(picker.or(box)).toBeVisible({ timeout: 60_000 });
  if (await picker.isVisible()) {
    await page.getByRole("button", { name: /General-purpose AI company brain/i }).click();
  }
  await expect(box).toBeEnabled({ timeout: 30_000 });
  await box.fill("What did Kim send me? Reply to her.");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText(DESCRIPTION).first()).toBeVisible({ timeout: 15_000 });
}

const answers = (page: Page) =>
  page.evaluate(() => (window as unknown as { __answers: Record<string, unknown>[] }).__answers.slice());
const emailCalls = (page: Page) =>
  page.evaluate(() => (window as unknown as { __emailCalls: string[] }).__emailCalls.slice());

function parsed(answer: unknown): Record<string, unknown> {
  const text = String(answer);
  expect(text.startsWith("APPROVE ")).toBe(true);
  return JSON.parse(text.slice("APPROVE ".length)).reply;
}

/** Task 5909: click in the middle of the card's text and type a word. The
 *  text box itself takes the click: no "Edit text" first, no second copy.
 *  Returns the text that Send must carry. */
async function typeInTheMiddle(page: Page, scope: Page | Locator, name: string, before: string, word: string): Promise<string> {
  const body = scope.locator("[data-mail-body]").first();
  await body.waitFor();
  await expect(body.getByRole("button", { name: "Edit text" })).toHaveCount(0);
  await expect(body.locator("[data-mail-preview]")).toHaveCount(0);
  const box = scope.getByRole("textbox", { name });
  await expect(box).toHaveCount(1);
  await expect(box).toHaveValue(before);
  // The app's own type, not monospace, and no resize handle.
  expect(await box.evaluate((el) => getComputedStyle(el).resize)).toBe("none");
  expect(await box.evaluate((el) => getComputedStyle(el).fontFamily)).not.toMatch(/mono/i);
  const bb = (await box.boundingBox())!;
  await box.click({ position: { x: bb.width / 2, y: bb.height / 2 } });
  const at = await box.evaluate((el) => (el as HTMLTextAreaElement).selectionStart);
  expect(at).toBeGreaterThan(0);
  expect(at).toBeLessThan(before.length);
  await page.keyboard.type(word);
  const want = before.slice(0, at) + word + before.slice(at);
  await expect(box).toHaveValue(want);
  return want;
}

/** True when *answer* carries *text*, as JSON or as JSON inside a string. */
function carries(answer: unknown, text: string): boolean {
  const s = JSON.stringify(answer);
  const once = JSON.stringify(text).slice(1, -1);
  return s.includes(once) || s.includes(JSON.stringify(once).slice(1, -1));
}

test.describe("the reply card in the main chat", () => {
  test.describe.configure({ timeout: 120_000 });

  test("task 5909: click in the middle of the reply text, type a word, Send carries it there", async ({ page }) => {
    await ask(page);
    const card = page.locator("[data-reply-card]");
    await expect(card).toBeVisible();
    const want = await typeInTheMiddle(page, card, "Reply text", REPLY_FORM.body, " kindly ");
    await card.locator("[data-reply-send]").click();
    await expect.poll(() => answers(page)).toHaveLength(1);
    const [a] = await answers(page);
    expect(parsed(a.answer).body).toBe(want);
  });

  test("task 5909 PR 2: a formatted reply shows once, a click in a word and a key change that word, Send holds the other lines", async ({ page }) => {
    await ask(page, { ...REPLY_FORM, body: RICH });
    const card = page.locator("[data-reply-card]");
    await expect(card).toBeVisible();
    const body = card.locator("[data-mail-body]").first();
    const editor = await richEditor(card, "Reply text");
    const want = await typeInWord(page, body, editor, "plan", "X");
    await card.locator("[data-reply-send]").click();
    await expect.poll(() => answers(page)).toHaveLength(1);
    const [a] = await answers(page);
    expect(parsed(a.answer).body).toBe(want);
  });

  test("task 5909 PR 2: a link of a formatted reply opens on a click, and a click on the words puts the cursor there", async ({ page }) => {
    await ask(page, { ...REPLY_FORM, body: "**Hi** Kim,\n\nSee the [plan](https://example.com/plan) for May." });
    await page.evaluate(() => {
      const w = window as unknown as { __opened: string[]; open: (u?: string) => null };
      w.__opened = [];
      w.open = (u?: string) => { w.__opened.push(String(u)); return null; };
    });
    const card = page.locator("[data-reply-card]");
    const editor = card.locator("[data-mail-rich]");
    await expect(editor).toBeVisible({ timeout: 20_000 });
    await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
    await page.waitForTimeout(300);
    await editor.locator("a", { hasText: "plan" }).click();
    await expect.poll(() => page.evaluate(() => (window as unknown as { __opened: string[] }).__opened)).toEqual(["https://example.com/plan"]);
    const at = await wordCentre(editor, "for May");
    await page.mouse.click(at.x, at.y);
    await expect(editor).toBeFocused();
    await expect(card.locator("textarea")).toHaveCount(0);
  });

  test("task 5909 PR 2: `__init__` in a formatted reply takes the text box", async ({ page }) => {
    const marked = "**Hi** Kim,\n\nUse __init__ in the code.\n\n- rates";
    await ask(page, { ...REPLY_FORM, body: marked });
    const card = page.locator("[data-reply-card]");
    await expect(card).toBeVisible();
    await page.waitForTimeout(1500);
    await expect(card.locator("[data-mail-rich]")).toHaveCount(0);
    const text = await cardText(card, "Reply text");
    await expect(text).toHaveValue(marked);
  });

  test("describe, card, every person ticked, edit, Send: the run goes on and says Sent", async ({ page }) => {
    await ask(page);
    const card = page.locator("[data-reply-card]");
    await expect(card).toBeVisible();
    // The card says what it answers, in the sender's words.
    await expect(card).toContainText("Kim Lee <kim@contoso.test>");
    await expect(card).toContainText("Quote for June");
    await expect(card.locator("[data-reply-excerpt]")).toContainText("confirm the June price");
    // ONE list: every person of the email, each ticked. Reply all is on.
    await expect(card.locator('[data-reply-mode="reply-all"]')).toHaveAttribute("aria-pressed", "true");
    const to = card.locator('[data-reply-recipients="to"]');
    await expect(to).toContainText("kim@contoso.test");
    await expect(to).toContainText("lee@contoso.test");
    await expect(card.locator('[data-reply-recipients="cc"]')).toContainText("ops@contoso.test");
    const summary = card.locator("[data-reply-summary]");
    await expect(summary).toHaveText("Reply to kim@contoso.test, lee@contoso.test");
    await expect(card.locator("[data-reply-notice]")).toHaveText(REPLY_FORM.notices[0]);
    await expect(card.locator("[data-reply-count]")).toContainText("Sends to 3 of 3");
    await expect(card.locator("[data-reply-left-out]")).toHaveCount(0);
    // Reply ticks the sender alone, and the card names who is left out.
    await card.locator('[data-reply-mode="reply"]').click();
    await expect(summary).toHaveText("Reply to kim@contoso.test");
    await expect(card.locator("[data-reply-left-out]")).toHaveText(
      "lee@contoso.test, ops@contoso.test will not get this.",
    );
    await expect(to).toContainText("lee@contoso.test");
    await page.screenshot({ path: "test-results/reply-one-list-sender.png" });
    await card.locator('[data-reply-mode="reply-all"]').click();
    await expect(card.locator("[data-reply-count]")).toContainText("Sends to 3 of 3");
    const box = (await cardText(card, "Reply text"));
    await expect(box).toHaveValue(REPLY_FORM.body);
    await box.fill("Hi all,\n\nConfirmed for June.\n\nJane");
    // The box holds the whole text: no inner scroll hides a line.
    const fits = await box.evaluate((el) => el.scrollHeight <= el.clientHeight + 2);
    expect(fits).toBe(true);
    await expect(card.locator("[data-reply-lines]")).toContainText("5 lines");
    await card.locator("[data-reply-send]").click();

    await expect.poll(() => answers(page)).toHaveLength(1);
    const [a] = await answers(page);
    expect(a).toMatchObject({ request_id: RID });
    expect(parsed(a.answer)).toEqual({
      action: "send",
      reply_all: true,
      body: "Hi all,\n\nConfirmed for June.\n\nJane",
      to: ["kim@contoso.test", "lee@contoso.test"],
      cc: ["ops@contoso.test"],
      bcc: [], // §21.15: the card always names its ticked Bcc
      message_id: MAIL_ID,
    });
    await expect(card).toHaveCount(0);
    await expect(page.getByText(RESULTS.send).first()).toBeVisible({ timeout: 15_000 });
    // No Email app opened, and the page reached no email route itself.
    expect(new URL(page.url()).pathname).toBe("/chat");
    expect(await actingEmailCalls(page)).toEqual([]);
  });

  test("a Bcc row: the proposed Bcc starts ticked, and a typed Bcc joins it (21.15)", async ({ page }) => {
    const withBcc = {
      ...REPLY_FORM,
      recipients: {
        reply: { to: ["kim@contoso.test"], cc: [], bcc: ["veena@acme.test"] },
        reply_all: { ...REPLY_FORM.recipients.reply_all, bcc: ["veena@acme.test"] },
      },
      marks: { "veena@acme.test": "added to this reply" },
    };
    await ask(page, withBcc);
    const card = page.locator("[data-reply-card]");
    const bcc = card.locator('[data-reply-recipients="bcc"]');
    await expect(bcc).toContainText("veena@acme.test");
    await expect(card.locator("[data-reply-bcc-note]")).toContainText("Bcc (hidden from the others)");
    await expect(card.locator("[data-reply-count]")).toContainText("Sends to 4 of 4");
    await card.getByRole("textbox", { name: "Add a Bcc address" }).fill("geo@acme.test");
    await card.locator("[data-reply-bcc-submit]").click();
    await expect(bcc).toContainText("geo@acme.test");
    await expect(card.locator("[data-reply-count]")).toContainText("Sends to 5 of 5");
    await page.screenshot({ path: "test-results/reply-bcc-light.png" });
    await card.locator("[data-reply-send]").click();
    await expect.poll(() => answers(page)).toHaveLength(1);
    const reply = parsed((await answers(page))[0].answer);
    expect(reply.bcc).toEqual(["veena@acme.test", "geo@acme.test"]);
    expect(await actingEmailCalls(page)).toEqual(["POST /api/email/reply-card/bcc"]);
  });

  test("a tick box takes a person off: the answer names only the ticked people", async ({ page }) => {
    await ask(page);
    const card = page.locator("[data-reply-card]");
    const count = card.locator("[data-reply-count]");
    await expect(count).toContainText("Sends to 3 of 3");
    await card.getByRole("checkbox", { name: "Send to lee@contoso.test" }).uncheck();
    await expect(count).toContainText("Sends to 2 of 3");
    await expect(card.locator("[data-reply-summary]")).toHaveText("Reply to kim@contoso.test");
    await page.screenshot({ path: "test-results/reply-ticks-light.png" });
    // No ticked To: nothing can go.
    await card.getByRole("checkbox", { name: "Send to kim@contoso.test" }).uncheck();
    await expect(card.locator("[data-reply-send]")).toBeDisabled();
    await card.getByRole("checkbox", { name: "Send to kim@contoso.test" }).check();
    await card.locator("[data-reply-send]").click();
    await expect.poll(() => answers(page)).toHaveLength(1);
    const reply = parsed((await answers(page))[0].answer);
    expect(reply.to).toEqual(["kim@contoso.test"]);
    expect(reply.cc).toEqual(["ops@contoso.test"]);
    expect(reply.reply_all).toBe(true);
  });

  test("a held card lists every person with the new address unticked, and words on each", async ({ page }) => {
    const held = {
      ...REPLY_FORM,
      reply_all: true,
      classes: { "kim@contoso.test": "thread", "lee@contoso.test": "new", "ops@contoso.test": "org" },
      ticked: {
        reply: { to: ["kim@contoso.test"], cc: [] },
        reply_all: { to: ["kim@contoso.test"], cc: ["ops@contoso.test"] },
      },
      marks: {
        "lee@contoso.test": "new address — not in your contacts · on Kim Lee's original email",
        "ops@contoso.test": "you usually copy them",
      },
    };
    await ask(page, held);
    const card = page.locator("[data-reply-card]");
    await expect(card.locator('[data-reply-mode="reply-all"]')).toHaveAttribute("aria-pressed", "true");
    await expect(card.locator('[data-reply-person="ops@contoso.test"]')).toContainText(
      "you usually copy them",
    );
    await expect(card.locator("[data-reply-left-out]")).toHaveText("lee@contoso.test will not get this.");
    await expect(card.getByRole("checkbox", { name: "Send to lee@contoso.test" })).not.toBeChecked();
    await expect(card.getByRole("checkbox", { name: "Send to kim@contoso.test" })).toBeChecked();
    await expect(card.locator('[data-reply-mark="new"]')).toBeVisible();
    await expect(card.locator("[data-reply-count]")).toContainText("Sends to 2 of 3");
    await page.screenshot({ path: "test-results/reply-ticks-held.png" });
    await card.locator("[data-reply-save]").click();
    await expect.poll(() => answers(page)).toHaveLength(1);
    const reply = parsed((await answers(page))[0].answer);
    expect(reply.to).toEqual(["kim@contoso.test"]);
    expect(reply.cc).toEqual(["ops@contoso.test"]);
  });

  test("Save to Drafts answers save, with every ticked person", async ({ page }) => {
    await ask(page);
    const card = page.locator("[data-reply-card]");
    await card.locator("[data-reply-save]").click();
    await expect.poll(() => answers(page)).toHaveLength(1);
    expect(parsed((await answers(page))[0].answer)).toEqual({
      action: "save",
      reply_all: true,
      body: REPLY_FORM.body,
      to: ["kim@contoso.test", "lee@contoso.test"],
      cc: ["ops@contoso.test"],
      bcc: [], // §21.15: the card always names its ticked Bcc
      message_id: MAIL_ID,
    });
    await expect(page.getByText(RESULTS.save).first()).toBeVisible({ timeout: 15_000 });
    expect(await actingEmailCalls(page)).toEqual([]);
  });

  test("Discard answers REJECT, and nothing is sent", async ({ page }) => {
    await ask(page);
    const card = page.locator("[data-reply-card]");
    await card.locator("[data-reply-discard]").click();
    // A Discard is a Reject: it waits 5 s for Undo (#916) before the POST.
    await expect.poll(() => answers(page), { timeout: 15_000 }).toHaveLength(1);
    expect((await answers(page))[0]).toMatchObject({ request_id: RID, answer: "REJECT" });
    await expect(card).toHaveCount(0);
    await expect(page.getByText(RESULTS.REJECT).first()).toBeVisible({ timeout: 15_000 });
    expect(await actingEmailCalls(page)).toEqual([]);
  });

  test("an earlier Reply never wins: the ticks of the card are what goes", async ({ page }) => {
    await ask(page);
    const card = page.locator("[data-reply-card]");
    await card.locator('[data-reply-mode="reply"]').click();
    await card.getByRole("checkbox", { name: "Send to ops@contoso.test" }).check();
    await card.locator("[data-reply-send]").click();
    await expect.poll(() => answers(page)).toHaveLength(1);
    const reply = parsed((await answers(page))[0].answer);
    expect(reply.to).toEqual(["kim@contoso.test"]);
    expect(reply.cc).toEqual(["ops@contoso.test"]);
  });

  test("the Link field keeps the selection, holds the text, and gives focus back (task 5536)", async ({ page }) => {
    await ask(page);
    const card = page.locator("[data-reply-card]");
    const box = await cardText(card, "Reply text");
    await box.fill("See the terms.");
    await box.evaluate((el: HTMLTextAreaElement) => el.setSelectionRange(8, 13));
    const linkButton = card.getByRole("button", { name: "Link", exact: true });
    await linkButton.click();
    const field = card.getByRole("textbox", { name: "Link address" });
    await expect(field).toBeFocused();
    // The text cannot change under the kept selection (review P2-b).
    await expect(box).toHaveAttribute("readonly", "");
    await expect(card.getByRole("button", { name: "Bold" })).toBeDisabled();
    // Escape closes the field, and focus goes back to the text box with its
    // selection (review P2-c).
    await field.press("Escape");
    await expect(field).toHaveCount(0);
    await expect(box).toBeFocused();
    expect(await box.evaluate((el: HTMLTextAreaElement) => [el.selectionStart, el.selectionEnd])).toEqual([8, 13]);
    await expect(box).not.toHaveAttribute("readonly", "");
    // Add link wraps the kept words, and focus comes back.
    await linkButton.click();
    await field.fill("example.com/terms");
    await field.press("Enter");
    await expect(box).toHaveValue("See the [terms](https://example.com/terms).");
    await expect(box).toBeFocused();
  });

  test("an empty body cannot be sent", async ({ page }) => {
    await ask(page);
    const card = page.locator("[data-reply-card]");
    await (await cardText(card, "Reply text")).fill("   ");
    await expect(card.locator("[data-reply-send]")).toBeDisabled();
    await expect(card.locator("[data-reply-save]")).toBeDisabled();
    expect(await answers(page)).toEqual([]);
  });
});
